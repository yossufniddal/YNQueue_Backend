from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import create_access_token, get_current_user, verify_password
from ..db import get_db
from ..schemas import LoginRequest, TokenResponse, UserResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, db: Connection = Depends(get_db)):
    row = db.execute(
        text(
            "SELECT UserId, Username, DisplayName, Role, PasswordHash, IsActive, LastLoginAt "
            "FROM dbo.Users WHERE Username = :u"
        ),
        {"u": req.username},
    ).mappings().first()

    if not row or not row["IsActive"] or not verify_password(req.password, row["PasswordHash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")

    db.execute(
        text("UPDATE dbo.Users SET LastLoginAt = SYSUTCDATETIME() WHERE UserId = :uid"),
        {"uid": row["UserId"]},
    )

    token = create_access_token(row["UserId"], row["Username"], row["Role"])
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "user_id": row["UserId"],
            "username": row["Username"],
            "display_name": row["DisplayName"],
            "role": row["Role"],
            "is_active": row["IsActive"],
            "last_login_at": row["LastLoginAt"],
        },
    }


@router.get("/me", response_model=UserResponse)
def me(user: dict = Depends(get_current_user)):
    return {
        "user_id": user["UserId"],
        "username": user["Username"],
        "display_name": user["DisplayName"],
        "role": user["Role"],
        "is_active": user["IsActive"],
        "last_login_at": None,
    }
