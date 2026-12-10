import httpx, json
base="http://127.0.0.1:18001/api/v1"
c=httpx.Client(base_url=base, timeout=30, trust_env=False)
tok=c.post("/auth/login", json={"username":"qa_admin","password":"QaPassw0rd!2026"}).json()["access_token"]
h={"Authorization":f"Bearer {tok}"}
txs=c.get("/transactions", params={"month":"2026-12","page_size":500}, headers=h).json()["items"]
seen={}
for t in txs:
    if t["tx_type"] not in seen: seen[t["tx_type"]]=t
for typ, t in seen.items():
    r=c.get(f"/transactions/{t['id']}", headers=h)
    body=r.json()
    print(typ, t["id"], r.status_code, "cat=", body.get("category_id"), "to=", body.get("to_account_id"), "refund_of=", body.get("refund_of_transaction_id"), "archived=", body.get("category_is_archived"))
out={"types":{k:{"id":v["id"],"status":c.get(f"/transactions/{v['id']}",headers=h).status_code} for k,v in seen.items()}}
open(r"C:\Users\27363\Desktop\bookkeeping\.qa\report\get_single_types.json","w",encoding="utf-8").write(json.dumps(out,ensure_ascii=False,indent=2))
