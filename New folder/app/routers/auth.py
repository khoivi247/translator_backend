import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import urlopen

from fastapi import APIRouter, Depends, HTTPException, status

from ..config import settings
from ..db import execute, execute_returning, fetch_one
from ..deps import get_current_user, get_db
from ..schemas import (
    AuthResponse,
    ForgotPasswordIn,
    GoogleLoginIn,
    LoginIn,
    ProfileUpdateIn,
    RegisterIn,
    ResetPasswordIn,
    UserOut,
)
from ..security import (
    create_access_token,
    hash_password,
    hash_reset_token,
    new_reset_token,
    utc_after_minutes,
    utc_now_string,
    verify_password,
)

router = APIRouter()

USER_COLUMNS = "id, name, username, email, role, credits, last_checkin_at, created_at"
CHECKIN_REWARD = 50
CHECKIN_INTERVAL_HOURS = 6
CHECKIN_FORMAT = "%Y-%m-%d %H:%M:%S"


def public_user(row: dict) -> dict:
    return {
        key: row[key]
        for key in ("id", "name", "username", "email", "role", "credits", "last_checkin_at", "created_at")
        if key in row
    }


def checkin_state(user: dict) -> dict:
    last_value = user.get("last_checkin_at")
    if not last_value:
        return {
            "can_checkin": True,
            "last_checkin_at": None,
            "next_checkin_at": None,
            "reward": CHECKIN_REWARD,
            "interval_hours": CHECKIN_INTERVAL_HOURS,
        }

    last = datetime.strptime(last_value, CHECKIN_FORMAT).replace(tzinfo=timezone.utc)
    next_at = last + timedelta(hours=CHECKIN_INTERVAL_HOURS)
    now = datetime.now(timezone.utc)
    return {
        "can_checkin": now >= next_at,
        "last_checkin_at": last_value,
        "next_checkin_at": next_at.strftime(CHECKIN_FORMAT),
        "reward": CHECKIN_REWARD,
        "interval_hours": CHECKIN_INTERVAL_HOURS,
    }


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterIn, db=Depends(get_db)):
    email = str(payload.email).strip().lower()
    username = (payload.username or "").strip().lower() or None

    if fetch_one(db, "SELECT id FROM users WHERE email = ?", (email,)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email đã được đăng ký")
    if username and fetch_one(db, "SELECT id FROM users WHERE username = ?", (username,)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tên đăng nhập đã tồn tại")

    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    user = execute_returning(
        db,
        f"INSERT INTO users (name, username, email, password_hash) VALUES (?, ?, ?, ?) RETURNING {USER_COLUMNS}",
        (payload.name.strip(), username, email, password_hash),
    )
    if not user:
        raise HTTPException(status_code=500, detail="Không thể tạo tài khoản")

    return {
        "token": create_access_token(user["id"], user["email"], user["role"]),
        "user": public_user(user),
    }


@router.post("/login", response_model=AuthResponse)
def login(payload: LoginIn, db=Depends(get_db)):
    identifier = str(payload.email).strip().lower()
    user = fetch_one(
        db,
        f"SELECT {USER_COLUMNS}, password_hash FROM users "
        "WHERE email = ? OR lower(username) = ? LIMIT 1",
        (identifier, identifier),
    )
    if not user or not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email/tên đăng nhập hoặc mật khẩu không đúng",
        )

    return {
        "token": create_access_token(user["id"], user["email"], user["role"]),
        "user": public_user(user),
    }


@router.post("/google", response_model=AuthResponse)
def google_login(payload: GoogleLoginIn, db=Depends(get_db)):
    if not settings.google_client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google login chưa được cấu hình trên máy chủ",
        )

    try:
        with urlopen(
            f"https://oauth2.googleapis.com/tokeninfo?id_token={quote(payload.credential)}",
            timeout=10,
        ) as response:
            profile = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Không xác thực được tài khoản Google",
        ) from exc

    audience = str(profile.get("aud") or "")
    if audience != settings.google_client_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google token không hợp lệ")
    if str(profile.get("email_verified", "")).lower() not in ("true", "1"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Email Google chưa được xác minh")

    email = str(profile.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Google token thiếu email")

    user = fetch_one(db, f"SELECT {USER_COLUMNS} FROM users WHERE email = ?", (email,))
    if not user:
        name = str(profile.get("name") or email.split("@")[0] or "Google User").strip()[:120]
        user = execute_returning(
            db,
            f"INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?) RETURNING {USER_COLUMNS}",
            (name, email, hash_password(secrets.token_urlsafe(32))),
        )
    if not user:
        raise HTTPException(status_code=500, detail="Không thể tạo tài khoản Google")

    return {
        "token": create_access_token(user["id"], user["email"], user["role"]),
        "user": public_user(user),
    }


@router.get("/me", response_model=UserOut)
def me(user=Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(payload: ProfileUpdateIn, user=Depends(get_current_user), db=Depends(get_db)):
    assignments = []
    params = []

    if payload.name is not None:
        assignments.append("name = ?")
        params.append(payload.name.strip())

    if payload.new_password is not None:
        if not payload.current_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cần nhập mật khẩu hiện tại để đổi mật khẩu",
            )
        current = fetch_one(db, "SELECT password_hash FROM users WHERE id = ?", (user["id"],))
        if not current or not verify_password(payload.current_password, current["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mật khẩu hiện tại không đúng",
            )
        try:
            assignments.append("password_hash = ?")
            params.append(hash_password(payload.new_password))
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if not assignments:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Không có trường cần cập nhật")

    assignments.append("updated_at = CURRENT_TIMESTAMP")
    params.append(user["id"])
    execute(db, f"UPDATE users SET {', '.join(assignments)} WHERE id = ?", params)

    return fetch_one(db, f"SELECT {USER_COLUMNS} FROM users WHERE id = ?", (user["id"],))


@router.get("/checkin")
def get_checkin_status(user=Depends(get_current_user)):
    return checkin_state(user)


@router.post("/checkin")
def checkin(user=Depends(get_current_user), db=Depends(get_db)):
    state = checkin_state(user)
    if not state["can_checkin"]:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Bạn cần đợi đến {state['next_checkin_at']} (UTC) để điểm danh tiếp",
        )

    now = utc_now_string()
    reference = f"CHECKIN-{user['id']}-{int(time.time())}"
    transaction = execute_returning(
        db,
        "INSERT INTO transactions (user_id, amount, type, status, method, reference) "
        "VALUES (?, ?, 'credit', 'success', 'Check-in', ?) RETURNING *",
        (user["id"], CHECKIN_REWARD, reference),
    )
    execute(
        db,
        "UPDATE users SET last_checkin_at = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (now, user["id"]),
    )
    updated = fetch_one(db, f"SELECT {USER_COLUMNS} FROM users WHERE id = ?", (user["id"],))
    next_at = (
        datetime.strptime(now, CHECKIN_FORMAT).replace(tzinfo=timezone.utc)
        + timedelta(hours=CHECKIN_INTERVAL_HOURS)
    ).strftime(CHECKIN_FORMAT)

    return {
        "message": f"Điểm danh thành công, nhận {CHECKIN_REWARD} credit",
        "reward": CHECKIN_REWARD,
        "credits": updated["credits"] if updated else user["credits"],
        "last_checkin_at": now,
        "next_checkin_at": next_at,
        "can_checkin": False,
        "transaction": transaction,
        "user": public_user(updated) if updated else None,
    }


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordIn, db=Depends(get_db)):
    email = str(payload.email).strip().lower()
    user = fetch_one(db, "SELECT id FROM users WHERE email = ?", (email,))

    response = {"message": "Nếu email tồn tại, hướng dẫn đặt lại mật khẩu đã được tạo."}

    if user:
        token, token_hash = new_reset_token()
        execute(
            db,
            "INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (?, ?, ?)",
            (user["id"], token_hash, utc_after_minutes(settings.reset_token_expire_minutes)),
        )
        if settings.debug:
            response["reset_token"] = token

    return response


@router.post("/reset-password")
def reset_password(payload: ResetPasswordIn, db=Depends(get_db)):
    token_hash = hash_reset_token(payload.token)
    reset = fetch_one(
        db,
        "SELECT id, user_id FROM password_resets WHERE token_hash = ? AND used = 0 AND expires_at > ? ORDER BY id DESC LIMIT 1",
        (token_hash, utc_now_string()),
    )
    if not reset:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token đặt lại mật khẩu không hợp lệ hoặc đã hết hạn",
        )

    try:
        password_hash = hash_password(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    execute(
        db,
        "UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (password_hash, reset["user_id"]),
    )
    execute(db, "UPDATE password_resets SET used = 1 WHERE user_id = ?", (reset["user_id"],))

    return {"message": "Đặt lại mật khẩu thành công"}
