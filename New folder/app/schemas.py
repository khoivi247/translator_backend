from typing import Literal, Optional

from pydantic import BaseModel, EmailStr, Field

TranslationType = Literal["translate", "dubbing", "extract"]
TranslationStatus = Literal["processing", "completed", "failed"]
TransactionType = Literal["credit", "debit"]
TransactionStatus = Literal["pending", "success", "failed"]
UserRole = Literal["user", "admin"]


class UserOut(BaseModel):
    id: int
    name: str
    username: Optional[str] = None
    email: str
    role: str
    credits: int
    last_checkin_at: Optional[str] = None
    created_at: Optional[str] = None


class AuthResponse(BaseModel):
    token: str
    user: UserOut


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    username: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=40,
        pattern=r"^[a-zA-Z0-9_.-]+$",
    )
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=72)


class ForgotPasswordIn(BaseModel):
    email: EmailStr


class ResetPasswordIn(BaseModel):
    token: str = Field(min_length=10)
    password: str = Field(min_length=8, max_length=72)


class GoogleLoginIn(BaseModel):
    credential: str = Field(min_length=20)


class ProfileUpdateIn(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    current_password: Optional[str] = Field(default=None, max_length=72)
    new_password: Optional[str] = Field(default=None, min_length=8, max_length=72)


class TranslationIn(BaseModel):
    type: TranslationType
    name: str = Field(min_length=1, max_length=255)
    status: TranslationStatus = "completed"
    duration: Optional[str] = None
    credits: int = Field(default=0, ge=0, le=100000)
    source_lang: Optional[str] = Field(default=None, max_length=20)
    target_lang: Optional[str] = Field(default=None, max_length=20)


class TranslationOut(BaseModel):
    id: int
    user_id: int
    type: str
    status: str
    name: str
    duration: Optional[str] = None
    credits: int
    source_lang: Optional[str] = None
    target_lang: Optional[str] = None
    created_at: Optional[str] = None


class TransactionIn(BaseModel):
    amount: int = Field(gt=0, le=100000000)
    type: TransactionType = "credit"
    status: TransactionStatus = "success"
    method: str = Field(default="Bank Transfer", max_length=50)
    reference: Optional[str] = Field(default=None, max_length=100)


class UsageIn(BaseModel):
    feature: Literal["dubbing", "subtitle", "translate", "extract", "other"]
    quantity: int = Field(default=1, ge=1, le=20)


class TransactionOut(BaseModel):
    id: int
    user_id: int
    amount: int
    type: str
    status: str
    method: str
    reference: Optional[str] = None
    created_at: Optional[str] = None


class TransactionSummary(BaseModel):
    total_used: int
    total_recharged: int
    balance: int


class AdminUserUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    role: Optional[UserRole] = None
    credits: Optional[int] = Field(default=None, ge=0)


class AdminStats(BaseModel):
    users: int
    admins: int
    translations: int
    transactions: int
    credits_in_circulation: int
