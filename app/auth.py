from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import text
from sqlalchemy.engine import Connection

from .config import get_settings
from .db import get_db

security = HTTPBearer(auto_error=True)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash or password_hash == "REPLACE_WITH_REAL_HASH":
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(user_id: int, username: str, role: str) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=s.jwt_expire_hours)).timestamp()),
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm)


def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(security),
    db: Connection = Depends(get_db),
) -> dict:
    s = get_settings()
    try:
        payload = jwt.decode(creds.credentials, s.jwt_secret, algorithms=[s.jwt_algorithm])
        user_id = int(payload["sub"])
    except (JWTError, KeyError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")

    row = db.execute(
        text(
            "SELECT UserId, Username, DisplayName, Role, IsActive "
            "FROM dbo.Users WHERE UserId = :uid"
        ),
        {"uid": user_id},
    ).mappings().first()

    if not row or not row["IsActive"]:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or inactive")
    return dict(row)


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["Role"] != "Admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin role required")
    return user
