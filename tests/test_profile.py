import re
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LUCIDE_URL = "https://unpkg.com/lucide@1.96.0/dist/umd/lucide.min.js"


def login(client):
    return client.post("/login", data={"email": "demo@spendly.com", "password": "demo123"})


def profile_html(client):
    login(client)
    response = client.get("/profile")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def assert_redirects_to_login(response):
    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_signed_out_user_is_redirected(client):
    assert_redirects_to_login(client.get("/profile"))


def test_profile_is_protected_again_after_logout(client):
    login(client)
    client.get("/logout")

    assert_redirects_to_login(client.get("/profile"))


def between(html, start, end):
    """Return the part of the page from `start` up to the next `end`."""
    begin = html.index(start)
    return html[begin:html.index(end, begin)]


def text_of(fragment):
    return " ".join(re.sub(r"<[^>]+>", " ", fragment).split())


def test_user_card(client):
    card = text_of(between(profile_html(client), 'class="profile-card profile-user"', "</section>"))

    # created_at is filled by SQLite's datetime('now'), which is UTC.
    joined = datetime.now(timezone.utc).strftime("%B %Y")

    for text in ("DU", "Demo User", "demo@spendly.com", f"Member since {joined}"):
        assert text in card


def test_summary_stats(client):
    stats = text_of(between(profile_html(client), 'class="profile-stats"', "</section>"))

    assert "Total spent ₹5,951.50" in stats
    assert "Transactions 8" in stats
    assert "Top category Shopping" in stats


def test_transaction_table(client):
    body = between(profile_html(client), "<tbody>", "</tbody>")
    rows = [text_of(row) for row in re.findall(r"<tr>.*?</tr>", body, re.DOTALL)]

    assert len(rows) == 8
    # The seed data is dated in the current month.
    month = date.today().strftime("%b %Y")
    assert rows[0] == f"21 {month} Dinner out Food ₹280.25"
    assert rows[-1] == f"02 {month} Groceries Food ₹450.00"


def test_category_breakdown(client):
    breakdown = between(profile_html(client), 'class="profile-categories"', "</ul>")
    rows = [text_of(row) for row in re.findall(r"<li.*?</li>", breakdown, re.DOTALL)]

    assert len(rows) == 7
    assert rows[0] == "Shopping 37% ₹2,200.75"
    assert rows[-1] == "Transport 2% ₹120.50"
    assert breakdown.count("<progress") == 7


def test_navbar_shows_user_and_logout(client):
    nav = between(profile_html(client), '<nav class="navbar">', "</nav>")

    assert 'href="/profile" class="nav-user">Demo User</a>' in nav
    assert 'href="/logout"' in nav


def test_no_inline_styles_or_hex_colours(client):
    assert "style=" not in profile_html(client)
    for path in ("templates/profile.html", "static/css/profile.css"):
        source = (ROOT / path).read_text(encoding="utf-8")
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", source), path


def test_lucide_is_pinned_and_only_on_profile(client):
    assert "lucide" not in client.get("/").get_data(as_text=True)

    html = profile_html(client)

    assert LUCIDE_URL in html
    assert 'integrity="sha384-' in html
