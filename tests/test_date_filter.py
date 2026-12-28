"""Tests for Step 6: date filter on the profile page.

Based on .claude/specs/06-date-filter-profile-page.md. The `app` fixture comes
from conftest.py (temporary, seeded database).
"""

import re
from collections import Counter
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

import pytest

import database.db as db
from database.queries import (
    get_category_breakdown,
    get_recent_transactions,
    get_summary_stats,
)

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
PASSWORD = "password123"
EMPTY_MESSAGE = "No transactions in this period."
PRESETS = ("All Time", "Today", "This Month", "Last 3 Months", "Last 6 Months")


# ---------------------------------------------------------------------- #
# HTML helpers                                                            #
# ---------------------------------------------------------------------- #

class Page(HTMLParser):
    """Collects the forms, inputs, labels, links and text of a page."""

    def __init__(self, html):
        super().__init__()
        self.html = html
        self.forms, self.inputs, self.links = [], [], []
        self.buttons, self.labels, self.texts = [], [], []
        self._form = self._link = self._button = self._label = None
        self._skip = 0
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "form":
            self._form = {"attrs": attrs, "inputs": []}
            self.forms.append(self._form)
        elif tag == "input":
            field = {"attrs": attrs, "label": self._label}
            self.inputs.append(field)
            if self._form is not None:
                self._form["inputs"].append(field)
        elif tag == "label":
            self._label = {"for": attrs.get("for"), "text": ""}
            self.labels.append(self._label)
        elif tag == "a":
            self._link = {"attrs": attrs, "text": ""}
            self.links.append(self._link)
        elif tag == "button":
            self._button = {"attrs": attrs, "text": ""}
            self.buttons.append(self._button)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        elif tag == "form":
            self._form = None
        elif tag == "label":
            self._label = None
        elif tag == "a":
            self._link = None
        elif tag == "button":
            self._button = None

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text or self._skip:
            return
        self.texts.append(text)
        for element in (self._link, self._button, self._label):
            if element is not None:
                element["text"] = f"{element['text']} {text}".strip()

    def input_named(self, name):
        found = [f for f in self.inputs if f["attrs"].get("name") == name]
        assert len(found) == 1, f"Expected exactly one input named {name}"
        return found[0]

    def value_of(self, name):
        return self.input_named(name)["attrs"].get("value") or ""

    def label_of(self, name):
        field = self.input_named(name)
        if field["label"] is not None:
            return field["label"]["text"]
        field_id = field["attrs"].get("id")
        return next(
            (l["text"] for l in self.labels if field_id and l["for"] == field_id), None
        )

    def links_labelled(self, text):
        return [link for link in self.links if link["text"] == text]

    def preset(self, text):
        found = self.links_labelled(text)
        assert len(found) == 1, f"Expected exactly one '{text}' preset link"
        return found[0]["attrs"]


def text_of(fragment):
    return " ".join(re.sub(r"<[^>]+>", " ", fragment).split())


def between(html, start, end):
    assert start in html, f"Expected {start!r} in the page"
    begin = html.index(start)
    return html[begin:html.index(end, begin)]


def stats_of(html):
    return text_of(between(html, 'class="profile-stats"', "</section>"))


def user_card_of(html):
    return text_of(between(html, 'class="profile-card profile-user"', "</section>"))


def transaction_rows(html):
    """Data rows of the table as text. An empty-state row has too few cells."""
    rows = []
    for body in re.findall(r"<tbody[^>]*>(.*?)</tbody>", html, re.DOTALL):
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.DOTALL):
            if len(re.findall(r"<td[\s>]", row)) >= 4:
                rows.append(text_of(row))
    return rows


def category_rows(html):
    items = re.findall(r"<li[\s>].*?</li>", html, re.DOTALL)
    return [text_of(item) for item in items if "<progress" in item]


def assert_stats(html, total, count, top):
    stats = stats_of(html)
    assert f"Total spent ₹{total}" in stats, stats
    assert re.search(rf"Transactions {count}\b", stats), stats
    assert f"Top category {top}" in stats, stats


def added_text(page, baseline):
    """Text nodes that `page` shows in addition to those on `baseline`."""
    return Counter(page.texts) - Counter(baseline.texts)


def preset_looks(page):
    """What could visually mark a preset link: its class and aria-current."""
    return {
        label: (
            tuple(sorted((page.preset(label).get("class") or "").split())),
            page.preset(label).get("aria-current"),
        )
        for label in PRESETS
    }


def assert_highlighted(page, active):
    """`active` differs from the other presets; None means all look alike."""
    looks = preset_looks(page)
    others = {looks[label] for label in PRESETS if label != active}
    assert len(others) == 1, f"Inactive presets should look the same: {looks}"
    if active is not None:
        assert looks[active] not in others, f"'{active}' is not highlighted: {looks}"


# ---------------------------------------------------------------------- #
# Data helpers and fixtures                                               #
# ---------------------------------------------------------------------- #

def run_sql(sql, params=()):
    conn = db.get_db()
    try:
        rows = [tuple(row) for row in conn.execute(sql, params).fetchall()]
        conn.commit()
        return rows
    finally:
        conn.close()


def snapshot():
    return (
        run_sql("SELECT * FROM users ORDER BY id"),
        run_sql("SELECT * FROM expenses ORDER BY id"),
    )


def make_user(expenses, email="filter@example.com", name="Filter Person"):
    """Create a user with (amount, category, date, description) expenses."""
    user_id = db.create_user(name, email, PASSWORD)
    for amount, category, day, description in expenses:
        run_sql(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (user_id, amount, category, day, description),
        )
    return user_id


def sign_in(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    response = client.post("/login", data={"email": email, "password": password})
    assert response.status_code == 302, "Sign in failed"


def get_page(client, params=None):
    response = client.get("/profile", query_string=params)
    assert response.status_code == 200, f"Expected 200 for {params}"
    return Page(response.get_data(as_text=True))


@pytest.fixture
def auth_client(client):
    """A client signed in as the seeded demo user."""
    sign_in(client)
    return client


@pytest.fixture
def month(app):
    """YYYY-MM of the seeded expenses."""
    return run_sql("SELECT substr(MIN(date), 1, 7) FROM expenses")[0][0]


@pytest.fixture
def busy_client(client):
    """Signed in as a user with 15 expenses in January 2026 and 1 in March."""
    expenses = [(10, "Food", f"2026-01-{d:02d}", f"Jan item {d:02d}") for d in range(1, 16)]
    expenses.append((5, "Other", "2026-03-01", "March item"))
    make_user(expenses)
    sign_in(client, "filter@example.com", PASSWORD)
    return client


def freeze_today(monkeypatch, today):
    """Make app.py see `today` as the current date."""
    import app as app_module

    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls(today.year, today.month, today.day)

    monkeypatch.setattr(app_module, "date", FrozenDate)


# ---------------------------------------------------------------------- #
# Auth guard                                                              #
# ---------------------------------------------------------------------- #

class TestAuthGuard:
    @pytest.mark.parametrize("query", [
        "start_date=2026-01-01",
        "end_date=2026-01-31",
        "start_date=2026-01-01&end_date=2026-01-31",
        "start_date=abc",
        "start_date=2026-02-01&end_date=2026-01-01",
        "start_date=2026-01-01&user_id=1",
    ])
    def test_signed_out_filter_request_redirects_to_login(self, client, query):
        response = client.get(f"/profile?{query}")

        assert response.status_code == 302, "Signed-out users must be redirected"
        assert urlsplit(response.headers["Location"]).path == "/login"

    def test_filter_after_logout_redirects_to_login(self, auth_client):
        auth_client.get("/logout")

        response = auth_client.get("/profile?start_date=2026-01-01")

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"

    def test_stale_session_with_filter_redirects_to_login(self, client):
        with client.session_transaction() as session:
            session["user_id"] = 9999

        response = client.get("/profile?start_date=2026-01-01")

        assert response.status_code == 302
        assert urlsplit(response.headers["Location"]).path == "/login"


# ---------------------------------------------------------------------- #
# Filtering the three sections                                            #
# ---------------------------------------------------------------------- #

class TestSeedDataRanges:
    @pytest.mark.parametrize("start, end, total, count, top, descriptions", [
        (1, 9, "2,970.50", 4, "Bills",
         ["Pharmacy", "Electricity bill", "Metro card recharge", "Groceries"]),
        (15, 15, "2,200.75", 1, "Shopping", ["New shoes"]),
        (15, 28, "2,631.00", 3, "Shopping", ["Dinner out", "Gift", "New shoes"]),
        (1, 4, "570.50", 2, "Food", ["Metro card recharge", "Groceries"]),
    ])
    def test_range_filters_stats_rows_and_categories(
        self, auth_client, month, start, end, total, count, top, descriptions
    ):
        params = {}
        if start:
            params["start_date"] = f"{month}-{start:02d}"
        if end:
            params["end_date"] = f"{month}-{end:02d}"

        page = get_page(auth_client, params)
        rows = transaction_rows(page.html)

        assert_stats(page.html, total, count, top)
        assert len(rows) == len(descriptions), rows
        for row, description in zip(rows, descriptions):
            assert description in row, "Rows should be the in-range ones, newest first"
        categories = category_rows(page.html)
        assert len(categories) == count, "Each seeded row here has its own category"
        assert categories[0].startswith(top)

    def test_category_percentages_are_computed_within_range(self, auth_client, month):
        page = get_page(
            auth_client, {"start_date": f"{month}-01", "end_date": f"{month}-09"}
        )

        assert category_rows(page.html) == [
            "Bills 61% ₹1,800.00",
            "Health 20% ₹600.00",
            "Food 15% ₹450.00",
            "Transport 4% ₹120.50",
        ]

    def test_filtered_percentages_sum_to_100_when_rounding_drifts(self, client):
        make_user([
            (10, "Food", "2026-01-10", "a"),
            (10, "Bills", "2026-01-10", "b"),
            (10, "Other", "2026-01-10", "c"),
            (500, "Shopping", "2026-02-10", "outside"),
        ])
        sign_in(client, "filter@example.com", PASSWORD)

        page = get_page(client, {"start_date": "2026-01-01", "end_date": "2026-01-31"})
        percentages = [
            int(re.search(r"(\d+)%", row).group(1)) for row in category_rows(page.html)
        ]

        assert len(percentages) == 3, "The out-of-range category must be excluded"
        assert sum(percentages) == 100

    def test_no_parameters_shows_all_data(self, auth_client):
        page = get_page(auth_client)

        assert_stats(page.html, "5,951.50", 8, "Shopping")
        assert len(transaction_rows(page.html)) == 8
        assert len(category_rows(page.html)) == 7
        assert "Recent transactions" in page.texts

    def test_user_card_is_unaffected_by_filter(self, auth_client):
        unfiltered = get_page(auth_client)
        filtered = get_page(
            auth_client, {"start_date": "1990-01-01", "end_date": "1990-01-31"}
        )

        assert user_card_of(filtered.html) == user_card_of(unfiltered.html)

    def test_unpadded_dates_are_normalised_before_querying(self, client):
        make_user([
            (1, "Food", "2025-12-31", "before"),
            (2, "Food", "2026-01-05", "inside"),
            (4, "Food", "2026-01-12", "after"),
        ])
        sign_in(client, "filter@example.com", PASSWORD)

        page = get_page(client, {"start_date": "2026-1-1", "end_date": "2026-1-9"})
        rows = transaction_rows(page.html)

        assert_stats(page.html, "2.00", 1, "Food")
        assert len(rows) == 1 and "inside" in rows[0], rows


# ---------------------------------------------------------------------- #
# Empty range                                                             #
# ---------------------------------------------------------------------- #

class TestEmptyRange:
    @pytest.mark.parametrize("params", [
        {"start_date": "1990-01-01", "end_date": "1990-01-31"},
        {"start_date": "9999-12-01", "end_date": "9999-12-31"},
        {"start_date": "1900-01-01", "end_date": "1900-01-31"},
    ])
    def test_range_with_no_expenses_shows_empty_states(self, auth_client, params):
        page = get_page(auth_client, params)

        assert_stats(page.html, "0.00", 0, "—")
        assert transaction_rows(page.html) == []
        assert category_rows(page.html) == []
        assert page.texts.count(EMPTY_MESSAGE) == 2, (
            "Message should replace both the table rows and the category list"
        )

    def test_matching_range_does_not_show_empty_message(self, auth_client, month):
        page = get_page(
            auth_client, {"start_date": f"{month}-01", "end_date": f"{month}-28"}
        )

        assert EMPTY_MESSAGE not in page.texts


# ---------------------------------------------------------------------- #
# Table size and heading                                                  #
# ---------------------------------------------------------------------- #

class TestTableSizeAndHeading:
    def test_unfiltered_table_shows_10_most_recent(self, busy_client):
        rows = transaction_rows(get_page(busy_client).html)

        assert len(rows) == 10
        assert "March item" in rows[0]
        assert "Jan item 07" in rows[-1]

    @pytest.mark.parametrize("params, expected", [
        ({"start_date": "2026-01-01", "end_date": "2026-01-31"}, 15),
        ({"start_date": "2026-01-01", "end_date": "2026-12-31"}, 16),
        ({"start_date": "2025-01-01", "end_date": "2026-01-31"}, 15),
    ])
    def test_filtered_table_shows_every_match(self, busy_client, params, expected):
        page = get_page(busy_client, params)

        assert len(transaction_rows(page.html)) == expected
        assert re.search(rf"Transactions {expected}\b", stats_of(page.html))

    def test_empty_parameters_count_as_unfiltered(self, busy_client):
        page = get_page(busy_client, {"start_date": "", "end_date": ""})

        assert len(transaction_rows(page.html)) == 10
        assert "Recent transactions" in page.texts

    def test_filtered_table_is_headed_transactions(self, auth_client, month):
        page = get_page(
            auth_client, {"start_date": f"{month}-01", "end_date": f"{month}-28"}
        )

        assert "Recent transactions" not in page.texts
        # One is the summary stat label, the other the table heading.
        assert page.texts.count("Transactions") >= 2


# ---------------------------------------------------------------------- #
# Filter form and Clear link                                              #
# ---------------------------------------------------------------------- #

class TestFilterForm:
    def test_form_is_a_get_to_profile_with_labelled_date_inputs(self, auth_client):
        page = get_page(auth_client)
        forms = [
            f for f in page.forms
            if any(i["attrs"].get("name") == "start_date" for i in f["inputs"])
        ]

        assert len(forms) == 1, "Expected one date filter form"
        assert forms[0]["attrs"].get("method", "get").lower() == "get"
        assert forms[0]["attrs"].get("action") == "/profile"
        for name, label in (("start_date", "From"), ("end_date", "To")):
            assert page.input_named(name)["attrs"].get("type") == "date"
            assert page.label_of(name) == label
        submit_labels = [b["text"] for b in page.buttons] + [
            i["attrs"].get("value") for i in page.inputs
            if i["attrs"].get("type") == "submit"
        ]
        assert "Apply" in submit_labels

    def test_form_sits_between_user_card_and_stats(self, auth_client):
        html = get_page(auth_client).html

        card = html.index('class="profile-card profile-user"')
        field = html.index('name="start_date"')
        stats = html.index('class="profile-stats"')

        assert card < field < stats

    def test_preset_links_are_above_date_fields(self, auth_client):
        html = get_page(auth_client).html
        field = html.index('name="start_date"')

        for label in PRESETS:
            match = re.search(rf">\s*{label}\s*</a>", html)
            assert match and match.start() < field, f"'{label}' should be above the fields"

    @pytest.mark.parametrize("params", [
        {"start_date": "2026-01-01", "end_date": "2026-01-31"},
        {"start_date": "2026-01-01"},
        {"end_date": "2026-01-31"},
    ])
    def test_inputs_keep_submitted_values(self, auth_client, params):
        page = get_page(auth_client, params)

        for name in ("start_date", "end_date"):
            assert page.value_of(name) == params.get(name, "")

    def test_inputs_are_blank_without_filter(self, auth_client):
        page = get_page(auth_client)

        assert page.value_of("start_date") == ""
        assert page.value_of("end_date") == ""

    def test_clear_link_is_hidden_without_parameters(self, auth_client):
        assert get_page(auth_client).links_labelled("Clear") == []

    @pytest.mark.parametrize("params", [
        {"start_date": "2026-01-01"},
        {"end_date": "2026-01-31"},
        {"start_date": "abc"},
        {"start_date": "2026-02-01", "end_date": "2026-01-01"},
    ])
    def test_clear_link_appears_and_returns_to_unfiltered_page(self, auth_client, params):
        clear = get_page(auth_client, params).links_labelled("Clear")

        assert len(clear) == 1, "Expected a Clear link"
        assert clear[0]["attrs"].get("href") == "/profile"
        cleared = Page(auth_client.get(clear[0]["attrs"]["href"]).get_data(as_text=True))
        assert_stats(cleared.html, "5,951.50", 8, "Shopping")


# ---------------------------------------------------------------------- #
# Validation                                                              #
# ---------------------------------------------------------------------- #

MALFORMED = [
    "abc",
    "2026-13-01",
    "2026-02-30",
    "2025-02-29",
    "01/01/2026",
    "20260101",
    "2026-01-01T00:00:00",
    "   ",
    "' OR '1'='1",
    "2026-01-01'; DROP TABLE expenses; --",
    "<script>alert(1)</script>",
    "9" * 5000,
]


def assert_rejected(client, params):
    """200, a validation message, and the unfiltered data."""
    baseline = get_page(client)
    page = get_page(client, params)

    message = added_text(page, baseline) - Counter({"Clear": 1})
    assert message, "Expected a validation message"
    assert stats_of(page.html) == stats_of(baseline.html)
    assert transaction_rows(page.html) == transaction_rows(baseline.html)
    assert category_rows(page.html) == category_rows(baseline.html)
    assert "Recent transactions" in page.texts
    return page


class TestValidation:
    @pytest.mark.parametrize("value", MALFORMED)
    @pytest.mark.parametrize("name", ["start_date", "end_date"])
    def test_malformed_date_is_rejected(self, auth_client, name, value):
        page = assert_rejected(auth_client, {name: value})

        assert "<script>alert(1)</script>" not in page.html, "Input must be escaped"

    @pytest.mark.parametrize("bad, good", [
        ("start_date", "end_date"),
        ("end_date", "start_date"),
    ])
    def test_one_malformed_date_discards_the_whole_filter(
        self, auth_client, month, bad, good
    ):
        assert_rejected(auth_client, {bad: "abc", good: f"{month}-09"})

    def test_start_after_end_is_rejected_and_values_kept(self, auth_client, month):
        params = {"start_date": f"{month}-15", "end_date": f"{month}-09"}

        page = assert_rejected(auth_client, params)

        assert page.value_of("start_date") == params["start_date"]
        assert page.value_of("end_date") == params["end_date"]

    def test_rejected_range_keeps_the_10_row_limit(self, busy_client):
        assert_rejected(
            busy_client, {"start_date": "2026-02-01", "end_date": "2026-01-01"}
        )

    def test_valid_range_shows_no_validation_message(self, auth_client, month):
        baseline = get_page(auth_client)
        page = get_page(
            auth_client, {"start_date": f"{month}-01", "end_date": f"{month}-28"}
        )

        extra = added_text(page, baseline) - Counter({"Clear": 1, "Transactions": 1})
        assert not extra, f"Unexpected text on a valid filtered page: {extra}"


# ---------------------------------------------------------------------- #
# Presets                                                                 #
# ---------------------------------------------------------------------- #

class TestPresets:
    @pytest.mark.parametrize("today, three_months, six_months", [
        (date(2026, 12, 28), "2026-09-28", "2026-06-28"),
        (date(2026, 2, 15), "2025-11-15", "2025-08-15"),
        (date(2026, 5, 31), "2026-02-28", "2025-11-30"),
        (date(2024, 5, 31), "2024-02-29", "2023-11-30"),
        (date(2026, 8, 31), "2026-05-31", "2026-02-28"),
    ])
    def test_preset_links_carry_the_expected_dates(
        self, auth_client, monkeypatch, today, three_months, six_months
    ):
        freeze_today(monkeypatch, today)

        page = get_page(auth_client)

        assert page.preset("All Time")["href"] == "/profile"
        for label, start in (("Last 3 Months", three_months), ("Last 6 Months", six_months)):
            url = urlsplit(page.preset(label)["href"])
            assert url.path == "/profile"
            assert parse_qs(url.query) == {
                "start_date": [start],
                "end_date": [today.isoformat()],
            }, label

    @pytest.mark.parametrize("label, total, count, top", [
        ("Last 3 Months", "6.00", 2, "Health"),
        ("Last 6 Months", "30.00", 4, "Entertainment"),
    ])
    def test_preset_filters_all_sections_and_is_highlighted(
        self, client, monkeypatch, label, total, count, top
    ):
        today = date(2026, 12, 28)
        freeze_today(monkeypatch, today)
        make_user([
            (1, "Food", (today + timedelta(days=1)).isoformat(), "tomorrow"),
            (2, "Transport", today.isoformat(), "today"),
            (4, "Health", "2026-09-28", "three month start"),
            (8, "Bills", "2026-09-27", "before three months"),
            (16, "Entertainment", "2026-06-28", "six month start"),
            (32, "Shopping", "2026-06-27", "before six months"),
        ])
        sign_in(client, "filter@example.com", PASSWORD)
        href = get_page(client).preset(label)["href"]

        response = client.get(href)
        page = Page(response.get_data(as_text=True))

        assert response.status_code == 200
        assert_stats(page.html, total, count, top)
        assert len(transaction_rows(page.html)) == count
        assert len(category_rows(page.html)) == count
        assert_highlighted(page, label)

    def test_all_time_is_highlighted_without_filter(self, auth_client):
        assert_highlighted(get_page(auth_client), "All Time")

    def test_all_time_removes_the_filter(self, auth_client):
        filtered = get_page(auth_client, {"end_date": "1990-01-01"})

        response = auth_client.get(filtered.preset("All Time")["href"])
        page = Page(response.get_data(as_text=True))

        assert_stats(page.html, "5,951.50", 8, "Shopping")
        assert_highlighted(page, "All Time")

    def test_custom_range_highlights_no_preset(self, auth_client):
        page = get_page(
            auth_client, {"start_date": "2001-01-01", "end_date": "2001-01-31"}
        )

        assert_highlighted(page, None)

    def test_rejected_range_highlights_all_time(self, auth_client):
        assert_highlighted(get_page(auth_client, {"start_date": "abc"}), "All Time")


# ---------------------------------------------------------------------- #
# Data isolation and side effects                                         #
# ---------------------------------------------------------------------- #

class TestIsolationAndSideEffects:
    def test_filter_never_includes_another_users_expenses(self, auth_client, month):
        make_user([(99999, "Bills", f"{month}-15", "Someone else")])

        page = get_page(
            auth_client, {"start_date": f"{month}-15", "end_date": f"{month}-15"}
        )

        assert_stats(page.html, "2,200.75", 1, "Shopping")
        assert "Someone else" not in page.html

    def test_user_id_in_url_is_ignored(self, auth_client, month):
        other_id = make_user([(99999, "Bills", f"{month}-15", "Someone else")])

        page = get_page(
            auth_client, {"start_date": f"{month}-01", "user_id": other_id}
        )

        assert_stats(page.html, "5,951.50", 8, "Shopping")
        assert "Someone else" not in page.html
        assert "filter@example.com" not in page.html

    @pytest.mark.parametrize("params", [
        {"start_date": "2026-01-01", "end_date": "2026-01-31"},
        {"start_date": "2026-02-01", "end_date": "2026-01-01"},
        {"start_date": "2026-01-01'; DROP TABLE expenses; --"},
        {"end_date": "2026-01-01' OR 1=1; DELETE FROM users; --"},
    ])
    def test_filtering_does_not_change_the_database(self, auth_client, params):
        before = snapshot()

        get_page(auth_client, params)

        assert snapshot() == before


# ---------------------------------------------------------------------- #
# Query helpers                                                           #
# ---------------------------------------------------------------------- #

class TestQueryHelpers:
    @pytest.fixture
    def user_id(self, app):
        return make_user([
            (1, "Food", "2026-01-31", "before"),
            (2, "Bills", "2026-02-01", "first day"),
            (4, "Health", "2026-02-28", "last day"),
            (8, "Other", "2026-03-01", "after"),
        ])

    @pytest.mark.parametrize("bounds, descriptions, total, top", [
        ({}, ["after", "last day", "first day", "before"], 15, "Other"),
        ({"start_date": "2026-02-01", "end_date": "2026-02-28"},
         ["last day", "first day"], 6, "Health"),
        ({"start_date": "2026-02-28"}, ["after", "last day"], 12, "Other"),
        ({"end_date": "2026-02-01"}, ["first day", "before"], 3, "Bills"),
        ({"start_date": "2027-01-01"}, [], 0, "—"),
    ])
    def test_helpers_apply_inclusive_optional_bounds(
        self, user_id, bounds, descriptions, total, top
    ):
        rows = get_recent_transactions(user_id, **bounds)
        stats = get_summary_stats(user_id, **bounds)
        categories = get_category_breakdown(user_id, **bounds)

        assert [row["description"] for row in rows] == descriptions
        assert stats == {
            "total_spent": total,
            "transaction_count": len(descriptions),
            "top_category": top,
        }
        assert sum(item["amount"] for item in categories) == total
        assert sum(item["pct"] for item in categories) == (100 if descriptions else 0)


@pytest.mark.parametrize(
    "params, message",
    [
        (
            {"start_date": "2026-02-02", "end_date": "2026-02-01"},
            "From date must be on or before To date.",
        ),
        ({"start_date": "abc"}, "Enter dates in YYYY-MM-DD format."),
    ],
)
def test_validation_message_wording(auth_client, params, message):
    response = auth_client.get("/profile", query_string=params)
    assert message in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "params",
    [{"start_date": "", "end_date": ""}, {"start_date": ""}, {"end_date": ""}],
)
def test_apply_without_a_date_asks_for_one(auth_client, params):
    page = Page(auth_client.get("/profile", query_string=params).get_data(as_text=True))

    assert "Please select a date." in page.html
    assert page.links_labelled("Clear") == []
    assert "Recent transactions" in page.texts


@pytest.mark.parametrize(
    "params",
    [
        {"start_date": "2026-01-01"},
        {"end_date": "2026-01-31"},
        {"start_date": "2026-01-01", "end_date": ""},
        {"start_date": "", "end_date": "2026-01-31"},
    ],
)
def test_only_one_date_asks_for_both(auth_client, params):
    page = Page(auth_client.get("/profile", query_string=params).get_data(as_text=True))

    assert "Please select both From and To dates." in page.html
    assert len(page.links_labelled("Clear")) == 1
    assert "Recent transactions" in page.texts
    for name, value in params.items():
        assert page.value_of(name) == value


@pytest.mark.parametrize("label", ["Today", "This Month"])
def test_today_and_this_month_presets(client, label):
    today = date.today()
    first = today.replace(day=1)
    next_month = (first + timedelta(days=32)).replace(day=1)
    start, end = {
        "Today": (today, today),
        "This Month": (first, next_month - timedelta(days=1)),
    }[label]
    make_user([
        (10, "Food", start.isoformat(), "first-day"),
        (10, "Food", end.isoformat(), "last-day"),
        (10, "Food", (start - timedelta(days=1)).isoformat(), "before"),
        (10, "Food", (end + timedelta(days=1)).isoformat(), "after"),
    ])
    sign_in(client, "filter@example.com", PASSWORD)

    link = get_page(client).links_labelled(label)[0]
    query = parse_qs(urlsplit(link["attrs"]["href"]).query)
    assert query == {
        "start_date": [start.isoformat()],
        "end_date": [end.isoformat()],
    }

    page = Page(client.get(link["attrs"]["href"]).get_data(as_text=True))
    rows = " ".join(transaction_rows(page.html))
    assert len(transaction_rows(page.html)) == 2
    assert "first-day" in rows and "last-day" in rows
    active = page.links_labelled(label)[0]
    assert active["attrs"].get("aria-current") == "true"
    assert page.html.count('aria-current="true"') == 1
