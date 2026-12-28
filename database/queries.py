"""Read-only query helpers for the profile page. No Flask imports."""

from datetime import datetime

from database.db import get_db

RECENT_LIMIT = 10


def get_user_by_id(user_id):
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT name, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()

    if row is None:
        return None
    joined = datetime.strptime(row["created_at"][:10], "%Y-%m-%d")
    return {
        "name": row["name"],
        "email": row["email"],
        "member_since": joined.strftime("%B %Y"),
    }


# >>> SECTION 1: TRANSACTION HISTORY
def get_recent_transactions(
    user_id, limit=RECENT_LIMIT, start_date=None, end_date=None
):
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT date, description, category, amount FROM expenses "
            "WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?) "
            "ORDER BY date DESC, id DESC LIMIT ?",
            # SQLite treats a negative LIMIT as no limit.
            (
                user_id,
                start_date, start_date,
                end_date, end_date,
                -1 if limit is None else limit,
            ),
        ).fetchall()
    finally:
        conn.close()

    return [
        {
            "date": row["date"],
            "description": row["description"] or "",
            "category": row["category"],
            "amount": row["amount"],
        }
        for row in rows
    ]
# <<< SECTION 1


# >>> SECTION 2: SUMMARY STATS
def get_summary_stats(user_id, start_date=None, end_date=None):
    conn = get_db()
    try:
        totals = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count "
            "FROM expenses WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?) ",
            (user_id, start_date, start_date, end_date, end_date),
        ).fetchone()
        top = conn.execute(
            "SELECT category FROM expenses WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?) "
            "GROUP BY category ORDER BY SUM(amount) DESC, category ASC LIMIT 1",
            (user_id, start_date, start_date, end_date, end_date),
        ).fetchone()
    finally:
        conn.close()

    return {
        "total_spent": round(totals["total"], 2),
        "transaction_count": totals["count"],
        "top_category": top["category"] if top else "—",
    }
# <<< SECTION 2


# >>> SECTION 3: CATEGORY BREAKDOWN
def get_category_breakdown(user_id, start_date=None, end_date=None):
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT category, SUM(amount) AS total FROM expenses "
            "WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?) "
            "GROUP BY category "
            "ORDER BY SUM(amount) DESC, category ASC",
            (user_id, start_date, start_date, end_date, end_date),
        ).fetchall()
    finally:
        conn.close()

    total = sum(row["total"] for row in rows)
    if not rows or total <= 0:
        return []
    breakdown = [
        {
            "name": row["category"],
            "amount": round(row["total"], 2),
            "pct": round(row["total"] / total * 100),
        }
        for row in rows
    ]
    # Rounding can drift from 100; the largest category absorbs the difference.
    breakdown[0]["pct"] += 100 - sum(item["pct"] for item in breakdown)
    return breakdown
# <<< SECTION 3
