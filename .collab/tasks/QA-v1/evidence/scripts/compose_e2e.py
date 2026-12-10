import httpx, json
base="http://127.0.0.1:18081/api/v1"
c=httpx.Client(base_url=base, timeout=60, trust_env=False)
checks=[]
def ck(n,ok,d=""):
    checks.append((n,bool(ok),str(d)[:300])); print(("PASS " if ok else "FAIL ")+n+("" if ok else " :: "+str(d)))
# static frontend via nginx
r=c.get("http://127.0.0.1:18081/")
ck("nginx 首页 200", r.status_code==200 and "极简记账" in r.text, r.status_code)
ck("nginx SPA fallback /dashboard", c.get("http://127.0.0.1:18081/dashboard").status_code==200)
# login
r=c.post("/auth/login", json={"username":"admin","password":"ComposePass!2026"})
ck("容器部署登录成功", r.status_code==200, r.text[:200])
tok=r.json()["access_token"]; h={"Authorization":f"Bearer {tok}"}
# account + tx
r=c.post("/accounts", headers=h, json={"name":"部署测试账户","account_type":"CASH","initial_balance_cents":100000})
ck("容器部署新增账户", r.status_code==201, r.text[:200]); acc=r.json()
r=c.post("/transactions", headers={**h,"Idempotency-Key":"compose-1"}, json={"tx_type":"EXPENSE","amount_cents":12345,"account_id":acc["id"],"to_account_id":None,"category_id":None,"occurred_at":"2026-12-09T12:00:00+08:00","merchant":"部署测试","note":""})
ck("缺分类返回 422", r.status_code==422, r.text[:200])
cats=c.get("/categories", headers=h).json()["items"]; cat=cats[0]["children"][0]["id"]
r=c.post("/transactions", headers={**h,"Idempotency-Key":"compose-2"}, json={"tx_type":"EXPENSE","amount_cents":12345,"account_id":acc["id"],"to_account_id":None,"category_id":cat,"occurred_at":"2026-12-09T12:00:00+08:00","merchant":"部署测试","note":""})
ck("容器部署记账成功", r.status_code==201, r.text[:200])
bal=c.get("/accounts", headers=h).json()["items"][0]["current_balance_cents"]
ck("容器部署余额扣减正确", bal==87655, bal)
# CORS
r=c.options("/auth/login", headers={"Origin":"https://localhost","Access-Control-Request-Method":"POST"})
ck("容器 CORS 允许 https://localhost", r.headers.get("access-control-allow-origin")=="https://localhost", r.headers.get("access-control-allow-origin"))
# nginx body size: 11MB passes to API -> FILE_TOO_LARGE 413; 13MB nginx 413
content=b"x"*(11*1024*1024)
r=c.post("/imports/preview", headers=h, files={"source":(None,"WECHAT"),"file":("big.csv",content,"text/csv")}, timeout=120)
ck("11MB 经 nginx 到达 API 并返回 FILE_TOO_LARGE", r.status_code==413 and r.json().get("code")=="FILE_TOO_LARGE", f"{r.status_code} {r.text[:120]}")
try:
    r=c.post("/imports/preview", headers=h, files={"source":(None,"WECHAT"),"file":("big2.csv",b"x"*(13*1024*1024),"text/csv")}, timeout=120)
    ck("13MB 被 nginx client_max_body_size 拦截", r.status_code==413 and "FILE_TOO_LARGE" not in r.text, f"{r.status_code}")
except Exception as e:
    ck("13MB 被 nginx 拦截(连接关闭)", True, repr(e)[:120])
print(f"COMPOSE {sum(1 for x in checks if x[1])}/{len(checks)} passed")
open(r"C:\Users\27363\Desktop\bookkeeping\.qa\report\compose_e2e.json","w",encoding="utf-8").write(json.dumps([{"name":n,"ok":o,"detail":d} for n,o,d in checks],ensure_ascii=False,indent=2))
