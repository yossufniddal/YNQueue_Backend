from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.engine import Connection

from ..auth import hash_password, require_admin
from ..db import get_db
from ..schemas import UserCreate, UserPasswordReset, UserResponse, UserUpdate

router = APIRouter(prefix="/api/users", tags=["users"])


_FIELD_MAP = {
    "display_name": "DisplayName",
    "role": "Role",
    "is_active": "IsActive",
}


def _row_to_response(row) -> dict:
    return {
        "user_id": row["UserId"],
        "username": row["Username"],
        "display_name": row["DisplayName"],
        "role": row["Role"],
        "is_active": bool(row["IsActive"]),
        "last_login_at": row["LastLoginAt"],
    }


def _get_or_404(db: Connection, user_id: int) -> dict:
    row = db.execute(
        text(
            "SELECT UserId, Username, DisplayName, Role, IsActive, LastLoginAt "
            "FROM dbo.Users WHERE UserId = :uid"
        ),
        {"uid": user_id},
    ).mappings().first()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return _row_to_response(row)


@router.get("", response_model=list[UserResponse])
def list_users(
    include_inactive: bool = False,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    where = "" if include_inactive else "WHERE IsActive = 1"
    rows = db.execute(
        text(
            "SELECT UserId, Username, DisplayName, Role, IsActive, LastLoginAt "
            f"FROM dbo.Users {where} ORDER BY Username"
        )
    ).mappings().all()
    return [_row_to_response(r) for r in rows]


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    exists = db.execute(
        text("SELECT 1 FROM dbo.Users WHERE Username = :u"), {"u": body.username}
    ).first()
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Username '{body.username}' is taken")

    uid = db.execute(
        text(
            "INSERT INTO dbo.Users (Username, PasswordHash, DisplayName, Role, IsActive) "
            "OUTPUT inserted.UserId "
            "VALUES (:username, :password_hash, :display_name, :role, :is_active)"
        ),
        {
            "username": body.username,
            "password_hash": hash_password(body.password),
            "display_name": body.display_name,
            "role": body.role,
            "is_active": body.is_active,
        },
    ).scalar_one()
    return _get_or_404(db, uid)


@router.get("/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    return _get_or_404(db, user_id)


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    body: UserUpdate,
    db: Connection = Depends(get_db),
    actor: dict = Depends(require_admin),
):
    fields = body.model_dump(exclude_unset=True)
    if not fields:
        return _get_or_404(db, user_id)

    if user_id == actor["UserId"] and fields.get("is_active") is False:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot deactivate yourself")
    if user_id == actor["UserId"] and "role" in fields and fields["role"] != "Admin":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot demote yourself")

    set_parts = [f"{_FIELD_MAP[k]} = :{k}" for k in fields if k in _FIELD_MAP]
    set_parts.append("UpdatedAt = SYSUTCDATETIME()")
    set_clause = ", ".join(set_parts)

    params = dict(fields)
    params["uid"] = user_id
    result = db.execute(
        text(f"UPDATE dbo.Users SET {set_clause} WHERE UserId = :uid"),
        params,
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")

    return _get_or_404(db, user_id)


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(
    user_id: int,
    body: UserPasswordReset,
    db: Connection = Depends(get_db),
    _: dict = Depends(require_admin),
):
    result = db.execute(
        text(
            "UPDATE dbo.Users SET PasswordHash = :ph, UpdatedAt = SYSUTCDATETIME() "
            "WHERE UserId = :uid"
        ),
        {"ph": hash_password(body.new_password), "uid": user_id},
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return None


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    db: Connection = Depends(get_db),
    actor: dict = Depends(require_admin),
):
    """Soft delete (sets IsActive = 0). DeskSessions and TicketEvents reference users
    historically, so hard delete is not safe."""
    if user_id == actor["UserId"]:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot delete yourself")
    result = db.execute(
        text("UPDATE dbo.Users SET IsActive = 0, UpdatedAt = SYSUTCDATETIME() WHERE UserId = :uid"),
        {"uid": user_id},
    )
    if result.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return None
