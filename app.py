import calendar
import os
import re
import sqlite3
from datetime import date, datetime

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import (
    CATEGORIES,
    create_expense,
    create_user,
    get_db,
    get_user_by_email,
    init_db,
    seed_db,
)
from database.queries import (
    RECENT_LIMIT,
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
)

app = Flask(__name__)
# Without SECRET_KEY, sessions are signed with a random key and end on restart.
app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024

DUPLICATE_EMAIL_ERROR = "An account with this email already exists."
INVALID_LOGIN_ERROR = "Invalid email or password."
INVALID_DATE_ERROR = "Enter dates in YYYY-MM-DD format."
DATE_ORDER_ERROR = "From date must be on or before To date."
NO_DATE_ERROR = "Please select a date."
ONE_DATE_ERROR = "Please select both From and To dates."
MAX_AMOUNT = 10_000_000
MAX_DESCRIPTION_LENGTH = 200
AMOUNT_ERROR = f"Enter an amount above 0, up to {MAX_AMOUNT:,}, with at most 2 decimals."
CATEGORY_ERROR = "Please select a category."
EXPENSE_DATE_ERROR = "Please enter a valid date."
FUTURE_DATE_ERROR = "Date cannot be in the future."
DESCRIPTION_ERROR = f"Description must be {MAX_DESCRIPTION_LENGTH} characters or fewer."
# float() alone would also accept "nan", "inf", "1e3" and "1_000".
AMOUNT_PATTERN = re.compile(r"\d+(\.\d{1,2})?|\.\d{1,2}", re.ASCII)
PRESET_MONTHS = (("Last 3 Months", 3), ("Last 6 Months", 6))

with app.app_context():
    init_db()
    seed_db()


# >>> SECTION 1: TRANSACTION HISTORY
def _profile_transactions(user_id, start_date=None, end_date=None):
    # A filtered view lists every match, so the rows agree with the count.
    limit = None if start_date or end_date else RECENT_LIMIT
    transactions = get_recent_transactions(
        user_id, limit, start_date, end_date
    )
    for transaction in transactions:
        parsed = datetime.strptime(transaction["date"], "%Y-%m-%d")
        transaction["date_label"] = parsed.strftime("%d %b %Y")
    return transactions
# <<< SECTION 1


# >>> SECTION 2: SUMMARY STATS
def _profile_stats(user_id, start_date=None, end_date=None):
    return get_summary_stats(user_id, start_date, end_date)
# <<< SECTION 2


# >>> SECTION 3: CATEGORY BREAKDOWN
def _profile_categories(user_id, start_date=None, end_date=None):
    return get_category_breakdown(user_id, start_date, end_date)
# <<< SECTION 3


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


def _validate_registration(name, email, password):
    if not name or not email or not password:
        return "All fields are required."
    if "@" not in email:
        return "Please enter a valid email address."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    if get_user_by_email(email) is not None:
        return DUPLICATE_EMAIL_ERROR
    return None


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("landing"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = _validate_registration(name, email, password)
    if error is None:
        try:
            create_user(name, email, password)
        except sqlite3.IntegrityError:
            error = DUPLICATE_EMAIL_ERROR

    if error is not None:
        return render_template("register.html", error=error, name=name, email=email), 400

    flash("Account created! Please sign in.", "success")
    return redirect(url_for("login"))


def _authenticate(email, password):
    user = get_user_by_email(email)
    if user is None or not check_password_hash(user["password_hash"], password):
        return None
    return user


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("landing"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not email or not password:
        return render_template("login.html", error="All fields are required.", email=email), 400

    user = _authenticate(email, password)
    if user is None:
        return render_template("login.html", error=INVALID_LOGIN_ERROR, email=email), 401

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("profile"))


def _initials(name):
    return "".join(part[0] for part in name.split()[:2]).upper()


def _parse_date_param(value):
    """Return value as YYYY-MM-DD, None if empty. Raises ValueError if malformed."""
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%d").date().isoformat()


def _parse_date_filter(args):
    dates = {"start_date": None, "end_date": None}
    error = None
    for key in dates:
        try:
            dates[key] = _parse_date_param(args.get(key))
        except ValueError:
            error = INVALID_DATE_ERROR

    submitted = "start_date" in args or "end_date" in args
    filled = sum(1 for key in dates if args.get(key))
    nothing_selected = submitted and filled == 0
    if nothing_selected:
        error = NO_DATE_ERROR
    elif error is None and filled == 1:
        error = ONE_DATE_ERROR

    inputs = {key: value or "" for key, value in dates.items()}
    start_date, end_date = dates["start_date"], dates["end_date"]
    if error is None and start_date and end_date and start_date > end_date:
        error = DATE_ORDER_ERROR
    if error is not None:
        start_date = end_date = None

    return {
        "start_date": start_date,
        "end_date": end_date,
        "inputs": inputs,
        "error": error,
        "is_filtered": bool(start_date or end_date),
        "show_clear": submitted and not nothing_selected,
    }


def _months_before(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    month += 1
    # 31 May minus 3 months is the last day of February.
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _date_presets(start_date, end_date):
    today = date.today()
    unfiltered = not (start_date or end_date)
    presets = [{"label": "All Time", "params": {}, "active": unfiltered}]
    last_day = calendar.monthrange(today.year, today.month)[1]
    ranges = [
        ("Today", today, today),
        ("This Month", today.replace(day=1), today.replace(day=last_day)),
    ]
    ranges += [
        (label, _months_before(today, months), today)
        for label, months in PRESET_MONTHS
    ]
    for label, first, last in ranges:
        bounds = (first.isoformat(), last.isoformat())
        params = {"start_date": bounds[0], "end_date": bounds[1]}
        active = (start_date, end_date) == bounds
        presets.append({"label": label, "params": params, "active": active})
    return presets


def _current_user():
    """Return the signed-in user, or None (clearing a stale session)."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
    return user


@app.route("/profile")
def profile():
    user = _current_user()
    if user is None:
        return redirect(url_for("login"))
    user_id = session["user_id"]
    user["initials"] = _initials(user["name"])
    date_filter = _parse_date_filter(request.args)
    bounds = (date_filter["start_date"], date_filter["end_date"])

    return render_template(
        "profile.html",
        user=user,
        date_filter=date_filter,
        presets=_date_presets(*bounds),
        stats=_profile_stats(user_id, *bounds),
        transactions=_profile_transactions(user_id, *bounds),
        categories=_profile_categories(user_id, *bounds),
    )


@app.route("/analytics")
def analytics():
    if _current_user() is None:
        return redirect(url_for("login"))

    return render_template("analytics.html")


def _validate_expense(form):
    """Return (values, None) for a valid form, else (None, error message)."""
    raw_amount = form.get("amount", "").strip()
    if not AMOUNT_PATTERN.fullmatch(raw_amount):
        return None, AMOUNT_ERROR
    amount = float(raw_amount)
    if not 0 < amount <= MAX_AMOUNT:
        return None, AMOUNT_ERROR

    category = form.get("category", "")
    if category not in CATEGORIES:
        return None, CATEGORY_ERROR

    try:
        expense_date = _parse_date_param(form.get("date", ""))
    except ValueError:
        expense_date = None
    if expense_date is None:
        return None, EXPENSE_DATE_ERROR
    if expense_date > date.today().isoformat():
        return None, FUTURE_DATE_ERROR

    # Browsers submit line breaks as CRLF; count each as one character.
    description = form.get("description", "").replace("\r\n", "\n").strip()
    if len(description) > MAX_DESCRIPTION_LENGTH:
        return None, DESCRIPTION_ERROR

    values = {
        "amount": amount,
        "category": category,
        "expense_date": expense_date,
        "description": description or None,
    }
    return values, None


def _render_expense_form(form, error=None):
    return render_template(
        "add_expense.html",
        categories=CATEGORIES,
        form=form,
        today=date.today().isoformat(),
        max_amount=MAX_AMOUNT,
        max_description_length=MAX_DESCRIPTION_LENGTH,
        error=error,
    )


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if _current_user() is None:
        return redirect(url_for("login"))

    if request.method == "GET":
        return _render_expense_form({"date": date.today().isoformat()})

    values, error = _validate_expense(request.form)
    if error is not None:
        return _render_expense_form(request.form, error), 400

    create_expense(session["user_id"], **values)
    flash("Expense added.", "success")
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    # Clear before flashing: flash messages are stored in the session.
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("login"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1", port=5001)
