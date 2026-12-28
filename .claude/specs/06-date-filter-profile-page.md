# Spec: Date Filter For Profile Page

## Overview
Step 6 lets a signed-in user narrow the profile page to a date range. Since
Step 5 the page shows live data, but the summary stats and category breakdown
always cover every expense the user has ever recorded, so there is no way to
answer "how much did I spend this month?". This step adds a From / To filter
that applies to the summary stats, the transaction list and the category
breakdown together. The filter lives in the URL, so a filtered view can be
reloaded or bookmarked.

Above the date fields, five preset links set the range in one click: "All Time",
"Today", "This Month", "Last 3 Months" and "Last 6 Months".

## Depends on
- Step 1: Database setup (`expenses.date` stored as `YYYY-MM-DD` text)
- Step 3: Login / Logout (`session["user_id"]` is set on login)
- Step 4: Profile page static UI
- Step 5: Backend connection (`database/queries.py` feeds the profile page)

## Routes
No new routes. The existing `GET /profile` (logged-in) accepts two optional
query parameters:

- `start_date` — `YYYY-MM-DD`, first day included
- `end_date` — `YYYY-MM-DD`, last day included

Example: `/profile?start_date=2026-01-01&end_date=2026-01-31`

## Database changes
No database changes. `expenses.date` is `TEXT NOT NULL` in `YYYY-MM-DD` form
(see `database/db.py`), so string comparison gives correct date ordering.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter form between the user card and the summary stats:
    `method="get"`, action `url_for('profile')`, two `<input type="date">`
    fields labelled "From" and "To", an "Apply" button and a "Clear" link to
    `url_for('profile')`. "Clear" appears when at least one date was submitted.
  - The inputs keep the submitted values after the page reloads.
  - Show a validation message when the range is rejected.
  - Head the table "Recent transactions" when unfiltered and "Transactions"
    when filtered.
  - Show "No transactions in this period." in place of the table rows, and of
    the category list, when a filter matches nothing.

  - Preset links above the date fields. "All Time" links to `url_for('profile')`;
    "Last 3 Months" and "Last 6 Months" pass `start_date` (the same day that many
    months ago, or the month's last day if it has no such day) and `end_date`
    (today), computed in `app.py`. "Today" passes today as both dates, and
    "This Month" passes the first and last day of the current month. The preset matching the applied range is
    highlighted.

## Files to change
- `app.py` — read and validate the two parameters in the `profile()` flow and
  pass the dates to the three profile helpers
- `database/queries.py` — `get_summary_stats`, `get_recent_transactions` and
  `get_category_breakdown` take optional `start_date=None, end_date=None`
- `templates/profile.html` — filter form, validation message, empty states
- `static/css/profile.css` — filter form styles, including the narrow-screen
  layout
- `CLAUDE.md` — note the date filter in the `GET /profile` row of the route table

## Files to create
- `tests/test_date_filter.py`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` only via `get_db()`
- Parameterised queries only — no f-strings or string formatting in SQL. An
  optional bound can be written as `AND (? IS NULL OR date >= ?)`
- Passwords hashed with werkzeug (no changes to auth in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles, no new JavaScript — a plain GET form is enough
- DB logic stays in `database/queries.py`; keep `profile()` small by parsing the
  dates in a helper function
- Every query still filters by the session's `user_id`; the user id is never
  read from the URL
- Parse each parameter with `datetime.strptime(value, "%Y-%m-%d")` and pass the
  re-formatted `YYYY-MM-DD` string to the queries, never the raw input
- Both dates are required. If only one is given, show "Please select both From
  and To dates." with the unfiltered data
- Pressing "Apply" with both fields empty shows "Please select a date.", the
  unfiltered data and no "Clear" link
- If either date is malformed, or `start_date` is after `end_date`, return 200
  with a validation message and unfiltered data — never a 500
- Both bounds are inclusive
- Without a filter the table shows the 10 most recent transactions, as today.
  With a filter it shows every transaction in the range, so the rows agree with
  the transaction count
- Category percentages are computed within the filtered range and still sum to
  100
- The user card (name, email, member since) is not affected by the filter
- Existing tests must keep passing without being edited

## Definition of done

- [ ] "Today" and "This Month" filter all three sections and are highlighted
- [ ] "Last 3 Months" and "Last 6 Months" filter all three sections and are highlighted
- [ ] "All Time" removes the filter and is highlighted when no filter is applied
Signed in as the demo user (`demo@spendly.com` / `demo123`) on a freshly seeded
database. The seed puts 8 expenses in the month the database was created; use
that month in the checks below.

- [ ] `/profile` with no parameters looks as before, apart from the new filter form
- [ ] From = day 1 and To = day 9 shows 4 transactions, total ₹2,970.50 and top
      category "Bills"
- [ ] From = day 15 and To = day 15 shows exactly the "New shoes" expense
- [ ] Picking only From or only To shows "Please select both From and To dates."
      and the unfiltered data
- [ ] After applying, both inputs still show the chosen dates and the URL
      contains them
- [ ] A range with no expenses shows ₹0.00, 0 transactions, top category "—" and
      "No transactions in this period."
- [ ] A From date later than the To date shows a validation message and the
      unfiltered data
- [ ] `/profile?start_date=abc` returns 200 with a validation message
- [ ] "Clear" returns to the unfiltered page
- [ ] A user with more than 10 expenses in a range sees all of them when filtered
- [ ] Visiting `/profile?start_date=2026-01-01` while signed out redirects to `/login`
- [ ] The filter form is usable on a phone-width screen
- [ ] `pytest` passes
