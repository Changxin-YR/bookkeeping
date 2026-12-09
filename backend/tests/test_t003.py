from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event, Lock
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile
from time import sleep

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.cli import seed_defaults
from app.main import app
from app.models import Account, Category, ImportBatch, KeywordRule, Transaction


FIXTURES = Path(__file__).parent / "fixtures" / "bills"


def _upload(client, headers, source: str, filename: str, content: bytes):
    return client.post(
        "/api/v1/imports/preview",
        headers=headers,
        files={"source": (None, source), "file": (filename, content, "text/csv")},
    )


def _commit_rows(preview_json, *, account_id=None, to_account_id=None, category_id=None, include=True, note=""):
    rows = []
    for row in preview_json["rows"]:
        rows.append(
            {
                "staging_id": row["staging_id"],
                "include": include,
                "account_id": account_id if account_id is not None else row.get("suggested_account_id"),
                "to_account_id": to_account_id if to_account_id is not None else row.get("suggested_to_account_id"),
                "category_id": category_id if category_id is not None else row.get("suggested_category_id"),
                "note": note,
            }
        )
    return rows


def _raw_multipart_upload(client, headers, source: str, file_disposition: str, content: bytes):
    boundary = "----codex-t003-boundary"
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"source\"\r\n\r\n{source}\r\n".encode("utf-8")
        + f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; {file_disposition}\r\nContent-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n".encode("utf-8")
        + content
        + f"\r\n--{boundary}--\r\n".encode("ascii")
    )
    return client.post(
        "/api/v1/imports/preview",
        headers={**headers, "Content-Type": f"multipart/form-data; boundary={boundary}"},
        content=body,
    )


def _xlsx_with_non_default_sheet() -> bytes:
    source = (FIXTURES / "wechat_v1.xlsx").read_bytes()
    output = BytesIO()
    with ZipFile(BytesIO(source)) as archive, ZipFile(output, "w", ZIP_DEFLATED) as rewritten:
        for name in archive.namelist():
            data = archive.read(name)
            target_name = name
            if name == "xl/worksheets/sheet1.xml":
                target_name = "xl/worksheets/sheet2.xml"
            elif name == "xl/workbook.xml":
                data = data.replace(b"r:id=\"rId1\"", b"r:id=\"rId2\"")
            elif name == "xl/_rels/workbook.xml.rels":
                data = data.replace(b"Id=\"rId1\"", b"Id=\"rId2\"")
                data = data.replace(b"Target=\"worksheets/sheet1.xml\"", b"Target=\"worksheets/sheet2.xml\"")
            elif name == "[Content_Types].xml":
                data = data.replace(b"/xl/worksheets/sheet1.xml", b"/xl/worksheets/sheet2.xml")
            rewritten.writestr(target_name, data)
    return output.getvalue()


def _make_account(db_session, user_id: int, name: str, balance: int = 0) -> Account:
    account = Account(user_id=user_id, name=name, account_type="CASH", initial_balance_cents=balance, current_balance_cents=balance, is_archived=False)
    db_session.add(account)
    db_session.commit()
    db_session.refresh(account)
    return account


def test_import_preview_supports_isolated_platform_formats_and_boundaries(client, user_a, login_headers):
    headers = login_headers("user-a", "password-a")
    wechat_csv = _upload(client, headers, "WECHAT", "wechat_v1.csv", (FIXTURES / "wechat_v1.csv").read_bytes())
    assert wechat_csv.status_code == 200, wechat_csv.text
    wechat_json = wechat_csv.json()
    assert wechat_json["summary"]["valid_rows"] == 4
    assert wechat_json["summary"]["invalid_rows"] == 1
    assert {row["tx_type"] for row in wechat_json["rows"]} == {"EXPENSE", "REFUND", "TRANSFER"}
    assert any(row["match_source"] == "UNCONFIRMED" for row in wechat_json["rows"])

    wechat_xlsx = _upload(client, headers, "WECHAT", "wechat_v1.xlsx", (FIXTURES / "wechat_v1.xlsx").read_bytes())
    assert wechat_xlsx.status_code == 200, wechat_xlsx.text
    assert wechat_xlsx.json()["summary"]["valid_rows"] == 2
    assert wechat_xlsx.json()["rows"][0]["occurred_at"].startswith("2026-03-10T18:20:00")

    for filename in ("alipay_v1_utf8.csv", "alipay_v1_gb18030.csv"):
        response = _upload(client, headers, "ALIPAY", filename, (FIXTURES / filename).read_bytes())
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["summary"]["expense_cents"] == 123450
        assert payload["summary"]["refund_cents"] == 2000
        assert payload["summary"]["transfer_count"] == 1

    invalid = _upload(client, headers, "ALIPAY", "alipay_invalid_precision.csv", (FIXTURES / "alipay_invalid_precision.csv").read_bytes())
    assert invalid.status_code == 400
    assert invalid.json()["code"] == "INVALID_AMOUNT_PRECISION"


def test_import_preview_preserves_utf8_and_rfc5987_filenames(client, user_a, login_headers):
    headers = login_headers("user-a", "password-a")
    content = (FIXTURES / "wechat_v1.xlsx").read_bytes()
    filename = "微信支付账单(202603).xlsx"

    utf8_filename = _upload(client, headers, "WECHAT", filename, content)
    assert utf8_filename.status_code == 200, utf8_filename.text
    assert utf8_filename.json()["filename"] == filename

    encoded_filename = quote(filename, safe="")
    rfc5987_filename = _raw_multipart_upload(
        client,
        headers,
        "WECHAT",
        f"filename*=UTF-8''{encoded_filename}",
        content,
    )
    assert rfc5987_filename.status_code == 200, rfc5987_filename.text
    assert rfc5987_filename.json()["filename"] == filename


def test_xlsx_preview_resolves_non_default_sheet_relationship(client, user_a, login_headers):
    headers = login_headers("user-a", "password-a")
    response = _upload(client, headers, "WECHAT", "non-default-sheet.xlsx", _xlsx_with_non_default_sheet())
    assert response.status_code == 200, response.text
    assert response.json()["summary"]["valid_rows"] == 2


def test_unmapped_transfer_with_keyword_commits_without_category(
    client,
    db_session,
    user_a,
    account_a,
    category_a_l2,
    login_headers,
):
    destination = _make_account(db_session, user_a.id, "Unmapped transfer target")
    db_session.add(
        KeywordRule(
            user_id=user_a.id,
            pattern="信用卡还款",
            priority=200,
            flow_type="EXPENSE",
            category_id=category_a_l2.id,
        )
    )
    db_session.commit()
    headers = login_headers("user-a", "password-a")
    content = (
        "说明\n"
        "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商户单号,商品说明,备注\n"
        "2026-03-22 10:00:00,支出,20.00,支付成功,unmapped-transfer-001,信用卡还款,未知钱包,信用卡还款,,信用卡还款,\n"
    ).encode("utf-8")

    preview = _upload(client, headers, "WECHAT", "unmapped-transfer.csv", content)
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    row = payload["rows"][0]
    assert row["tx_type"] == "TRANSFER"
    assert row["suggested_category_id"] is None
    assert row["match_source"] == "TRANSFER"

    committed = client.post(
        f"/api/v1/imports/{payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-unmapped-transfer"},
        json={
            "rows": [{
                "staging_id": row["staging_id"],
                "account_id": account_a.id,
                "to_account_id": destination.id,
                "category_id": None,
            }],
        },
    )
    assert committed.status_code == 200, committed.text
    assert committed.json()["imported_rows"] == 1
    db_session.expire_all()
    transaction = db_session.scalar(select(Transaction).where(Transaction.import_batch_id == payload["batch_id"]))
    assert transaction is not None
    assert transaction.tx_type == "TRANSFER"
    assert transaction.account_id == account_a.id
    assert transaction.to_account_id == destination.id
    assert transaction.category_id is None


def test_collision_rows_keep_unconfirmed_category_state(client, db_session, user_a, category_a_l2, login_headers):
    db_session.add(
        KeywordRule(
            user_id=user_a.id,
            pattern="碰撞商户",
            priority=200,
            flow_type="EXPENSE",
            category_id=category_a_l2.id,
        )
    )
    db_session.commit()
    headers = login_headers("user-a", "password-a")
    content = (
        "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型\n"
        "2026-03-20 10:00:00,支出,1.00,支付成功,same-id,碰撞商户,钱包,商户消费\n"
        "2026-03-20 11:00:00,支出,2.00,支付成功,same-id,碰撞商户,钱包,商户消费\n"
    ).encode("utf-8")
    response = _upload(client, headers, "WECHAT", "collision-keyword.csv", content)
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    assert all(row["id_collision"] for row in rows)
    assert all(row["match_source"] == "UNCONFIRMED" for row in rows)
    assert all(row["suggested_category_id"] is None for row in rows)


def test_import_commit_two_pass_persists_refund_and_rollback_restores_balance(client, db_session, user_a, account_a, category_a_l2, login_headers):
    destination = _make_account(db_session, user_a.id, "Imported destination", 5000)
    headers = login_headers("user-a", "password-a")
    preview = _upload(client, headers, "WECHAT", "wechat_v1.csv", (FIXTURES / "wechat_v1.csv").read_bytes())
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    rows = []
    for row in payload["rows"]:
        rows.append({"staging_id": row["staging_id"], "include": True, "account_id": account_a.id, "to_account_id": destination.id if row["tx_type"] == "TRANSFER" else None, "category_id": None if row["tx_type"] == "TRANSFER" else category_a_l2.id, "note": "imported"})
    committed = client.post(f"/api/v1/imports/{payload['batch_id']}/commit", headers={**headers, "Idempotency-Key": "commit-t003-1"}, json={"rows": rows})
    assert committed.status_code == 200, committed.text
    assert committed.json()["imported_rows"] == 4
    imported = db_session.scalars(select(Transaction).where(Transaction.import_batch_id == payload["batch_id"]).order_by(Transaction.id)).all()
    assert len(imported) == 4
    expense = next(row for row in imported if row.tx_type == "EXPENSE" and row.external_tx_id == "PAY:wx-pay-001")
    refund = next(row for row in imported if row.tx_type == "REFUND")
    assert refund.parent_external_tx_id == "PAY:wx-pay-001"
    assert refund.refund_of_transaction_id == expense.id
    assert refund.refund_target_type == "EXPENSE"
    assert refund.import_staging_id is not None
    assert refund.import_fingerprint is not None
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == -3150
    assert db_session.get(Account, destination.id).current_balance_cents == 15000
    rolled_back = client.post(f"/api/v1/imports/{payload['batch_id']}/rollback", headers={**headers, "Idempotency-Key": "rollback-t003-1"})
    assert rolled_back.status_code == 200, rolled_back.text
    assert rolled_back.json()["deleted_rows"] == 4
    assert db_session.scalar(select(func.count(Transaction.id)).where(Transaction.import_batch_id == payload["batch_id"])) == 0
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 10000
    assert db_session.get(Account, destination.id).current_balance_cents == 5000


def test_import_rollback_rejects_mutated_member_without_partial_delete(client, db_session, account_a, category_a_l2, login_headers):
    headers = login_headers("user-a", "password-a")
    preview = _upload(client, headers, "WECHAT", "wechat_v1.xlsx", (FIXTURES / "wechat_v1.xlsx").read_bytes())
    payload = preview.json()
    rows = _commit_rows(payload, account_id=account_a.id, category_id=category_a_l2.id)
    committed = client.post(f"/api/v1/imports/{payload['batch_id']}/commit", headers={**headers, "Idempotency-Key": "commit-t003-mutate"}, json={"rows": rows})
    assert committed.status_code == 200, committed.text
    tx = db_session.scalar(select(Transaction).where(Transaction.import_batch_id == payload["batch_id"], Transaction.tx_type == "EXPENSE"))
    tx.amount_cents += 1
    db_session.commit()
    rollback = client.post(f"/api/v1/imports/{payload['batch_id']}/rollback", headers=headers)
    assert rollback.status_code == 409
    assert rollback.json()["code"] == "BATCH_MUTATED"
    assert tx.id in rollback.json()["detail"]["mutated_transaction_ids"]
    assert db_session.scalar(select(func.count(Transaction.id)).where(Transaction.import_batch_id == payload["batch_id"])) == 2
    batch = db_session.get(ImportBatch, payload["batch_id"])
    assert batch.status == "COMMITTED"


def test_import_is_idempotent_across_repeated_file(client, db_session, account_a, category_a_l2, login_headers):
    headers = login_headers("user-a", "password-a")
    first = _upload(client, headers, "WECHAT", "wechat_v1.xlsx", (FIXTURES / "wechat_v1.xlsx").read_bytes())
    payload = first.json()
    result = client.post(f"/api/v1/imports/{payload['batch_id']}/commit", headers={**headers, "Idempotency-Key": "commit-t003-repeat"}, json={"rows": _commit_rows(payload, account_id=account_a.id, category_id=category_a_l2.id)})
    assert result.status_code == 200, result.text
    repeated = _upload(client, headers, "WECHAT", "wechat_v1.xlsx", (FIXTURES / "wechat_v1.xlsx").read_bytes())
    repeated_payload = repeated.json()
    assert all(row["is_duplicate"] for row in repeated_payload["rows"])
    skipped = client.post(f"/api/v1/imports/{repeated_payload['batch_id']}/commit", headers={**headers, "Idempotency-Key": "commit-t003-repeat-2"}, json={"rows": _commit_rows(repeated_payload, account_id=account_a.id, category_id=category_a_l2.id)})
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["imported_rows"] == 0
    assert skipped.json()["skipped_rows"] == result.json()["imported_rows"]


def test_import_mapping_memory_and_authoritative_validation(client, db_session, user_a, account_a, account_b, category_a_l2, login_headers):
    _make_account(db_session, user_a.id, "Other import account", 0)
    custom = "\ufeff说明\n交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商品说明\n2026-03-20 10:00:00,支出,12.00,支付成功,custom-001,记忆商户,记忆钱包,商户消费,测试\n"
    headers = login_headers("user-a", "password-a")
    first = _upload(client, headers, "WECHAT", "memory.csv", custom.encode("utf-8"))
    payload = first.json()
    row = payload["rows"][0]
    committed = client.post(f"/api/v1/imports/{payload['batch_id']}/commit", headers={**headers, "Idempotency-Key": "commit-memory-1"}, json={"pay_method_mappings": [{"raw_pay_method": "记忆钱包", "account_id": account_a.id, "remember": True}], "rows": [{"staging_id": row["staging_id"], "account_id": account_a.id, "category_id": category_a_l2.id, "remember_merchant": True}]})
    assert committed.status_code == 200, committed.text
    second = _upload(client, headers, "WECHAT", "memory.csv", custom.replace("custom-001", "custom-002").encode("utf-8"))
    assert second.status_code == 200, second.text
    second_row = second.json()["rows"][0]
    assert second_row["suggested_account_id"] == account_a.id
    assert second_row["suggested_category_id"] == category_a_l2.id
    invalid = _upload(client, headers, "WECHAT", "wechat_v1.xlsx", (FIXTURES / "wechat_v1.xlsx").read_bytes())
    invalid_payload = invalid.json()
    commit = client.post(f"/api/v1/imports/{invalid_payload['batch_id']}/commit", headers={**headers, "Idempotency-Key": "commit-cross-user"}, json={"rows": _commit_rows(invalid_payload, account_id=account_b.id, category_id=category_a_l2.id)})
    assert commit.status_code == 422
    assert commit.json()["code"] == "IMPORT_VALIDATION_FAILED"
    assert db_session.scalar(select(func.count(Transaction.id)).where(Transaction.import_batch_id == invalid_payload["batch_id"])) == 0


def test_import_limits_and_expired_preview(client, user_a, login_headers, monkeypatch):
    headers = login_headers("user-a", "password-a")
    import_service = __import__("app.services.import_service", fromlist=["PARSE_TIMEOUT_SECONDS"])
    monkeypatch.setattr(import_service, "PARSE_TIMEOUT_SECONDS", -1)
    response = _upload(client, headers, "WECHAT", "wechat_v1.csv", (FIXTURES / "wechat_v1.csv").read_bytes())
    assert response.status_code == 408
    assert response.json()["code"] == "PARSE_TIMEOUT"
    monkeypatch.setattr(import_service, "PARSE_TIMEOUT_SECONDS", 15.0)
    response = _upload(client, headers, "WECHAT", "wechat_v1.csv", (FIXTURES / "wechat_v1.csv").read_bytes())
    assert response.status_code == 200
    batch_id = response.json()["batch_id"]
    from app.db import get_session
    db = get_session()
    try:
        batch = db.get(ImportBatch, batch_id)
        batch.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    expired = client.post(f"/api/v1/imports/{batch_id}/commit", headers={**headers, "Idempotency-Key": "commit-expired"}, json={"rows": _commit_rows(response.json(), include=False)})
    assert expired.status_code == 410
    assert expired.json()["code"] == "PREVIEW_EXPIRED"


def test_import_preview_rejects_large_file_and_collision_is_marked(client, user_a, login_headers):
    headers = login_headers("user-a", "password-a")
    large = _upload(client, headers, "WECHAT", "large.csv", b"x" * (10 * 1024 * 1024 + 1))
    assert large.status_code == 413
    assert large.json()["code"] == "FILE_TOO_LARGE"
    csv_content = "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型\n2026-03-20 10:00:00,支出,1.00,支付成功,same-id,商户,钱包,商户消费\n2026-03-20 11:00:00,支出,2.00,支付成功,same-id,商户,钱包,商户消费\n".encode("utf-8")
    collision = _upload(client, headers, "WECHAT", "collision.csv", csv_content)
    assert collision.status_code == 200, collision.text
    assert collision.json()["summary"]["collision_count"] == 2
    assert all(row["id_collision"] for row in collision.json()["rows"])



def test_transfer_mapping_memory_and_preview_lifecycle(client, db_session, user_a, account_a, login_headers):
    destination = _make_account(db_session, user_a.id, "Transfer target", 0)
    headers = login_headers("user-a", "password-a")
    first_text = "\ufeff说明\n交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型\n2026-03-21 10:00:00,/,20.00,支付成功,transfer-001,零钱通,零钱,转入零钱通\n"
    first = _upload(client, headers, "WECHAT", "transfer.csv", first_text.encode("utf-8"))
    assert first.status_code == 200, first.text
    first_payload = first.json()
    first_row = first_payload["rows"][0]
    committed = client.post(
        f"/api/v1/imports/{first_payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-transfer-memory"},
        json={
            "rows": [{
                "staging_id": first_row["staging_id"],
                "account_id": account_a.id,
                "to_account_id": destination.id,
                "remember_transfer": True,
            }],
        },
    )
    assert committed.status_code == 200, committed.text
    second = _upload(client, headers, "WECHAT", "transfer.csv", first_text.replace("transfer-001", "transfer-002").encode("utf-8"))
    assert second.status_code == 200, second.text
    second_row = second.json()["rows"][0]
    assert second_row["suggested_account_id"] == account_a.id
    assert second_row["suggested_to_account_id"] == destination.id

    abandoned = _upload(client, headers, "WECHAT", "transfer.csv", first_text.replace("transfer-001", "transfer-003").encode("utf-8"))
    assert abandoned.status_code == 200
    delete_response = client.delete(f"/api/v1/imports/{abandoned.json()['batch_id']}", headers=headers)
    assert delete_response.status_code == 204
    batches = client.get("/api/v1/imports/batches", headers=headers)
    assert batches.status_code == 200
    assert all(item["status"] in {"COMMITTED", "ROLLED_BACK"} for item in batches.json()["items"])


def test_import_preview_enforces_two_active_parses(client, user_a, login_headers, monkeypatch):
    headers = login_headers("user-a", "password-a")
    import_service = __import__("app.services.import_service", fromlist=["parse_wechat"])
    original = import_service.parse_wechat
    started = Event()
    started_lock = Lock()
    started_count = 0

    def slow_parse(*args, **kwargs):
        nonlocal started_count
        with started_lock:
            started_count += 1
            if started_count >= 2:
                started.set()
        sleep(0.5)
        return original(*args, **kwargs)

    monkeypatch.setattr(import_service, "parse_wechat", slow_parse)
    content = (FIXTURES / "wechat_v1.csv").read_bytes()

    def upload_from_isolated_client(filename: str):
        with TestClient(app) as isolated_client:
            return _upload(isolated_client, headers, "WECHAT", filename, content)

    with ThreadPoolExecutor(max_workers=3) as executor:
        first = [executor.submit(upload_from_isolated_client, f"concurrent-{index}.csv") for index in range(2)]
        assert started.wait(2)
        futures = first + [executor.submit(upload_from_isolated_client, "concurrent-2.csv")]
        responses = [future.result() for future in futures]
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 200, 429]
    assert any(response.json().get("code") == "TOO_MANY_CONCURRENT_IMPORTS" for response in responses)



def test_import_preview_rejects_missing_columns_and_resource_limits(client, user_a, login_headers):
    headers = login_headers("user-a", "password-a")
    missing_columns = (
        "交易时间,收/支,金额(元),当前状态,交易单号,支付方式,交易类型\n"
        "2026-03-20 10:00:00,支出,1.00,支付成功,missing-merchant,零钱,商户消费\n"
    ).encode("utf-8")
    missing = _upload(client, headers, "WECHAT", "missing-column.csv", missing_columns)
    assert missing.status_code == 400, missing.text
    assert missing.json()["code"] == "MISSING_REQUIRED_COLUMNS"
    assert "交易对方" in missing.json()["detail"]["missing_columns"]

    header = "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型\n"
    row = "2026-03-20 10:00:00,支出,1.00,支付成功,row-id,测试商户,零钱,商户消费\n"
    too_many_rows = _upload(
        client,
        headers,
        "WECHAT",
        "too-many-rows.csv",
        (header + row * 10_001).encode("utf-8"),
    )
    assert too_many_rows.status_code == 422, too_many_rows.text
    assert too_many_rows.json()["code"] == "TOO_MANY_ROWS"

    too_many_cells = _upload(
        client,
        headers,
        "WECHAT",
        "too-many-cells.csv",
        (header + ",".join(["cell"] * 301) + "\n") * 1_001,
    )
    assert too_many_cells.status_code == 422, too_many_cells.text
    assert too_many_cells.json()["code"] == "TOO_MANY_CELLS"


def test_import_commit_validates_archived_missing_and_mismatched_rows(
    client,
    db_session,
    user_a,
    account_a,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    content = (
        "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型\n"
        "2026-03-20 10:00:00,支出,1.00,支付成功,validation-row,测试商户,零钱,商户消费\n"
    ).encode("utf-8")

    archived_account = _make_account(db_session, user_a.id, "Archived import account")
    archived_account.is_archived = True
    db_session.commit()
    preview = _upload(client, headers, "WECHAT", "archived-account.csv", content)
    payload = preview.json()
    rejected = client.post(
        f"/api/v1/imports/{payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-archived-account"},
        json={"rows": _commit_rows(payload, account_id=archived_account.id, category_id=category_a_l2.id)},
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["code"] == "IMPORT_VALIDATION_FAILED"
    assert db_session.scalar(select(func.count(Transaction.id)).where(Transaction.import_batch_id == payload["batch_id"])) == 0

    category_a_l2.is_archived = True
    db_session.commit()
    preview = _upload(client, headers, "WECHAT", "archived-category.csv", content.replace(b"validation-row", b"validation-row-2"))
    payload = preview.json()
    rejected = client.post(
        f"/api/v1/imports/{payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-archived-category"},
        json={"rows": _commit_rows(payload, account_id=account_a.id, category_id=category_a_l2.id)},
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["code"] == "IMPORT_VALIDATION_FAILED"
    assert db_session.scalar(select(func.count(Transaction.id)).where(Transaction.import_batch_id == payload["batch_id"])) == 0

    parent = Category(
        user_id=user_a.id,
        parent_id=None,
        level=1,
        name="Income validation",
        flow_type="INCOME",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(parent)
    db_session.flush()
    income_category = Category(
        user_id=user_a.id,
        parent_id=parent.id,
        level=2,
        name="Income child validation",
        flow_type="INCOME",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(income_category)
    db_session.commit()
    preview = _upload(client, headers, "WECHAT", "wrong-direction.csv", content.replace(b"validation-row", b"validation-row-3"))
    payload = preview.json()
    rejected = client.post(
        f"/api/v1/imports/{payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-wrong-flow"},
        json={"rows": _commit_rows(payload, account_id=account_a.id, category_id=income_category.id)},
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["code"] == "IMPORT_VALIDATION_FAILED"
    assert any(error["code"] == "CATEGORY_FLOW_MISMATCH" for error in rejected.json()["detail"])
    assert db_session.scalar(select(func.count(Transaction.id)).where(Transaction.import_batch_id == payload["batch_id"])) == 0

    preview = _upload(client, headers, "WECHAT", "missing-commit-fields.csv", content.replace(b"validation-row", b"validation-row-4"))
    payload = preview.json()
    rejected = client.post(
        f"/api/v1/imports/{payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-missing-fields"},
        json={"rows": [{"staging_id": payload["rows"][0]["staging_id"], "include": True}]},
    )
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["code"] == "IMPORT_VALIDATION_FAILED"
    assert {error["field"] for error in rejected.json()["detail"]} >= {"account_id", "category_id"}
    assert db_session.scalar(select(func.count(Transaction.id)).where(Transaction.import_batch_id == payload["batch_id"])) == 0


def test_import_partial_refunds_are_stable_across_batches_and_file_order(
    client,
    db_session,
    user_a,
    account_a,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    header = "交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商户单号,商品说明\n"
    first_content = (
        header
        + "2026-03-20 10:00:00,支出,100.00,支付成功,partial-order,测试商户,零钱,商户消费,merchant-order,商品\n"
        + "2026-03-21 10:00:00,收入,30.00,退款成功,partial-order,测试商户,零钱,商户消费退款,refund-one,退款\n"
    ).encode("utf-8")
    first_preview = _upload(client, headers, "WECHAT", "partial-first.csv", first_content)
    assert first_preview.status_code == 200, first_preview.text
    first_payload = first_preview.json()
    first_commit = client.post(
        f"/api/v1/imports/{first_payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-partial-first"},
        json={"rows": _commit_rows(first_payload, account_id=account_a.id, category_id=category_a_l2.id)},
    )
    assert first_commit.status_code == 200, first_commit.text
    assert first_commit.json()["imported_rows"] == 2

    second_content = (
        header
        + "2026-03-22 10:00:00,收入,20.00,退款成功,partial-order,测试商户,零钱,商户消费退款,refund-two,退款\n"
    ).encode("utf-8")
    second_preview = _upload(client, headers, "WECHAT", "partial-second.csv", second_content)
    assert second_preview.status_code == 200, second_preview.text
    second_payload = second_preview.json()
    second_row = second_payload["rows"][0]
    assert second_row["tx_type"] == "REFUND"
    assert second_row["parent_external_tx_id"] == "PAY:partial-order"
    assert second_row["match_source"] == "REFUND_TRACE"
    second_commit = client.post(
        f"/api/v1/imports/{second_payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-partial-second"},
        json={"rows": _commit_rows(second_payload, account_id=account_a.id, category_id=category_a_l2.id)},
    )
    assert second_commit.status_code == 200, second_commit.text
    assert second_commit.json()["imported_rows"] == 1

    repeated_content = (
        header
        + second_content.decode("utf-8").split(header, 1)[1]
        + first_content.decode("utf-8").split(header, 1)[1]
    ).encode("utf-8")
    repeated = _upload(
        client,
        headers,
        "WECHAT",
        "partial-reordered.csv",
        repeated_content,
    )
    assert repeated.status_code == 200, repeated.text
    repeated_payload = repeated.json()
    assert len(repeated_payload["rows"]) == 3
    assert all(row["is_duplicate"] for row in repeated_payload["rows"])
    repeated_commit = client.post(
        f"/api/v1/imports/{repeated_payload['batch_id']}/commit",
        headers={**headers, "Idempotency-Key": "commit-partial-repeated"},
        json={"rows": _commit_rows(repeated_payload, account_id=account_a.id, category_id=category_a_l2.id)},
    )
    assert repeated_commit.status_code == 200, repeated_commit.text
    assert repeated_commit.json()["imported_rows"] == 0
    assert repeated_commit.json()["skipped_rows"] == 3

    imported = db_session.scalars(
        select(Transaction).where(Transaction.source == "WECHAT").order_by(Transaction.id.asc())
    ).all()
    assert [row.tx_type for row in imported] == ["EXPENSE", "REFUND", "REFUND"]
    assert sum(row.amount_cents for row in imported if row.tx_type == "REFUND") == 5_000
    assert all(row.refund_of_transaction_id == imported[0].id for row in imported[1:])
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 5_000


def test_import_labeled_benchmark_is_deterministic(client, db_session, user_a, login_headers):
    seed_defaults(user_id=user_a.id)
    medicine = db_session.scalar(
        select(Category).where(
            Category.user_id == user_a.id,
            Category.level == 2,
            Category.flow_type == "EXPENSE",
            Category.name == "药品",
        )
    )
    assert medicine is not None
    db_session.add(
        KeywordRule(
            user_id=user_a.id,
            pattern="感冒灵",
            priority=200,
            flow_type="EXPENSE",
            category_id=medicine.id,
        )
    )
    db_session.commit()
    headers = login_headers("user-a", "password-a")

    expected_rows = {}
    with (FIXTURES / "labeled_benchmark.csv").open(encoding="utf-8-sig", newline="") as handle:
        import csv

        for item in csv.DictReader(handle):
            expected_rows.setdefault(item["source"], []).append(item)

    previews = {
        "WECHAT": _upload(client, headers, "WECHAT", "wechat_v1.csv", (FIXTURES / "wechat_v1.csv").read_bytes()),
        "ALIPAY": _upload(client, headers, "ALIPAY", "alipay_v1_utf8.csv", (FIXTURES / "alipay_v1_utf8.csv").read_bytes()),
    }
    correct = 0
    denominator = 0
    for source, response in previews.items():
        assert response.status_code == 200, response.text
        rows = response.json()["rows"]
        labels = expected_rows[source]
        assert len(rows) == len(labels)
        for row, label in zip(rows, labels):
            assert row["tx_type"] == label["expected_tx_type"]
            if row["tx_type"] in {"EXPENSE", "INCOME", "REFUND"} and not (
                source == "WECHAT" and row["merchant"] == "个人收款"
            ):
                denominator += 1
                category = db_session.get(Category, row["suggested_category_id"]) if row["suggested_category_id"] else None
                if category is not None and category.name == label["expected_category"]:
                    correct += 1
            if source == "WECHAT" and row["merchant"] == "个人收款":
                assert row["match_source"] == "UNCONFIRMED"
                assert row["suggested_category_id"] is None
    assert denominator > 0
    assert correct / denominator >= 0.85
