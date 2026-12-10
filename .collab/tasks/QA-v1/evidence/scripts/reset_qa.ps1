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
$env:DATABASE_URL = 'postgresql+psycopg://bookkeeping:bookkeeping@127.0.0.1:15432/bookkeeping_qa'
$env:JWT_SECRET = 'qa-secret-for-bookkeeping-must-be-at-least-32-chars'
$env:TZ = 'Asia/Shanghai'
$env:CORS_ALLOW_ORIGINS = 'http://127.0.0.1:8720,http://localhost:8720,https://localhost,capacitor://localhost'
Push-Location (Join-Path $root 'backend')
try {
  & .\.venv\Scripts\python.exe -m alembic upgrade head 2>&1 | Select-Object -Last 2
  & .\.venv\Scripts\python.exe -m app.cli seed-user qa_admin 'QaPassw0rd!2026' 2>&1
  & .\.venv\Scripts\python.exe -m app.cli seed-defaults --username qa_admin 2>&1 | Select-Object -Last 1
} finally {
  Pop-Location
}
$p = Start-Process -FilePath (Join-Path $root 'backend\.venv\Scripts\python.exe') -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','18001','--log-level','info' -WorkingDirectory (Join-Path $root 'backend') -RedirectStandardOutput (Join-Path $root '.qa\api.log') -RedirectStandardError (Join-Path $root '.qa\api.err.log') -PassThru -WindowStyle Hidden
$p.Id | Set-Content $pidFile
Start-Sleep -Seconds 3
(Invoke-WebRequest -Uri 'http://127.0.0.1:18001/api/v1/health' -UseBasicParsing).Content
