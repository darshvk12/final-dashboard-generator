import asyncio
from motor.motor_asyncio import AsyncIOMotorClient
import bcrypt
import uuid
from datetime import datetime, timezone

# MongoDB connection
MONGO_URL = "mongodb://localhost:27017"
DB_NAME = "myapp"

async def init_db():
    # Connect to MongoDB
    client = AsyncIOMotorClient(MONGO_URL)
    db = client[DB_NAME]
    
    # Create test user
    test_user = {
        "id": str(uuid.uuid4()),
        "email": "test@example.com",
        "name": "Test User",
        "password": bcrypt.hashpw("test123".encode('utf-8'), bcrypt.gensalt()).decode('utf-8'),
        "created_at": datetime.now(timezone.utc)
    }
    
    # Check if user exists
    existing_user = await db.users.find_one({"email": test_user["email"]})
    if not existing_user:
        await db.users.insert_one(test_user)
        print(f"Created test user: {test_user['email']}")
    else:
        print(f"Test user already exists: {test_user['email']}")

if __name__ == "__main__":
    asyncio.run(init_db())