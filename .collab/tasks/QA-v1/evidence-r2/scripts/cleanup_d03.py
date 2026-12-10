import httpx, concurrent.futures, json
base="http://127.0.0.1:18001/api/v1"
c=httpx.Client(base_url=base, timeout=60, trust_env=False)
tok=c.post("/auth/login", json={"username":"qa_admin","password":"QaPassw0rd!2026"}).json()["access_token"]
h={"Authorization":f"Bearer {tok}"}
items=c.get("/transactions", params={"keyword":"D03压力测试","page_size":1000}, headers=h).json()["items"]
def dele(tx): return c.delete(f"/transactions/{tx['id']}", headers=h).status_code
with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
    ds=list(ex.map(dele, items))
print("deleted", len(ds), "ok", ds.count(204), "remaining", c.get("/transactions", params={"keyword":"D03压力测试","page_size":1}, headers=h).json()["total"])
print("total now", c.get("/transactions", params={"page_size":1}, headers=h).json()["total"])
