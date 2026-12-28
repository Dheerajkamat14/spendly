from datetime import date

import database.db as db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
)

SEED_USER_ID = 1


def execute(sql, params=()):
    conn = db.get_db()
    try:
        conn.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def new_user():
    return db.create_user("New Person", "new@example.com", "password123")


def add_expense(user_id, amount, category, day="2026-01-10", description="Item"):
    execute(
        "INSERT INTO expenses (user_id, amount, category, date, description) VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, category, day, description),
    )


def sign_in(client, email="demo@spendly.com", password="demo123"):
    client.post("/login", data={"email": email, "password": password})


def test_user_found(app):
    execute("UPDATE users SET created_at = ? WHERE id = ?", ("2026-01-15 10:00:00", SEED_USER_ID))

    assert get_user_by_id(SEED_USER_ID) == {
        "name": "Demo User",
        "email": "demo@spendly.com",
        "member_since": "January 2026",
    }


def test_user_missing(app):
    assert get_user_by_id(9999) is None


def test_transactions_newest_first(app):
    rows = get_recent_transactions(SEED_USER_ID)
    month = date.today().strftime("%Y-%m")

    assert len(rows) == 8
    assert set(rows[0]) == {"date", "description", "category", "amount"}
    assert [r["date"] for r in rows] == sorted((r["date"] for r in rows), reverse=True)
    assert rows[0] == {"date": f"{month}-21", "description": "Dinner out",
                       "category": "Food", "amount": 280.25}


def test_transactions_limit(app):
    assert len(get_recent_transactions(SEED_USER_ID, limit=3)) == 3


def test_transactions_null_description(app):
    user_id = new_user()
    add_expense(user_id, 10, "Food", description=None)

    assert get_recent_transactions(user_id)[0]["description"] == ""


def test_transactions_empty(app):
    assert get_recent_transactions(new_user()) == []


def test_stats_seed_user(app):
    assert get_summary_stats(SEED_USER_ID) == {
        "total_spent": 5951.50,
        "transaction_count": 8,
        "top_category": "Shopping",
    }


def test_stats_empty(app):
    assert get_summary_stats(new_user()) == {
        "total_spent": 0,
        "transaction_count": 0,
        "top_category": "—",
    }


def test_categories_seed_user(app):
    rows = get_category_breakdown(SEED_USER_ID)

    assert len(rows) == 7
    assert rows[0] == {"name": "Shopping", "amount": 2200.75, "pct": 37}
    assert [r["amount"] for r in rows] == sorted((r["amount"] for r in rows), reverse=True)
    assert all(isinstance(r["pct"], int) for r in rows)
    assert sum(r["pct"] for r in rows) == 100


def test_categories_rounding_remainder(app):
    user_id = new_user()
    for category in ("Food", "Bills", "Other"):
        add_expense(user_id, 10, category)

    assert [(r["name"], r["pct"]) for r in get_category_breakdown(user_id)] == [
        ("Bills", 34), ("Food", 33), ("Other", 33),
    ]


def test_categories_empty(app):
    assert get_category_breakdown(new_user()) == []


def test_route_signed_out(client):
    response = client.get("/profile")

    assert response.status_code == 302
    assert response.headers["Location"] == "/login"


def test_route_seed_user(client):
    sign_in(client)
    response = client.get("/profile")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    for text in ("Demo User", "demo@spendly.com", "₹5,951.50", "Shopping"):
        assert text in html


def test_route_new_user(client):
    new_user()
    sign_in(client, "new@example.com", "password123")
    response = client.get("/profile")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "₹0.00" in html
    assert "<progress" not in html
    assert "Demo User" not in html


def test_route_stale_session(client):
    with client.session_transaction() as session:
        session["user_id"] = 9999

    response = client.get("/profile")

    assert response.status_code == 302
    assert response.headers["Location"] == "/login"
    with client.session_transaction() as session:
        assert "user_id" not in session
