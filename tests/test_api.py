import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SECRET_KEY", "test-secret-key")

from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def register(client, email="owner@example.com", username="Owner"):
    response = client.post("/api/auth/register", json={
        "email": email, "username": username, "password": "password123"
    })
    assert response.status_code == 201, response.text
    return response.json()


def auth(client, token):
    client.headers.update({"Authorization": f"Bearer {token}"})


def test_register_create_board_and_default_columns(client):
    result = register(client)
    auth(client, result["access_token"])
    response = client.post("/api/boards", json={"name": "Тестовая доска", "description": "Описание"})
    assert response.status_code == 201, response.text
    board = response.json()
    assert board["name"] == "Тестовая доска"
    assert [column["name"] for column in board["columns"]] == ["К выполнению", "В работе", "Готово"]


def test_card_assignment_due_date_and_comment(client):
    owner = register(client)
    auth(client, owner["access_token"])
    teammate = register(client, "member@example.com", "Member")
    board = client.post("/api/boards", json={"name": "Team"}).json()
    client.post(f"/api/boards/{board['id']}/members", json={"email": "member@example.com"})
    column_id = board["columns"][0]["id"]

    card_response = client.post(f"/api/columns/{column_id}/cards", json={
        "title": "Сделать MVP", "description": "Первый релиз",
        "assignee_id": teammate["user"]["id"], "due_date": "2026-12-31"
    })
    assert card_response.status_code == 201, card_response.text
    card = card_response.json()
    assert card["assignee"]["email"] == "member@example.com"
    assert card["due_date"] == "2026-12-31"

    comment = client.post(f"/api/cards/{card['id']}/comments", json={"content": "Начал работу"})
    assert comment.status_code == 201, comment.text
    assert comment.json()["content"] == "Начал работу"
    assert comment.json()["user"]["email"] == "owner@example.com"


def test_non_member_cannot_read_board(client):
    owner = register(client)
    board = client.post("/api/boards", headers={"Authorization": f"Bearer {owner['access_token']}"}, json={"name": "Private"}).json()
    outsider = register(client, "outsider@example.com", "Outsider")
    response = client.get(f"/api/boards/{board['id']}", headers={"Authorization": f"Bearer {outsider['access_token']}"})
    assert response.status_code == 403


def test_card_can_be_moved_and_reordered(client):
    owner = register(client)
    auth(client, owner["access_token"])
    board = client.post("/api/boards", json={"name": "Move board"}).json()
    first_column, second_column = board["columns"][0], board["columns"][1]
    first = client.post(f"/api/columns/{first_column['id']}/cards", json={"title": "First"}).json()
    second = client.post(f"/api/columns/{first_column['id']}/cards", json={"title": "Second"}).json()

    moved = client.post(f"/api/cards/{first['id']}/move", json={"column_id": second_column["id"], "position": 0})
    assert moved.status_code == 200, moved.text
    columns = {column["id"]: column for column in moved.json()["columns"]}
    assert [card["title"] for card in columns[first_column["id"]]["cards"]] == ["Second"]
    assert [card["title"] for card in columns[second_column["id"]]["cards"]] == ["First"]

    reordered = client.post(f"/api/cards/{first['id']}/move", json={"column_id": first_column["id"], "position": 0})
    assert reordered.status_code == 200, reordered.text


def test_only_board_members_can_be_assignees(client):
    owner = register(client)
    auth(client, owner["access_token"])
    outsider = register(client, "not-member@example.com", "Outsider")
    board = client.post("/api/boards", json={"name": "Assignment"}).json()
    response = client.post(f"/api/columns/{board['columns'][0]['id']}/cards", json={
        "title": "Task", "assignee_id": outsider["user"]["id"]
    })
    assert response.status_code == 400


def test_removing_member_revokes_access_and_clears_assignment(client):
    owner = register(client)
    auth(client, owner["access_token"])
    member = register(client, "member@example.com", "Member")
    board = client.post("/api/boards", json={"name": "Members"}).json()
    client.post(f"/api/boards/{board['id']}/members", json={"email": "member@example.com"})
    card = client.post(f"/api/columns/{board['columns'][0]['id']}/cards", json={
        "title": "Assigned", "assignee_id": member["user"]["id"]
    }).json()

    removed = client.delete(f"/api/boards/{board['id']}/members/{member['user']['id']}")
    assert removed.status_code == 200, removed.text
    assert removed.json()["members"] == []
    assert removed.json()["columns"][0]["cards"][0]["assignee"] is None

    denied = client.get(f"/api/boards/{board['id']}", headers={"Authorization": f"Bearer {member['access_token']}"})
    assert denied.status_code == 403


def test_registration_rejects_blank_username_and_invalid_email(client):
    blank_username = client.post("/api/auth/register", json={
        "email": "person@example.com", "username": "   ", "password": "password123"
    })
    invalid_email = client.post("/api/auth/register", json={
        "email": "not-an-email", "username": "Person", "password": "password123"
    })
    assert blank_username.status_code == 422
    assert invalid_email.status_code == 422


def test_patch_rejects_null_text_fields_without_server_error(client):
    owner = register(client)
    auth(client, owner["access_token"])
    board = client.post("/api/boards", json={"name": "Patch safety"}).json()
    card = client.post(f"/api/columns/{board['columns'][0]['id']}/cards", json={
        "title": "Keep title", "description": "Keep description"
    }).json()

    null_board_name = client.patch(f"/api/boards/{board['id']}", json={"name": None})
    null_board_description = client.patch(f"/api/boards/{board['id']}", json={"description": None})
    null_card_title = client.patch(f"/api/cards/{card['id']}", json={"title": None})
    null_card_description = client.patch(f"/api/cards/{card['id']}", json={"description": None})

    assert null_board_name.status_code == 422
    assert null_board_description.status_code == 422
    assert null_card_title.status_code == 422
    assert null_card_description.status_code == 422

    cleared = client.patch(f"/api/cards/{card['id']}", json={"assignee_id": None, "due_date": None})
    assert cleared.status_code == 200, cleared.text


def test_board_and_card_deletion_remove_related_records(client):
    owner = register(client)
    auth(client, owner["access_token"])
    board = client.post("/api/boards", json={"name": "Delete safely"}).json()

    card = client.post(f"/api/columns/{board['columns'][0]['id']}/cards", json={"title": "Delete card"}).json()
    comment = client.post(f"/api/cards/{card['id']}/comments", json={"content": "Temporary comment"})
    assert comment.status_code == 201
    deleted_card = client.delete(f"/api/cards/{card['id']}")
    assert deleted_card.status_code == 204
    assert client.get(f"/api/cards/{card['id']}/comments").status_code == 404

    card_in_deleted_board = client.post(f"/api/columns/{board['columns'][0]['id']}/cards", json={"title": "Removed with board"}).json()
    comment = client.post(f"/api/cards/{card_in_deleted_board['id']}/comments", json={"content": "Also removed"})
    assert comment.status_code == 201
    deleted_board = client.delete(f"/api/boards/{board['id']}")
    assert deleted_board.status_code == 204
    assert client.get(f"/api/boards/{board['id']}").status_code == 404
    assert client.get(f"/api/cards/{card_in_deleted_board['id']}/comments").status_code == 404


def test_only_owner_can_change_board_settings_and_members(client):
    owner = register(client)
    board = client.post("/api/boards", headers={
        "Authorization": f"Bearer {owner['access_token']}"
    }, json={"name": "Owner permissions"}).json()
    member = register(client, "member@example.com", "Member")
    outsider = register(client, "outsider@example.com", "Outsider")

    add = client.post(f"/api/boards/{board['id']}/members", headers={
        "Authorization": f"Bearer {owner['access_token']}"
    }, json={"email": "member@example.com"})
    assert add.status_code == 201

    member_headers = {"Authorization": f"Bearer {member['access_token']}"}
    assert client.patch(f"/api/boards/{board['id']}", headers=member_headers,
                        json={"name": "Changed by member"}).status_code == 403
    assert client.delete(f"/api/boards/{board['id']}", headers=member_headers).status_code == 403
    assert client.post(f"/api/boards/{board['id']}/members", headers=member_headers,
                       json={"email": "outsider@example.com"}).status_code == 403


def test_member_can_comment_but_cannot_assign_outsider(client):
    owner = register(client)
    auth(client, owner["access_token"])
    member = register(client, "member@example.com", "Member")
    outsider = register(client, "outsider@example.com", "Outsider")
    board = client.post("/api/boards", json={"name": "Comment permissions"}).json()
    client.post(f"/api/boards/{board['id']}/members", json={"email": "member@example.com"})
    card = client.post(f"/api/columns/{board['columns'][0]['id']}/cards", json={"title": "Task"}).json()

    member_headers = {"Authorization": f"Bearer {member['access_token']}"}
    comment = client.post(f"/api/cards/{card['id']}/comments", headers=member_headers,
                          json={"content": "Комментарий участника"})
    assert comment.status_code == 201
    forbidden_assignment = client.patch(f"/api/cards/{card['id']}", headers=member_headers,
                                        json={"assignee_id": outsider["user"]["id"]})
    assert forbidden_assignment.status_code == 400


def test_card_cannot_be_moved_to_another_boards_column(client):
    owner = register(client)
    auth(client, owner["access_token"])
    first_board = client.post("/api/boards", json={"name": "First"}).json()
    second_board = client.post("/api/boards", json={"name": "Second"}).json()
    card = client.post(f"/api/columns/{first_board['columns'][0]['id']}/cards", json={"title": "Task"}).json()

    response = client.post(f"/api/cards/{card['id']}/move", json={
        "column_id": second_board["columns"][0]["id"], "position": 0
    })
    assert response.status_code == 400


def test_adding_existing_member_twice_is_idempotent(client):
    owner = register(client)
    auth(client, owner["access_token"])
    register(client, "member@example.com", "Member")
    board = client.post("/api/boards", json={"name": "Unique membership"}).json()

    first = client.post(f"/api/boards/{board['id']}/members", json={"email": "member@example.com"})
    second = client.post(f"/api/boards/{board['id']}/members", json={"email": "MEMBER@example.com"})
    assert first.status_code == 201
    assert second.status_code == 201
    assert len(second.json()["members"]) == 1


def test_invalid_or_tampered_tokens_return_401(client):
    owner = register(client)
    token = owner["access_token"]
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")

    valid_response = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    bad_response = client.get("/api/me", headers={"Authorization": f"Bearer {tampered}"})
    missing_response = client.get("/api/me")

    assert valid_response.status_code == 200
    assert bad_response.status_code == 401
    assert missing_response.status_code == 401
