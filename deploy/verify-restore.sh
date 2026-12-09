#!/usr/bin/env bash
set -euo pipefail

# 恢复冒烟演练脚本：创建隔离临时库 bk_restore_verify -> pg_restore -> 校验核心表可读 -> 自动销毁临时库
# 用法: ./deploy/verify-restore.sh /path/to/bk_YYYY-MM-DD.dump.gz

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup.dump.gz>" >&2
  exit 2
fi

BACKUP_FILE="$1"
if [ ! -s "${BACKUP_FILE}" ]; then
  echo "ERROR: Backup file missing or empty: ${BACKUP_FILE}" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "${SCRIPT_DIR}/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "${SCRIPT_DIR}/.env"
  set +a
fi

POSTGRES_USER="${POSTGRES_USER:-bookkeeping}"
VERIFY_DB="bk_restore_verify"

cleanup() {
  docker exec bk-postgres psql -U "${POSTGRES_USER}" -d postgres -v ON_ERROR_STOP=1 \
    -c "DROP DATABASE IF EXISTS ${VERIFY_DB} WITH (FORCE);" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "Creating isolated restore database: ${VERIFY_DB}"
docker exec bk-postgres psql -U "${POSTGRES_USER}" -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS ${VERIFY_DB} WITH (FORCE);" \
  -c "CREATE DATABASE ${VERIFY_DB};"

echo "Restoring ${BACKUP_FILE} into ${VERIFY_DB}..."
if [[ "${BACKUP_FILE}" == *.gpg ]]; then
  gpg --batch --decrypt "${BACKUP_FILE}" | gunzip -c | docker exec -i bk-postgres pg_restore \
    --exit-on-error \
    --no-owner \
    -U "${POSTGRES_USER}" \
    -d "${VERIFY_DB}"
else
  gunzip -c "${BACKUP_FILE}" | docker exec -i bk-postgres pg_restore \
    --exit-on-error \
    --no-owner \
    -U "${POSTGRES_USER}" \
    -d "${VERIFY_DB}"
fi

echo "Verifying core tables readability..."
docker exec bk-postgres psql -U "${POSTGRES_USER}" -d "${VERIFY_DB}" -v ON_ERROR_STOP=1 -c "
  SELECT
    (SELECT COUNT(*) FROM users) AS users_count,
    (SELECT COUNT(*) FROM accounts) AS accounts_count,
    (SELECT COUNT(*) FROM transactions) AS transactions_count;
"

echo "Restore smoke test PASSED for ${BACKUP_FILE}"
