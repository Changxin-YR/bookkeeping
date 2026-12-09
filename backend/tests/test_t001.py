from __future__ import annotations

from datetime import datetime, timedelta, timezone

import jwt
from app.cli import seed_defaults, seed_user
from app.config import Settings, get_settings
from app.errors import AppError
from app.models import Category, ImportBatch, ImportStagingRow, Transaction
from sqlalchemy import inspect, text


def test_weak_jwt_secret_fails_fast():
    settings = Settings(jwt_secret="too-short")
    try:
        settings.validate_startup()
    except RuntimeError as exc:
        assert "JWT_SECRET" in str(exc)
    else:
        raise AssertionError("weak JWT secret was accepted")


def test_health_and_error_envelope(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "timezone": "Asia/Shanghai"}

    invalid = client.post("/api/v1/auth/login", json={"username": "missing", "password": "wrong"})
    assert invalid.status_code == 401
    assert set(invalid.json()) == {"code", "message", "detail"}
    assert invalid.json()["code"] == "INVALID_CREDENTIALS"


def test_login_has_expiry_and_rejects_expired_and_forged_tokens(client, user_a):
    response = client.post("/api/v1/auth/login", json={"username": user_a.username, "password": "password-a"})
    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 30 * 24 * 60 * 60
    assert body["expires_at"].endswith("+08:00")

    expired = jwt.encode(
        {
            "sub": str(user_a.id),
            "iat": datetime.now(timezone.utc) - timedelta(minutes=5),
            "exp": datetime.now(timezone.utc) - timedelta(minutes=2),
            "iss": "bookkeeping",
        },
        get_settings().jwt_secret,
        algorithm="HS256",
    )
    expired_response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert expired_response.status_code == 401
    assert expired_response.json()["code"] == "TOKEN_EXPIRED"

    forged_response = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer forged.token.value"})
    assert forged_response.status_code == 401
    assert forged_response.json()["code"] == "INVALID_TOKEN"


def test_accounts_include_archived_in_total_and_keep_tenant_isolation(
    client,
    user_a,
    user_b,
    account_a,
    account_b,
    login_headers,
):
    headers_a = login_headers(user_a.username, "password-a")
    archive_response = client.patch(
        f"/api/v1/accounts/{account_a.id}",
        headers=headers_a,
        json={"is_archived": True},
    )
    assert archive_response.status_code == 200

    listed = client.get("/api/v1/accounts", headers=headers_a)
    assert listed.status_code == 200
    assert listed.json()["items"] == []
    assert listed.json()["total_balance_cents"] == 10000
    assert listed.json()["active_balance_cents"] == 0

    listed_all = client.get("/api/v1/accounts?include_archived=true", headers=headers_a)
    assert listed_all.status_code == 200
    assert listed_all.json()["items"][0]["id"] == account_a.id
    assert listed_all.json()["items"][0]["has_transactions"] is False

    foreign = client.patch(
        f"/api/v1/accounts/{account_b.id}",
        headers=headers_a,
        json={"name": "stolen"},
    )
    assert foreign.status_code == 404
    assert foreign.json()["code"] == "NOT_FOUND"


def test_category_tree_archival_parent_guard_and_delete_rules(
    client,
    user_a,
    category_a_l1,
    category_a_l2,
    login_headers,
):
    headers = login_headers(user_a.username, "password-a")
    tree = client.get("/api/v1/categories", headers=headers)
    assert tree.status_code == 200
    assert tree.json()["items"][0]["id"] == category_a_l1.id
    assert tree.json()["items"][0]["children"][0]["id"] == category_a_l2.id

    has_children = client.delete(f"/api/v1/categories/{category_a_l1.id}", headers=headers)
    assert has_children.status_code == 409
    assert has_children.json()["code"] == "CATEGORY_HAS_CHILDREN"

    archived = client.patch(
        f"/api/v1/categories/{category_a_l1.id}",
        headers=headers,
        json={"is_archived": True},
    )
    assert archived.status_code == 200
    create_under_archived = client.post(
        "/api/v1/categories",
        headers=headers,
        json={"parent_id": category_a_l1.id, "name": "Coffee", "flow_type": "EXPENSE"},
    )
    assert create_under_archived.status_code == 409
    assert create_under_archived.json()["code"] == "RESOURCE_ARCHIVED"

    delete_child = client.delete(f"/api/v1/categories/{category_a_l2.id}", headers=headers)
    assert delete_child.status_code == 204
    delete_parent = client.delete(f"/api/v1/categories/{category_a_l1.id}", headers=headers)
    assert delete_parent.status_code == 204


def test_database_foreign_keys_and_in_use_delete_guards(
    client,
    db_session,
    user_a,
    account_a,
    category_a_l2,
    login_headers,
):
    transaction = Transaction(
        user_id=user_a.id,
        tx_type="EXPENSE",
        amount_cents=100,
        account_id=account_a.id,
        category_id=category_a_l2.id,
        occurred_at=datetime.now(timezone.utc),
        merchant="test",
        note="",
        source="MANUAL",
    )
    db_session.add(transaction)
    db_session.commit()

    headers = login_headers(user_a.username, "password-a")
    account_delete = client.delete(f"/api/v1/accounts/{account_a.id}", headers=headers)
    assert account_delete.status_code == 409
    assert account_delete.json()["code"] == "ACCOUNT_IN_USE"

    category_delete = client.delete(f"/api/v1/categories/{category_a_l2.id}", headers=headers)
    assert category_delete.status_code == 409
    assert category_delete.json()["code"] == "CATEGORY_IN_USE"


def test_seed_commands_are_idempotent(db_session):
    assert seed_user("seeded", "seed-password") == 0
    assert seed_defaults(username="seeded") == 0
    assert seed_defaults(username="seeded") == 0
    counts = db_session.execute(text("SELECT count(*) FROM categories WHERE user_id = 1")).scalar_one()
    keyword_count = db_session.execute(text("SELECT count(*) FROM keyword_rules WHERE user_id = 1")).scalar_one()
    assert counts > 0
    assert keyword_count > 0


def test_migration_has_all_tables_and_v4_refund_columns(migrated_database):
    table_names = set(inspect(migrated_database).get_table_names())
    expected = {
        "users",
        "accounts",
        "categories",
        "import_batches",
        "transactions",
        "import_staging_rows",
        "merchant_rules",
        "keyword_rules",
        "payment_account_mappings",
        "transfer_account_mappings",
        "budgets",
        "idempotency_keys",
    }
    assert expected <= table_names
    with migrated_database.connect() as connection:
        transaction_generated = connection.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'transactions' AND is_generated = 'ALWAYS'
        """)).scalars().all()
        staging_generated = connection.execute(text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'import_staging_rows' AND is_generated = 'ALWAYS'
        """)).scalars().all()
        assert set(transaction_generated) >= {"tx_category_flow", "tx_category_level"}
        assert "refund_target_type" not in transaction_generated
        assert "suggested_refund_target_type" not in staging_generated

        refund_constraint = connection.execute(text("""
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'transactions'::regclass
              AND contype = 'f'
              AND pg_get_constraintdef(oid) LIKE '%refund_of_transaction_id%'
        """)).scalar_one()
        assert "refund_of_transaction_id" in refund_constraint
        assert "refund_target_type" in refund_constraint
        assert "SET NULL" in refund_constraint

        staging_refund_constraint = connection.execute(text("""
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conrelid = 'import_staging_rows'::regclass
              AND contype = 'f'
              AND pg_get_constraintdef(oid) LIKE '%suggested_refund_of_id%'
        """)).scalar_one()
        assert "suggested_refund_of_id" in staging_refund_constraint
        assert "suggested_refund_target_type" in staging_refund_constraint
        assert "SET NULL" in staging_refund_constraint

        constraint = connection.execute(text("""
            SELECT pg_get_constraintdef(oid)
            FROM pg_constraint
            WHERE conname = 'fk_transactions_import_staging'
        """)).scalar_one()
        assert "import_staging_id" in constraint
        assert "SET NULL" in constraint


def test_deleting_refund_source_nulls_both_refund_target_columns(
    db_session,
    user_a,
    account_a,
    category_a_l2,
):
    original = Transaction(
        user_id=user_a.id,
        tx_type="EXPENSE",
        amount_cents=100,
        account_id=account_a.id,
        category_id=category_a_l2.id,
        occurred_at=datetime.now(timezone.utc),
        merchant="original",
        note="",
        source="MANUAL",
    )
    db_session.add(original)
    db_session.commit()
    db_session.refresh(original)

    refund = Transaction(
        user_id=user_a.id,
        tx_type="REFUND",
        amount_cents=100,
        account_id=account_a.id,
        category_id=category_a_l2.id,
        occurred_at=datetime.now(timezone.utc),
        merchant="refund",
        note="",
        source="MANUAL",
        refund_of_transaction_id=original.id,
        refund_target_type="EXPENSE",
    )
    batch = ImportBatch(
        user_id=user_a.id,
        source="WECHAT",
        filename="refund.csv",
        status="PREVIEW",
        total_rows=1,
    )
    db_session.add_all([refund, batch])
    db_session.commit()
    db_session.refresh(refund)
    db_session.refresh(batch)

    staging = ImportStagingRow(
        user_id=user_a.id,
        batch_id=batch.id,
        row_index=1,
        tx_type="REFUND",
        amount_cents=100,
        occurred_at=datetime.now(timezone.utc),
        merchant="refund",
        item_desc="",
        raw_tx_kind="",
        raw_pay_method="",
        raw_platform_cat="",
        external_tx_id="refund-1",
        match_source="REFUND_TRACE",
        suggested_refund_of_id=original.id,
        suggested_refund_target_type="EXPENSE",
    )
    db_session.add(staging)
    db_session.commit()

    db_session.delete(original)
    db_session.commit()
    db_session.expire_all()

    remaining_refund = db_session.get(Transaction, refund.id)
    remaining_staging = db_session.get(ImportStagingRow, staging.id)
    assert remaining_refund is not None
    assert remaining_refund.refund_of_transaction_id is None
    assert remaining_refund.refund_target_type is None
    assert remaining_staging is not None
    assert remaining_staging.suggested_refund_of_id is None
    assert remaining_staging.suggested_refund_target_type is None
