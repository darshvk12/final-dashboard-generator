FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /srv/server
COPY server/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY server/ ./
COPY --from=web /web/dist /srv/web/dist
RUN useradd --create-home app && mkdir /data && chown app /data
USER app
ENV APP_ENV=production DATA_DIR=/data PORT=8000
VOLUME /data
EXPOSE 8000
# Set FORWARDED_ALLOW_IPS to your proxy's address so rate limits see real visitor addresses.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers"]
