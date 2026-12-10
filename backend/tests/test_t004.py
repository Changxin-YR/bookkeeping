from __future__ import annotations

from uuid import uuid4

from sqlalchemy import select

from app.models import Transaction
from app.parsers.base import legacy_hash_row
from app.schemas.common import MAX_AMOUNT_CENTS


WECHAT_HEADER = "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商品说明\n"


def _upload(client, headers, filename: str, body: str):
    return client.post(
        "/api/v1/imports/preview",
        headers=headers,
        files={"source": (None, "WECHAT"), "file": (filename, body.encode("utf-8"), "text/csv")},
    )


def _commit(client, headers, preview: dict, account_id: int, category_id: int, key: str):
    rows = [
        {
            "staging_id": row["staging_id"],
            "include": True,
            "account_id": account_id,
            "to_account_id": None,
            "category_id": category_id,
            "note": row["item_desc"] or "",
            "remember_merchant": False,
            "remember_transfer": False,
        }
        for row in preview["rows"]
    ]
    return client.post(
        f"/api/v1/imports/{preview['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": key},
        json={"rows": rows},
    )


def test_legacy_import_fingerprint_can_still_be_rolled_back(
    client, db_session, account_a, category_a_l2, login_headers
):
    headers = login_headers("user-a", "password-a")
    body = (
        WECHAT_HEADER
        + "2026-05-10 12:00:00,支出,12.00,支付成功,LEGACY001,旧指纹商户,招商银行储蓄卡(1234),商户消费,午餐\n"
        + "2026-05-10 18:00:00,支出,8.00,支付成功,LEGACY002,旧指纹商户,招商银行储蓄卡(1234),商户消费,晚餐\n"
    )
    preview = _upload(client, headers, "legacy.csv", body).json()
    committed = _commit(client, headers, preview, account_a.id, category_a_l2.id, f"legacy-{uuid4()}")
    assert committed.status_code == 200, committed.text

    rows = list(
        db_session.scalars(
            select(Transaction).where(Transaction.import_batch_id == preview["batch_id"])
        ).all()
    )
    assert len(rows) == 2
    for row in rows:
        row.import_fingerprint = legacy_hash_row(
            row.tx_type,
            row.amount_cents,
            row.account_id,
            row.to_account_id,
            row.category_id,
            row.occurred_at,
        )
    db_session.commit()

    rolled_back = client.post(f"/api/v1/imports/{preview['batch_id']}/rollback", headers=headers)
    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["deleted_rows"] == 2


def test_legacy_import_fingerprint_rejects_merchant_and_note_mutations(
    client, db_session, account_a, category_a_l2, login_headers
):
    headers = login_headers("user-a", "password-a")
    body = (
        WECHAT_HEADER
        + "2026-05-10 12:00:00,支出,12.00,支付成功,LEGACY003,旧指纹商户,招商银行储蓄卡(1234),商户消费,午餐\n"
        + "2026-05-10 18:00:00,支出,8.00,支付成功,LEGACY004,旧指纹商户,招商银行储蓄卡(1234),商户消费,晚餐\n"
    )
    preview = _upload(client, headers, "legacy-mutation.csv", body).json()
    committed = _commit(client, headers, preview, account_a.id, category_a_l2.id, f"legacy-mutation-{uuid4()}")
    assert committed.status_code == 200, committed.text

    rows = list(
        db_session.scalars(
            select(Transaction).where(Transaction.import_batch_id == preview["batch_id"]).order_by(Transaction.id.asc())
        ).all()
    )
    assert len(rows) == 2
    for row in rows:
        row.import_fingerprint = legacy_hash_row(
            row.tx_type,
            row.amount_cents,
            row.account_id,
            row.to_account_id,
            row.category_id,
            row.occurred_at,
        )
    db_session.commit()

    merchant_edit = client.put(
        f"/api/v1/transactions/{rows[0].id}",
        headers=headers,
        json={"merchant": "升级后修改的商户"},
    )
    assert merchant_edit.status_code == 200, merchant_edit.text
    note_edit = client.put(
        f"/api/v1/transactions/{rows[1].id}",
        headers=headers,
        json={"note": "升级后补充的备注"},
    )
    assert note_edit.status_code == 200, note_edit.text

    rolled_back = client.post(f"/api/v1/imports/{preview['batch_id']}/rollback", headers=headers)
    assert rolled_back.status_code == 409, rolled_back.text
    payload = rolled_back.json()
    assert payload["code"] == "BATCH_MUTATED"
    assert set(payload["detail"]["mutated_transaction_ids"]) == {rows[0].id, rows[1].id}

    db_session.expire_all()
    remaining = list(
        db_session.scalars(
            select(Transaction).where(Transaction.import_batch_id == preview["batch_id"])
        ).all()
    )
    assert {row.id for row in remaining} == {rows[0].id, rows[1].id}


def test_equal_refund_collisions_are_disambiguated_by_timestamp(
    client, db_session, account_a, category_a_l2, login_headers
):
    headers = login_headers("user-a", "password-a")
    body = (
        "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商户单号,商品说明\n"
        + "2026-05-11 20:00:00,支出,10.00,支付成功,EQ001,等额退款商户,招商银行储蓄卡(1234),商户消费,,商品\n"
        + "2026-05-11 20:10:00,收入,5.00,已全额退款,EQ001,等额退款商户,招商银行储蓄卡(1234),商户消费退款,M-EQ-1,退款一\n"
        + "2026-05-11 20:20:00,收入,5.00,已全额退款,EQ001,等额退款商户,招商银行储蓄卡(1234),商户消费退款,M-EQ-1,退款二\n"
    )
    preview = _upload(client, headers, "equal-refund.csv", body)
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["summary"]["collision_count"] == 0
    assert all(not row["id_collision"] for row in payload["rows"])

    committed = _commit(client, headers, payload, account_a.id, category_a_l2.id, f"eq-{uuid4()}")
    assert committed.status_code == 200, committed.text
    assert committed.json()["imported_rows"] == 3
    stored = list(
        db_session.scalars(
            select(Transaction).where(Transaction.import_batch_id == payload["batch_id"])
        ).all()
    )
    assert len({row.external_tx_id for row in stored}) == 3


def test_long_external_ids_are_hashed_without_collision(
    client, db_session, account_a, category_a_l2, login_headers
):
    headers = login_headers("user-a", "password-a")
    prefix = "Z" * 160
    body = (
        WECHAT_HEADER
        + f"2026-05-12 10:00:00,支出,1.00,支付成功,{prefix}A,长单号商户,招商银行储蓄卡(1234),商户消费,商品\n"
        + f"2026-05-12 10:01:00,支出,1.00,支付成功,{prefix}B,长单号商户,招商银行储蓄卡(1234),商户消费,商品\n"
    )
    preview = _upload(client, headers, "long-ids.csv", body)
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["summary"]["valid_rows"] == 2

    committed = _commit(client, headers, payload, account_a.id, category_a_l2.id, f"long-{uuid4()}")
    assert committed.status_code == 200, committed.text
    assert committed.json()["imported_rows"] == 2, committed.text
    stored = list(
        db_session.scalars(
            select(Transaction).where(Transaction.import_batch_id == payload["batch_id"])
        ).all()
    )
    assert len({row.external_tx_id for row in stored}) == 2
    assert all(len(row.external_tx_id or "") <= 160 for row in stored)


def test_amount_upper_bound_is_validated(client, user_a, account_a, login_headers):
    headers = login_headers("user-a", "password-a")
    payload = {
        "tx_type": "EXPENSE",
        "amount_cents": MAX_AMOUNT_CENTS + 1,
        "account_id": account_a.id,
        "to_account_id": None,
        "category_id": None,
        "occurred_at": "2026-05-12T12:00:00+08:00",
        "merchant": "",
        "note": "",
    }
    response = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": f"max-{uuid4()}"},
        json=payload,
    )
    assert response.status_code == 422
    account = client.post(
        "/api/v1/accounts",
        headers=headers,
        json={"name": "溢出账户", "account_type": "CASH", "initial_balance_cents": MAX_AMOUNT_CENTS + 1},
    )
    assert account.status_code == 422


def test_login_rate_limit(client):
    username = f"rate-limit-{uuid4().hex[:8]}"
    statuses = []
    for _ in range(31):
        response = client.post("/api/v1/auth/login", json={"username": username, "password": "wrong"})
        statuses.append(response.status_code)
    assert statuses[:30] == [401] * 30
    assert statuses[30] == 429


def test_logout_revokes_only_current_session(client, user_a):
    login = client.post("/api/v1/auth/login", json={"username": "user-a", "password": "password-a"})
    assert login.status_code == 200
    token_one = login.json()["access_token"]
    login_two = client.post("/api/v1/auth/login", json={"username": "user-a", "password": "password-a"})
    assert login_two.status_code == 200
    token_two = login_two.json()["access_token"]
    headers_one = {"Authorization": f"Bearer {token_one}"}
    headers_two = {"Authorization": f"Bearer {token_two}"}

    assert client.get("/api/v1/auth/me", headers=headers_one).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers_two).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=headers_one).status_code == 204
    assert client.get("/api/v1/auth/me", headers=headers_one).status_code == 401
    assert client.get("/api/v1/auth/me", headers=headers_two).status_code == 200

    relogin = client.post("/api/v1/auth/login", json={"username": "user-a", "password": "password-a"})
    assert relogin.status_code == 200


def test_login_failure_tracking_is_bounded(client, monkeypatch):
    from app.routers import auth as auth_module

    monkeypatch.setattr(auth_module, "_LOGIN_MAX_TRACKED_KEYS", 3)
    with auth_module._login_lock:
        auth_module._login_attempts.clear()
    try:
        for index in range(12):
            response = client.post(
                "/api/v1/auth/login",
                json={"username": f"flood-{index}", "password": "wrong"},
            )
            assert response.status_code == 401
        with auth_module._login_lock:
            assert len(auth_module._login_attempts) <= 3
    finally:
        with auth_module._login_lock:
            auth_module._login_attempts.clear()


def test_active_preview_batches_are_capped(client, account_a, category_a_l2, login_headers, monkeypatch):
    from app.services import import_service

    monkeypatch.setattr(import_service, "MAX_ACTIVE_PREVIEW_BATCHES", 1)
    headers = login_headers("user-a", "password-a")
    body = WECHAT_HEADER + "2026-05-13 12:00:00,支出,1.00,支付成功,CAP001,限流商户,招商银行储蓄卡(1234),商户消费,商品\n"

    first = _upload(client, headers, "cap-1.csv", body)
    assert first.status_code == 200, first.text
    second = _upload(client, headers, "cap-2.csv", body)
    assert second.status_code == 429, second.text
    assert second.json()["code"] == "TOO_MANY_PREVIEW_BATCHES"

    abandoned = client.delete(f"/api/v1/imports/{first.json()['batch_id']}", headers=headers)
    assert abandoned.status_code == 204
    third = _upload(client, headers, "cap-3.csv", body)
    assert third.status_code == 200, third.text
