from datetime import date, datetime
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator


class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=255)
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Укажите корректный email")
        return value

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Имя пользователя должно содержать не менее 2 символов")
        return value


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    username: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class BoardCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)


class BoardUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name", "description", mode="before")
    @classmethod
    def reject_null_text_fields(cls, value):
        if value is None:
            raise ValueError("Поле не может быть null; передайте строку или пустую строку")
        return value


class MemberAdd(BaseModel):
    email: str = Field(min_length=5, max_length=255)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
            raise ValueError("Укажите корректный email")
        return value


class ColumnCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ColumnUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class CardCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    assignee_id: int | None = None
    due_date: date | None = None


class CardUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=10000)
    assignee_id: int | None = None
    due_date: date | None = None

    @field_validator("title", "description", mode="before")
    @classmethod
    def reject_null_text_fields(cls, value):
        if value is None:
            raise ValueError("Поле не может быть null; передайте строку или пустую строку")
        return value


class CardMove(BaseModel):
    column_id: int
    position: int = Field(ge=0)


class CommentCreate(BaseModel):
    content: str = Field(min_length=1, max_length=5000)


class CommentOut(BaseModel):
    id: int
    content: str
    created_at: datetime
    user: UserOut


class CardOut(BaseModel):
    id: int
    column_id: int
    title: str
    description: str
    assignee: UserOut | None
    due_date: date | None
    position: float
    created_at: datetime
    updated_at: datetime


class ColumnOut(BaseModel):
    id: int
    name: str
    position: float
    cards: list[CardOut]


class MemberOut(BaseModel):
    id: int
    email: str
    username: str
    role: str


class BoardOut(BaseModel):
    id: int
    name: str
    description: str
    owner_id: int
    owner: UserOut
    members: list[MemberOut]
    columns: list[ColumnOut]
    created_at: datetime


class BoardListOut(BaseModel):
    id: int
    name: str
    description: str
    owner_id: int
