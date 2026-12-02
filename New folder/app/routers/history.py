from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..db import execute, execute_returning, fetch_all, fetch_one
from ..deps import get_current_user, get_db
from ..schemas import TranslationIn, TranslationOut, TranslationStatus, TranslationType

router = APIRouter()


def get_owned_translation(db, translation_id: int, user: dict) -> dict:
    row = fetch_one(db, "SELECT * FROM translations WHERE id = ?", (translation_id,))
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lịch sử")
    if user.get("role") != "admin" and row["user_id"] != user["id"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền truy cập")
    return row


@router.get("", response_model=list[TranslationOut])
def list_translations(
    type: Optional[TranslationType] = Query(default=None),
    status_filter: Optional[TranslationStatus] = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user=Depends(get_current_user),
    db=Depends(get_db),
):
    clauses = []
    params = []

    if user.get("role") != "admin":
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
        f"SELECT * FROM translations {where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
        params,
    )


@router.post("", response_model=TranslationOut, status_code=status.HTTP_201_CREATED)
def create_translation(payload: TranslationIn, user=Depends(get_current_user), db=Depends(get_db)):
    if payload.credits > user.get("credits", 0):
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail="Không đủ credit")

    row = execute_returning(
        db,
        "INSERT INTO translations (user_id, type, status, name, duration, credits, source_lang, target_lang) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?) RETURNING *",
        (
            user["id"],
            payload.type,
            payload.status,
            payload.name.strip(),
            payload.duration,
            payload.credits,
            payload.source_lang,
            payload.target_lang,
        ),
    )
    if not row:
        raise HTTPException(status_code=500, detail="Không thể tạo lịch sử")

    if payload.credits > 0:
        execute(
            db,
            "INSERT INTO transactions (user_id, amount, type, status, method, reference) "
            "VALUES (?, ?, 'debit', 'success', 'Usage', ?)",
            (user["id"], payload.credits, f"translation-{row['id']}"),
        )
        row = fetch_one(db, "SELECT * FROM translations WHERE id = ?", (row["id"],))

    return row


@router.get("/{translation_id}", response_model=TranslationOut)
def get_translation(translation_id: int, user=Depends(get_current_user), db=Depends(get_db)):
    return get_owned_translation(db, translation_id, user)


@router.delete("/{translation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_translation(translation_id: int, user=Depends(get_current_user), db=Depends(get_db)):
    get_owned_translation(db, translation_id, user)
    execute(db, "DELETE FROM translations WHERE id = ?", (translation_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
