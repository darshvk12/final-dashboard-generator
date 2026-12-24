"""Stripe subscriptions. A plan only ever changes from a signed Stripe webhook, never from the browser."""
from __future__ import annotations

import logging

import stripe
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .auth import current_user
from .db import User, get_db

router = APIRouter(prefix="/api/billing")
log = logging.getLogger("dashgen")
stripe.api_key = config.STRIPE_SECRET_KEY
ACTIVE = {"active", "trialing", "past_due"}


class Checkout(BaseModel):
    plan: str


@router.get("/plans")
def plans():
    return {"plans": [{"id": k, **v} for k, v in config.PLANS.items()], "enabled": bool(config.STRIPE_SECRET_KEY)}


@router.post("/checkout")
def checkout(body: Checkout, user: User = Depends(current_user), db: Session = Depends(get_db)):
    price = config.STRIPE_PRICES.get(body.plan)
    if not config.STRIPE_SECRET_KEY or not price:
        raise HTTPException(503, "Payments aren't set up on this server yet.")
    if user.stripe_subscription:
        raise HTTPException(409, "You already have a subscription. Change it under Manage billing.")
    try:
        if not user.stripe_customer:
            user.stripe_customer = stripe.Customer.create(email=user.email, name=user.name, metadata={"user_id": user.id}).id
            db.commit()
        s = stripe.checkout.Session.create(mode="subscription", customer=user.stripe_customer, line_items=[{"price": price, "quantity": 1}],
                                           success_url=f"{config.APP_URL}/account?paid=1", cancel_url=f"{config.APP_URL}/account")
    except stripe.StripeError:
        log.exception("Stripe checkout failed")
        raise HTTPException(502, "The payment provider didn't respond. You haven't been charged. Try again.") from None
    return {"url": s.url}


@router.post("/portal")
def portal(user: User = Depends(current_user)):
    if not config.STRIPE_SECRET_KEY or not user.stripe_customer:
        raise HTTPException(409, "There is no billing account yet.")
    try:
        return {"url": stripe.billing_portal.Session.create(customer=user.stripe_customer, return_url=f"{config.APP_URL}/account").url}
    except stripe.StripeError:
        log.exception("Stripe portal failed")
        raise HTTPException(502, "The payment provider didn't respond. Try again.") from None


def fetch_subscription(sub_id: str) -> dict:
    return stripe.Subscription.retrieve(sub_id).to_dict()


@router.post("/webhook")
async def webhook(request: Request, db: Session = Depends(get_db)):
    if not config.STRIPE_WEBHOOK_SECRET:
        raise HTTPException(503, "Webhook secret is not set.")
    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(payload, request.headers.get("stripe-signature", ""), config.STRIPE_WEBHOOK_SECRET)
    except (ValueError, stripe.SignatureVerificationError):
        raise HTTPException(400, "Invalid signature.") from None
    if not event["type"].startswith("customer.subscription."):
        return {"ok": True}
    # Events can arrive late or out of order, so act on Stripe's current state rather than the event's copy.
    try:
        sub = fetch_subscription(event["data"]["object"]["id"])
    except stripe.StripeError:
        log.exception("Could not read the subscription")
        raise HTTPException(502, "Retry later.") from None
    user = db.scalar(select(User).where(User.stripe_customer == sub["customer"]))
    if not user:
        log.warning("Subscription event for an unknown customer")
        return {"ok": True}
    price = sub["items"]["data"][0]["price"]["id"]
    plan = next((p for p, x in config.STRIPE_PRICES.items() if x and x == price), None)
    if sub["status"] in ACTIVE and plan:
        user.plan, user.stripe_subscription = plan, sub["id"]
    elif sub["status"] in ACTIVE:
        log.error("Subscription uses a price that is not in STRIPE_PRICE_PRO or STRIPE_PRICE_BUSINESS")
    elif user.stripe_subscription in (None, sub["id"]):
        user.plan, user.stripe_subscription = "free", None
    db.commit()
    return {"ok": True}
