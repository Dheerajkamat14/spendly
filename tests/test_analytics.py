def sign_in(client):
    return client.post(
        "/login", data={"email": "demo@spendly.com", "password": "demo123"}
    )


def test_signed_out_visit_redirects_to_login(client):
    response = client.get("/analytics")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_signed_out_navbar_has_no_analytics_link(client):
    assert b'href="/analytics"' not in client.get("/").data


def test_signed_in_user_sees_coming_soon_page(client):
    sign_in(client)

    response = client.get("/analytics")

    assert response.status_code == 200
    assert b"COMING SOON" in response.data
    assert b"Advanced Analytics" in response.data


def test_analytics_link_is_active_only_on_its_page(client):
    sign_in(client)

    on_page = client.get("/analytics").data
    elsewhere = client.get("/profile").data

    assert b'aria-current="page">Analytics</a>' in on_page
    assert b'href="/analytics"' in elsewhere
    assert b'class="nav-page is-active"' not in elsewhere


def test_stale_session_is_cleared_and_redirected(client):
    with client.session_transaction() as session:
        session["user_id"] = 9999

    response = client.get("/analytics")

    assert response.headers["Location"].endswith("/login")
    with client.session_transaction() as session:
        assert "user_id" not in session
