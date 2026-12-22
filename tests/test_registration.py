from werkzeug.security import check_password_hash

import database.db as db

VALID = {"name": "Test User", "email": "test@example.com", "password": "Sup3rSecretPw!"}


def post_register(client, **overrides):
    data = {**VALID, **overrides}
    return client.post("/register", data=data)


def test_get_register_renders_form(client):
    response = client.get("/register")
    assert response.status_code == 200
    assert "Create your account" in response.text
    assert 'action="/register"' in response.text


def test_register_success_creates_hashed_user(client):
    post_register(client)
    user = db.get_user_by_email("test@example.com")
    assert user is not None
    assert user["name"] == "Test User"
    assert user["password_hash"] != VALID["password"]
    assert check_password_hash(user["password_hash"], VALID["password"])


def test_register_success_redirects_to_login(client):
    response = post_register(client)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_register_success_flash_shown_on_login(client):
    response = client.post("/register", data=VALID, follow_redirects=True)
    assert response.status_code == 200
    assert "Account created" in response.text
    assert "auth-success" in response.text


def test_register_duplicate_email(client, count_users):
    before = count_users()
    response = post_register(client, email="demo@spendly.com")
    assert response.status_code == 400
    assert "already exists" in response.text
    assert count_users() == before


def test_register_duplicate_email_case_insensitive(client, count_users):
    before = count_users()
    response = post_register(client, email="DEMO@Spendly.com")
    assert response.status_code == 400
    assert "already exists" in response.text
    assert count_users() == before


def test_register_short_password(client, count_users):
    response = post_register(client, password="short77")
    assert response.status_code == 400
    assert "at least 8 characters" in response.text
    assert count_users("test@example.com") == 0


def test_register_blank_name(client, count_users):
    response = post_register(client, name="   ")
    assert response.status_code == 400
    assert "All fields are required" in response.text
    assert count_users("test@example.com") == 0


def test_register_blank_email(client, count_users):
    before = count_users()
    response = post_register(client, email="   ")
    assert response.status_code == 400
    assert "All fields are required" in response.text
    assert count_users() == before


def test_register_invalid_email(client, count_users):
    before = count_users()
    response = post_register(client, email="nope")
    assert response.status_code == 400
    assert "valid email" in response.text
    assert count_users() == before


def test_failed_submit_repopulates_fields(client):
    response = post_register(client, email="demo@spendly.com")
    assert response.status_code == 400
    assert 'value="Test User"' in response.text
    assert 'value="demo@spendly.com"' in response.text
    assert VALID["password"] not in response.text


def test_email_stored_lowercase_and_trimmed(client):
    post_register(client, email="  New@Example.COM ")
    assert db.get_user_by_email("new@example.com") is not None
