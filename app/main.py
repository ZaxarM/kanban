from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from . import models, schemas
from .database import Base, engine, get_db
from .models import Board, BoardColumn, BoardMember, Card, Comment, User
from .security import create_access_token, get_current_user, hash_password, verify_password


Base.metadata.create_all(bind=engine)
app = FastAPI(title="Kanban MVP", version="1.0.0", description="Минимальная Kanban-доска для командной работы")
STATIC_DIR = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC_DIR / "index.html")


def board_for_user(db: Session, board_id: int, user: User) -> Board:
    board = db.scalar(
        select(Board)
        .where(Board.id == board_id)
        .options(
            joinedload(Board.owner),
            selectinload(Board.members).joinedload(BoardMember.user),
            selectinload(Board.columns).selectinload(BoardColumn.cards).joinedload(Card.assignee),
        )
    )
    if board is None:
        raise HTTPException(status_code=404, detail="Доска не найдена")
    if board.owner_id != user.id and not any(member.user_id == user.id for member in board.members):
        raise HTTPException(status_code=403, detail="Нет доступа к этой доске")
    return board


def board_for_column(db: Session, column_id: int, user: User) -> tuple[BoardColumn, Board]:
    column = db.get(BoardColumn, column_id)
    if column is None:
        raise HTTPException(status_code=404, detail="Колонка не найдена")
    board = board_for_user(db, column.board_id, user)
    return column, board


def card_for_user(db: Session, card_id: int, user: User) -> tuple[Card, Board]:
    card = db.scalar(select(Card).where(Card.id == card_id).options(joinedload(Card.column)))
    if card is None:
        raise HTTPException(status_code=404, detail="Карточка не найдена")
    board = board_for_user(db, card.column.board_id, user)
    return card, board


def ensure_assignee_is_member(db: Session, board: Board, assignee_id: int | None):
    if assignee_id is None:
        return
    allowed = assignee_id == board.owner_id or db.scalar(
        select(BoardMember.user_id).where(
            BoardMember.board_id == board.id,
            BoardMember.user_id == assignee_id,
        )
    ) is not None
    if not allowed:
        raise HTTPException(status_code=400, detail="Исполнитель должен быть владельцем или участником доски")


def board_to_dict(board: Board) -> dict:
    member_data = [
        {"id": member.user.id, "email": member.user.email, "username": member.user.username, "role": "member"}
        for member in board.members
    ]
    return {
        "id": board.id,
        "name": board.name,
        "description": board.description,
        "owner_id": board.owner_id,
        "owner": board.owner,
        "members": member_data,
        "columns": [
            {
                "id": column.id,
                "name": column.name,
                "position": column.position,
                "cards": [
                    {
                        "id": card.id,
                        "column_id": card.column_id,
                        "title": card.title,
                        "description": card.description,
                        "assignee": card.assignee,
                        "due_date": card.due_date,
                        "position": card.position,
                        "created_at": card.created_at,
                        "updated_at": card.updated_at,
                    }
                    for card in sorted(column.cards, key=lambda item: item.position)
                ],
            }
            for column in sorted(board.columns, key=lambda item: item.position)
        ],
        "created_at": board.created_at,
    }


@app.post("/api/auth/register", response_model=schemas.TokenOut, status_code=201)
def register(data: schemas.RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == data.email)):
        raise HTTPException(status_code=409, detail="Пользователь с таким email уже существует")
    user = User(email=data.email, username=data.username, password_hash=hash_password(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Пользователь с таким email уже существует")
    db.refresh(user)
    return {"access_token": create_access_token(user.id), "user": user}


@app.post("/api/auth/login", response_model=schemas.TokenOut)
def login(data: schemas.LoginIn, db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный email или пароль")
    return {"access_token": create_access_token(user.id), "user": user}


@app.get("/api/me", response_model=schemas.UserOut)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@app.get("/api/boards", response_model=list[schemas.BoardListOut])
def list_boards(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return db.scalars(
        select(Board)
        .outerjoin(BoardMember, BoardMember.board_id == Board.id)
        .where(or_(Board.owner_id == current_user.id, BoardMember.user_id == current_user.id))
        .distinct()
        .order_by(Board.created_at.desc())
    ).all()


@app.post("/api/boards", response_model=schemas.BoardOut, status_code=201)
def create_board(data: schemas.BoardCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Название доски не может быть пустым")
    board = Board(name=name, description=data.description.strip(), owner_id=current_user.id)
    db.add(board)
    db.flush()
    for position, title in enumerate(("К выполнению", "В работе", "Готово")):
        db.add(BoardColumn(board_id=board.id, name=title, position=position))
    db.commit()
    return board_to_dict(board_for_user(db, board.id, current_user))


@app.get("/api/boards/{board_id}", response_model=schemas.BoardOut)
def get_board(board_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return board_to_dict(board_for_user(db, board_id, current_user))


@app.patch("/api/boards/{board_id}", response_model=schemas.BoardOut)
def update_board(board_id: int, data: schemas.BoardUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    board = board_for_user(db, board_id, current_user)
    if board.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Изменять настройки доски может только владелец")
    updates = data.model_dump(exclude_unset=True)
    if "name" in updates:
        updates["name"] = updates["name"].strip()
        if not updates["name"]:
            raise HTTPException(status_code=422, detail="Название доски не может быть пустым")
    if "description" in updates:
        updates["description"] = updates["description"].strip()
    for key, value in updates.items():
        setattr(board, key, value)
    db.commit()
    return board_to_dict(board_for_user(db, board_id, current_user))


@app.delete("/api/boards/{board_id}", status_code=204)
def delete_board(board_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    board = board_for_user(db, board_id, current_user)
    if board.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Удалять доску может только владелец")
    db.delete(board)
    db.commit()


@app.post("/api/boards/{board_id}/members", response_model=schemas.BoardOut, status_code=201)
def add_member(board_id: int, data: schemas.MemberAdd, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    board = board_for_user(db, board_id, current_user)
    if board.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Добавлять участников может только владелец")
    email = data.email.strip().lower()
    member = db.scalar(select(User).where(User.email == email))
    if member is None:
        raise HTTPException(status_code=404, detail="Пользователь с таким email не зарегистрирован")
    if member.id == board.owner_id:
        raise HTTPException(status_code=400, detail="Владелец уже имеет доступ к доске")
    if db.get(BoardMember, (board.id, member.id)) is None:
        db.add(BoardMember(board_id=board.id, user_id=member.id))
        db.commit()
    return board_to_dict(board_for_user(db, board_id, current_user))


@app.delete("/api/boards/{board_id}/members/{user_id}", response_model=schemas.BoardOut)
def remove_member(board_id: int, user_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    board = board_for_user(db, board_id, current_user)
    if board.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Удалять участников может только владелец")
    membership = db.get(BoardMember, (board.id, user_id))
    if membership is not None:
        for column in board.columns:
            for card in column.cards:
                if card.assignee_id == user_id:
                    card.assignee_id = None
        board.members.remove(membership)
        db.commit()
    return board_to_dict(board_for_user(db, board_id, current_user))


@app.post("/api/boards/{board_id}/columns", response_model=schemas.BoardOut, status_code=201)
def create_column(board_id: int, data: schemas.ColumnCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    board = board_for_user(db, board_id, current_user)
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Название колонки не может быть пустым")
    position = max((column.position for column in board.columns), default=-1) + 1
    db.add(BoardColumn(board_id=board.id, name=name, position=position))
    db.commit()
    return board_to_dict(board_for_user(db, board_id, current_user))


@app.patch("/api/columns/{column_id}", response_model=schemas.BoardOut)
def update_column(column_id: int, data: schemas.ColumnUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    column, board = board_for_column(db, column_id, current_user)
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Название колонки не может быть пустым")
    column.name = name
    db.commit()
    return board_to_dict(board_for_user(db, board.id, current_user))


@app.post("/api/columns/{column_id}/cards", response_model=schemas.CardOut, status_code=201)
def create_card(column_id: int, data: schemas.CardCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    column, board = board_for_column(db, column_id, current_user)
    ensure_assignee_is_member(db, board, data.assignee_id)
    title = data.title.strip()
    if not title:
        raise HTTPException(status_code=422, detail="Название карточки не может быть пустым")
    position = max((card.position for card in column.cards), default=-1) + 1
    card = Card(column_id=column.id, title=title, description=data.description.strip(), assignee_id=data.assignee_id, due_date=data.due_date, position=position)
    db.add(card)
    db.commit()
    db.refresh(card)
    card = db.scalar(select(Card).where(Card.id == card.id).options(joinedload(Card.assignee)))
    return card


@app.patch("/api/cards/{card_id}", response_model=schemas.CardOut)
def update_card(card_id: int, data: schemas.CardUpdate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    card, board = card_for_user(db, card_id, current_user)
    updates = data.model_dump(exclude_unset=True)
    if "title" in updates:
        updates["title"] = updates["title"].strip()
        if not updates["title"]:
            raise HTTPException(status_code=422, detail="Название карточки не может быть пустым")
    if "description" in updates:
        updates["description"] = updates["description"].strip()
    if "assignee_id" in updates:
        ensure_assignee_is_member(db, board, updates["assignee_id"])
    for key, value in updates.items():
        setattr(card, key, value)
    db.commit()
    return db.scalar(select(Card).where(Card.id == card_id).options(joinedload(Card.assignee)))


@app.post("/api/cards/{card_id}/move", response_model=schemas.BoardOut)
def move_card(card_id: int, data: schemas.CardMove, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    card, board = card_for_user(db, card_id, current_user)
    target_column = db.get(BoardColumn, data.column_id)
    if target_column is None or target_column.board_id != board.id:
        raise HTTPException(status_code=400, detail="Целевая колонка должна принадлежать этой доске")
    source_column = card.column
    source_cards = sorted([item for item in source_column.cards if item.id != card.id], key=lambda item: item.position)
    target_cards = source_cards if source_column.id == target_column.id else sorted(
        [item for item in target_column.cards if item.id != card.id], key=lambda item: item.position
    )
    insert_at = min(data.position, len(target_cards))
    target_cards.insert(insert_at, card)
    if source_column.id != target_column.id:
        for index, item in enumerate(source_cards):
            item.position = index
    card.column = target_column
    for index, item in enumerate(target_cards):
        item.position = index
    db.commit()
    return board_to_dict(board_for_user(db, board.id, current_user))


@app.delete("/api/cards/{card_id}", status_code=204)
def delete_card(card_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    card, _board = card_for_user(db, card_id, current_user)
    db.delete(card)
    db.commit()


@app.get("/api/cards/{card_id}/comments", response_model=list[schemas.CommentOut])
def list_comments(card_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    card_for_user(db, card_id, current_user)
    return db.scalars(select(Comment).where(Comment.card_id == card_id).options(joinedload(Comment.user)).order_by(Comment.created_at)).all()


@app.post("/api/cards/{card_id}/comments", response_model=schemas.CommentOut, status_code=201)
def add_comment(card_id: int, data: schemas.CommentCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    card_for_user(db, card_id, current_user)
    content = data.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Комментарий не может быть пустым")
    comment = Comment(card_id=card_id, user_id=current_user.id, content=content)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return db.scalar(select(Comment).where(Comment.id == comment.id).options(joinedload(Comment.user)))


@app.get("/api/health")
def health():
    return {"status": "ok"}
