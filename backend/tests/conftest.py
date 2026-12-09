from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

os.environ.setdefault("JWT_SECRET", "test-secret-for-bookkeeping-must-be-at-least-32-chars")
os.environ.setdefault("TZ", "Asia/Shanghai")
os.environ.setdefault("CORS_ALLOW_ORIGINS", "http://testserver,https://localhost,capacitor://localhost")

from app.config import database_url_for_sqlalchemy, get_settings
from app.db import get_engine
from app.main import app
from app.models import Account, Category, Transaction, User
from app.routers.auth import hash_password


@pytest.fixture(scope="session")
def migrated_database():
    settings = get_settings()
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))
    config.set_main_option(
        "sqlalchemy.url",
        database_url_for_sqlalchemy(settings.database_url).replace("%", "%%"),
    )
    command.upgrade(config, "head")
    yield get_engine()


@pytest.fixture(autouse=True)
def clean_database(migrated_database):
    with migrated_database.begin() as connection:
        connection.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture
def db_session(migrated_database):
    with Session(migrated_database, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def user_a(db_session):
    user = User(
        username="user-a",
        password_hash=hash_password("password-a"),
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def user_b(db_session):
    user = User(
        username="user-b",
        password_hash=hash_password("password-b"),
        created_at=datetime.now(timezone.utc),
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def account_a(db_session, user_a):
    account = Account(
        user_id=user_a.id,
        name="A cash",
        account_type="CASH",
        initial_balance_cents=10000,
        current_balance_cents=10000,
        is_archived=False,
    )
    db_session.add(account)
    db_session.commit()
    db_session.refresh(account)
    return account


@pytest.fixture
def account_b(db_session, user_b):
    account = Account(
        user_id=user_b.id,
        name="B cash",
        account_type="CASH",
        initial_balance_cents=20000,
        current_balance_cents=20000,
        is_archived=False,
    )
    db_session.add(account)
    db_session.commit()
    db_session.refresh(account)
    return account


@pytest.fixture
def category_a_l1(db_session, user_a):
    category = Category(
        user_id=user_a.id,
        parent_id=None,
        level=1,
        name="Food",
        flow_type="EXPENSE",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(category)
    db_session.commit()
    db_session.refresh(category)
    return category


@pytest.fixture
def category_a_l2(db_session, category_a_l1):
    category = Category(
        user_id=category_a_l1.user_id,
        parent_id=category_a_l1.id,
        level=2,
        name="Lunch",
        flow_type="EXPENSE",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(category)
    db_session.commit()
    db_session.refresh(category)
    return category


@pytest.fixture
def login_headers(client):
    def _login(username: str, password: str) -> dict[str, str]:
        response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return _login
