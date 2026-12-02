from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel

from ..db import execute, execute_returning, fetch_all, fetch_one
from ..deps import get_current_user, get_db, require_admin
from ..schemas import (
    TransactionIn,
    TransactionOut,
    TransactionStatus,
    TransactionSummary,
    TransactionType,
    UsageIn,
)

router = APIRouter()

USAGE_COSTS = {
    "dubbing": 50,
    "subtitle": 50,
    "translate": 15,
    "extract": 15,
    "other": 15,
}


class TransactionStatusUpdate(BaseModel):
    status: TransactionStatus


def get_owned_transaction(db, transaction_id: int, user: dict) -> dict:
    row = fetch_one(db, "SELECT * FROM transactions WHERE id = ?", (transaction_id,))
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giao dịch")
    if user.get("role") != "admin" and row["user_id"] != user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền truy cập")
    return row


@router.get("", response_model=list[TransactionOut])
def list_transactions(
    type: Optional[TransactionType] = Query(default=None),
    status_filter: Optional[TransactionStatus] = Query(default=None, alias="status"),
    user_id: Optional[int] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    clauses = []
    params = []

    if user.get("role") == "admin":
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
    else:
        clauses.append("user_id = ?")
        params.append(user["id"])

    if type:
        clauses.append("type = ?")
        params.append(type)
    if status_filter:
        clauses.append("status = ?")
        params.append(status_filter)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.extend([limit, offset])

    return fetch_all(
        db,
        f"SELECT * FROM transactions {where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        params,
    )


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_transaction(payload: TransactionIn, user=Depends(get_current_user), db=Depends(get_db)):
    is_admin = user.get("role") == "admin"

    if not is_admin and payload.type == "debit":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ admin có thể tạo giao dịch trừ credit",
        )

    transaction_status = payload.status
    if not is_admin and transaction_status == "success":
        transaction_status = "pending"

    reference = (payload.reference or "").strip() or f"TXN-{uuid4().hex[:12].upper()}"
    if fetch_one(db, "SELECT id FROM transactions WHERE reference = ?", (reference,)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Mã giao dịch đã tồn tại")

    row = execute_returning(
        db,
        "INSERT INTO transactions (user_id, amount, type, status, method, reference) "
        "VALUES (?, ?, ?, ?, ?, ?) RETURNING *",
        (
            user["id"],
            payload.amount,
            payload.type,
            transaction_status,
            payload.method,
            reference,
        ),
    )
    if not row:
        raise HTTPException(status_code=500, detail="Không thể tạo giao dịch")
    return row


@router.get("/summary", response_model=TransactionSummary)
def transaction_summary(user=Depends(get_current_user), db=Depends(get_db)):
    row = fetch_one(
        db,
        "SELECT "
        "COALESCE(SUM(CASE WHEN type = 'debit' AND status = 'success' THEN amount ELSE 0 END), 0) AS total_used, "
        "COALESCE(SUM(CASE WHEN type = 'credit' AND status = 'success' THEN amount ELSE 0 END), 0) AS total_recharged, "
        "(SELECT credits FROM users WHERE id = ?) AS balance "
        "FROM transactions WHERE user_id = ?",
        (user["id"], user["id"]),
    )
    return {
        "total_used": int(row["total_used"] or 0),
        "total_recharged": int(row["total_recharged"] or 0),
        "balance": int(row["balance"] or 0),
    }


@router.post("/use")
def use_credits(payload: UsageIn, user=Depends(get_current_user), db=Depends(get_db)):
    cost = USAGE_COSTS[payload.feature] * payload.quantity
    account = fetch_one(db, "SELECT credits FROM users WHERE id = ?", (user["id"],))
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy tài khoản")

    balance = int(account["credits"] or 0)
    if balance < cost:
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=f"Không đủ credit. Cần {cost}, hiện có {balance}",
        )

    reference = f"USE-{uuid4().hex[:16].upper()}"
    transaction = execute_returning(
        db,
        "INSERT INTO transactions (user_id, amount, type, status, method, reference) "
        "VALUES (?, ?, 'debit', 'success', ?, ?) RETURNING *",
        (user["id"], cost, f"Usage: {payload.feature}", reference),
    )
    updated = fetch_one(db, "SELECT credits FROM users WHERE id = ?", (user["id"],))

    return {
        "message": f"Đã trừ {cost} credit",
        "feature": payload.feature,
        "cost": cost,
        "credits": int(updated["credits"] or 0) if updated else balance - cost,
        "transaction": transaction,
    }


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_transaction(transaction_id: int, user=Depends(get_current_user), db=Depends(get_db)):
    return get_owned_transaction(db, transaction_id, user)


@router.patch("/{transaction_id}", response_model=TransactionOut)
def update_transaction_status(
    transaction_id: int,
    payload: TransactionStatusUpdate,
    admin=Depends(require_admin),
    db=Depends(get_db),
):
    existing = fetch_one(db, "SELECT * FROM transactions WHERE id = ?", (transaction_id,))
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy giao dịch")
    if existing["status"] == "success" and payload.status != "success":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Không thể hoàn tác giao dịch đã cộng/trừ credit",
        )

    execute(db, "UPDATE transactions SET status = ? WHERE id = ?", (payload.status, transaction_id))
    return fetch_one(db, "SELECT * FROM transactions WHERE id = ?", (transaction_id,))
