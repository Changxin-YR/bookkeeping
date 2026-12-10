$ErrorActionPreference = 'Stop'
$root = 'C:\Users\27363\Desktop\bookkeeping'
$pidFile = Join-Path $root '.qa\api.pid'
if (Test-Path $pidFile) {
  $apiPid = [int](Get-Content $pidFile)
  Stop-Process -Id $apiPid -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 1
}
docker exec bookkeeping-pg16-t003 psql -U bookkeeping -d postgres -c "DROP DATABASE IF EXISTS bookkeeping_qa WITH (FORCE);" | Out-Null
docker exec bookkeeping-pg16-t003 psql -U bookkeeping -d postgres -c "CREATE DATABASE bookkeeping_qa;" | Out-Null
docker cp (Join-Path $root '.qa\api_state.dump') bookkeeping-pg16-t003:/tmp/api_state.dump | Out-Null
docker exec bookkeeping-pg16-t003 pg_restore -U bookkeeping -d bookkeeping_qa --no-owner /tmp/api_state.dump
if ($LASTEXITCODE -ne 0) { throw "pg_restore failed: $LASTEXITCODE" }
$env:DATABASE_URL = 'postgresql+psycopg://bookkeeping:bookkeeping@127.0.0.1:15432/bookkeeping_qa'
$env:JWT_SECRET = 'qa-secret-for-bookkeeping-must-be-at-least-32-chars'
$env:TZ = 'Asia/Shanghai'
$env:CORS_ALLOW_ORIGINS = 'http://127.0.0.1:8720,http://localhost:8720,https://localhost,capacitor://localhost'
$p = Start-Process -FilePath (Join-Path $root 'backend\.venv\Scripts\python.exe') -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','18001','--log-level','info' -WorkingDirectory (Join-Path $root 'backend') -RedirectStandardOutput (Join-Path $root '.qa\api.log') -RedirectStandardError (Join-Path $root '.qa\api.err.log') -PassThru -WindowStyle Hidden
$p.Id | Set-Content $pidFile
Start-Sleep -Seconds 3
(Invoke-WebRequest -Uri 'http://127.0.0.1:18001/api/v1/health' -UseBasicParsing).Content
