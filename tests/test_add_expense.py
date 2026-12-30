"""Tests for Step 7: Add Expense (.claude/specs/07-add-expense.md).

The `app` fixture comes from tests/conftest.py. It points the database at a
temporary file and seeds the demo user, so the real database is never touched.
`app` is deliberately not imported at module level for the same reason.
"""

from datetime import date, timedelta
from html.parser import HTMLParser

import pytest
from flask import url_for

import database.db as db
from database.queries import get_category_breakdown, get_summary_stats

SPEC_CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]
ADD_URL = "/expenses/add"
DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
OTHER_EMAIL = "second@example.com"
OTHER_PASSWORD = "secondpass123"


# ------------------------------------------------------------------ #
# HTML helpers                                                        #
# ------------------------------------------------------------------ #

class PageParser(HTMLParser):
    """Collects the forms, fields, options, links and buttons on a page."""

    def __init__(self):
        super().__init__()
        self.forms = []
        self.fields = {}
        self.options = []
        self.links = []
        self.buttons = []
        self.classes = set()
        self.style_tags = 0
        self.style_attributes = 0
        self._link = None
        self._button = None
        self._option = None
        self._textarea = None
        self._select = None

    def handle_starttag(self, tag, attrs):
        attrs = {key: value if value is not None else "" for key, value in attrs}
        self.classes.update(attrs.get("class", "").split())
        if "style" in attrs:
            self.style_attributes += 1

        if tag == "style":
            self.style_tags += 1
        elif tag == "form":
            self.forms.append(attrs)
        elif tag == "input":
            if attrs.get("type") == "submit":
                self.buttons.append(attrs.get("value", ""))
            elif "name" in attrs:
                self.fields[attrs["name"]] = dict(attrs, tag=tag)
        elif tag == "select":
            self._select = attrs.get("name")
            self.fields[self._select] = dict(attrs, tag=tag)
        elif tag == "textarea":
            self._textarea = dict(attrs, tag=tag, value="")
            self.fields[attrs.get("name")] = self._textarea
        elif tag == "option":
            self._option = dict(attrs, select=self._select, text="")
            self.options.append(self._option)
        elif tag == "a":
            self._link = {"href": attrs.get("href", ""), "text": ""}
            self.links.append(self._link)
        elif tag == "button":
            self._button = len(self.buttons)
            self.buttons.append("")

    def handle_endtag(self, tag):
        if tag == "a":
            self._link = None
        elif tag == "button":
            self._button = None
        elif tag == "option":
            self._option = None
        elif tag == "textarea":
            self._textarea = None
        elif tag == "select":
            self._select = None

    def handle_data(self, data):
        if self._link is not None:
            self._link["text"] += data
        if self._button is not None:
            self.buttons[self._button] += data
        if self._option is not None:
            self._option["text"] += data
        if self._textarea is not None:
            self._textarea["value"] += data

    def category_options(self):
        return [o for o in self.options if o["select"] == "category"]

    def selected_category(self):
        selected = [o for o in self.category_options() if "selected" in o]
        return selected[0].get("value", selected[0]["text"].strip()) if selected else ""


def parse(response):
    parser = PageParser()
    parser.feed(response.get_data(as_text=True))
    return parser


# ------------------------------------------------------------------ #
# Database helpers                                                    #
# ------------------------------------------------------------------ #

def fetch_all(sql, params=()):
    conn = db.get_db()
    try:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def all_expenses():
    return fetch_all("SELECT * FROM expenses ORDER BY id")


def user_id_for(email):
    return fetch_all("SELECT id FROM users WHERE email = ?", (email,))[0]["id"]


def new_rows(before):
    known = {row["id"] for row in before}
    return [row for row in all_expenses() if row["id"] not in known]


def valid_form(**overrides):
    form = {
        "amount": "123.45",
        "category": "Food",
        "date": date.today().isoformat(),
        "description": "Spec test lunch",
    }
    form.update(overrides)
    return form


def path_for(app, endpoint):
    with app.test_request_context():
        return url_for(endpoint)


def assert_redirects_to(response, path):
    assert response.status_code == 302, f"Expected 302, got {response.status_code}"
    location = response.headers["Location"]
    assert location.endswith(path), f"Expected redirect to {path}, got {location}"


def assert_saved_one(response, before):
    assert_redirects_to(response, "/profile")
    rows = new_rows(before)
    assert len(rows) == 1, f"Expected exactly one new expense, got {len(rows)}"
    return rows[0]


def assert_rejected(response, before):
    assert response.status_code == 400, f"Expected 400, got {response.status_code}"
    assert "auth-error" in parse(response).classes, "Expected an error message block"
    assert b"Expense added." not in response.data, "Must not report success"
    assert all_expenses() == before, "A rejected submit must not change the database"


# ------------------------------------------------------------------ #
# Fixtures (`app` comes from conftest.py)                             #
# ------------------------------------------------------------------ #

@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_client(app):
    """A client signed in as the seeded demo user."""
    client = app.test_client()
    response = client.post(
        "/login", data={"email": DEMO_EMAIL, "password": DEMO_PASSWORD}
    )
    assert response.status_code == 302, "Demo user login failed"
    return client


@pytest.fixture
def other_client(app):
    """A client signed in as a second user who has no expenses."""
    db.create_user("Second User", OTHER_EMAIL, OTHER_PASSWORD)
    client = app.test_client()
    response = client.post(
        "/login", data={"email": OTHER_EMAIL, "password": OTHER_PASSWORD}
    )
    assert response.status_code == 302, "Second user login failed"
    return client


# ------------------------------------------------------------------ #
# Database layer                                                      #
# ------------------------------------------------------------------ #

class TestDatabaseLayer:
    def test_categories_constant_matches_spec_list(self, app):
        assert list(db.CATEGORIES) == SPEC_CATEGORIES

    def test_create_expense_inserts_one_row_and_returns_its_id(self, app):
        user_id = user_id_for(DEMO_EMAIL)
        before = all_expenses()

        new_id = db.create_expense(user_id, 99.5, "Health", "2025-03-05", "Vitamins")

        rows = new_rows(before)
        assert len(rows) == 1, "Expected exactly one inserted row"
        row = rows[0]
        assert row["id"] == new_id, "Returned id must be the new row's id"
        assert (
            row["user_id"], row["amount"], row["category"], row["date"], row["description"]
        ) == (user_id, 99.5, "Health", "2025-03-05", "Vitamins")

    def test_create_expense_with_none_description_stores_null(self, app):
        new_id = db.create_expense(
            user_id_for(DEMO_EMAIL), 10.0, "Other", "2025-03-05", None
        )

        rows = fetch_all("SELECT description FROM expenses WHERE id = ?", (new_id,))
        assert rows == [{"description": None}]

    def test_create_expense_treats_sql_text_as_data(self, app):
        text = "x'); DROP TABLE expenses; --"
        count_before = len(all_expenses())

        new_id = db.create_expense(
            user_id_for(DEMO_EMAIL), 10.0, "Other", "2025-03-05", text
        )

        assert len(all_expenses()) == count_before + 1
        rows = fetch_all("SELECT description FROM expenses WHERE id = ?", (new_id,))
        assert rows[0]["description"] == text


# ------------------------------------------------------------------ #
# Auth guard                                                          #
# ------------------------------------------------------------------ #

class TestAuthGuard:
    def test_get_signed_out_redirects_to_login(self, client):
        assert_redirects_to(client.get(ADD_URL), "/login")

    @pytest.mark.parametrize(
        "form",
        [valid_form(), valid_form(amount="-1"), {}],
        ids=["valid", "invalid", "empty"],
    )
    def test_post_signed_out_redirects_and_saves_nothing(self, client, form):
        before = all_expenses()

        response = client.post(ADD_URL, data=form)

        assert_redirects_to(response, "/login")
        assert all_expenses() == before

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_session_for_missing_user_is_cleared_and_redirected(self, client, method):
        with client.session_transaction() as session:
            session["user_id"] = 999999
            session["user_name"] = "Ghost"
        before = all_expenses()

        if method == "get":
            response = client.get(ADD_URL)
        else:
            response = client.post(ADD_URL, data=valid_form())

        assert_redirects_to(response, "/login")
        with client.session_transaction() as session:
            assert "user_id" not in session, "Stale session must be cleared"
            assert "user_name" not in session, "Stale session must be cleared"
        assert all_expenses() == before

    def test_user_deleted_after_login_cannot_add_expense(self, other_client):
        conn = db.get_db()
        try:
            conn.execute("DELETE FROM users WHERE email = ?", (OTHER_EMAIL,))
            conn.commit()
        finally:
            conn.close()
        before = all_expenses()

        response = other_client.post(ADD_URL, data=valid_form())

        assert_redirects_to(response, "/login")
        assert all_expenses() == before


# ------------------------------------------------------------------ #
# The form (GET)                                                      #
# ------------------------------------------------------------------ #

class TestForm:
    def test_get_renders_post_form_with_add_expense_action(self, app, auth_client):
        response = auth_client.get(ADD_URL)

        assert response.status_code == 200
        forms = [
            f for f in parse(response).forms
            if f.get("action") == path_for(app, "add_expense")
        ]
        assert len(forms) == 1, "Expected one form posting to add_expense"
        assert forms[0].get("method", "").lower() == "post"

    def test_get_amount_field_has_number_constraints(self, auth_client):
        amount = parse(auth_client.get(ADD_URL)).fields["amount"]

        assert amount.get("type") == "number"
        assert amount.get("step") == "0.01"
        assert amount.get("min") == "0.01"

    def test_get_labels_amount_in_rupees(self, auth_client):
        assert "₹" in auth_client.get(ADD_URL).get_data(as_text=True)

    def test_get_category_select_lists_placeholder_then_all_categories(
        self, auth_client
    ):
        page = parse(auth_client.get(ADD_URL))

        assert page.fields["category"]["tag"] == "select"
        options = page.category_options()
        assert options[0].get("value") == "", "First option must be empty"
        assert options[0]["text"].strip() == "Select a category"
        values = [o.get("value", o["text"].strip()) for o in options[1:]]
        assert values == SPEC_CATEGORIES
        assert page.selected_category() == "", "No category should be preselected"

    def test_get_date_defaults_to_today_and_caps_at_today(self, auth_client):
        field = parse(auth_client.get(ADD_URL)).fields["date"]
        today = date.today().isoformat()

        assert field.get("type") == "date"
        assert field.get("value") == today
        assert field.get("max") == today

    def test_get_amount_and_description_start_empty(self, auth_client):
        fields = parse(auth_client.get(ADD_URL)).fields

        assert fields["amount"].get("value", "") == ""
        assert fields["description"].get("value", "") == ""

    def test_get_description_is_optional_with_maxlength_200(self, auth_client):
        description = parse(auth_client.get(ADD_URL)).fields["description"]

        assert description.get("maxlength") == "200"
        assert "required" not in description

    def test_get_has_submit_button_and_cancel_link_to_profile(self, app, auth_client):
        page = parse(auth_client.get(ADD_URL))

        assert "Add expense" in [text.strip() for text in page.buttons]
        cancel = [link for link in page.links if link["text"].strip() == "Cancel"]
        assert len(cancel) == 1, "Expected one Cancel link"
        assert cancel[0]["href"] == path_for(app, "profile")

    def test_get_reuses_existing_form_classes_without_inline_styles(self, auth_client):
        page = parse(auth_client.get(ADD_URL))

        expected = {"auth-section", "auth-card", "form-group", "form-input", "btn-submit"}
        assert expected <= page.classes, f"Missing classes: {expected - page.classes}"
        assert "auth-error" not in page.classes, "No error on a fresh form"
        assert page.style_tags == 0
        assert page.style_attributes == 0

    def test_get_saves_nothing(self, auth_client):
        before = all_expenses()

        auth_client.get(ADD_URL)

        assert all_expenses() == before

    def test_unsupported_method_returns_405(self, auth_client):
        assert auth_client.put(ADD_URL, data=valid_form()).status_code == 405


# ------------------------------------------------------------------ #
# Successful submit                                                   #
# ------------------------------------------------------------------ #

class TestValidSubmit:
    def test_valid_expense_is_saved_for_signed_in_user(self, auth_client):
        before = all_expenses()
        form = valid_form()

        response = auth_client.post(ADD_URL, data=form)

        row = assert_saved_one(response, before)
        assert row["user_id"] == user_id_for(DEMO_EMAIL)
        assert row["amount"] == pytest.approx(123.45)
        assert row["category"] == "Food"
        assert row["date"] == form["date"]
        assert row["description"] == "Spec test lunch"

    def test_valid_expense_flashes_success_on_profile(self, auth_client):
        response = auth_client.post(ADD_URL, data=valid_form(), follow_redirects=True)

        assert response.status_code == 200
        assert response.request.path == "/profile"
        assert b"Expense added." in response.data

    def test_success_message_is_shown_only_once(self, auth_client):
        auth_client.post(ADD_URL, data=valid_form(), follow_redirects=True)

        assert b"Expense added." not in auth_client.get("/profile").data

    @pytest.mark.parametrize("category", SPEC_CATEGORIES)
    def test_every_listed_category_is_accepted(self, auth_client, category):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(category=category))

        assert assert_saved_one(response, before)["category"] == category

    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("0.01", 0.01),
            (".5", 0.5),
            (" 12.50 ", 12.5),
            ("1", 1.0),
            ("10.5", 10.5),
            ("99.99", 99.99),
            ("10000000", 10_000_000.0),
            ("10000000.00", 10_000_000.0),
        ],
    )
    def test_amount_within_limits_is_accepted(self, auth_client, raw, expected):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(amount=raw))

        row = assert_saved_one(response, before)
        assert row["amount"] == pytest.approx(expected)

    @pytest.mark.parametrize("day", ["2000-01-01", "2024-02-29"])
    def test_past_date_is_accepted(self, auth_client, day):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(date=day))

        assert assert_saved_one(response, before)["date"] == day

    def test_date_is_stored_reformatted_not_raw(self, auth_client):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(date="2025-3-5"))

        assert assert_saved_one(response, before)["date"] == "2025-03-05"

    @pytest.mark.parametrize(
        "raw", ["", "   ", " \t\r\n "], ids=["empty", "spaces", "mixed-whitespace"]
    )
    def test_blank_description_is_stored_as_null(self, auth_client, raw):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(description=raw))

        assert assert_saved_one(response, before)["description"] is None

    def test_omitted_description_is_stored_as_null(self, auth_client):
        before = all_expenses()
        form = valid_form()
        del form["description"]

        response = auth_client.post(ADD_URL, data=form)

        assert assert_saved_one(response, before)["description"] is None

    def test_description_is_stripped(self, auth_client):
        before = all_expenses()

        response = auth_client.post(
            ADD_URL, data=valid_form(description="  Coffee beans  ")
        )

        assert assert_saved_one(response, before)["description"] == "Coffee beans"

    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("a" * 200, "a" * 200),
            ("é" * 200, "é" * 200),
            ("  " + "b" * 200 + "  ", "b" * 200),
        ],
        ids=["ascii-200", "unicode-200", "200-after-stripping"],
    )
    def test_description_up_to_200_characters_is_accepted(
        self, auth_client, raw, expected
    ):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(description=raw))

        assert assert_saved_one(response, before)["description"] == expected

    def test_sql_injection_description_is_stored_verbatim(self, auth_client):
        before = all_expenses()
        text = "'; DROP TABLE expenses; --"

        response = auth_client.post(ADD_URL, data=valid_form(description=text))

        assert assert_saved_one(response, before)["description"] == text
        assert len(all_expenses()) == len(before) + 1

    def test_html_in_description_is_escaped_on_profile(self, auth_client):
        payload = "<script>alert('x')</script>"

        response = auth_client.post(
            ADD_URL, data=valid_form(description=payload), follow_redirects=True
        )

        assert payload.encode() not in response.data
        assert b"&lt;script&gt;" in response.data


# ------------------------------------------------------------------ #
# Validation failures                                                 #
# ------------------------------------------------------------------ #

class TestValidation:
    @pytest.mark.parametrize(
        "amount",
        [
            "", "   ", "0", "0.00", "-1", "-0.01", "abc", "12abc", "12,50",
            "nan", "NaN", "inf", "-inf", "Infinity", "1e309",
            "0.001", "12.345", "10000000.01", "10000001",
            "-5", "1e3", "1e400", "1_000", "1,000", "1.000",
        ],
    )
    def test_invalid_amount_is_rejected(self, auth_client, amount):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(amount=amount))

        assert_rejected(response, before)

    @pytest.mark.parametrize(
        "category",
        ["", "Travel", "Groceries", "food", "FOOD", "Food ", "Food' OR '1'='1"],
    )
    def test_category_outside_the_list_is_rejected(self, auth_client, category):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(category=category))

        assert_rejected(response, before)

    @pytest.mark.parametrize(
        "day",
        [
            "", "not-a-date", "2025-13-01", "2025-02-30", "2025-02-29",
            "15/03/2025", "2025-03-05T10:00", "2025-03-05'; --",
        ],
    )
    def test_invalid_date_is_rejected(self, auth_client, day):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data=valid_form(date=day))

        assert_rejected(response, before)

    @pytest.mark.parametrize("days_ahead", [1, 30, 366])
    def test_future_date_is_rejected(self, auth_client, days_ahead):
        before = all_expenses()
        future = (date.today() + timedelta(days=days_ahead)).isoformat()

        response = auth_client.post(ADD_URL, data=valid_form(date=future))

        assert_rejected(response, before)

    @pytest.mark.parametrize("length", [201, 1000])
    def test_description_over_200_characters_is_rejected(self, auth_client, length):
        before = all_expenses()

        response = auth_client.post(
            ADD_URL, data=valid_form(description="a" * length)
        )

        assert_rejected(response, before)

    @pytest.mark.parametrize("field", ["amount", "category", "date"])
    def test_missing_required_field_is_rejected(self, auth_client, field):
        before = all_expenses()
        form = valid_form()
        del form[field]

        response = auth_client.post(ADD_URL, data=form)

        assert_rejected(response, before)

    def test_completely_empty_post_is_rejected(self, auth_client):
        before = all_expenses()

        response = auth_client.post(ADD_URL, data={})

        assert_rejected(response, before)

    @pytest.mark.parametrize(
        "overrides",
        [
            {"amount": "-5"},
            {"category": ""},
            {"date": (date.today() + timedelta(days=1)).isoformat()},
            {"description": "z" * 201},
        ],
        ids=["bad-amount", "no-category", "future-date", "long-description"],
    )
    def test_failed_submit_keeps_entered_values(self, auth_client, overrides):
        form = valid_form(
            amount="77.25",
            category="Bills",
            date="2025-03-05",
            description="Keep this text",
        )
        form.update(overrides)

        response = auth_client.post(ADD_URL, data=form)

        assert response.status_code == 400
        page = parse(response)
        assert page.fields["amount"].get("value") == form["amount"]
        assert page.selected_category() == form["category"]
        assert page.fields["date"].get("value") == form["date"]
        assert page.fields["description"].get("value") == form["description"]

    def test_kept_values_are_html_escaped(self, auth_client):
        payload = '"><script>alert(1)</script>'

        response = auth_client.post(
            ADD_URL, data=valid_form(amount="bad", description=payload)
        )

        assert response.status_code == 400
        assert b"<script>alert(1)</script>" not in response.data
        assert parse(response).fields["description"].get("value") == payload


# ------------------------------------------------------------------ #
# Profile page and ownership                                          #
# ------------------------------------------------------------------ #

class TestProfileIntegration:
    def test_profile_has_add_expense_link(self, app, auth_client):
        page = parse(auth_client.get("/profile"))

        links = [
            link for link in page.links
            if link["href"] == path_for(app, "add_expense")
        ]
        assert links, "Profile page must link to the add expense form"
        assert any("Add expense" in link["text"] for link in links)

    def test_no_navbar_link_to_add_expense(self, app, auth_client):
        page = parse(auth_client.get("/analytics"))

        assert path_for(app, "add_expense") not in [l["href"] for l in page.links]

    def test_totals_count_and_category_go_up_by_new_expense(self, auth_client):
        user_id = user_id_for(DEMO_EMAIL)
        stats_before = get_summary_stats(user_id)
        food_before = {
            c["name"]: c["amount"] for c in get_category_breakdown(user_id)
        }["Food"]

        auth_client.post(ADD_URL, data=valid_form(amount="100.50", category="Food"))

        stats_after = get_summary_stats(user_id)
        food_after = {
            c["name"]: c["amount"] for c in get_category_breakdown(user_id)
        }["Food"]
        assert stats_after["total_spent"] == pytest.approx(
            stats_before["total_spent"] + 100.50
        )
        assert stats_after["transaction_count"] == stats_before["transaction_count"] + 1
        assert food_after == pytest.approx(food_before + 100.50)

    def test_new_users_profile_shows_their_added_expenses(self, other_client):
        other_client.post(
            ADD_URL,
            data=valid_form(amount="111.11", description="First new item"),
        )
        other_client.post(
            ADD_URL,
            data=valid_form(
                amount="222.22", category="Transport", description="Second new item"
            ),
        )

        body = other_client.get("/profile").get_data(as_text=True)

        for expected in (
            "First new item", "Second new item", "111.11", "222.22", "333.33",
            "Food", "Transport",
        ):
            assert expected in body, f"Expected {expected!r} on the profile page"

    def test_expense_dated_today_appears_in_transaction_list(self, auth_client):
        response = auth_client.post(
            ADD_URL,
            data=valid_form(description="Bought today marker"),
            follow_redirects=True,
        )

        assert b"Bought today marker" in response.data

    def test_expense_without_description_does_not_show_none(self, other_client):
        response = other_client.post(
            ADD_URL,
            data=valid_form(amount="44.44", description=""),
            follow_redirects=True,
        )

        body = response.get_data(as_text=True)
        assert "44.44" in body
        assert "None" not in body

    @pytest.mark.parametrize("where", ["form", "query"])
    def test_user_id_comes_from_session_only(self, auth_client, other_client, where):
        demo_id = user_id_for(DEMO_EMAIL)
        other_id = user_id_for(OTHER_EMAIL)
        before = all_expenses()

        if where == "form":
            response = auth_client.post(ADD_URL, data=valid_form(user_id=str(other_id)))
        else:
            response = auth_client.post(
                f"{ADD_URL}?user_id={other_id}", data=valid_form()
            )

        assert assert_saved_one(response, before)["user_id"] == demo_id

    def test_second_user_cannot_see_demo_users_expense(
        self, auth_client, other_client
    ):
        auth_client.post(ADD_URL, data=valid_form(description="Demo private marker"))

        response = other_client.get("/profile")

        assert response.status_code == 200
        assert b"Demo private marker" not in response.data
        assert get_summary_stats(user_id_for(OTHER_EMAIL))["transaction_count"] == 0


# ------------------------------------------------------------------ #
# Seed data and request limits                                        #
# ------------------------------------------------------------------ #

def test_seeded_categories_are_all_known(app):
    conn = db.get_db()
    try:
        rows = conn.execute("SELECT DISTINCT category FROM expenses").fetchall()
    finally:
        conn.close()

    assert {row["category"] for row in rows} <= set(db.CATEGORIES)


def test_oversized_request_is_refused(client):
    response = client.post(
        "/login", data={"email": "x" * 70_000, "password": "password123"}
    )

    assert response.status_code == 413


def test_session_cookie_is_same_site_lax(client):
    response = client.post(
        "/login", data={"email": "demo@spendly.com", "password": "demo123"}
    )

    assert "SameSite=Lax" in response.headers["Set-Cookie"]
