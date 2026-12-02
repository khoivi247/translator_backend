from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..db import execute, fetch_all, fetch_one
from ..deps import get_db, require_admin
from ..schemas import AdminStats, AdminUserUpdate, UserOut

router = APIRouter()

USER_COLUMNS = "id, name, username, email, role, credits, last_checkin_at, created_at"


@router.get("/users", response_model=list[UserOut])
def list_users(
    search: Optional[str] = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin=Depends(require_admin),
    db=Depends(get_db),
):
    if search:
        pattern = f"%{search.strip()}%"
        return fetch_all(
            db,
            f"SELECT {USER_COLUMNS} FROM users "
            "WHERE name LIKE ? OR username LIKE ? OR email LIKE ? "
            "ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (pattern, pattern, pattern, limit, offset),
        )

    return fetch_all(
        db,
        f"SELECT {USER_COLUMNS} FROM users ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        (limit, offset),
    )


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    payload: AdminUserUpdate,
    admin=Depends(require_admin),
    db=Depends(get_db),
):
    existing = fetch_one(db, f"SELECT {USER_COLUMNS} FROM users WHERE id = ?", (user_id,))
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy người dùng")

    assignments = []
    params = []

    if payload.name is not None:
        assignments.append("name = ?")
        params.append(payload.name.strip())
    if payload.role is not None:
        assignments.append("role = ?")
        params.append(payload.role)
    if payload.credits is not None:
        assignments.append("credits = ?")
        params.append(payload.credits)

    if not assignments:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Không có trường cần cập nhật")

    assignments.append("updated_at = CURRENT_TIMESTAMP")
    params.append(user_id)
    execute(db, f"UPDATE users SET {', '.join(assignments)} WHERE id = ?", params)

    return fetch_one(db, f"SELECT {USER_COLUMNS} FROM users WHERE id = ?", (user_id,))


@router.get("/stats", response_model=AdminStats)
def stats(admin=Depends(require_admin), db=Depends(get_db)):
    row = fetch_one(
        db,
        "SELECT "
        "(SELECT COUNT(*) FROM users) AS users, "
        "(SELECT COUNT(*) FROM users WHERE role = 'admin') AS admins, "
        "(SELECT COUNT(*) FROM translations) AS translations, "
        "(SELECT COUNT(*) FROM transactions) AS transactions, "
        "(SELECT COALESCE(SUM(credits), 0) FROM users) AS credits_in_circulation",
    )
    return {
        "users": int(row["users"] or 0),
        "admins": int(row["admins"] or 0),
        "translations": int(row["translations"] or 0),
        "transactions": int(row["transactions"] or 0),
        "credits_in_circulation": int(row["credits_in_circulation"] or 0),
    }
