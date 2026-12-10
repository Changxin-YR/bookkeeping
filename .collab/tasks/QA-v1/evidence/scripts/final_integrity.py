import httpx, json
from collections import defaultdict
base="http://127.0.0.1:18001/api/v1"
c=httpx.Client(base_url=base, timeout=60, trust_env=False)
tok=c.post("/auth/login", json={"username":"qa_admin","password":"QaPassw0rd!2026"}).json()["access_token"]
h={"Authorization":f"Bearer {tok}"}
checks=[]
def ck(name, ok, detail=""):
    checks.append({"name":name,"ok":bool(ok),"detail":str(detail)[:500]})
    print(("PASS " if ok else "FAIL ")+name+("" if ok else " :: "+str(detail)))
acc=c.get("/accounts?include_archived=true", headers=h).json()
tx=c.get("/transactions?page=1&page_size=1000", headers=h).json()
d=defaultdict(int)
for t in tx["items"]:
    a=t["amount_cents"]
    if t["tx_type"]=="EXPENSE": d[t["account_id"]]-=a
    elif t["tx_type"] in ("INCOME","REFUND"): d[t["account_id"]]+=a
    else:
        d[t["account_id"]]-=a; d[t["to_account_id"]]+=a
for x in acc["items"]:
    expected=x["initial_balance_cents"]+d[x["id"]]
    ck(f"余额恒等式 {x['name']}", x["current_balance_cents"]==expected, f"{x['current_balance_cents']} vs {expected}")
ck("总资产=账户余额之和", acc["total_balance_cents"]==sum(x["current_balance_cents"] for x in acc["items"]))
ck("启用资产=启用账户余额之和", acc["active_balance_cents"]==sum(x["current_balance_cents"] for x in acc["items"] if not x["is_archived"]))
for month in ("2026-08","2026-09","2026-10","2026-11","2026-12","2027-01","2027-03"):
    s=c.get("/stats/monthly", params={"month":month}, headers=h).json()
    t=c.get("/transactions", params={"month":month,"page_size":1000}, headers=h).json()
    ck(f"{month} 三数相等(净支出)", s["net_expense_cents"]==sum(x["net_expense_cents"] for x in s["categories"])==t["scope_net_expense_cents"], f'{s["net_expense_cents"]} {sum(x["net_expense_cents"] for x in s["categories"])} {t["scope_net_expense_cents"]}')
    ck(f"{month} 收入一致", s["income_cents"]==t["scope_income_cents"], f'{s["income_cents"]} {t["scope_income_cents"]}')
    ck(f"{month} 结余公式", s["balance_cents"]==s["income_cents"]-s["net_expense_cents"])
    ck(f"{month} 无 NaN", all(isinstance(v,(int,float)) and v==v for v in [s["net_expense_cents"],s["income_cents"],s["balance_cents"]]))
b=c.get("/budgets", params={"month":"2026-12"}, headers=h).json()
s=c.get("/stats/monthly", params={"month":"2026-12"}, headers=h).json()
ck("预算总消耗==月度净支出", b["total"]["spent_cents"]==s["net_expense_cents"], f'{b["total"]["spent_cents"]} vs {s["net_expense_cents"]}')
for item in b["categories"]:
    cur=next((x for x in s["categories"] if x["category_l1_id"]==item["category_l1_id"]), None)
    spent=cur["net_expense_cents"] if cur else 0
    ck(f"预算分类消耗一致 {item['category_l1_name']}", item["spent_cents"]==spent, f'{item["spent_cents"]} vs {spent}')
    if item["budget_cents"] is not None:
        expect="OVER" if spent>=item["budget_cents"] else ("WARNING" if spent*100>=item["budget_cents"]*80 else "NORMAL")
        ck(f"预算状态计算 {item['category_l1_name']}", item["status"]==expect, f'{item["status"]} vs {expect} spent={spent} budget={item["budget_cents"]}')
batches=c.get("/imports/batches", headers=h).json()["items"]
ck("无 PREVIEW 批次残留", all(x["status"] in ("COMMITTED","ROLLED_BACK") for x in batches), [x["status"] for x in batches])
for x in batches:
    rows=c.get("/transactions", params={"import_batch_id":x["batch_id"],"page_size":1000}, headers=h).json()["total"]
    if x["status"]=="ROLLED_BACK": ck(f"批次{x['batch_id']} 撤销后无流水", rows==0, rows)
    else: ck(f"批次{x['batch_id']} 流水数==入库数", rows==x["imported_rows"], f"{rows} vs {x['imported_rows']}")
bad=[]
for t in tx["items"]:
    if t["tx_type"]=="TRANSFER":
        if t["category_id"] is not None or t["to_account_id"] is None or t["to_account_id"]==t["account_id"]: bad.append(t["id"])
    else:
        if t["category_id"] is None or t["to_account_id"] is not None: bad.append(t["id"])
ck("流水形状不变量", not bad, bad[:10])
ck("金额均为正整数分", all(isinstance(t["amount_cents"],int) and t["amount_cents"]>0 for t in tx["items"]))
ext=[t.get("external_tx_id") for t in tx["items"] if t.get("external_tx_id")]
ck("导入外部单号无重复", len(ext)==len(set(ext)))
summary={"total":len(checks),"passed":sum(1 for x in checks if x["ok"]),"failed":sum(1 for x in checks if not x["ok"]),"checks":checks}
open(r"C:\Users\27363\Desktop\bookkeeping\.qa\report\integrity.json","w",encoding="utf-8").write(json.dumps(summary,ensure_ascii=False,indent=2))
print(f"INTEGRITY {summary['passed']}/{summary['total']} passed, {summary['failed']} failed")
