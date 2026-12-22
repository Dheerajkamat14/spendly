# Spec: Login and Logout

## Overview
Let a registered user sign in and sign out. `GET /login` already renders a form that posts to `/login`, but the route only accepts `GET`, and `/logout` is still a stub. This step adds `POST /login`, which checks the email and password and starts a Flask session, and implements `/logout`, which ends it. The navbar reflects whether someone is signed in. Later steps (profile and expense management) depend on knowing who the current user is.

## Depends on
- Step 01 — Database setup (`users` table, `get_db()`, `init_db()`, `seed_db()`)
- Step 02 — Registration (`create_user()`, `get_user_by_email()`, hashed passwords)

## Routes
- `GET /login` — render the sign-in form; redirect to `/` if already signed in — public
- `POST /login` — verify credentials, start the session, redirect to `/` on success; re-render the form with an error on failure — public
- `GET /logout` — clear the session, flash a confirmation, redirect to `/login` — public (harmless when not signed in)

`/register` (`GET` and `POST`) also redirects to `/` when already signed in.

`/` is the post-login destination because `/profile` is still a stub (Step 4).

## Database changes
No database changes. `get_user_by_email()` in `database/db.py` already returns `id`, `name`, `email` and `password_hash`.

## Templates
- **Create:** none
- **Modify:**
  - `templates/base.html` — when `session.user_id` is set, the navbar shows the user's name and a "Sign out" link (`url_for('logout')`) in place of "Sign in" and "Get started"
  - `templates/login.html` — re-populate the `email` field after a failed submit (never the password). The form action, flash messages and `{% if error %}` block already exist

## Files to change
- `app.py` — handle `POST /login`, implement `/logout`, redirect signed-in users away from `/login` and `/register`
- `templates/base.html` — see above
- `templates/login.html` — see above
- `static/css/style.css` — keep "Sign out" visible on narrow screens (the current mobile rule hides every `.nav-links a` except `.nav-cta`), and style the user's name
- `CLAUDE.md` — update the route table: `/logout` is implemented and `/login` accepts `POST`

## Files to create
- `tests/test_login_logout.py`

## New dependencies
No new dependencies. `werkzeug.security` and Flask's `session` are already available.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug — verify with `check_password_hash`, never compare plain text
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic stays in `database/db.py`; reuse `get_user_by_email()`
- Use `url_for()` for every internal link and redirect
- Use Flask's built-in signed-cookie `session` with the existing `app.secret_key` — no Flask-Login
- On successful login, call `session.clear()` before storing `user_id` and `user_name`
- Never put the password or password hash in the session, logs or a template
- Trim and lowercase the email before lookup, matching registration. Do not strip the password
- Do not enforce a minimum password length at login (the seeded demo password `demo123` is 7 characters)
- Unknown email and wrong password show the same message ("Invalid email or password.") with HTTP status 401
- Missing email or password shows "All fields are required." with HTTP status 400
- Do not implement `/profile` or the expense routes, and do not add a login-required guard until a protected page exists

## Definition of done
- [ ] Signing in with `demo@spendly.com` / `demo123` redirects to `/`
- [ ] After signing in, the navbar shows "Demo User" and "Sign out", not "Sign in" or "Get started"
- [ ] The signed-in state persists across page loads (`/`, `/terms`, `/privacy`)
- [ ] `DEMO@Spendly.com` with the correct password also signs in
- [ ] A newly registered account can sign in
- [ ] A wrong password and an unknown email show the same error and leave the user signed out
- [ ] Empty or whitespace-only email, or an empty password, shows an error
- [ ] After a failed submit, the email is pre-filled and the password field is empty
- [ ] Visiting `/login` or `/register` while signed in redirects to `/`
- [ ] Clicking "Sign out" redirects to `/login`, shows a confirmation, and restores the signed-out navbar
- [ ] Visiting `/logout` while signed out redirects to `/login` without an error
- [ ] "Sign out" is visible on a narrow (mobile) screen
- [ ] `pytest` passes, including the existing registration tests
- [ ] The app starts on port 5001 without errors
