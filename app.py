import os
import sqlite3
from datetime import datetime

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import create_user, get_db, get_user_by_email, init_db, seed_db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
    get_user_by_id,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")

DUPLICATE_EMAIL_ERROR = "An account with this email already exists."
INVALID_LOGIN_ERROR = "Invalid email or password."

with app.app_context():
    init_db()
    seed_db()


# >>> SECTION 1: TRANSACTION HISTORY (subagent 1)
def _profile_transactions(user_id):
    transactions = get_recent_transactions(user_id)
    for transaction in transactions:
        parsed = datetime.strptime(transaction["date"], "%Y-%m-%d")
        transaction["date_label"] = parsed.strftime("%d %b %Y")
    return transactions
# <<< SECTION 1


# >>> SECTION 2: SUMMARY STATS (subagent 2)
def _profile_stats(user_id):
    return get_summary_stats(user_id)
# <<< SECTION 2


# >>> SECTION 3: CATEGORY BREAKDOWN (subagent 3)
def _profile_categories(user_id):
    return get_category_breakdown(user_id)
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


@app.route("/profile")
def profile():
    user_id = session.get("user_id")
    if not user_id:
        return redirect(url_for("login"))

    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
        return redirect(url_for("login"))
    user["initials"] = _initials(user["name"])

    return render_template(
        "profile.html",
        user=user,
        stats=_profile_stats(user_id),
        transactions=_profile_transactions(user_id),
        categories=_profile_categories(user_id),
    )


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

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
