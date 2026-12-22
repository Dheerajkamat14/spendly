import pytest

import database.db as db


@pytest.fixture
def app(monkeypatch, tmp_path):
    # Point every DB call at a throwaway file before app.py is imported,
    # because app.py runs init_db()/seed_db() at import time.
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))

    import app as app_module

    db.init_db()
    db.seed_db()

    app_module.app.config.update(TESTING=True)
    yield app_module.app


@pytest.fixture
def count_users(app):
    def _count(email=None):
        conn = db.get_db()
        try:
            if email is None:
                return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            return conn.execute(
                "SELECT COUNT(*) FROM users WHERE email = ?", (email,)
            ).fetchone()[0]
        finally:
            conn.close()

    return _count
