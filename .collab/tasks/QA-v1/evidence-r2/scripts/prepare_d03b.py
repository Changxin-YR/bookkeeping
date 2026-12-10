import httpx, json, concurrent.futures
base="http://127.0.0.1:18001/api/v1"
c=httpx.Client(base_url=base, timeout=60, trust_env=False)
tok=c.post("/auth/login", json={"username":"qa_admin","password":"QaPassw0rd!2026"}).json()["access_token"]
h={"Authorization":f"Bearer {tok}"}
# delete Jan batch
items=c.get("/transactions", params={"keyword":"D03压力测试","page_size":1000}, headers=h).json()["items"]
def dele(tx): return c.delete(f"/transactions/{tx['id']}", headers=h).status_code
with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
    ds=list(ex.map(dele, items))
print("deleted", len(ds), ds.count(204))
cats=c.get("/categories", headers=h).json()["items"]; food=next(x for x in cats if x["name"]=="餐饮美食"); lunch=next(x for x in food["children"] if x["name"]=="午餐")
acc=next(a for a in c.get("/accounts", headers=h).json()["items"] if a["name"]=="现金钱包")
def create(i):
    r=c.post("/transactions", headers={**h,"Idempotency-Key":f"d03-load-dec-{i}"}, json={"tx_type":"EXPENSE","amount_cents":100,"account_id":acc["id"],"to_account_id":None,"category_id":lunch["id"],"occurred_at":"2026-12-09T22:00:00+08:00","merchant":"D03压力测试","note":""})
    return r.status_code
with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
    statuses=list(ex.map(create, range(201)))
print("created", statuses.count(201), "fail", [s for s in statuses if s!=201][:5])
baseline=c.get("/transactions", params={"keyword":"历史基线","page_size":5}, headers=h).json()["items"][0]
first200=c.get("/transactions", params={"page":1,"page_size":200}, headers=h).json()["items"]
in200=any(x["id"]==baseline["id"] for x in first200)
total=c.get("/transactions", params={"page_size":1}, headers=h).json()["total"]
print("baseline", baseline["id"], "total", total, "in_latest200", in200)
r=c.get(f"/transactions/{baseline['id']}", headers=h)
print("GET single", r.status_code, r.json()["amount_cents"])
open(r"C:\Users\27363\Desktop\bookkeeping\.qa\report\d03_setup.json","w",encoding="utf-8").write(json.dumps({"baseline_id":baseline["id"],"total":total,"in_latest200":in200,"get_single":r.status_code},ensure_ascii=False,indent=2))
