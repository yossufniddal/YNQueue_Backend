"""Bootstrap helper: set/reset the password of a user (creates if missing).

Usage:
    python scripts/set_admin_password.py <username> <new_password> [role]

If the user does not exist, it is created with the given role (default: Admin).
Existing users keep their role; only the password is updated.
"""
import sys
from pathlib import Path

# allow running from project root
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402

from app.auth import hash_password  # noqa: E402
from app.db import get_engine  # noqa: E402


VALID_ROLES = {"Admin", "Operator", "Display", "Viewer"}


def main() -> int:
    if len(sys.argv) not in (3, 4):
        print(__doc__)
        return 2

    username, password = sys.argv[1], sys.argv[2]
    role = sys.argv[3] if len(sys.argv) == 4 else "Admin"
    if role not in VALID_ROLES:
        print(f"Invalid role: {role}. Must be one of {sorted(VALID_ROLES)}.")
        return 2

    pw_hash = hash_password(password)

    engine = get_engine()
    with engine.begin() as conn:
        existing = conn.execute(
            text("SELECT UserId, Role FROM dbo.Users WHERE Username = :u"),
            {"u": username},
        ).mappings().first()

        if existing:
            conn.execute(
                text(
                    "UPDATE dbo.Users SET PasswordHash = :ph, IsActive = 1, "
                    "UpdatedAt = SYSUTCDATETIME() WHERE Username = :u"
                ),
                {"ph": pw_hash, "u": username},
            )
            print(f"Updated password for existing user '{username}' (role={existing['Role']}).")
        else:
            conn.execute(
                text(
                    "INSERT INTO dbo.Users (Username, PasswordHash, DisplayName, Role) "
                    "VALUES (:u, :ph, :dn, :r)"
                ),
                {"u": username, "ph": pw_hash, "dn": username.title(), "r": role},
            )
            print(f"Created {role} user '{username}'.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
