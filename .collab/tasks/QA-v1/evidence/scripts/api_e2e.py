"""End-to-end HTTP test of the Bookkeeping API with realistic synthetic data.

Run against the QA server on 127.0.0.1:18001 (database bookkeeping_qa).
Writes a JSON report and prints PASS/FAIL per check.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import jwt
import psycopg

BASE = "http://127.0.0.1:18001/api/v1"
ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).resolve().parent / "fixtures"
REPORT = Path(__file__).resolve().parent / "report"
REPORT.mkdir(parents=True, exist_ok=True)
PYTHON = ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
DB_DSN = "host=127.0.0.1 port=15432 dbname=bookkeeping_qa user=bookkeeping password=bookkeeping"
JWT_SECRET = "qa-secret-for-bookkeeping-must-be-at-least-32-chars"

USERNAME = "qa_admin"
PASSWORD = "QaPassw0rd!2026"


class Checker:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self.failures = 0

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.items.append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            self.failures += 1
            print(f"[FAIL] {name} :: {detail}", flush=True)
        else:
            print(f"[PASS] {name}", flush=True)
        return bool(ok)

    def eq(self, name: str, actual, expected) -> bool:
        return self.check(name, actual == expected, f"actual={actual!r} expected={expected!r}")

    def status(self, name: str, response: httpx.Response, expected: int, code: str | None = None) -> bool:
        ok = response.status_code == expected
        if code is not None:
            body = safe_json(response)
            ok = ok and isinstance(body, dict) and body.get("code") == code
        return self.check(
            name,
            ok,
            f"status={response.status_code} body={response.text[:400]}",
        )

    def summary(self) -> dict:
        total = len(self.items)
        return {
            "total": total,
            "passed": total - self.failures,
            "failed": self.failures,
            "failures": [item for item in self.items if not item["ok"]],
            "checks": self.items,
        }


def safe_json(response: httpx.Response):
    try:
        return response.json()
    except Exception:
        return None


C = Checker()
CLIENT = httpx.Client(base_url=BASE, timeout=90.0, trust_env=False)
TOKEN = ""
HEADERS: dict[str, str] = {}
_idem_counter = 0
_UNSET = object()


def api(method: str, path: str, *, token=_UNSET, expect: int | None = None, **kwargs) -> httpx.Response:
    headers = dict(kwargs.pop("headers", {}))
    effective_token = TOKEN if token is _UNSET else token
    if effective_token:
        headers["Authorization"] = f"Bearer {effective_token}"
    response = CLIENT.request(method, path, headers=headers, **kwargs)
    if expect is not None and response.status_code != expect:
        print(f"  !! unexpected status {response.status_code} for {method} {path}: {response.text[:300]}", flush=True)
    return response


def next_idem(prefix: str = "idem") -> str:
    global _idem_counter
    _idem_counter += 1
    return f"{prefix}-{_idem_counter:04d}"


def get_accounts(include_archived: bool = True) -> dict:
    resp = api("GET", f"/accounts?include_archived={'true' if include_archived else 'false'}", expect=200)
    return resp.json()


def get_categories(include_archived: bool = True) -> list[dict]:
    resp = api("GET", f"/categories?include_archived={'true' if include_archived else 'false'}", expect=200)
    return resp.json()["items"]


def cat_id(tree: list[dict], l1: str, l2: str | None = None, flow: str = "EXPENSE") -> int:
    for parent in tree:
        if parent["name"] == l1 and parent["flow_type"] == flow:
            if l2 is None:
                return parent["id"]
            for child in parent["children"]:
                if child["name"] == l2:
                    return child["id"]
    raise KeyError(f"category not found: {flow}/{l1}/{l2}")


def create_tx(
    tx_type: str,
    amount: int,
    account_id: int,
    occurred: str,
    *,
    category_id: int | None = None,
    to_account_id: int | None = None,
    merchant: str = "",
    note: str = "",
    refund_of: int | None = None,
    idem: str | None = None,
) -> httpx.Response:
    payload = {
        "tx_type": tx_type,
        "amount_cents": amount,
        "account_id": account_id,
        "to_account_id": to_account_id,
        "category_id": category_id,
        "occurred_at": occurred,
        "merchant": merchant,
        "note": note,
        "refund_of_transaction_id": refund_of,
    }
    headers = {"Idempotency-Key": idem or next_idem("tx")}
    return api("POST", "/transactions", json=payload, headers=headers)


def ledger_check(label: str) -> None:
    accounts = get_accounts(True)["items"]
    tx_resp = api("GET", "/transactions?page=1&page_size=1000", expect=200).json()
    deltas = {acc["id"]: 0 for acc in accounts}
    for tx in tx_resp["items"]:
        amount = tx["amount_cents"]
        if tx["tx_type"] == "EXPENSE":
            deltas[tx["account_id"]] -= amount
        elif tx["tx_type"] in ("INCOME", "REFUND"):
            deltas[tx["account_id"]] += amount
        else:
            deltas[tx["account_id"]] -= amount
            deltas[tx["to_account_id"]] += amount
    for acc in accounts:
        expected = acc["initial_balance_cents"] + deltas.get(acc["id"], 0)
        C.eq(f"{label}: 账户余额恒等式 {acc['name']}", acc["current_balance_cents"], expected)


def upload(source: str, filename: str, content: bytes) -> httpx.Response:
    files = {
        "source": (None, source),
        "file": (filename, content, "application/octet-stream"),
    }
    return api("POST", "/imports/preview", files=files)


def commit_rows(preview: dict, *, overrides: dict[int, dict] | None = None) -> list[dict]:
    rows = []
    for row in preview["rows"]:
        if row["is_duplicate"]:
            continue
        entry = {
            "staging_id": row["staging_id"],
            "include": True,
            "account_id": row.get("suggested_account_id"),
            "to_account_id": row.get("suggested_to_account_id"),
            "category_id": row.get("suggested_category_id"),
            "note": row.get("item_desc") or "",
            "remember_merchant": False,
            "remember_transfer": False,
        }
        if overrides and row["staging_id"] in overrides:
            entry.update(overrides[row["staging_id"]])
        rows.append(entry)
    return rows


def tx_total() -> int:
    return api("GET", "/transactions?page=1&page_size=1", expect=200).json()["total"]


# ---------------------------------------------------------------------------
# 1. Health & auth
# ---------------------------------------------------------------------------
def test_health_and_auth() -> None:
    print("\n=== 1. 健康检查与鉴权 ===", flush=True)
    r = CLIENT.get(f"{BASE}/health")
    C.status("健康检查 /health 返回 200", r, 200)
    C.eq("健康检查时区为 Asia/Shanghai", (safe_json(r) or {}).get("timezone"), "Asia/Shanghai")

    r = api("POST", "/auth/login", json={"username": USERNAME, "password": "wrong-password"}, token=None, expect=401)
    C.status("错误密码登录返回 401", r, 401, "INVALID_CREDENTIALS")

    r = api("POST", "/auth/login", json={"username": "no-such-user", "password": "x"}, token=None, expect=401)
    C.status("不存在用户登录返回 401", r, 401, "INVALID_CREDENTIALS")

    r = api("POST", "/auth/login", json={"username": USERNAME, "password": PASSWORD}, token=None, expect=200)
    C.status("正确账号密码登录成功", r, 200)
    global TOKEN, HEADERS
    body = r.json()
    TOKEN = body["access_token"]
    HEADERS = {"Authorization": f"Bearer {TOKEN}"}
    C.check("登录返回令牌与用户信息", TOKEN and body["user"]["username"] == USERNAME, str(body)[:200])
    C.eq("令牌有效期 30 天", body["expires_in"], 30 * 24 * 3600)

    r = api("GET", "/auth/me", expect=200)
    C.eq("GET /auth/me 返回当前用户", (safe_json(r) or {}).get("username"), USERNAME)

    r = api("GET", "/accounts", token=None, expect=401)
    C.status("未携带 Token 访问返回 401", r, 401, "INVALID_TOKEN")

    r = api("GET", "/accounts", token="not-a-jwt", expect=401)
    C.status("畸形 Token 返回 401", r, 401, "INVALID_TOKEN")

    bad = jwt.encode(
        {"sub": "1", "iat": datetime.now(timezone.utc) - timedelta(days=2),
         "exp": datetime.now(timezone.utc) - timedelta(days=1), "iss": "bookkeeping"},
        "wrong-secret-but-long-enough-0000000000",
        algorithm="HS256",
    )
    r = api("GET", "/accounts", token=bad, expect=401)
    C.status("伪造签名 Token 返回 401", r, 401, "INVALID_TOKEN")

    expired = jwt.encode(
        {"sub": "1", "iat": datetime.now(timezone.utc) - timedelta(days=2),
         "exp": datetime.now(timezone.utc) - timedelta(days=1), "iss": "bookkeeping"},
        JWT_SECRET,
        algorithm="HS256",
    )
    r = api("GET", "/accounts", token=expired, expect=401)
    C.status("过期 Token 返回 401 TOKEN_EXPIRED", r, 401, "TOKEN_EXPIRED")

    r = CLIENT.options(
        f"{BASE}/auth/login",
        headers={
            "Origin": "http://127.0.0.1:8720",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    C.eq("CORS 预检允许本地前端 Origin", r.status_code, 200)
    C.eq(
        "CORS 预检返回允许来源",
        r.headers.get("access-control-allow-origin"),
        "http://127.0.0.1:8720",
    )


# ---------------------------------------------------------------------------
# 2. Accounts
# ---------------------------------------------------------------------------
ACCOUNTS: dict[str, dict] = {}
CATS: dict[str, int] = {}


def load_default_categories() -> None:
    tree = get_categories(True)
    for parent in tree:
        for child in parent["children"]:
            CATS[f"{parent['name']}/{child['name']}"] = child["id"]
    for name, flow in (
        ("餐饮美食", "EXPENSE"),
        ("交通出行", "EXPENSE"),
        ("购物消费", "EXPENSE"),
        ("居家生活", "EXPENSE"),
        ("医疗健康", "EXPENSE"),
        ("娱乐休闲", "EXPENSE"),
        ("教育学习", "EXPENSE"),
        ("人情往来", "EXPENSE"),
    ):
        CATS[name] = cat_id(tree, name, flow=flow)


def test_accounts() -> None:
    print("\n=== 2. 账户管理 ===", flush=True)
    load_default_categories()
    specs = [
        ("招商银行工资卡", "DEBIT_CARD", 12_865_000),
        ("支付宝余额", "ALIPAY", 328_655),
        ("微信零钱", "WECHAT", 156_220),
        ("现金钱包", "CASH", 58_000),
        ("招商银行信用卡", "CREDIT_CARD", -234_000),
        ("交通银行储蓄卡", "DEBIT_CARD", 4_500_000),
        ("待删除测试账户", "OTHER", 0),
    ]
    for name, account_type, balance in specs:
        r = api("POST", "/accounts", json={"name": name, "account_type": account_type, "initial_balance_cents": balance}, expect=201)
        C.status(f"新增账户「{name}」", r, 201)
        if r.status_code == 201:
            ACCOUNTS[name] = r.json()
            C.eq(f"账户「{name}」当前余额=期初余额", ACCOUNTS[name]["current_balance_cents"], balance)

    C.eq("成功创建 7 个账户", len(ACCOUNTS), 7)

    r = api("POST", "/accounts", json={"name": "招商银行工资卡", "account_type": "DEBIT_CARD", "initial_balance_cents": 0}, expect=409)
    C.status("重复账户名返回 409 DUPLICATE_RESOURCE", r, 409, "DUPLICATE_RESOURCE")

    r = api("POST", "/accounts", json={"name": "", "account_type": "CASH", "initial_balance_cents": 0}, expect=422)
    C.status("空账户名返回 422", r, 422, "VALIDATION_ERROR")

    r = api("POST", "/accounts", json={"name": "非法类型账户", "account_type": "BITCOIN", "initial_balance_cents": 0}, expect=422)
    C.status("非法账户类型返回 422", r, 422, "VALIDATION_ERROR")

    acc = ACCOUNTS["招商银行工资卡"]
    r = api("PATCH", f"/accounts/{acc['id']}", json={"name": "招商银行储蓄卡", "account_type": "DEBIT_CARD"}, expect=200)
    C.status("编辑账户名称/类型", r, 200)
    C.eq("编辑后名称生效", (safe_json(r) or {}).get("name"), "招商银行储蓄卡")
    C.eq("编辑账户不影响余额", (safe_json(r) or {}).get("current_balance_cents"), acc["current_balance_cents"])
    ACCOUNTS["招商银行储蓄卡"] = ACCOUNTS.pop("招商银行工资卡")
    ACCOUNTS["招商银行储蓄卡"]["name"] = "招商银行储蓄卡"

    # A historic transaction makes the account/category deletion protection testable.
    r = create_tx("EXPENSE", 1_000, ACCOUNTS["招商银行储蓄卡"]["id"], "2026-08-15T12:00:00+08:00", category_id=CATS["餐饮美食/午餐"], merchant="历史基线", note="用于删除保护")
    C.status("创建历史基线流水（用于删除保护）", r, 201)
    TX_IDS["baseline"] = r.json()["id"]

    r = api("PATCH", "/accounts/999999", json={"name": "不存在"}, expect=404)
    C.status("编辑不存在账户返回 404", r, 404, "NOT_FOUND")

    # Archive an unused account, verify list filters and archived-reference rejection
    r = api("POST", "/accounts", json={"name": "休眠测试账户", "account_type": "OTHER", "initial_balance_cents": 12345}, expect=201)
    dormant = r.json()
    r = api("PATCH", f"/accounts/{dormant['id']}", json={"is_archived": True}, expect=200)
    C.check("停用账户成功", r.status_code == 200 and r.json()["is_archived"] is True, r.text[:200])
    active = get_accounts(False)
    C.check("默认账户列表不含已停用账户", all(a["id"] != dormant["id"] for a in active["items"]), str([a["name"] for a in active["items"]]))
    archived = get_accounts(True)
    C.check("include_archived=true 含已停用账户", any(a["id"] == dormant["id"] for a in archived["items"]), "")
    C.eq("总资产含停用账户", archived["total_balance_cents"], sum(a["current_balance_cents"] for a in archived["items"]))
    C.eq("启用资产不含停用账户", active["active_balance_cents"], sum(a["current_balance_cents"] for a in active["items"]))

    r = create_tx("EXPENSE", 100, dormant["id"], "2026-12-01T10:00:00+08:00", category_id=CATS["餐饮美食/午餐"])
    C.status("引用已停用账户记账返回 409 RESOURCE_ARCHIVED", r, 409, "RESOURCE_ARCHIVED")

    r = api("DELETE", f"/accounts/{dormant['id']}", expect=204)
    C.status("删除无流水账户返回 204", r, 204)
    r = api("PATCH", f"/accounts/{dormant['id']}", json={"name": "x"}, expect=404)
    C.status("删除后账户不可再访问", r, 404, "NOT_FOUND")

    in_use = ACCOUNTS["招商银行储蓄卡"]
    r = api("DELETE", f"/accounts/{in_use['id']}", expect=409)
    C.status("删除有流水账户返回 409 ACCOUNT_IN_USE", r, 409, "ACCOUNT_IN_USE")

    # temporary delete success check
    tmp = ACCOUNTS["待删除测试账户"]
    r = api("DELETE", f"/accounts/{tmp['id']}", expect=204)
    C.status("删除无流水测试账户返回 204", r, 204)
    ACCOUNTS.pop("待删除测试账户")


# ---------------------------------------------------------------------------
# 3. Categories
# ---------------------------------------------------------------------------
def test_categories() -> None:
    print("\n=== 3. 两级分类管理 ===", flush=True)
    tree = get_categories(True)
    C.eq("默认支出分类一级数量为 9", len([x for x in tree if x["flow_type"] == "EXPENSE"]), 9)
    C.eq("默认收入分类一级数量为 3", len([x for x in tree if x["flow_type"] == "INCOME"]), 3)
    C.eq("默认一级分类共 12 个", len(tree), 12)
    C.check("默认分类下均有二级分类", all(len(x["children"]) > 0 for x in tree), "")

    for parent in tree:
        for child in parent["children"]:
            CATS[f"{parent['name']}/{child['name']}"] = child["id"]
    CATS["餐饮美食"] = cat_id(tree, "餐饮美食")
    CATS["医疗健康"] = cat_id(tree, "医疗健康")
    CATS["人情往来"] = cat_id(tree, "人情往来")
    CATS["娱乐休闲"] = cat_id(tree, "娱乐休闲")

    r = api("POST", "/categories", json={"parent_id": None, "name": "宠物", "flow_type": "EXPENSE", "sort_order": 99}, expect=201)
    C.status("新增一级分类「宠物」", r, 201)
    pet_l1 = r.json()["id"]
    r = api("POST", "/categories", json={"parent_id": pet_l1, "name": "猫粮", "flow_type": "EXPENSE", "sort_order": 0}, expect=201)
    C.status("新增二级分类「宠物/猫粮」", r, 201)
    pet_l2 = r.json()["id"]

    r = api("POST", "/categories", json={"parent_id": pet_l1, "name": "猫粮", "flow_type": "EXPENSE", "sort_order": 0}, expect=409)
    C.status("同级重名二级分类返回 409", r, 409, "DUPLICATE_RESOURCE")

    r = api("POST", "/categories", json={"parent_id": pet_l1, "name": "狗粮", "flow_type": "INCOME", "sort_order": 0}, expect=400)
    C.status("子分类方向与父分类不一致返回 400", r, 400, "CATEGORY_FLOW_MISMATCH")

    r = api("POST", "/categories", json={"parent_id": pet_l2, "name": "猫砂", "flow_type": "EXPENSE", "sort_order": 0}, expect=422)
    C.status("二级分类下再建分类返回 422", r, 422, "VALIDATION_ERROR")

    r = api("PATCH", f"/categories/{pet_l2}", json={"name": "猫粮（升级版）", "sort_order": 5}, expect=200)
    C.status("重命名二级分类", r, 200)
    C.eq("重命名结果生效", (safe_json(r) or {}).get("name"), "猫粮（升级版）")

    r = api("DELETE", f"/categories/{pet_l1}", expect=409)
    C.status("删除有子分类的一级分类返回 409", r, 409, "CATEGORY_HAS_CHILDREN")

    r = api("PATCH", f"/categories/{pet_l2}", json={"is_archived": True}, expect=200)
    C.check("停用二级分类成功", r.status_code == 200 and r.json()["is_archived"] is True, r.text[:200])
    r = create_tx("EXPENSE", 99, ACCOUNTS["现金钱包"]["id"], "2026-12-01T11:00:00+08:00", category_id=pet_l2)
    C.status("引用已停用分类记账返回 409", r, 409, "RESOURCE_ARCHIVED")

    r = api("DELETE", f"/categories/{pet_l2}", expect=204)
    C.status("删除无流水二级分类返回 204", r, 204)
    r = api("DELETE", f"/categories/{pet_l1}", expect=204)
    C.status("删除无子分类一级分类返回 204", r, 204)

    r = api("DELETE", f"/categories/{CATS['餐饮美食/午餐']}", expect=409)
    C.status("删除有流水二级分类返回 409 CATEGORY_IN_USE", r, 409, "CATEGORY_IN_USE")

    # flow filter
    r = api("GET", "/categories?flow_type=INCOME", expect=200)
    C.check("按收入方向筛选分类", all(x["flow_type"] == "INCOME" for x in r.json()["items"]), "")
    r = api("GET", "/categories?flow_type=BAD", expect=422)
    C.status("非法 flow_type 返回 422", r, 422, "VALIDATION_ERROR")


# ---------------------------------------------------------------------------
# 4. Transactions
# ---------------------------------------------------------------------------
TX_IDS: dict[str, int] = {}


def test_transactions() -> None:
    print("\n=== 4. 流水记账与余额一致性 ===", flush=True)
    wage = ACCOUNTS["招商银行储蓄卡"]["id"]
    alipay = ACCOUNTS["支付宝余额"]["id"]
    wechat = ACCOUNTS["微信零钱"]["id"]
    cash = ACCOUNTS["现金钱包"]["id"]
    credit = ACCOUNTS["招商银行信用卡"]["id"]
    bank2 = ACCOUNTS["交通银行储蓄卡"]["id"]

    # invalid payload shapes
    cases = [
        ("金额为 0 返回 422", dict(tx_type="EXPENSE", amount_cents=0, account_id=wage, category_id=CATS["餐饮美食/午餐"], occurred_at="2026-12-01T12:00:00+08:00")),
        ("金额为负返回 422", dict(tx_type="EXPENSE", amount_cents=-100, account_id=wage, category_id=CATS["餐饮美食/午餐"], occurred_at="2026-12-01T12:00:00+08:00")),
        ("金额为浮点返回 422", dict(tx_type="EXPENSE", amount_cents=12.5, account_id=wage, category_id=CATS["餐饮美食/午餐"], occurred_at="2026-12-01T12:00:00+08:00")),
        ("转账双边账户相同返回 422", dict(tx_type="TRANSFER", amount_cents=100, account_id=wage, to_account_id=wage, occurred_at="2026-12-01T12:00:00+08:00")),
        ("支出指定转入账户返回 422", dict(tx_type="EXPENSE", amount_cents=100, account_id=wage, to_account_id=alipay, category_id=CATS["餐饮美食/午餐"], occurred_at="2026-12-01T12:00:00+08:00")),
        ("转账指定分类返回 422", dict(tx_type="TRANSFER", amount_cents=100, account_id=wage, to_account_id=alipay, category_id=CATS["餐饮美食/午餐"], occurred_at="2026-12-01T12:00:00+08:00")),
        ("引用一级分类返回 422", dict(tx_type="EXPENSE", amount_cents=100, account_id=wage, category_id=CATS["餐饮美食"], occurred_at="2026-12-01T12:00:00+08:00")),
        ("非法时间格式返回 422", dict(tx_type="EXPENSE", amount_cents=100, account_id=wage, category_id=CATS["餐饮美食/午餐"], occurred_at="not-a-date")),
        ("非法类型返回 422", dict(tx_type="BORROW", amount_cents=100, account_id=wage, category_id=CATS["餐饮美食/午餐"], occurred_at="2026-12-01T12:00:00+08:00")),
    ]
    for name, payload in cases:
        r = api("POST", "/transactions", json=payload, headers={"Idempotency-Key": next_idem("bad")}, expect=422)
        C.status(name, r, 422)

    r = create_tx("EXPENSE", 100, wage, "2026-12-01T12:00:00+08:00", category_id=CATS["工资收入/工资"])
    C.status("支出引用收入分类返回 400 CATEGORY_FLOW_MISMATCH", r, 400, "CATEGORY_FLOW_MISMATCH")

    r = create_tx("REFUND", 100, alipay, "2026-12-01T12:00:00+08:00", category_id=CATS["餐饮美食/午餐"], refund_of=999999)
    C.status("退款指向不存在流水返回 404", r, 404, "NOT_FOUND")

    # realistic manual ledger across 2026-09..2026-12
    ledger = [
        # key, type, amount, account, category, occurred, merchant, note, to_account, refund_of
        ("sep_income", "INCOME", 2_500_000, wage, "工资收入/工资", "2026-09-01T09:00:00+08:00", "上海某某科技有限公司", "9月工资", None, None),
        ("sep_rent", "EXPENSE", 450_000, wage, "居家生活/房租", "2026-09-02T10:00:00+08:00", "万科物业", "9月房租", None, None),
        ("sep_lunch", "EXPENSE", 4_580, wechat, "餐饮美食/午餐", "2026-09-05T12:30:00+08:00", "老乡鸡", "工作日午餐", None, None),
        ("sep_shop", "EXPENSE", 32_800, alipay, "购物消费/日用百货", "2026-09-10T19:00:00+08:00", "天猫超市", "日用品采购", None, None),
        ("sep_taxi", "EXPENSE", 9_990, wechat, "交通出行/打车", "2026-09-30T23:59:59+08:00", "滴滴出行", "跨月边界-9月末", None, None),
        ("oct_income", "INCOME", 2_500_000, wage, "工资收入/工资", "2026-10-01T09:00:00+08:00", "上海某某科技有限公司", "10月工资", None, None),
        ("oct_transfer", "TRANSFER", 300_000, wage, None, "2026-10-01T09:30:00+08:00", "", "还信用卡备用金", alipay, None),
        ("oct_dinner", "EXPENSE", 26_800, alipay, "餐饮美食/晚餐", "2026-10-03T20:15:00+08:00", "海底捞", "朋友聚餐", None, None),
        ("oct_shop", "EXPENSE", 89_900, alipay, "购物消费/服饰鞋包", "2026-10-15T14:00:00+08:00", "优衣库", "秋装（12月部分退款）", None, None),
        ("oct_boundary", "EXPENSE", 5_600, cash, "餐饮美食/早餐", "2026-10-31T23:59:59+08:00", "巴比馒头", "跨月边界-10月末", None, None),
        ("nov_income", "INCOME", 2_500_000, wage, "工资收入/工资", "2026-11-01T00:00:00+08:00", "上海某某科技有限公司", "11月工资", None, None),
        ("nov_rent", "EXPENSE", 450_000, wage, "居家生活/房租", "2026-11-02T10:00:00+08:00", "万科物业", "11月房租", None, None),
        ("nov_shop", "EXPENSE", 168_000, credit, "购物消费/数码电器", "2026-11-11T00:30:00+08:00", "京东商城", "双十一耳机", None, None),
        ("nov_interest", "INCOME", 125_000, wage, "投资理财/利息", "2026-11-20T09:00:00+08:00", "招商银行", "理财利息", None, None),
        ("nov_travel", "EXPENSE", 60_000, alipay, "娱乐休闲/旅游", "2026-11-25T20:00:00+08:00", "携程旅行", "周末周边游", None, None),
        ("nov_transfer", "TRANSFER", 150_000, alipay, None, "2026-11-28T10:00:00+08:00", "", "补充微信零钱", wechat, None),
        ("nov_boundary", "EXPENSE", 1_850, wechat, "餐饮美食/咖啡茶饮", "2026-11-30T23:59:59+08:00", "瑞幸咖啡", "跨月边界-11月末", None, None),
        ("dec_income", "INCOME", 2_850_000, wage, "工资收入/工资", "2026-12-01T00:00:00+08:00", "上海某某科技有限公司", "12月工资", None, None),
        ("dec_rent", "EXPENSE", 520_000, wage, "居家生活/房租", "2026-12-01T09:30:00+08:00", "万科物业", "12月房租", None, None),
        ("dec_meituan", "EXPENSE", 6_850, wechat, "餐饮美食/外卖", "2026-12-02T12:31:00+08:00", "美团外卖", "午餐外卖", None, None),
        ("dec_starbucks", "EXPENSE", 3_500, alipay, "餐饮美食/咖啡茶饮", "2026-12-03T08:15:00+08:00", "星巴克", "拿铁", None, None),
        ("dec_didi", "EXPENSE", 4_230, alipay, "交通出行/打车", "2026-12-04T19:05:00+08:00", "滴滴出行", "晚高峰打车", None, None),
        ("dec_jd", "EXPENSE", 129_900, alipay, "购物消费/日用百货", "2026-12-05T20:00:00+08:00", "京东商城", "京东购物（部分退款）", None, None),
        ("dec_medical", "EXPENSE", 18_640, wechat, "医疗健康/药品", "2026-12-06T11:20:00+08:00", "益丰大药房", "感冒药", None, None),
        ("dec_movie", "EXPENSE", 12_000, alipay, "娱乐休闲/电影", "2026-12-07T21:00:00+08:00", "万达影城", "电影票（部分退款）", None, None),
        ("dec_breakfast", "EXPENSE", 1_200, cash, "餐饮美食/早餐", "2026-12-08T07:30:00+08:00", "巴比馒头", "早餐", None, None),
        ("dec_water", "EXPENSE", 32_860, wage, "居家生活/水电煤", "2026-12-09T06:00:00+08:00", "国家电网", "12月电费", None, None),
        ("dec_taobao", "EXPENSE", 45_890, alipay, "购物消费/日用百货", "2026-12-09T06:30:00+08:00", "淘宝", "生活用品", None, None),
        ("dec_travel", "EXPENSE", 30_000, alipay, "娱乐休闲/旅游", "2026-12-09T07:00:00+08:00", "携程旅行", "演出门票（大部分退款）", None, None),
        ("dec_bonus", "INCOME", 500_000, wage, "工资收入/奖金", "2026-12-09T07:30:00+08:00", "上海某某科技有限公司", "季度奖金", None, None),
        ("dec_dinner", "EXPENSE", 6_600, wechat, "人情往来/聚会", "2026-12-09T08:00:00+08:00", "老盛昌", "同事聚餐", None, None),
        ("dec_book", "EXPENSE", 3_990, alipay, "教育学习/书籍", "2026-12-09T08:30:00+08:00", "当当网", "技术书籍", None, None),
    ]
    for key, tx_type, amount, account, category, occurred, merchant, note, to_account, refund_of in ledger:
        r = create_tx(
            tx_type, amount, account, occurred,
            category_id=CATS[category] if category else None,
            to_account_id=to_account,
            merchant=merchant,
            note=note,
            idem=f"ledger-{key}",
        )
        if r.status_code != 201:
            C.check(f"创建流水 {key}", False, r.text[:300])
            continue
        TX_IDS[key] = r.json()["id"]
    C.eq("手工流水全部创建成功", len(TX_IDS), len(ledger) + 1)
    ledger_check("手工流水后")

    # refunds (including cross-month refund of October expense)
    refunds = [
        ("dec_refund_jd", 29_900, alipay, "购物消费/日用百货", "2026-12-09T09:00:00+08:00", "京东商城", "京东部分退款", TX_IDS["dec_jd"]),
        ("dec_refund_travel", 48_000, alipay, "娱乐休闲/旅游", "2026-12-09T09:10:00+08:00", "携程旅行", "演出门票退款", TX_IDS["dec_travel"]),
        ("dec_refund_movie", 6_000, alipay, "娱乐休闲/电影", "2026-12-09T09:20:00+08:00", "万达影城", "电影票退款", TX_IDS["dec_movie"]),
        ("dec_refund_oct", 89_900, alipay, "购物消费/服饰鞋包", "2026-12-09T09:30:00+08:00", "优衣库", "10月订单跨月退款", TX_IDS["oct_shop"]),
    ]
    for key, amount, account, category, occurred, merchant, note, target in refunds:
        r = create_tx("REFUND", amount, account, occurred, category_id=CATS[category], merchant=merchant, note=note, refund_of=target, idem=f"ledger-{key}")
        C.status(f"创建退款流水 {key}（指向流水 #{target}）", r, 201)
        if r.status_code == 201:
            TX_IDS[key] = r.json()["id"]
            C.eq(f"退款 {key} 记录原支出 ID", r.json()["refund_of_transaction_id"], target)

    # transfer in December
    r = create_tx("TRANSFER", 100_000, wage, "2026-12-09T09:40:00+08:00", to_account_id=wechat, note="补充微信零钱", idem="ledger-dec_transfer")
    C.status("创建转账流水（招行 -> 微信零钱）", r, 201)
    if r.status_code == 201:
        TX_IDS["dec_transfer"] = r.json()["id"]
    ledger_check("退款与转账后")

    # list & filters
    r = api("GET", "/transactions?month=2026-12&page=1&page_size=200", expect=200)
    dec = r.json()
    C.eq("12 月流水总数（含导入前手工数据）", dec["total"], 20)
    C.eq("12 月净支出（手工数据）", dec["scope_net_expense_cents"], 641_860)
    C.eq("12 月总收入（手工数据）", dec["scope_income_cents"], 3_350_000)
    C.check("12 月列表不串入 11 月流水", all(x["occurred_at"][:7] in ("2026-12",) for x in dec["items"]), "")

    r = api("GET", "/transactions?month=2026-12&tx_type=REFUND&page_size=100", expect=200)
    C.eq("按类型筛选退款", r.json()["total"], 4)
    r = api("GET", "/transactions?month=2026-12&tx_type=TRANSFER&page_size=100", expect=200)
    C.eq("按类型筛选转账", r.json()["total"], 1)
    C.eq("按类型筛选转账净支出为 0", r.json()["scope_net_expense_cents"], 0)
    r = api("GET", f"/transactions?month=2026-12&category_l1_id={CATS['餐饮美食']}&page_size=100", expect=200)
    C.check("按一级分类筛选", all(x["category_l1_id"] == CATS["餐饮美食"] for x in r.json()["items"]), r.text[:200])
    C.eq("按一级分类筛选数量", r.json()["total"], 3)
    r = api("GET", f"/transactions?month=2026-12&account_id={alipay}&page_size=100", expect=200)
    C.check("按账户筛选（含转入）", all(alipay in {x["account_id"], x["to_account_id"]} for x in r.json()["items"]), "")
    r = api("GET", "/transactions?month=2026-12&keyword=京东&page_size=100", expect=200)
    C.eq("关键字搜索商户", r.json()["total"], 2)
    r = api("GET", "/transactions?month=2026-12&keyword=退款&page_size=100", expect=200)
    C.eq("关键字搜索备注命中 7 条（4 退款 + 3 原单）", r.json()["total"], 7)
    r = api("GET", "/transactions?month=2026-12&page=2&page_size=5", expect=200)
    C.eq("分页 page_size 生效", len(r.json()["items"]), 5)
    page1 = api("GET", "/transactions?month=2026-12&page=1&page_size=5", expect=200).json()["items"]
    C.check("分页不重复", not ({x["id"] for x in page1} & {x["id"] for x in r.json()["items"]}), "")
    r = api("GET", "/transactions?month=2026-13", expect=422)
    C.status("非法月份查询返回 422", r, 422, "VALIDATION_ERROR")

    # edit chain: amount -> account -> type -> transfer -> refund -> delete, checking invariant each time
    r = create_tx("EXPENSE", 8_888, alipay, "2026-12-09T10:00:00+08:00", category_id=CATS["餐饮美食/午餐"], merchant="编辑测试商户", note="待编辑", idem="edit-chain")
    C.status("创建编辑链测试流水", r, 201)
    chain_id = r.json()["id"]

    r = api("PUT", f"/transactions/{chain_id}", json={"amount_cents": 9_999}, expect=200)
    C.eq("修改金额成功", (safe_json(r) or {}).get("amount_cents"), 9_999)
    ledger_check("修改金额后")

    r = api("PUT", f"/transactions/{chain_id}", json={"account_id": cash}, expect=200)
    C.eq("修改账户成功", (safe_json(r) or {}).get("account_id"), cash)
    ledger_check("修改账户后")

    r = api("PUT", f"/transactions/{chain_id}", json={"tx_type": "INCOME", "account_id": wage, "category_id": CATS["其他收入/其他收入"]}, expect=200)
    C.eq("修改类型为收入成功", (safe_json(r) or {}).get("tx_type"), "INCOME")
    C.eq("改类型后分类正确", (safe_json(r) or {}).get("category_name"), "其他收入")
    ledger_check("修改类型后")

    r = api("PUT", f"/transactions/{chain_id}", json={"tx_type": "TRANSFER", "account_id": wage, "to_account_id": alipay}, expect=200)
    body = safe_json(r) or {}
    C.check("修改为转账成功且清空分类", body.get("tx_type") == "TRANSFER" and body.get("category_id") is None, str(body)[:300])
    ledger_check("修改为转账后")

    r = api("PUT", f"/transactions/{chain_id}", json={"tx_type": "REFUND", "account_id": alipay, "to_account_id": None, "category_id": CATS["餐饮美食/午餐"], "refund_of_transaction_id": TX_IDS["dec_meituan"]}, expect=200)
    body = safe_json(r) or {}
    C.check("修改为退款并关联原支出", body.get("tx_type") == "REFUND" and body.get("refund_of_transaction_id") == TX_IDS["dec_meituan"], str(body)[:300])
    ledger_check("修改为退款后")

    r = api("PUT", f"/transactions/{chain_id}", json={"refund_of_transaction_id": TX_IDS["dec_income"]}, expect=422)
    C.status("退款指向收入流水返回 422", r, 422, "VALIDATION_ERROR")

    r = api("PUT", f"/transactions/{chain_id}", json={"tx_type": "EXPENSE", "to_account_id": None, "refund_of_transaction_id": None, "category_id": CATS["餐饮美食/午餐"]}, expect=200)
    C.eq("改回支出并解除退款关联", (safe_json(r) or {}).get("refund_of_transaction_id"), None)
    ledger_check("改回支出后")

    r = api("DELETE", f"/transactions/{chain_id}", expect=204)
    C.status("删除流水返回 204", r, 204)
    ledger_check("删除流水后")
    r = api("DELETE", f"/transactions/{chain_id}", expect=404)
    C.status("重复删除流水返回 404", r, 404, "NOT_FOUND")
    r = api("PUT", f"/transactions/{chain_id}", json={"amount_cents": 1}, expect=404)
    C.status("编辑不存在流水返回 404", r, 404, "NOT_FOUND")

    # idempotency
    before_total = tx_total()
    before_balance = {a["id"]: a["current_balance_cents"] for a in get_accounts(True)["items"]}
    payload = {
        "tx_type": "EXPENSE",
        "amount_cents": 12_345,
        "account_id": wechat,
        "to_account_id": None,
        "category_id": CATS["餐饮美食/午餐"],
        "occurred_at": "2026-12-09T10:10:00+08:00",
        "merchant": "幂等测试商户",
        "note": "同 key 连发",
    }
    idem_key = "idem-replay-001"
    for index in range(5):
        r = api("POST", "/transactions", json=payload, headers={"Idempotency-Key": idem_key}, expect=201)
        C.status(f"幂等键同请求第 {index + 1} 次返回 201", r, 201)
    C.eq("幂等键同请求只新增 1 条流水", tx_total() - before_total, 1)
    after_balance = {a["id"]: a["current_balance_cents"] for a in get_accounts(True)["items"]}
    C.eq("幂等重放只扣款一次", before_balance[wechat] - after_balance[wechat], 12_345)

    r = api("POST", "/transactions", json={**payload, "amount_cents": 999}, headers={"Idempotency-Key": idem_key}, expect=409)
    C.status("同一幂等键不同 payload 返回 409", r, 409, "IDEMPOTENCY_KEY_REUSED")

    idem_tx_id = None
    r = api("GET", "/transactions?keyword=幂等测试商户&page_size=10", expect=200)
    if r.json()["items"]:
        idem_tx_id = r.json()["items"][0]["id"]
    before_total = tx_total()
    api("DELETE", f"/transactions/{idem_tx_id}", expect=204)
    after_delete_total = tx_total()
    C.eq("删除幂等测试流水后总数减 1", after_delete_total, before_total - 1)
    r = api("POST", "/transactions", json=payload, headers={"Idempotency-Key": idem_key}, expect=201)
    C.status("删除后重放旧幂等键返回缓存 201", r, 201)
    C.eq("删除后重放旧幂等键不会重建流水", tx_total(), after_delete_total)

    r = api("POST", "/transactions", json=payload, headers={"Idempotency-Key": "x" * 65}, expect=422)
    C.status("超长幂等键返回 422", r, 422, "VALIDATION_ERROR")

    # concurrent same key
    def concurrent_create(_: int):
        thread_client = httpx.Client(base_url=BASE, timeout=60.0, trust_env=False)
        try:
            return thread_client.post(
                "/transactions",
                headers={"Authorization": f"Bearer {TOKEN}", "Idempotency-Key": "idem-concurrent-001"},
                json={
                    "tx_type": "EXPENSE",
                    "amount_cents": 777,
                    "account_id": cash,
                    "to_account_id": None,
                    "category_id": CATS["餐饮美食/早餐"],
                    "occurred_at": "2026-12-09T10:20:00+08:00",
                    "merchant": "并发幂等商户",
                    "note": "并发",
                },
            )
        finally:
            thread_client.close()

    before_total = tx_total()
    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(concurrent_create, range(10)))
    C.check("10 路并发同幂等键全部成功", all(r.status_code == 201 for r in responses), str([r.status_code for r in responses]))
    C.eq("10 路并发同幂等键只写 1 条", tx_total() - before_total, 1)
    ledger_check("并发幂等后")
    leftover = api("GET", "/transactions?keyword=并发幂等商户&page_size=10", expect=200).json()["items"]
    for item in leftover:
        api("DELETE", f"/transactions/{item['id']}")
    C.eq("清理并发幂等测试流水", len(leftover), 1)
    ledger_check("清理并发幂等测试流水后")

    # concurrent update/delete stress
    r = create_tx("EXPENSE", 5_000, cash, "2026-12-09T10:30:00+08:00", category_id=CATS["餐饮美食/早餐"], merchant="并发编辑商户", idem="concurrent-edit")
    stress_id = r.json()["id"]

    def stress(index: int):
        thread_client = httpx.Client(base_url=BASE, timeout=60.0, trust_env=False)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        try:
            if index % 2 == 0:
                return thread_client.put(f"/transactions/{stress_id}", headers=headers, json={"amount_cents": 5_000 + index})
            return thread_client.delete(f"/transactions/{stress_id}", headers=headers)
        finally:
            thread_client.close()

    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(stress, range(10)))
    C.check("并发 PUT/DELETE 无 5xx", all(r.status_code < 500 for r in responses), str([r.status_code for r in responses]))
    ledger_check("并发 PUT/DELETE 后")
    api("DELETE", f"/transactions/{stress_id}")

    # batch category
    r = api("POST", "/transactions/batch-category", json={"transaction_ids": [TX_IDS["dec_meituan"], TX_IDS["dec_income"]], "category_id": CATS["餐饮美食/外卖"]}, expect=400)
    C.status("批量改分类混入收入流水返回 400", r, 400, "CATEGORY_FLOW_MISMATCH")
    r = api("POST", "/transactions/batch-category", json={"transaction_ids": [TX_IDS["dec_meituan"], TX_IDS["dec_dinner"]], "category_id": CATS["餐饮美食/外卖"]}, expect=200)
    C.eq("批量改分类更新 2 条", (safe_json(r) or {}).get("updated_count"), 2)
    r = api("GET", "/transactions?month=2026-12&category_id=" + str(CATS["餐饮美食/外卖"]) + "&page_size=100", expect=200)
    C.eq("批量改分类后按分类可查到 2 条", r.json()["total"], 2)
    # restore
    api("POST", "/transactions/batch-category", json={"transaction_ids": [TX_IDS["dec_meituan"]], "category_id": CATS["餐饮美食/外卖"]})
    api("POST", "/transactions/batch-category", json={"transaction_ids": [TX_IDS["dec_dinner"]], "category_id": CATS["人情往来/聚会"]})


# ---------------------------------------------------------------------------
# 5. Stats
# ---------------------------------------------------------------------------
def test_stats() -> None:
    print("\n=== 5. 月度统计与 UTC+8 边界 ===", flush=True)
    expected = {
        "2026-09": (2_500_000, 0, 497_370),
        "2026-10": (2_500_000, 0, 122_300),
        "2026-11": (2_625_000, 0, 679_850),
        "2026-12": (3_350_000, 173_800, 641_860),
    }
    # tuple order = (income_cents, refund_cents, net_expense_cents)
    for month in ("2026-09", "2026-10", "2026-11", "2026-12"):
        r = api("GET", f"/stats/monthly?month={month}", expect=200)
        stats = r.json()
        tx = api("GET", f"/transactions?month={month}&page_size=1000", expect=200).json()
        cat_sum = sum(c["net_expense_cents"] for c in stats["categories"])
        C.eq(f"{month} 净支出 == 分类净支出之和", stats["net_expense_cents"], cat_sum)
        C.eq(f"{month} 净支出 == 流水筛选范围净支出", stats["net_expense_cents"], tx["scope_net_expense_cents"])
        C.eq(f"{month} 收入 == 流水筛选范围收入", stats["income_cents"], tx["scope_income_cents"])
        C.eq(f"{month} 结余 == 收入 - 净支出", stats["balance_cents"], stats["income_cents"] - stats["net_expense_cents"])
        C.eq(f"{month} 总收入", stats["income_cents"], expected[month][0])
        C.eq(f"{month} 退款总额", stats["refund_cents"], expected[month][1])
        C.eq(f"{month} 净支出", stats["net_expense_cents"], expected[month][2])

    dec = api("GET", "/stats/monthly?month=2026-12", expect=200).json()
    by_name = {c["category_l1_name"]: c for c in dec["categories"]}
    C.eq("12 月购物净支出（含跨月退款）", by_name["购物消费"]["net_expense_cents"], 55_990)
    C.eq("12 月购物退款额（含跨月退款 899）", by_name["购物消费"]["refund_cents"], 119_800)
    C.eq("12 月娱乐净支出为负数", by_name["娱乐休闲"]["net_expense_cents"], -12_000)
    C.eq("12 月娱乐退款额", by_name["娱乐休闲"]["refund_cents"], 54_000)
    C.eq("12 月餐饮净支出", by_name["餐饮美食"]["net_expense_cents"], 11_550)
    C.eq("12 月居家净支出", by_name["居家生活"]["net_expense_cents"], 552_860)

    oct_stats = api("GET", "/stats/monthly?month=2026-10", expect=200).json()
    C.eq("10 月退款为 0（跨月退款计入 12 月）", oct_stats["refund_cents"], 0)
    C.eq("10 月服饰消费未冲减", next(c["net_expense_cents"] for c in oct_stats["categories"] if c["category_l1_name"] == "购物消费"), 89_900)

    nov_stats = api("GET", "/stats/monthly?month=2026-11", expect=200).json()
    C.eq("11 月含 11-30 23:59:59 流水", nov_stats["gross_expense_cents"], 679_850)
    dec_tx = api("GET", "/transactions?month=2026-11&keyword=跨月边界-11月末&page_size=10", expect=200).json()
    C.eq("11-30 23:59:59 流水归属 11 月", dec_tx["total"], 1)
    dec_tx2 = api("GET", "/transactions?month=2026-12&keyword=跨月边界-11月末&page_size=10", expect=200).json()
    C.eq("11-30 23:59:59 流水不串入 12 月", dec_tx2["total"], 0)
    boundary = api("GET", "/transactions?month=2026-12&keyword=12月工资&page_size=10", expect=200).json()
    C.eq("12-01 00:00:00 流水归属 12 月", boundary["total"], 1)

    r = api("GET", "/stats/trend?months=6&end_month=2026-12", expect=200)
    trend = r.json()["months"]
    C.eq("近 6 个月趋势点数", len(trend), 6)
    C.eq("近 6 个月趋势起点", trend[0]["month"], "2026-07")
    C.eq("近 6 个月趋势终点", trend[-1]["month"], "2026-12")
    C.eq("趋势 12 月净支出与月度统计一致", trend[-1]["net_expense_cents"], dec["net_expense_cents"])
    r = api("GET", "/stats/trend?months=12&end_month=2026-12", expect=200)
    C.eq("近 12 个月趋势点数", len(r.json()["months"]), 12)
    r = api("GET", "/stats/trend?months=7", expect=422)
    C.status("非法趋势月数返回 422", r, 422, "VALIDATION_ERROR")
    r = api("GET", "/stats/monthly?month=2026-00", expect=422)
    C.status("非法统计月份返回 422", r, 422, "VALIDATION_ERROR")


# ---------------------------------------------------------------------------
# 6. Budgets
# ---------------------------------------------------------------------------
def test_budgets() -> None:
    print("\n=== 6. 预算与预警 ===", flush=True)
    r = api("GET", "/budgets?month=2026-12", expect=200)
    data = r.json()
    C.eq("未设置预算时总额状态为 UNSET", data["total"]["status"], "UNSET")
    C.eq("预算页净支出与月度统计一致", data["total"]["spent_cents"], 641_860)
    C.eq("预算页一级分类数量", len(data["categories"]), 9)

    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": None, "amount_cents": 700_000}, expect=200)
    C.status("设置月度总预算 7000 元", r, 200)
    C.eq("总预算 7000 元状态为 WARNING", (safe_json(r) or {}).get("status"), "WARNING")
    C.eq("总预算使用率 91.69%", (safe_json(r) or {}).get("usage_percent"), 91.69)
    C.eq("总预算剩余 581.40 元", (safe_json(r) or {}).get("remaining_cents"), 58_140)

    category_budgets = {
        "餐饮美食": 20_000,
        "交通出行": 5_000,
        "购物消费": 50_000,
        "居家生活": 600_000,
        "医疗健康": 20_000,
        "娱乐休闲": 50_000,
        "教育学习": 5_000,
        "人情往来": 10_000,
    }
    for name, amount in category_budgets.items():
        r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": CATS[name], "amount_cents": amount}, expect=200)
        C.status(f"设置「{name}」预算 {amount / 100:.2f} 元", r, 200)

    data = api("GET", "/budgets?month=2026-12", expect=200).json()
    items = {item["category_l1_name"]: item for item in data["categories"]}
    C.eq("餐饮预算状态 NORMAL", items["餐饮美食"]["status"], "NORMAL")
    C.eq("餐饮预算使用率 57.75%", items["餐饮美食"]["usage_percent"], 57.75)
    C.eq("交通预算状态 WARNING", items["交通出行"]["status"], "WARNING")
    C.eq("购物预算状态 OVER", items["购物消费"]["status"], "OVER")
    C.eq("购物超支金额 59.90 元", items["购物消费"]["remaining_cents"], -5_990)
    C.eq("居家预算使用率 92.14%", items["居家生活"]["usage_percent"], 92.14)
    C.eq("医疗预算状态 WARNING", items["医疗健康"]["status"], "WARNING")
    C.eq("教育预算 79.8% 仍为 NORMAL", items["教育学习"]["status"], "NORMAL")
    C.eq("娱乐净支出为负时使用率 0", items["娱乐休闲"]["usage_percent"], 0.0)
    C.eq("娱乐净支出为负时剩余=预算-净支出", items["娱乐休闲"]["remaining_cents"], 62_000)
    C.eq("预算分类消耗之和 == 总消耗", sum(i["spent_cents"] for i in data["categories"]), data["total"]["spent_cents"])

    # boundary status exactly at 80% and 100% using a clean month (2026-09)
    # Sept net = 4,982.70 -> set total 6,228.375? use category Food: sept food 45.80 -> 80% budget 57.25 => not integer.
    # Use total budget 4982.70*? instead check 100% boundary with exact amount.
    r = api("PUT", "/budgets", json={"month": "2026-09", "category_l1_id": None, "amount_cents": 497_370}, expect=200)
    C.eq("预算恰好等于净支出时状态为 OVER", (safe_json(r) or {}).get("status"), "OVER")
    C.eq("预算恰好等于净支出时超支金额为 0", (safe_json(r) or {}).get("remaining_cents"), 0)
    r = api("PUT", "/budgets", json={"month": "2026-09", "category_l1_id": CATS["餐饮美食"], "amount_cents": 5_725}, expect=200)
    C.eq("消耗率恰好 80.0% 时状态为 WARNING", (safe_json(r) or {}).get("status"), "WARNING")
    r = api("PUT", "/budgets", json={"month": "2026-09", "category_l1_id": CATS["餐饮美食"], "amount_cents": 5_726}, expect=200)
    C.eq("消耗率低于 80.0% 时状态为 NORMAL", (safe_json(r) or {}).get("status"), "NORMAL")

    # archived category with budget + spend
    r = api("PATCH", f"/categories/{CATS['医疗健康']}", json={"is_archived": True}, expect=200)
    C.status("停用有预算和消耗的一级分类「医疗健康」", r, 200)
    data = api("GET", "/budgets?month=2026-12", expect=200).json()
    items = {item["category_l1_name"]: item for item in data["categories"]}
    C.check("已停用分类在预算页仍展示", "医疗健康" in items, str(list(items)))
    C.eq("已停用分类带 is_archived 标记", items["医疗健康"]["is_archived"], True)
    archived_stats = api("GET", "/stats/monthly?month=2026-12", expect=200).json()
    archived_cat = next(c for c in archived_stats["categories"] if c["category_l1_name"] == "医疗健康")
    C.eq("统计接口保留已停用分类并标记 is_archived", archived_cat["is_archived"], True)
    C.eq("统计接口分类加总仍等于总净支出", sum(c["net_expense_cents"] for c in archived_stats["categories"]), archived_stats["net_expense_cents"])
    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": CATS["医疗健康"], "amount_cents": 30_000}, expect=409)
    C.status("修改已停用分类预算返回 409", r, 409, "RESOURCE_ARCHIVED")

    # archived category with budget but zero spend
    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": CATS["人情往来"], "amount_cents": 10_000}, expect=200)
    api("PATCH", f"/categories/{CATS['人情往来']}", json={"is_archived": True}, expect=200)
    data = api("GET", "/budgets?month=2026-12", expect=200).json()
    items = {item["category_l1_name"]: item for item in data["categories"]}
    C.check("有预算的已停用分类仍展示", "人情往来" in items and items["人情往来"]["is_archived"], str(items.get("人情往来")))
    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": CATS["人情往来"], "amount_cents": None}, expect=200)
    C.status("清除已停用分类预算", r, 200)
    data = api("GET", "/budgets?month=2026-12", expect=200).json()
    items = {item["category_l1_name"]: item for item in data["categories"]}
    C.check("清除预算后仍有消费的已停用分类保留展示", "人情往来" in items and items["人情往来"]["budget_cents"] is None, str(items.get("人情往来")))

    # clear & re-set total
    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": None, "amount_cents": None}, expect=200)
    C.eq("清除总预算后状态 UNSET", (safe_json(r) or {}).get("status"), "UNSET")
    C.eq("清除总预算后预算金额为空", (safe_json(r) or {}).get("budget_cents"), None)
    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": None, "amount_cents": 600_000}, expect=200)
    C.eq("净支出超过预算时状态 OVER", (safe_json(r) or {}).get("status"), "OVER")
    C.eq("超支金额 418.60 元", (safe_json(r) or {}).get("remaining_cents"), -41_860)
    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": None, "amount_cents": 700_000}, expect=200)

    # copy previous
    r = api("POST", "/budgets/copy-previous", json={"month": "2027-01"}, expect=200)
    C.status("沿用 2026-12 预算到 2027-01", r, 200)
    jan = safe_json(r) or {}
    jan_names = {x["category_l1_name"] for x in jan.get("categories", []) if x["budget_cents"] is not None}
    C.check("沿用预算复制了启用分类", {"餐饮美食", "交通出行", "购物消费", "居家生活", "娱乐休闲", "教育学习"} <= jan_names, str(jan_names))
    C.check("沿用预算跳过已停用分类", "医疗健康" not in jan_names and "人情往来" not in jan_names, str(jan_names))
    C.eq("沿用后总预算一致", jan.get("total", {}).get("budget_cents"), 700_000)
    r = api("POST", "/budgets/copy-previous", json={"month": "2030-01"}, expect=404)
    C.status("上月无预算时沿用返回 404", r, 404, "PREVIOUS_MONTH_NO_BUDGET")

    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": CATS["餐饮美食/午餐"], "amount_cents": 100}, expect=400)
    C.status("预算引用二级分类返回 400", r, 400, "CATEGORY_FLOW_MISMATCH")
    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": 999999, "amount_cents": 100}, expect=404)
    C.status("预算引用不存在分类返回 404", r, 404, "NOT_FOUND")
    r = api("PUT", "/budgets", json={"month": "2026-12", "category_l1_id": None, "amount_cents": 0}, expect=422)
    C.status("预算金额为 0 返回 422", r, 422, "VALIDATION_ERROR")
    r = api("GET", "/budgets?month=2026-13", expect=422)
    C.status("非法预算月份返回 422", r, 422, "VALIDATION_ERROR")


# ---------------------------------------------------------------------------
# 7. Imports
# ---------------------------------------------------------------------------
def test_imports() -> None:
    print("\n=== 7. 微信/支付宝账单导入 ===", flush=True)
    wechat = ACCOUNTS["微信零钱"]["id"]
    wage = ACCOUNTS["招商银行储蓄卡"]["id"]
    alipay = ACCOUNTS["支付宝余额"]["id"]
    credit = ACCOUNTS["招商银行信用卡"]["id"]

    # 7.1 WeChat xlsx preview
    content = (FIX / "wechat_2026_12.xlsx").read_bytes()
    r = upload("WECHAT", "wechat_2026_12.xlsx", content)
    C.status("微信 .xlsx 预览成功", r, 200)
    preview = r.json()
    rows = preview["rows"]
    C.eq("微信 xlsx 有效行数", preview["summary"]["valid_rows"], 10)
    C.eq("微信 xlsx 无效行数（交易关闭）", preview["summary"]["invalid_rows"], 1)
    C.eq("微信 xlsx 有效支出合计", preview["summary"]["expense_cents"], 177_660)
    C.eq("微信 xlsx 退款合计", preview["summary"]["refund_cents"], 8_880)
    C.eq("微信 xlsx 转账数", preview["summary"]["transfer_count"], 1)
    C.eq("微信 xlsx 待确认数", preview["summary"]["unconfirmed_count"], 2)
    C.check("微信 xlsx 动态定位表头并解析 Excel 原生日期", rows[0]["occurred_at"].startswith("2026-12-02T12:31:20"), str(rows[0]["occurred_at"]))
    C.check("微信 xlsx 未映射支付方式被列出", "微信零钱" in preview["unmapped_pay_methods"] and "招商银行储蓄卡(1234)" in preview["unmapped_pay_methods"], str(preview["unmapped_pay_methods"]))
    C.eq("美团命中关键词规则", next(row2 for row2 in rows if row2["merchant"] == "美团外卖" and row2["amount_cents"] == 6_850)["match_source"], "KEYWORD_RULE")
    C.eq("退款回溯到原支出分类", next(row2 for row2 in rows if row2["tx_type"] == "REFUND")["match_source"], "REFUND_TRACE")
    C.eq("个人收款码标记待确认", next(row2 for row2 in rows if row2["merchant"] == "个人收款码")["match_source"], "UNCONFIRMED")
    C.check("提现识别为内部转账", any(row2["tx_type"] == "TRANSFER" for row2 in rows), "")
    # commit with per-payment-method mapping and memory
    overrides = {}
    for row in rows:
        method = row["raw_pay_method"]
        account_id = wechat if method == "微信零钱" else wage if method == "招商银行储蓄卡(1234)" else None
        entry = {"account_id": account_id} if account_id is not None else {}
        if row["tx_type"] == "TRANSFER":
            entry.update({"account_id": wechat, "to_account_id": wage, "remember_transfer": True})
        if row["tx_type"] in ("EXPENSE", "REFUND") and row["suggested_category_id"] is None:
            if row["merchant"] == "个人收款码":
                entry["category_id"] = CATS["餐饮美食/午餐"]
            elif row["merchant"] == "张三":
                entry["category_id"] = CATS["餐饮美食/外卖"]
        if entry:
            overrides[row["staging_id"]] = entry
    commit_payload = {
        "pay_method_mappings": [
            {"raw_pay_method": "微信零钱", "account_id": wechat, "remember": True},
            {"raw_pay_method": "招商银行储蓄卡(1234)", "account_id": wage, "remember": True},
        ],
        "rows": commit_rows(preview, overrides=overrides),
    }
    before_balances = {a["name"]: a["current_balance_cents"] for a in get_accounts(True)["items"]}
    r = api("POST", f"/imports/{preview['batch_id']}/commit", json=commit_payload, headers={"Idempotency-Key": "commit-wechat-1"}, expect=200)
    C.status("微信 xlsx 确认入库", r, 200)
    committed = safe_json(r) or {}
    C.eq("微信 xlsx 入库新增 10 条", committed.get("imported_rows"), 10)
    C.eq("微信 xlsx 入库跳过 0 条", committed.get("skipped_rows"), 0)
    after_balances = {a["name"]: a["current_balance_cents"] for a in get_accounts(True)["items"]}
    C.eq("微信导入后微信零钱余额变化", after_balances["微信零钱"] - before_balances["微信零钱"], -85_380)
    C.eq("微信导入后招行余额变化", after_balances["招商银行储蓄卡"] - before_balances["招商银行储蓄卡"], -83_400)
    ledger_check("微信导入后")

    # repeated upload -> duplicates
    r = upload("WECHAT", "wechat_2026_12.xlsx", content)
    dup = r.json()
    C.eq("重复上传微信账单全部标记重复", dup["summary"]["duplicate_rows_hint"], 10)
    C.eq("重复上传预览到账账户自动回填", next(x for x in dup["rows"] if x["merchant"] == "美团外卖")["suggested_account_id"], wechat)
    transfer_row = next(x for x in dup["rows"] if x["tx_type"] == "TRANSFER")
    C.check("双边转账映射自动回填", transfer_row["suggested_account_id"] == wechat and transfer_row["suggested_to_account_id"] == wage, str(transfer_row))
    r = api("POST", f"/imports/{dup['batch_id']}/commit", json={"rows": commit_rows(dup)}, headers={"Idempotency-Key": "commit-wechat-dup"}, expect=200)
    C.eq("全重复批次入库新增 0", (safe_json(r) or {}).get("imported_rows"), 0)
    C.eq("全重复批次跳过 10", (safe_json(r) or {}).get("skipped_rows"), 10)

    # reordered cross-file partial dedupe
    reordered = (FIX / "wechat_2026_12_reordered.csv").read_bytes()
    r = upload("WECHAT", "wechat_2026_12_reordered.csv", reordered)
    C.status("旧版微信 CSV 预览成功", r, 200)
    mixed = r.json()
    C.eq("跨文件乱序重传识别 4 条重复", mixed["summary"]["duplicate_rows_hint"], 4)
    C.eq("跨文件乱序重传新增 2 条", mixed["summary"]["valid_rows"] - mixed["summary"]["duplicate_rows_hint"], 2)
    mixed_overrides = {}
    for row in mixed["rows"]:
        if row["is_duplicate"]:
            continue
        entry = {"account_id": wechat}
        if row["tx_type"] != "TRANSFER" and row["suggested_category_id"] is None:
            entry["category_id"] = CATS["餐饮美食/外卖"]
        mixed_overrides[row["staging_id"]] = entry
    r = api("POST", f"/imports/{mixed['batch_id']}/commit", json={"rows": commit_rows(mixed, overrides=mixed_overrides), "pay_method_mappings": [{"raw_pay_method": "微信零钱", "account_id": wechat, "remember": True}]}, headers={"Idempotency-Key": "commit-wechat-mixed"}, expect=200)
    C.eq("跨文件部分重复入库新增 2", (safe_json(r) or {}).get("imported_rows"), 2)
    C.eq("跨文件部分重复入库跳过 4", (safe_json(r) or {}).get("skipped_rows"), 4)
    ledger_check("跨文件部分去重后")

    # rollback W1
    before_rollback = {a["name"]: a["current_balance_cents"] for a in get_accounts(True)["items"]}
    r = api("POST", f"/imports/{preview['batch_id']}/rollback", headers={"Idempotency-Key": "rollback-wechat-1"}, expect=200)
    C.status("整批撤销微信批次", r, 200)
    C.eq("整批撤销删除 10 条", (safe_json(r) or {}).get("deleted_rows"), 10)
    after_rollback = {a["name"]: a["current_balance_cents"] for a in get_accounts(True)["items"]}
    C.eq("撤销后微信零钱余额精确回退", after_rollback["微信零钱"], before_rollback["微信零钱"] + 85_380)
    C.eq("撤销后招行余额精确回退", after_rollback["招商银行储蓄卡"], before_rollback["招商银行储蓄卡"] + 83_400)
    ledger_check("撤销微信批次后")
    r = api("POST", f"/imports/{preview['batch_id']}/rollback", headers={"Idempotency-Key": "rollback-wechat-2"}, expect=409)
    C.status("重复撤销返回 409", r, 409, "BATCH_ALREADY_ROLLED_BACK")

    # 7.2 Alipay: GB18030 commit/rollback, then UTF-8-SIG parse + duplicate detection
    gb_content = (FIX / "alipay_2026_12_gb18030.csv").read_bytes()
    r = upload("ALIPAY", "alipay_2026_12_gb18030.csv", gb_content)
    C.status("支付宝 GB18030 编码账单预览成功", r, 200)
    ap = r.json()
    C.eq("支付宝支出合计（含 ¥ 与千分位清洗）", ap["summary"]["expense_cents"], 30_460)
    C.eq("支付宝收入合计", ap["summary"]["income_cents"], 50_000)
    C.eq("支付宝退款合计", ap["summary"]["refund_cents"], 6_660)
    C.eq("支付宝转账数", ap["summary"]["transfer_count"], 1)
    C.eq("支付宝无效行数（交易关闭）", ap["summary"]["invalid_rows"], 1)
    C.check("支付宝字段不含残留制表符", all("\t" not in (x["merchant"] + x["item_desc"] + x["raw_pay_method"]) for x in ap["rows"]), "")
    C.check("支付宝千分位金额解析正确", any(x["amount_cents"] == 100_000 for x in ap["rows"]), "")
    C.eq("支付宝收入行命中收入方向关键字", next(x for x in ap["rows"] if x["tx_type"] == "INCOME")["match_source"], "UNCONFIRMED")
    C.eq("支付宝退款行按退款标记归类", next(x for x in ap["rows"] if x["tx_type"] == "REFUND")["match_source"], "KEYWORD_RULE")

    overrides2 = {}
    for row in ap["rows"]:
        if row["tx_type"] == "TRANSFER":
            overrides2[row["staging_id"]] = {"account_id": alipay, "to_account_id": wage, "remember_transfer": True}
        elif row["merchant"] == "李四":
            overrides2[row["staging_id"]] = {"account_id": alipay, "category_id": CATS["其他收入/其他收入"]}
        elif row["merchant"] == "肯德基":
            overrides2[row["staging_id"]] = {"account_id": alipay, "category_id": CATS["餐饮美食/外卖"]}
        elif row["merchant"] == "高德打车":
            overrides2[row["staging_id"]] = {"account_id": credit}
        elif row["merchant"] == "天猫超市":
            overrides2[row["staging_id"]] = {"account_id": alipay}
        elif row["merchant"] == "国家电网":
            overrides2[row["staging_id"]] = {"account_id": alipay, "category_id": CATS["居家生活/水电煤"]}
        elif row["merchant"] == "瑞幸咖啡":
            overrides2[row["staging_id"]] = {"account_id": alipay}
    payload2 = {
        "pay_method_mappings": [
            {"raw_pay_method": "余额宝", "account_id": alipay, "remember": True},
            {"raw_pay_method": "花呗", "account_id": credit, "remember": True},
            {"raw_pay_method": "余额", "account_id": alipay, "remember": True},
        ],
        "rows": commit_rows(ap, overrides=overrides2),
    }
    before = {a["name"]: a["current_balance_cents"] for a in get_accounts(True)["items"]}
    r = api("POST", f"/imports/{ap['batch_id']}/commit", json=payload2, headers={"Idempotency-Key": "commit-alipay-gb18030"}, expect=200)
    C.status("支付宝 GB18030 确认入库", r, 200)
    C.eq("支付宝 GB18030 入库 7 条", (safe_json(r) or {}).get("imported_rows"), 7)
    after = {a["name"]: a["current_balance_cents"] for a in get_accounts(True)["items"]}
    C.eq("支付宝导入后支付宝余额变化", after["支付宝余额"] - before["支付宝余额"], -68_130)
    C.eq("支付宝导入后信用卡变化", after["招商银行信用卡"] - before["招商银行信用卡"], -5_670)
    C.eq("支付宝导入后招行收到转账", after["招商银行储蓄卡"] - before["招商银行储蓄卡"], 100_000)
    ledger_check("支付宝导入后")

    utf8_content = (FIX / "alipay_2026_12_utf8sig.csv").read_bytes()
    r = upload("ALIPAY", "alipay_2026_12_utf8sig.csv", utf8_content)
    C.status("支付宝 UTF-8-SIG 编码账单预览成功", r, 200)
    utf8_preview = r.json()
    C.eq("UTF-8-SIG 与 GB18030 解析结果行数一致", len(utf8_preview["rows"]), len(ap["rows"]))
    C.eq("UTF-8-SIG 同账单跨编码全部识别重复", utf8_preview["summary"]["duplicate_rows_hint"], 7)
    C.eq("UTF-8-SIG 重复批次入库新增 0", (safe_json(api("POST", f"/imports/{utf8_preview['batch_id']}/commit", json={"rows": commit_rows(utf8_preview)}, headers={"Idempotency-Key": "commit-alipay-utf8-dup"}, expect=200)) or {}).get("imported_rows"), 0)
    r = api("POST", f"/imports/{ap['batch_id']}/rollback", headers={"Idempotency-Key": "rollback-alipay-gb18030"}, expect=200)
    C.eq("支付宝整批撤销 7 条", (safe_json(r) or {}).get("deleted_rows"), 7)
    ledger_check("撤销支付宝批次后")

    # 7.3 rollback protection
    mutation = (FIX / "mutation_rollback.csv").read_bytes()
    r = upload("WECHAT", "mutation_rollback.csv", mutation)
    mp = r.json()
    C.status("创建 6 月回滚保护测试预览", r, 200)
    r = api("POST", f"/imports/{mp['batch_id']}/commit", json={"rows": commit_rows(mp, overrides={row["staging_id"]: {"account_id": wechat, "category_id": CATS["餐饮美食/午餐"]} for row in mp["rows"]}), "pay_method_mappings": [{"raw_pay_method": "微信零钱", "account_id": wechat, "remember": True}]}, headers={"Idempotency-Key": "commit-mutation"}, expect=200)
    C.status("提交回滚保护测试批次", r, 200)
    imported_tx = api("GET", f"/transactions?import_batch_id={mp['batch_id']}&page_size=10", expect=200).json()["items"]
    C.eq("回滚保护批次入库 2 条", len(imported_tx), 2)
    target = imported_tx[0]
    r = api("PUT", f"/transactions/{target['id']}", json={"amount_cents": target["amount_cents"] + 1}, expect=200)
    r = api("POST", f"/imports/{mp['batch_id']}/rollback", expect=409)
    C.status("批次内流水被修改后撤销返回 409", r, 409, "BATCH_MUTATED")
    detail = (safe_json(r) or {}).get("detail") or {}
    C.check("冲突清单包含被修改流水 ID", target["id"] in (detail.get("mutated_transaction_ids") or []), str(detail))
    # revert then rollback succeeds
    api("PUT", f"/transactions/{target['id']}", json={"amount_cents": target["amount_cents"]}, expect=200)
    r = api("POST", f"/imports/{mp['batch_id']}/rollback", expect=200)
    C.status("恢复原值后整批撤销成功", r, 200)
    C.eq("恢复后撤销删除 2 条", (safe_json(r) or {}).get("deleted_rows"), 2)

    deletion = (FIX / "mutation_delete.csv").read_bytes()
    r = upload("WECHAT", "mutation_delete.csv", deletion)
    dp = r.json()
    r = api("POST", f"/imports/{dp['batch_id']}/commit", json={"rows": commit_rows(dp, overrides={row["staging_id"]: {"account_id": wechat, "category_id": CATS["餐饮美食/午餐"]} for row in dp["rows"]})}, headers={"Idempotency-Key": "commit-delete"}, expect=200)
    C.status("提交删除保护测试批次", r, 200)
    imported_tx = api("GET", f"/transactions?import_batch_id={dp['batch_id']}&page_size=10", expect=200).json()["items"]
    C.eq("删除保护批次入库 2 条", len(imported_tx), 2)
    api("DELETE", f"/transactions/{imported_tx[0]['id']}", expect=204)
    r = api("POST", f"/imports/{dp['batch_id']}/rollback", expect=409)
    C.status("批次内流水被删除后撤销返回 409", r, 409, "BATCH_MUTATED")
    C.eq("删除后冲突清单报告实际剩余 1 条", ((safe_json(r) or {}).get("detail") or {}).get("actual_rows"), 1)
    # cleanup: remove the remaining tx and the dangling batch directly (test-only)
    api("DELETE", f"/transactions/{imported_tx[1]['id']}")
    with psycopg.connect(DB_DSN) as conn:
        conn.execute("DELETE FROM import_staging_rows WHERE batch_id = %s", (dp["batch_id"],))
        conn.execute("DELETE FROM import_batches WHERE id = %s", (dp["batch_id"],))
        conn.commit()

    # 7.4 preview lifecycle + validation failures
    small = (FIX / "small_commit.csv").read_bytes()
    r = upload("WECHAT", "small_commit.csv", small)
    sp = r.json()
    C.status("创建校验测试预览", r, 200)
    missing_rows = commit_rows(sp)
    missing_rows = [row for row in missing_rows if row["staging_id"] != sp["rows"][-1]["staging_id"]]
    r = api("POST", f"/imports/{sp['batch_id']}/commit", json={"rows": missing_rows}, headers={"Idempotency-Key": "commit-missing-rows"}, expect=422)
    C.status("缺少非重复暂存行返回 422 IMPORT_VALIDATION_FAILED", r, 422, "IMPORT_VALIDATION_FAILED")
    C.eq("校验失败时不写入任何流水", api("GET", f"/transactions?import_batch_id={sp['batch_id']}&page_size=10", expect=200).json()["total"], 0)
    bad_rows = commit_rows(sp, overrides={row["staging_id"]: {"account_id": 999999, "category_id": CATS["餐饮美食/午餐"]} for row in sp["rows"]})
    r = api("POST", f"/imports/{sp['batch_id']}/commit", json={"rows": bad_rows}, headers={"Idempotency-Key": "commit-bad-account"}, expect=422)
    C.status("提交不存在账户返回 422", r, 422, "IMPORT_VALIDATION_FAILED")
    bad_rows = commit_rows(sp, overrides={row["staging_id"]: {"account_id": wechat, "category_id": CATS["工资收入/工资"]} for row in sp["rows"]})
    r = api("POST", f"/imports/{sp['batch_id']}/commit", json={"rows": bad_rows}, headers={"Idempotency-Key": "commit-bad-category"}, expect=422)
    C.status("提交分类方向不匹配返回 422", r, 422, "IMPORT_VALIDATION_FAILED")
    dup_rows = commit_rows(sp)
    dup_rows.append(dict(dup_rows[0]))
    r = api("POST", f"/imports/{sp['batch_id']}/commit", json={"rows": dup_rows}, headers={"Idempotency-Key": "commit-dup-rows"}, expect=422)
    C.status("重复提交同一暂存行返回 422", r, 422, "IMPORT_VALIDATION_FAILED")
    r = api("POST", f"/imports/{sp['batch_id']}/commit", json={"rows": commit_rows(sp, overrides={row["staging_id"]: {"account_id": wechat, "category_id": CATS["餐饮美食/午餐"], "to_account_id": wechat} for row in sp["rows"]})}, headers={"Idempotency-Key": "commit-same-transfer"}, expect=422)
    C.status("转账双边账户相同返回 422", r, 422, "IMPORT_VALIDATION_FAILED")
    # correct commit after failures
    r = api("POST", f"/imports/{sp['batch_id']}/commit", json={"rows": commit_rows(sp, overrides={row["staging_id"]: {"account_id": wechat, "category_id": CATS["餐饮美食/午餐"]} for row in sp["rows"]})}, headers={"Idempotency-Key": "commit-small-ok"}, expect=200)
    C.status("修正后同一批次可正常入库", r, 200)
    C.eq("修正后入库 2 条", (safe_json(r) or {}).get("imported_rows"), 2)

    # abandon preview
    r = upload("WECHAT", "small_commit.csv", small.replace(b"SMALL001", b"SMALL101").replace(b"SMALL002", b"SMALL102"))
    vp = r.json()
    C.status("创建放弃预览批次", r, 200)
    r = api("DELETE", f"/imports/{vp['batch_id']}", expect=204)
    C.status("放弃预览返回 204", r, 204)
    r = api("POST", f"/imports/{vp['batch_id']}/commit", json={"rows": []}, headers={"Idempotency-Key": "commit-abandoned"}, expect=404)
    C.status("放弃后提交返回 404", r, 404, "NOT_FOUND")

    # expired preview
    r = upload("WECHAT", "small_commit.csv", small.replace(b"SMALL001", b"SMALL201").replace(b"SMALL002", b"SMALL202"))
    ep = r.json()
    with psycopg.connect(DB_DSN) as conn:
        conn.execute("UPDATE import_batches SET expires_at = NOW() - INTERVAL '1 second' WHERE id = %s", (ep["batch_id"],))
        conn.commit()
    r = api("POST", f"/imports/{ep['batch_id']}/commit", json={"rows": commit_rows(ep, overrides={row["staging_id"]: {"account_id": wechat, "category_id": CATS["餐饮美食/午餐"]} for row in ep["rows"]})}, headers={"Idempotency-Key": "commit-expired"}, expect=410)
    C.status("过期预览提交返回 410 PREVIEW_EXPIRED", r, 410, "PREVIEW_EXPIRED")
    api("DELETE", f"/imports/{ep['batch_id']}")

    # 7.5 resource limits
    large = b"x" * (10 * 1024 * 1024 + 1)
    r = upload("WECHAT", "large.csv", large)
    C.status("超过 10 MB 返回 413 FILE_TOO_LARGE", r, 413, "FILE_TOO_LARGE")
    r = upload("WECHAT", "too_many_rows.csv", (FIX / "too_many_rows.csv").read_bytes())
    C.status("超过 10,000 行返回 422 TOO_MANY_ROWS", r, 422, "TOO_MANY_ROWS")
    r = upload("WECHAT", "too_many_cells.csv", (FIX / "too_many_cells.csv").read_bytes())
    C.status("超过 300,000 单元格返回 422 TOO_MANY_CELLS", r, 422, "TOO_MANY_CELLS")
    r = upload("WECHAT", "missing_columns.csv", (FIX / "missing_columns.csv").read_bytes())
    C.status("缺少必需列返回 400 MISSING_REQUIRED_COLUMNS", r, 400, "MISSING_REQUIRED_COLUMNS")
    r = upload("WECHAT", "invalid_precision.csv", (FIX / "invalid_precision.csv").read_bytes())
    C.status("金额超过两位小数返回 400 INVALID_AMOUNT_PRECISION", r, 400, "INVALID_AMOUNT_PRECISION")
    r = upload("WECHAT", "bill.xls", b"whatever")
    C.status("微信不支持 .xls 格式返回 422", r, 422, "VALIDATION_ERROR")
    r = upload("ALIPAY", "bill.xlsx", (FIX / "wechat_2026_12.xlsx").read_bytes())
    C.status("支付宝不支持 .xlsx 格式返回 422", r, 422, "VALIDATION_ERROR")
    r = upload("FOO", "bill.csv", small)
    C.status("非法来源返回 422", r, 422, "VALIDATION_ERROR")
    r = api("POST", "/imports/999999/commit", json={"rows": []}, headers={"Idempotency-Key": "commit-unknown"}, expect=404)
    C.status("提交不存在批次返回 404", r, 404, "NOT_FOUND")
    r = api("POST", f"/imports/{sp['batch_id']}/commit", json={"rows": []}, headers={"Idempotency-Key": "commit-committed"}, expect=409)
    C.status("重复提交已入库批次返回 409", r, 409, "BATCH_ALREADY_COMMITTED")

    # 7.6 batches list
    r = api("GET", "/imports/batches", expect=200)
    batches = r.json()["items"]
    C.check("批次历史只含已提交/已撤销批次", all(x["status"] in {"COMMITTED", "ROLLED_BACK"} for x in batches), "")
    C.check("批次历史包含已撤销批次", any(x["status"] == "ROLLED_BACK" for x in batches), "")

    # 7.7 leave one committed batch for UI history
    final_content = (FIX / "final_wechat.csv").read_bytes()
    r = upload("WECHAT", "final_wechat.csv", final_content)
    fp = r.json()
    C.status("创建供 UI 使用的最终微信批次", r, 200)
    overrides3 = {row["staging_id"]: {"account_id": wechat, "category_id": CATS["餐饮美食/午餐"]} for row in fp["rows"]}
    r = api("POST", f"/imports/{fp['batch_id']}/commit", json={"rows": commit_rows(fp, overrides=overrides3), "pay_method_mappings": [{"raw_pay_method": "微信零钱", "account_id": wechat, "remember": True}]}, headers={"Idempotency-Key": "commit-final"}, expect=200)
    C.status("供 UI 使用的批次入库成功", r, 200)
    C.eq("供 UI 使用的批次入库 2 条", (safe_json(r) or {}).get("imported_rows"), 2)
    ledger_check("最终导入后")


# ---------------------------------------------------------------------------
# 8. Cross-tenant isolation
# ---------------------------------------------------------------------------
def test_tenant_isolation() -> None:
    print("\n=== 8. 多租户隔离 ===", flush=True)
    env = dict(os.environ)
    env.update(
        DATABASE_URL="postgresql+psycopg://bookkeeping:bookkeeping@127.0.0.1:15432/bookkeeping_qa",
        JWT_SECRET=JWT_SECRET,
        TZ="Asia/Shanghai",
    )
    subprocess.run(
        [str(PYTHON), "-m", "app.cli", "seed-user", "qa_other", "QaOtherPass!2026"],
        cwd=ROOT / "backend",
        env=env,
        capture_output=True,
        text=True,
    )
    r = api("POST", "/auth/login", json={"username": "qa_other", "password": "QaOtherPass!2026"}, token=None, expect=200)
    C.status("第二用户登录成功", r, 200)
    other_token = r.json()["access_token"]
    C.eq("第二用户账户列表为空", api("GET", "/accounts", token=other_token).json()["items"], [])
    C.eq("第二用户流水列表为空", api("GET", "/transactions", token=other_token).json()["total"], 0)
    C.eq("第二用户统计为空", api("GET", "/stats/monthly?month=2026-12", token=other_token).json()["net_expense_cents"], 0)
    C.eq("第二用户批历史为空", api("GET", "/imports/batches", token=other_token).json()["items"], [])

    r = api("PUT", f"/transactions/{TX_IDS['dec_meituan']}", token=other_token, json={"amount_cents": 1}, expect=404)
    C.status("跨用户编辑流水返回 404", r, 404, "NOT_FOUND")
    r = api("DELETE", f"/transactions/{TX_IDS['dec_meituan']}", token=other_token, expect=404)
    C.status("跨用户删除流水返回 404", r, 404, "NOT_FOUND")
    r = api("POST", "/transactions", token=other_token, json={
        "tx_type": "EXPENSE", "amount_cents": 100, "account_id": ACCOUNTS["微信零钱"]["id"],
        "to_account_id": None, "category_id": CATS["餐饮美食/午餐"],
        "occurred_at": "2026-12-09T11:00:00+08:00", "merchant": "", "note": "",
    }, headers={"Idempotency-Key": "cross-tenant"})
    C.status("跨用户引用账户记账返回 404", r, 404, "NOT_FOUND")
    r = api("PUT", "/budgets", token=other_token, json={"month": "2026-12", "category_l1_id": CATS["餐饮美食"], "amount_cents": 100}, expect=404)
    C.status("跨用户设置分类预算返回 404", r, 404, "NOT_FOUND")
    r = api("PATCH", f"/accounts/{ACCOUNTS['支付宝余额']['id']}", token=other_token, json={"name": "劫持"}, expect=404)
    C.status("跨用户编辑账户返回 404", r, 404, "NOT_FOUND")
    r = api("PATCH", f"/categories/{CATS['餐饮美食']}", token=other_token, json={"name": "劫持"}, expect=404)
    C.status("跨用户编辑分类返回 404", r, 404, "NOT_FOUND")


# ---------------------------------------------------------------------------
def main() -> int:
    print("API:", BASE)
    test_health_and_auth()
    test_accounts()
    test_categories()
    test_transactions()
    test_stats()
    test_budgets()
    test_imports()
    test_tenant_isolation()
    summary = C.summary()
    summary["base_url"] = BASE
    summary["finished_at"] = datetime.now(timezone.utc).isoformat()
    (REPORT / "api_e2e.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n===== API E2E: {summary['passed']}/{summary['total']} passed, {summary['failed']} failed =====", flush=True)
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
