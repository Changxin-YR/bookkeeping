import httpx, json
base="http://127.0.0.1:18001/api/v1"
c=httpx.Client(base_url=base, timeout=30, trust_env=False)
tok=c.post("/auth/login", json={"username":"qa_admin","password":"QaPassw0rd!2026"}).json()["access_token"]
h={"Authorization":f"Bearer {tok}"}
cats=c.get("/categories?include_archived=true", headers=h).json()["items"]
med=[x for x in cats if x["name"]=="医疗健康"][0]
accs=c.get("/accounts", headers=h).json()["items"]; wechat=[a for a in accs if a["name"]=="微信零钱"][0]
content="交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商品说明\n2026-12-09 16:00:00,支出,25.00,支付成功,ARCHTEST002,益丰大药房,微信零钱,医疗健康,感冒药\n".encode()
r=c.post("/imports/preview", headers=h, files={"source":(None,"WECHAT"),"file":("arch.csv",content,"text/csv")})
p=r.json(); row=p["rows"][0]
result={
 "archived_l1":{"id":med["id"],"name":med["name"],"is_archived":med["is_archived"]},
 "active_child":{"id":row["suggested_category_id"],"name":next(ch["name"] for ch in med["children"] if ch["id"]==row["suggested_category_id"]),"is_archived":next(ch["is_archived"] for ch in med["children"] if ch["id"]==row["suggested_category_id"])},
 "preview_match_source":row["match_source"],
 "preview_suggested_category_id":row["suggested_category_id"],
}
commit=c.post(f"/imports/{p['batch_id']}/commit", headers={**h,"Idempotency-Key":"arch-bug-test-2"}, json={"rows":[{"staging_id":row["staging_id"],"include":True,"account_id":wechat["id"],"to_account_id":None,"category_id":row["suggested_category_id"],"note":"","remember_merchant":False,"remember_transfer":False}]})
result["commit_status"]=commit.status_code
result["commit_error"]=commit.json()
c.delete(f"/imports/{p['batch_id']}", headers=h)
print(json.dumps(result, ensure_ascii=False, indent=2))
open(r"C:\Users\27363\Desktop\bookkeeping\.qa\report\archived_parent_bug.json","w",encoding="utf-8").write(json.dumps(result,ensure_ascii=False,indent=2))
