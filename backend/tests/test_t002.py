from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import func, select

from app.models import Account, Budget, Category, Transaction


def _expense_payload(category_id: int, account_id: int, amount: int = 1000, occurred_at: str = "2026-03-15T12:00:00+08:00") -> dict:
    return {
        "tx_type": "EXPENSE",
        "amount_cents": amount,
        "account_id": account_id,
        "category_id": category_id,
        "occurred_at": occurred_at,
        "merchant": "lunch",
        "note": "test",
    }


def _make_income_category(db_session, user_id: int) -> Category:
    l1 = Category(
        user_id=user_id,
        parent_id=None,
        level=1,
        name="Salary",
        flow_type="INCOME",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(l1)
    db_session.commit()
    db_session.refresh(l1)
    l2 = Category(
        user_id=user_id,
        parent_id=l1.id,
        level=2,
        name="Pay",
        flow_type="INCOME",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(l2)
    db_session.commit()
    db_session.refresh(l2)
    return l2


def _make_account(db_session, user_id: int, name: str, balance: int = 0) -> Account:
    account = Account(
        user_id=user_id,
        name=name,
        account_type="CASH",
        initial_balance_cents=balance,
        current_balance_cents=balance,
        is_archived=False,
    )
    db_session.add(account)
    db_session.commit()
    db_session.refresh(account)
    return account


def test_transaction_crud_preserves_balance_for_type_and_account_changes(
    client,
    db_session,
    user_a,
    account_a,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    second_account = _make_account(db_session, user_a.id, "A bank")

    created = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "crud-1"},
        json=_expense_payload(category_a_l2.id, account_a.id, 1000),
    )
    assert created.status_code == 201, created.text
    transaction_id = created.json()["id"]
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 9000

    updated = client.put(
        f"/api/v1/transactions/{transaction_id}",
        headers=headers,
        json={"amount_cents": 2000},
    )
    assert updated.status_code == 200, updated.text
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 8000

    updated = client.put(
        f"/api/v1/transactions/{transaction_id}",
        headers=headers,
        json={"account_id": second_account.id},
    )
    assert updated.status_code == 200, updated.text
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 10000
    db_session.expire_all()
    assert db_session.get(Account, second_account.id).current_balance_cents == -2000

    updated = client.put(
        f"/api/v1/transactions/{transaction_id}",
        headers=headers,
        json={
            "tx_type": "TRANSFER",
            "account_id": second_account.id,
            "to_account_id": account_a.id,
            "category_id": None,
        },
    )
    assert updated.status_code == 200, updated.text
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 12000
    db_session.expire_all()
    assert db_session.get(Account, second_account.id).current_balance_cents == -2000

    updated = client.put(
        f"/api/v1/transactions/{transaction_id}",
        headers=headers,
        json={
            "tx_type": "REFUND",
            "account_id": account_a.id,
            "to_account_id": None,
            "category_id": category_a_l2.id,
            "amount_cents": 500,
        },
    )
    assert updated.status_code == 200, updated.text
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 10500
    db_session.expire_all()
    assert db_session.get(Account, second_account.id).current_balance_cents == 0

    deleted = client.delete(f"/api/v1/transactions/{transaction_id}", headers=headers)
    assert deleted.status_code == 204
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 10000
    db_session.expire_all()
    assert db_session.get(Account, second_account.id).current_balance_cents == 0


def test_idempotency_key_is_bound_to_payload_and_survives_delete(
    client,
    db_session,
    account_a,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    payload = _expense_payload(category_a_l2.id, account_a.id, 1500)
    responses = [
        client.post(
            "/api/v1/transactions",
            headers={**headers, "Idempotency-Key": "same-key"},
            json=payload,
        )
        for _ in range(5)
    ]
    assert all(response.status_code == 201 for response in responses), [response.text for response in responses]
    transaction_id = responses[0].json()["id"]
    assert {response.json()["id"] for response in responses} == {transaction_id}
    assert db_session.scalar(select(func.count(Transaction.id))) == 1
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 8500

    conflict = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "same-key"},
        json=_expense_payload(category_a_l2.id, account_a.id, 1600),
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "IDEMPOTENCY_KEY_REUSED"

    assert client.delete(f"/api/v1/transactions/{transaction_id}", headers=headers).status_code == 204
    replay = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "same-key"},
        json=payload,
    )
    assert replay.status_code == 201
    assert replay.json()["id"] == transaction_id
    assert db_session.scalar(select(func.count(Transaction.id))) == 0
    db_session.expire_all()
    assert db_session.get(Account, account_a.id).current_balance_cents == 10000


def test_archived_resources_reject_new_writes_but_allow_historical_note_edit(
    client,
    db_session,
    account_a,
    category_a_l1,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    created = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "archived-history"},
        json=_expense_payload(category_a_l2.id, account_a.id),
    )
    assert created.status_code == 201, created.text
    transaction_id = created.json()["id"]

    account_a.is_archived = True
    category_a_l1.is_archived = True
    category_a_l2.is_archived = True
    db_session.commit()

    rejected = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "archived-new"},
        json=_expense_payload(category_a_l2.id, account_a.id),
    )
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "RESOURCE_ARCHIVED"

    edited = client.put(
        f"/api/v1/transactions/{transaction_id}",
        headers=headers,
        json={"note": "historical note"},
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["note"] == "historical note"

    other_account = _make_account(db_session, account_a.user_id, "Other")
    other_account.is_archived = True
    db_session.commit()
    rejected_change = client.put(
        f"/api/v1/transactions/{transaction_id}",
        headers=headers,
        json={"account_id": other_account.id},
    )
    assert rejected_change.status_code == 409
    assert rejected_change.json()["code"] == "RESOURCE_ARCHIVED"


def test_shared_month_scope_includes_archived_categories_and_utc8_boundaries(
    client,
    db_session,
    account_a,
    category_a_l1,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    march = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "march-expense"},
        json=_expense_payload(category_a_l2.id, account_a.id, 1000, "2026-03-31T23:59:59+08:00"),
    )
    assert march.status_code == 201, march.text
    april = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "april-expense"},
        json=_expense_payload(category_a_l2.id, account_a.id, 2000, "2026-04-01T00:00:00+08:00"),
    )
    assert april.status_code == 201, april.text
    refund = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "april-refund"},
        json={
            "tx_type": "REFUND",
            "amount_cents": 400,
            "account_id": account_a.id,
            "category_id": category_a_l2.id,
            "occurred_at": "2026-04-01T00:00:00+08:00",
            "refund_of_transaction_id": march.json()["id"],
        },
    )
    assert refund.status_code == 201, refund.text

    category_a_l1.is_archived = True
    category_a_l2.is_archived = True
    db_session.commit()

    march_stats = client.get("/api/v1/stats/monthly?month=2026-03", headers=headers)
    assert march_stats.status_code == 200, march_stats.text
    march_json = march_stats.json()
    assert march_json["gross_expense_cents"] == 1000
    assert march_json["refund_cents"] == 0
    assert march_json["net_expense_cents"] == 1000
    assert march_json["categories"][0]["is_archived"] is True
    assert sum(item["net_expense_cents"] for item in march_json["categories"]) == march_json["net_expense_cents"]

    april_stats = client.get("/api/v1/stats/monthly?month=2026-04", headers=headers)
    assert april_stats.status_code == 200, april_stats.text
    assert april_stats.json()["gross_expense_cents"] == 2000
    assert april_stats.json()["refund_cents"] == 400
    assert april_stats.json()["net_expense_cents"] == 1600

    listed = client.get("/api/v1/transactions?month=2026-03&page_size=1", headers=headers)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] == 1
    assert listed.json()["scope_net_expense_cents"] == march_json["net_expense_cents"]


def test_transaction_list_scope_matches_transfer_accounts_and_text_fields(
    client,
    db_session,
    account_a,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    transfer_account = _make_account(db_session, account_a.user_id, "Transfer")

    outbound = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "scope-transfer-outbound"},
        json={
            "tx_type": "TRANSFER",
            "amount_cents": 1000,
            "account_id": account_a.id,
            "to_account_id": transfer_account.id,
            "category_id": None,
            "occurred_at": "2026-03-10T12:00:00+08:00",
            "merchant": "outbound transfer",
            "note": "source account",
        },
    )
    assert outbound.status_code == 201, outbound.text

    inbound = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "scope-transfer-inbound"},
        json={
            "tx_type": "TRANSFER",
            "amount_cents": 800,
            "account_id": transfer_account.id,
            "to_account_id": account_a.id,
            "category_id": None,
            "occurred_at": "2026-03-11T12:00:00+08:00",
            "merchant": "inbound transfer",
            "note": "destination account",
        },
    )
    assert inbound.status_code == 201, inbound.text

    account_filtered = client.get(
        f"/api/v1/transactions?account_id={account_a.id}",
        headers=headers,
    )
    assert account_filtered.status_code == 200, account_filtered.text
    assert account_filtered.json()["total"] == 2
    assert {item["id"] for item in account_filtered.json()["items"]} == {
        outbound.json()["id"],
        inbound.json()["id"],
    }
    assert all(item["tx_type"] == "TRANSFER" for item in account_filtered.json()["items"])

    merchant_match = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "scope-keyword-merchant"},
        json={
            **_expense_payload(category_a_l2.id, account_a.id, 100),
            "merchant": "needle merchant",
            "note": "ordinary note",
        },
    )
    assert merchant_match.status_code == 201, merchant_match.text

    note_match = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "scope-keyword-note"},
        json={
            **_expense_payload(category_a_l2.id, account_a.id, 200),
            "merchant": "ordinary merchant",
            "note": "needle note",
        },
    )
    assert note_match.status_code == 201, note_match.text

    keyword_filtered = client.get("/api/v1/transactions?keyword=needle", headers=headers)
    assert keyword_filtered.status_code == 200, keyword_filtered.text
    assert keyword_filtered.json()["total"] == 2
    assert {item["id"] for item in keyword_filtered.json()["items"]} == {
        merchant_match.json()["id"],
        note_match.json()["id"],
    }


def test_batch_category_is_atomic_and_rejects_transfer(
    client,
    db_session,
    account_a,
    category_a_l2,
    user_a,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    transfer_account = _make_account(db_session, user_a.id, "Transfer target")
    other_l1 = Category(
        user_id=user_a.id,
        parent_id=None,
        level=1,
        name="Travel",
        flow_type="EXPENSE",
        sort_order=1,
        is_system=False,
        is_archived=False,
    )
    db_session.add(other_l1)
    db_session.commit()
    db_session.refresh(other_l1)
    other_l2 = Category(
        user_id=user_a.id,
        parent_id=other_l1.id,
        level=2,
        name="Taxi",
        flow_type="EXPENSE",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(other_l2)
    db_session.commit()
    db_session.refresh(other_l2)

    expense = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "batch-expense"},
        json=_expense_payload(category_a_l2.id, account_a.id),
    )
    transfer = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "batch-transfer"},
        json={
            "tx_type": "TRANSFER",
            "amount_cents": 200,
            "account_id": account_a.id,
            "to_account_id": transfer_account.id,
            "occurred_at": "2026-03-15T12:00:00+08:00",
        },
    )
    assert expense.status_code == 201
    assert transfer.status_code == 201

    rejected = client.post(
        "/api/v1/transactions/batch-category",
        headers=headers,
        json={"transaction_ids": [expense.json()["id"], transfer.json()["id"]], "category_id": other_l2.id},
    )
    assert rejected.status_code == 400
    original = client.get(f"/api/v1/transactions?category_id={category_a_l2.id}", headers=headers)
    assert original.json()["total"] == 1

    updated = client.post(
        "/api/v1/transactions/batch-category",
        headers=headers,
        json={"transaction_ids": [expense.json()["id"]], "category_id": other_l2.id},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["updated_count"] == 1


def test_budget_thresholds_clear_copy_replace_and_archived_guard(
    client,
    db_session,
    account_a,
    category_a_l1,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    expense = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "budget-expense"},
        json=_expense_payload(category_a_l2.id, account_a.id, 8000, "2026-03-10T12:00:00+08:00"),
    )
    assert expense.status_code == 201

    set_budget = client.put(
        "/api/v1/budgets",
        headers=headers,
        json={"month": "2026-03", "category_l1_id": category_a_l1.id, "amount_cents": 10000},
    )
    assert set_budget.status_code == 200, set_budget.text
    assert set_budget.json()["status"] == "WARNING"
    assert set_budget.json()["usage_percent"] == 80.0

    over = client.put(
        "/api/v1/budgets",
        headers=headers,
        json={"month": "2026-03", "category_l1_id": category_a_l1.id, "amount_cents": 8000},
    )
    assert over.status_code == 200
    assert over.json()["status"] == "OVER"

    refund = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "budget-refund"},
        json={
            "tx_type": "REFUND",
            "amount_cents": 9000,
            "account_id": account_a.id,
            "category_id": category_a_l2.id,
            "occurred_at": "2026-03-20T12:00:00+08:00",
            "refund_of_transaction_id": expense.json()["id"],
        },
    )
    assert refund.status_code == 201, refund.text
    negative = client.get("/api/v1/budgets?month=2026-03", headers=headers)
    assert negative.status_code == 200, negative.text
    negative_item = next(
        item for item in negative.json()["categories"] if item["category_l1_id"] == category_a_l1.id
    )
    assert negative_item["spent_cents"] == -1000
    assert negative_item["remaining_cents"] == 9000
    assert negative_item["usage_percent"] == 0.0
    assert negative_item["status"] == "NORMAL"

    cleared = client.put(
        "/api/v1/budgets",
        headers=headers,
        json={"month": "2026-03", "category_l1_id": category_a_l1.id, "amount_cents": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["status"] == "UNSET"
    assert cleared.json()["budget_cents"] is None

    db_session.add(Budget(user_id=category_a_l1.user_id, year_month="2026-02", category_l1_id=None, amount_cents=20000))
    db_session.add(Budget(user_id=category_a_l1.user_id, year_month="2026-02", category_l1_id=category_a_l1.id, amount_cents=5000))
    db_session.add(Budget(user_id=category_a_l1.user_id, year_month="2026-03", category_l1_id=None, amount_cents=999))
    db_session.commit()
    copied = client.post("/api/v1/budgets/copy-previous", headers=headers, json={"month": "2026-03"})
    assert copied.status_code == 200, copied.text
    copied_json = copied.json()
    assert copied_json["total"]["budget_cents"] == 20000
    assert next(item for item in copied_json["categories"] if item["category_l1_id"] == category_a_l1.id)["budget_cents"] == 5000

    category_a_l1.is_archived = True
    db_session.commit()
    rejected = client.put(
        "/api/v1/budgets",
        headers=headers,
        json={"month": "2026-04", "category_l1_id": category_a_l1.id, "amount_cents": 1000},
    )
    assert rejected.status_code == 409
    cleared_archived = client.put(
        "/api/v1/budgets",
        headers=headers,
        json={"month": "2026-03", "category_l1_id": category_a_l1.id, "amount_cents": None},
    )
    assert cleared_archived.status_code == 200


def test_copy_previous_budgets_preserves_target_when_source_only_has_archived_budget(
    client,
    db_session,
    category_a_l1,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    category_a_l1.is_archived = True
    db_session.add(
        Budget(
            user_id=category_a_l1.user_id,
            year_month="2026-02",
            category_l1_id=category_a_l1.id,
            amount_cents=5000,
        )
    )
    db_session.add(
        Budget(
            user_id=category_a_l1.user_id,
            year_month="2026-03",
            category_l1_id=None,
            amount_cents=999,
        )
    )
    db_session.commit()

    copied = client.post(
        "/api/v1/budgets/copy-previous",
        headers=headers,
        json={"month": "2026-03"},
    )
    assert copied.status_code == 404, copied.text
    assert copied.json()["code"] == "PREVIOUS_MONTH_NO_BUDGET"

    db_session.expire_all()
    target_rows = db_session.scalars(
        select(Budget)
        .where(
            Budget.user_id == category_a_l1.user_id,
            Budget.year_month == "2026-03",
        )
        .order_by(Budget.id.asc())
    ).all()
    assert len(target_rows) == 1
    assert target_rows[0].category_l1_id is None
    assert target_rows[0].amount_cents == 999


def test_concurrent_put_delete_does_not_drift_balance(
    client,
    db_session,
    account_a,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    created = client.post(
        "/api/v1/transactions",
        headers={**headers, "Idempotency-Key": "concurrent-target"},
        json=_expense_payload(category_a_l2.id, account_a.id, 1000),
    )
    assert created.status_code == 201, created.text
    transaction_id = created.json()["id"]

    def put(amount: int):
        return client.put(
            f"/api/v1/transactions/{transaction_id}",
            headers=headers,
            json={"amount_cents": amount},
        ).status_code

    def remove():
        return client.delete(f"/api/v1/transactions/{transaction_id}", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(put, amount) for amount in (1100, 1200, 1300, 1400)]
        futures.extend(pool.submit(remove) for _ in range(2))
        statuses = [future.result() for future in futures]
    assert all(status in {200, 204, 404} for status in statuses), statuses

    db_session.expire_all()
    account = db_session.get(Account, account_a.id)
    rows = db_session.scalars(select(Transaction).where(Transaction.user_id == account_a.user_id)).all()
    expected = account.initial_balance_cents
    for tx in rows:
        if tx.tx_type == "EXPENSE":
            expected -= tx.amount_cents
        elif tx.tx_type in {"INCOME", "REFUND"}:
            expected += tx.amount_cents
    assert account.current_balance_cents == expected


def test_tenant_isolation_covers_transactions_stats_and_budgets(
    client,
    db_session,
    user_a,
    user_b,
    account_a,
    account_b,
    category_a_l2,
    login_headers,
):
    category_b_l1 = Category(
        user_id=user_b.id,
        parent_id=None,
        level=1,
        name="B food",
        flow_type="EXPENSE",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(category_b_l1)
    db_session.commit()
    db_session.refresh(category_b_l1)
    category_b_l2 = Category(
        user_id=user_b.id,
        parent_id=category_b_l1.id,
        level=2,
        name="B lunch",
        flow_type="EXPENSE",
        sort_order=0,
        is_system=False,
        is_archived=False,
    )
    db_session.add(category_b_l2)
    db_session.commit()
    db_session.refresh(category_b_l2)

    headers_b = login_headers("user-b", "password-b")
    created = client.post(
        "/api/v1/transactions",
        headers={**headers_b, "Idempotency-Key": "tenant-b"},
        json=_expense_payload(category_b_l2.id, account_b.id, 700),
    )
    assert created.status_code == 201
    transaction_id = created.json()["id"]
    budget = client.put(
        "/api/v1/budgets",
        headers=headers_b,
        json={"month": "2026-03", "category_l1_id": category_b_l1.id, "amount_cents": 1000},
    )
    assert budget.status_code == 200

    headers_a = login_headers("user-a", "password-a")
    assert client.get(f"/api/v1/transactions/{transaction_id}", headers=headers_a).status_code in {404, 405}
    assert client.put(f"/api/v1/transactions/{transaction_id}", headers=headers_a, json={"note": "x"}).status_code == 404
    assert client.delete(f"/api/v1/transactions/{transaction_id}", headers=headers_a).status_code == 404
    stats = client.get("/api/v1/stats/monthly?month=2026-03", headers=headers_a)
    assert stats.status_code == 200
    assert stats.json()["net_expense_cents"] == 0
    budgets = client.get("/api/v1/budgets?month=2026-03", headers=headers_a)
    assert budgets.status_code == 200
    assert all(item["category_l1_id"] != category_b_l1.id for item in budgets.json()["categories"])











def test_concurrent_idempotency_key_commits_one_transaction(
    client,
    db_session,
    account_a,
    category_a_l2,
    login_headers,
):
    headers = login_headers("user-a", "password-a")
    payload = _expense_payload(category_a_l2.id, account_a.id, 2100)

    def submit():
        return client.post(
            "/api/v1/transactions",
            headers={**headers, "Idempotency-Key": "concurrent-key"},
            json=payload,
        )

    with ThreadPoolExecutor(max_workers=5) as pool:
        responses = [future.result() for future in [pool.submit(submit) for _ in range(5)]]
    assert all(response.status_code == 201 for response in responses), [response.text for response in responses]
    assert len({response.json()["id"] for response in responses}) == 1
    db_session.expire_all()
    assert db_session.scalar(select(func.count(Transaction.id))) == 1
    assert db_session.get(Account, account_a.id).current_balance_cents == 7900

