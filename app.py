import os
import sqlite3

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import create_user, get_db, get_user_by_email, init_db, seed_db

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-change-me")

DUPLICATE_EMAIL_ERROR = "An account with this email already exists."
INVALID_LOGIN_ERROR = "Invalid email or password."

# Sample data for the profile page, until Step 5 reads it from the database.
SAMPLE_USER = {
    "name": "Demo User",
    "initials": "DU",
    "email": "demo@spendly.com",
    "member_since": "December 2026",
}
SAMPLE_STATS = {"total_spent": 5951.50, "transaction_count": 8, "top_category": "Shopping"}
SAMPLE_TRANSACTIONS = [
    {"date": "2026-12-21", "date_label": "21 Dec 2026", "description": "Dinner out",
     "category": "Food", "amount": 280.25},
    {"date": "2026-12-18", "date_label": "18 Dec 2026", "description": "Gift",
     "category": "Other", "amount": 150.00},
    {"date": "2026-12-15", "date_label": "15 Dec 2026", "description": "New shoes",
     "category": "Shopping", "amount": 2200.75},
    {"date": "2026-12-12", "date_label": "12 Dec 2026", "description": "Movie night",
     "category": "Entertainment", "amount": 350.00},
    {"date": "2026-12-09", "date_label": "09 Dec 2026", "description": "Pharmacy",
     "category": "Health", "amount": 600.00},
    {"date": "2026-12-06", "date_label": "06 Dec 2026", "description": "Electricity bill",
     "category": "Bills", "amount": 1800.00},
    {"date": "2026-12-04", "date_label": "04 Dec 2026", "description": "Metro card recharge",
     "category": "Transport", "amount": 120.50},
    {"date": "2026-12-02", "date_label": "02 Dec 2026", "description": "Groceries",
     "category": "Food", "amount": 450.00},
]
SAMPLE_CATEGORIES = [
    {"name": "Shopping", "amount": 2200.75, "percent": 37},
    {"name": "Bills", "amount": 1800.00, "percent": 30},
    {"name": "Food", "amount": 730.25, "percent": 12},
    {"name": "Health", "amount": 600.00, "percent": 10},
    {"name": "Entertainment", "amount": 350.00, "percent": 6},
    {"name": "Other", "amount": 150.00, "percent": 3},
    {"name": "Transport", "amount": 120.50, "percent": 2},
]

with app.app_context():
    init_db()
    seed_db()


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


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))

    return render_template(
        "profile.html",
        user=SAMPLE_USER,
        stats=SAMPLE_STATS,
        transactions=SAMPLE_TRANSACTIONS,
        categories=SAMPLE_CATEGORIES,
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
