import pytest

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
INVALID_LOGIN = b"Invalid email or password."


def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


def navbar(response):
    # landing.html has its own /register links, so only inspect the navbar.
    html = response.get_data(as_text=True)
    return html[html.index('<nav class="navbar">'):html.index("</nav>")]


def signed_in_user(client):
    with client.session_transaction() as sess:
        return sess.get("user_id")


def test_login_page_renders(client):
    assert client.get("/login").status_code == 200


def test_demo_login_redirects_and_sets_session(client):
    with client.session_transaction() as sess:
        sess["stale"] = "value"

    response = login(client)

    assert response.status_code == 302
    assert response.headers["Location"] == "/profile"
    with client.session_transaction() as sess:
        assert set(sess.keys()) == {"user_id", "user_name"}
        assert sess["user_name"] == "Demo User"


def test_email_is_case_insensitive_and_trimmed(client):
    assert login(client, email="  DEMO@Spendly.com ").status_code == 302
    assert signed_in_user(client) is not None


def test_newly_registered_user_can_sign_in(client):
    client.post(
        "/register",
        data={"name": "Asha", "email": "asha@example.com", "password": "password123"},
    )

    response = login(client, "asha@example.com", "password123")

    assert response.status_code == 302
    assert signed_in_user(client) is not None


@pytest.mark.parametrize(
    "email, password",
    [
        (DEMO_EMAIL, "wrong-password"),
        ("nobody@example.com", DEMO_PASSWORD),
        (DEMO_EMAIL, "   "),
    ],
)
def test_bad_credentials_are_rejected(client, email, password):
    response = login(client, email, password)

    assert response.status_code == 401
    assert INVALID_LOGIN in response.data
    assert signed_in_user(client) is None


@pytest.mark.parametrize(
    "email, password",
    [("", DEMO_PASSWORD), ("   ", DEMO_PASSWORD), (DEMO_EMAIL, "")],
)
def test_missing_fields_are_rejected(client, email, password):
    response = login(client, email, password)

    assert response.status_code == 400
    assert b"All fields are required." in response.data
    assert signed_in_user(client) is None


def test_failed_login_prefills_email_only(client):
    response = login(client, password="wrong-password")

    assert f'value="{DEMO_EMAIL}"'.encode() in response.data
    assert b"wrong-password" not in response.data


@pytest.mark.parametrize("path", ["/", "/terms", "/privacy"])
def test_signed_in_navbar_persists_across_pages(client, path):
    login(client)

    nav = navbar(client.get(path))

    assert "Demo User" in nav
    assert 'href="/logout"' in nav
    assert 'href="/login"' not in nav
    assert 'href="/register"' not in nav


@pytest.mark.parametrize("path", ["/login", "/register"])
def test_signed_in_user_cannot_visit_auth_pages(client, path):
    login(client)

    response = client.get(path)

    assert response.status_code == 302
    assert response.headers["Location"] == "/"


@pytest.mark.parametrize("path", ["/login", "/register"])
def test_signed_in_user_cannot_post_to_auth_pages(client, count_users, path):
    login(client)
    before = count_users()

    response = client.post(
        path,
        data={"name": "Asha", "email": "asha@example.com", "password": "password123"},
    )

    assert response.status_code == 302
    assert response.headers["Location"] == "/"
    assert count_users() == before


def test_logout_clears_session_and_restores_navbar(client):
    login(client)

    response = client.get("/logout", follow_redirects=True)

    assert response.request.path == "/login"
    assert b"You have been signed out." in response.data
    assert signed_in_user(client) is None
    nav = navbar(response)
    assert 'href="/login"' in nav
    assert 'href="/register"' in nav
    assert 'href="/logout"' not in nav


def test_logout_when_signed_out(client):
    response = client.get("/logout")

    assert response.status_code == 302
    assert response.headers["Location"] == "/login"
