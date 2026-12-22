# Spec: Registration

## Overview
Make the registration page functional. `GET /register` already renders the form, but the form's POST goes nowhere. This step adds `POST /register`, which validates the input, creates a user with a hashed password,"After redirect, /login shows the success message. It is the first write path to the `users` table built in Step 1, and it is required before login and logout can be implemented.

## Depends on
- Step 01 — Database setup (`users` table, `get_db()`, `init_db()`)

## Routes
- `GET /register` — render the registration form (existing, unchanged behaviour) — public
- `POST /register` — validate the form, create the user, redirect to `/login` on success; re-render the form with an error on failure — public

## Database changes
No schema changes. The existing `users` table already has `name`, `email` (UNIQUE, NOT NULL) and `password_hash`.

New helpers in `database/db.py`:
- `create_user(name, email, password)` — hashes the password with werkzeug, inserts the row with a parameterised query, returns the new user id. Raises `sqlite3.IntegrityError` on a duplicate email.
- `get_user_by_email(email)` — returns the matching row or `None`. Used to give a friendly duplicate-email message.

## Templates
- **Create:** none
- **Modify:** `templates/register.html`
  - Change the form `action` from the hardcoded `/register` to `{{ url_for('register') }}`
  - Re-populate the `name` and `email` fields after a failed submit (never the password)
  - Keep the existing `{% if error %}` block for error messages

## Files to change
- `app.py` — allow `POST` on `/register` and add the handling logic
- `database/db.py` — add `create_user()` and `get_user_by_email()`
- `templates/register.html` — see above

## Files to create
- `.claude/specs/02-registration.md` (this file)
- `tests/test_registration.py`

## New dependencies
No new dependencies. `werkzeug.security` is already installed with Flask. `pytest` is used per CLAUDE.md.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only — never f-strings in SQL
- Passwords hashed with werkzeug (`generate_password_hash`)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic lives in `database/db.py`, not in the route
- Use `url_for()` for every internal link and redirect
- The route stays thin: read the form, call the helpers, render or redirect
- Server-side validation (the HTML `required` attribute is not enough):
  - name, email and password are all present after `.strip()` (do not strip the password)
  - email contains `@` and is stored lowercased and trimmed
  - password is at least 8 characters, matching the form placeholder
- A duplicate email must show an error on the form, not a 500. Catch `sqlite3.IntegrityError` as well as pre-checking, to cover races.
- Validation failures re-render `register.html` with the `error` variable and HTTP status 400. Do not return raw strings.
- Never store or log the plain-text password
- Do not implement login, sessions or logout. Those are later steps.

## Definition of done
- [ ] `GET /register` still renders the form
- [ ] Submitting valid details creates a row in `users` with a hashed `password_hash` (not the plain text)
- [ ] After a successful registration the browser is redirected to `/login`
- [ ] Registering with `demo@spendly.com` shows an "email already registered" style error and creates no second row
- [ ] The same email in a different case (`DEMO@Spendly.com`) is also rejected
- [ ] A password shorter than 8 characters shows an error and creates no user
- [ ] Empty or whitespace-only name or email shows an error and creates no user
- [ ] After a failed submit, name and email are pre-filled and the password field is empty
- [ ] The form action uses `url_for('register')`, with no hardcoded URL
- [ ] `pytest tests/test_registration.py` passes
- [ ] The app starts on port 5001 without errors
