from fastapi import Security, HTTPException, Depends, Request
from fastapi.security import OAuth2PasswordBearer, APIKeyHeader, APIKeyQuery
from jose import JWTError, jwt
from passlib.context import CryptContext
from datetime import datetime, timedelta
import os
import secrets
from enum import Enum
from pydantic import BaseModel
from typing import List, Optional
from collections import defaultdict
import time
import logging

# Secret Management
def get_secret(secret_name: str, default: Optional[str] = None) -> Optional[str]:
    """
    Retrieves a secret from a secure location (e.g., a vault).
    For now, it reads from environment variables.
    """
    return os.environ.get(secret_name, default)

# Security Event Logging
security_logger = logging.getLogger("security")
security_logger.setLevel(logging.INFO)
file_handler = logging.FileHandler("security_events.log")
formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
file_handler.setFormatter(formatter)
security_logger.addHandler(file_handler)

def log_security_event(message: str, user: str = "anonymous"):
    security_logger.info(f"User '{user}': {message}")

class Role(str, Enum):
    ADMIN = "admin"
    USER = "user"

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

class User(BaseModel):
    username: str
    hashed_password: str = ""
    roles: List[Role] = [Role.USER]
    disabled: Optional[bool] = None

async def get_user(username: str) -> Optional[User]:
    """Look up a user from the database by username."""
    from database import get_db_connection, close_db_connection
    db = await get_db_connection()
    try:
        cursor = await db.execute(
            "SELECT username, hashed_password, roles, disabled FROM users WHERE username = ?",
            (username,),
        )
        row = await cursor.fetchone()
        await cursor.close()
        if row is None:
            return None
        return User(
            username=row["username"],
            hashed_password=row["hashed_password"],
            roles=[Role(r.strip()) for r in row["roles"].split(",")],
            disabled=bool(row["disabled"]),
        )
    finally:
        await close_db_connection(db)

async def register_user(username: str, password: str, roles: List[Role] = None) -> bool:
    """Create a new user in the database. Returns True if created, False if already exists."""
    from database import get_db_connection, close_db_connection
    if roles is None:
        roles = [Role.USER]
    hashed = pwd_context.hash(password)
    roles_str = ",".join(r.value for r in roles)
    db = await get_db_connection()
    try:
        await db.execute(
            "INSERT OR IGNORE INTO users (username, hashed_password, roles) VALUES (?, ?, ?)",
            (username, hashed, roles_str),
        )
        await db.commit()
        return True
    except Exception:
        return False
    finally:
        await close_db_connection(db)


async def seed_default_admin():
    """Create a default admin user if no users exist. Password comes from env or defaults."""
    from database import get_db_connection, close_db_connection
    db = await get_db_connection()
    try:
        cursor = await db.execute("SELECT COUNT(*) as cnt FROM users")
        row = await cursor.fetchone()
        await cursor.close()
        if row["cnt"] == 0:
            admin_password = os.environ.get("DEFAULT_ADMIN_PASSWORD", "changeme")
            await register_user("admin", admin_password, [Role.ADMIN, Role.USER])
            logger.info("[security] Seeded default admin user (username: admin). Change the password!")
    finally:
        await close_db_connection(db)


# API Key Authentication
API_KEY_NAME = "access_token"

# In a real application, these keys would be stored securely, e.g., in a vault or database
API_KEYS = {
    get_secret("API_KEY", secrets.token_hex(32)): datetime.utcnow()
}

api_key_query = APIKeyQuery(name=API_KEY_NAME, auto_error=False)
api_key_header = APIKeyHeader(name=API_KEY_NAME, auto_error=False)

async def get_api_key(
    api_key_query: str = Security(api_key_query),
    api_key_header: str = Security(api_key_header),
):
    key = api_key_query or api_key_header
    if key in API_KEYS:
        log_security_event(f"API key authentication successful for key ending in ...{key[-4:]}")
        return key
    else:
        log_security_event(f"Failed API key authentication attempt with key ending in ...{key[-4:] if key else 'N/A'}")
        raise HTTPException(status_code=403, detail="Could not validate credentials")

def rotate_api_keys(max_age_days: int = 30):
    """
    Removes API keys that are older than max_age_days.
    A new key is not generated here, but should be done by a separate process.
    """
    now = datetime.utcnow()
    for key, creation_date in list(API_KEYS.items()):
        if (now - creation_date).days > max_age_days:
            del API_KEYS[key]
            log_security_event(f"Rotated API key ending in ...{key[-4:]}")

# JWT Token Authentication
SECRET_KEY = get_secret("SECRET_KEY", "a_secret_key")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: timedelta = None):
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=15)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

async def get_current_user(token: str = Depends(oauth2_scheme)):
    credentials_exception = HTTPException(
        status_code=401,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        log_security_event("JWT Error: Could not validate credentials")
        raise credentials_exception
    user = await get_user(username)
    if user is None:
        log_security_event(f"User '{username}' not found in database", user=username)
        raise credentials_exception
    return user

async def get_current_active_user(current_user: User = Depends(get_current_user)):
    if current_user.disabled:
        log_security_event(f"Inactive user '{current_user.username}' attempted to access a protected route", user=current_user.username)
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user

def has_role(role: Role):
    def role_checker(current_user: User = Depends(get_current_active_user)):
        if role not in current_user.roles:
            log_security_event(f"User '{current_user.username}' without role '{role.value}' attempted to access a protected route", user=current_user.username)
            raise HTTPException(status_code=403, detail="Operation not permitted")
        return current_user
    return role_checker

# Rate Limiting
user_request_counts = defaultdict(lambda: (0, 0))
ip_request_counts = defaultdict(lambda: (0, 0))

def user_rate_limit(limit: int = 100, window: int = 60):
    async def rate_limiter(request: Request, current_user: User = Depends(get_current_active_user)):
        user_id = current_user.username
        current_time = int(time.time())
        count, start_time = user_request_counts[user_id]

        if current_time > start_time + window:
            # New window
            user_request_counts[user_id] = (1, current_time)
        else:
            if count >= limit:
                log_security_event(f"User '{user_id}' exceeded rate limit", user=user_id)
                raise HTTPException(status_code=429, detail="Rate limit exceeded for user")
            user_request_counts[user_id] = (count + 1, start_time)
    return rate_limiter

def ip_rate_limit(limit: int = 1000, window: int = 60):
    async def rate_limiter(request: Request):
        ip = request.client.host
        current_time = int(time.time())
        count, start_time = ip_request_counts[ip]

        if current_time > start_time + window:
            # New window
            ip_request_counts[ip] = (1, current_time)
        else:
            if count >= limit:
                log_security_event(f"IP '{ip}' exceeded rate limit")
                raise HTTPException(status_code=429, detail="Rate limit exceeded for IP")
            ip_request_counts[ip] = (count + 1, start_time)
    return rate_limiter
