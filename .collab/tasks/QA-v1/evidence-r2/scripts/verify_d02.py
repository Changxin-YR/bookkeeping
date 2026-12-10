import httpx, json
base="http://127.0.0.1:18001/api/v1"
c=httpx.Client(base_url=base, timeout=60, trust_env=False)
tok=c.post("/auth/login", json={"username":"qa_admin","password":"QaPassw0rd!2026"}).json()["access_token"]
h={"Authorization":f"Bearer {tok}"}
checks=[]
def ck(n,ok,d=""):
    checks.append({"name":n,"ok":bool(ok),"detail":str(d)[:400]}); print(("PASS " if ok else "FAIL ")+n+("" if ok else " :: "+str(d)))
cats=c.get("/categories?include_archived=true", headers=h).json()["items"]
med=next(x for x in cats if x["name"]=="医疗健康")
child=next(x for x in med["children"] if x["name"]=="医疗")
ck("前置：医疗健康已停用、子分类医疗启用", med["is_archived"] and not child["is_archived"], f'{med["is_archived"]} {child["is_archived"]}')
accts=c.get("/accounts", headers=h).json()["items"]; wechat=next(a for a in accts if a["name"]=="微信零钱")
food=next(x for x in cats if x["name"]=="餐饮美食"); food_child=next(x for x in food["children"] if x["name"]=="外卖")
header="交易时间,收/支,金额(元),当前状态,交易单号,交易对方,支付方式,交易类型,商品说明\n"
def upload(name, row):
    content=(header+row).encode()
    r=c.post("/imports/preview", headers=h, files={"source":(None,"WECHAT"),"file":(name,content,"text/csv")})
    ck(f"预览 {name} 成功", r.status_code==200, r.text[:200])
    return r.json()
# archived parent
p=upload("arch_fixed.csv","2026-12-09 17:00:00,支出,25.00,支付成功,ARCHFIX001,益丰大药房,微信零钱,医疗健康,感冒药\n")
row=p["rows"][0]
ck("D-02：预览不再建议归档父分类的子分类", row["suggested_category_id"] is None, row)
ck("D-02：归档父分类行标记 UNCONFIRMED", row["match_source"]=="UNCONFIRMED", row["match_source"])
payload={"rows":[{"staging_id":row["staging_id"],"include":True,"account_id":wechat["id"],"to_account_id":None,"category_id":food_child["id"],"note":"","remember_merchant":False,"remember_transfer":False}]}
r=c.post(f"/imports/{p['batch_id']}/commit", headers={**h,"Idempotency-Key":"d02-fixed-commit"}, json=payload)
ck("D-02：手动选择有效分类后可正常入库", r.status_code==200 and r.json()["imported_rows"]==1, r.text[:300])
if r.status_code==200:
    rb=c.post(f"/imports/{p['batch_id']}/rollback", headers=h)
    ck("D-02：测试批次可撤销清理", rb.status_code==200, rb.text[:200])
# normal keyword mapping still works
p2=upload("normal_fixed.csv","2026-12-09 17:10:00,支出,28.00,支付成功,NORMALFIX001,美团外卖,微信零钱,商户消费,午餐\n")
row2=p2["rows"][0]
ck("修复未破坏关键词归类（美团->外卖）", row2["suggested_category_id"]==food_child["id"] and row2["match_source"]=="KEYWORD_RULE", row2)
c.delete(f"/imports/{p2['batch_id']}", headers=h)
out={"checks":checks,"passed":sum(1 for x in checks if x["ok"]),"total":len(checks)}
open(r"C:\Users\27363\Desktop\bookkeeping\.qa\report\d02_fixed.json","w",encoding="utf-8").write(json.dumps(out,ensure_ascii=False,indent=2))
print(f'D-02 {out["passed"]}/{out["total"]} passed')
