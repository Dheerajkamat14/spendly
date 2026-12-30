# Spec: Add Expense

## Overview
Step 7 lets a signed-in user record a new expense. So far the only expenses in
the database are the seeded demo rows, so a newly registered user has an empty
profile page and no way to fill it. This step replaces the `/expenses/add` stub
with a form that validates the input and saves the expense for the signed-in
user. The new expense then counts towards the profile page's summary stats,
transaction list and category breakdown.

## Depends on
- Step 1: Database setup (`expenses` table, `get_db()`)
- Step 3: Login / Logout (`session["user_id"]` is set on login)
- Step 5: Backend connection (the profile page reads live expenses)
- Step 6: Date filter (`_parse_date_param()` parses `YYYY-MM-DD` input)

## Routes
- `GET /expenses/add` — render the empty form, with the date set to today — logged-in
- `POST /expenses/add` — validate the form, save the expense, flash
  "Expense added." and redirect to `/profile`; re-render the form with an error
  and status 400 on failure — logged-in

Both redirect to `/login` when signed out, and clear the session first if its
user no longer exists, as `/profile` does.

## Database changes
No schema changes. The existing `expenses` table in `database/db.py` already has
`user_id`, `amount`, `category`, `date` and `description`.

New in `database/db.py`:
- `CATEGORIES` — the fixed list from Step 1: Food, Transport, Bills, Health,
  Entertainment, Shopping, Other
- `create_expense(user_id, amount, category, expense_date, description)` —
  inserts one row with a parameterised query and returns the new id

## Templates
- **Create:** `templates/add_expense.html`
  - A `method="post"` form with action `url_for('add_expense')`
  - Fields: Amount (₹, `type="number"`, `step="0.01"`, `min="0.01"`), Category
    (`<select>` built from `CATEGORIES`, with an empty "Select a category" first
    option), Date (`type="date"`, `max` set to today), Description (optional, `maxlength="200"`)
  - An "Add expense" submit button and a "Cancel" link to `url_for('profile')`
  - An error message block, and the submitted values kept after a failed submit
  - Reuses the existing form classes in `style.css` (`auth-section`,
    `auth-card`, `form-group`, `form-input`, `btn-submit`, `auth-error`)
- **Modify:** `templates/profile.html`
  - Add an "Add expense" link to `url_for('add_expense')`, visible without
    scrolling
  - Show flashed messages, so "Expense added." appears after saving

## Files to change
- `app.py` — replace the stub with the `GET` / `POST` route and a validation
  helper
- `database/db.py` — add `CATEGORIES` and `create_expense()`
- `templates/profile.html` — "Add expense" link and flash message
- `static/css/profile.css` — styles for the link and the message
- `CLAUDE.md` — move `/expenses/add` to implemented in the route table

## Files to create
- `templates/add_expense.html`
- `tests/test_add_expense.py`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs — raw `sqlite3` only via `get_db()`
- Parameterised queries only
- Passwords hashed with werkzeug (no changes to auth in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles, no new JavaScript
- DB writes live in `database/db.py`; `database/queries.py` stays read-only
- The user id comes from the session only, never from the form or the URL
- Server-side validation (the HTML attributes are not enough):
  - Amount is required, a finite number (reject `nan` and `inf`), greater than
    0, at most 10,000,000, with no more than 2 decimal places
  - Category is exactly one of `CATEGORIES`
  - Date is required and valid; store the re-formatted `YYYY-MM-DD` string,
    never the raw input. Today or earlier; future dates are rejected
  - Description is stripped, at most 200 characters, and stored as `NULL` when
    empty
- Do not add a navbar link; the entry point is the profile page
- Do not implement the edit or delete stubs (Steps 8 and 9)
- CSRF protection is out of scope: no form in the app has it yet
- Existing tests must keep passing without being edited

## Definition of done
Signed in as the demo user (`demo@spendly.com` / `demo123`).

- [ ] The profile page has an "Add expense" link that opens the form
- [ ] The form opens with today's date and all seven categories
- [ ] Saving a valid expense redirects to `/profile` and shows "Expense added."
- [ ] The total and transaction count go up by the new expense, and its category
      total changes to match
- [ ] An expense dated today appears in the transaction list
- [ ] An expense with no description saves and shows an empty description
- [ ] A missing, zero, negative or non-numeric amount shows an error and saves
      nothing
- [ ] A missing or unknown category, a missing or invalid date, and a
      description over 200 characters each show an error and save nothing
- [ ] A future date shows an error and saves nothing
- [ ] After a failed submit, the entered values are still in the form
- [ ] "Cancel" returns to the profile page without saving
- [ ] Visiting or posting to `/expenses/add` while signed out redirects to
      `/login` and saves nothing
- [ ] A second user cannot see the demo user's new expense
- [ ] The form is usable on a phone-width screen
- [ ] `pytest` passes
