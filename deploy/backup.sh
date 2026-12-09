#!/usr/bin/env bash
set -euo pipefail
umask 077

# 每日 03:00 (UTC+8) 定时备份与过期清理脚本
# Crontab 示例: 0 3 * * * /path/to/bookkeeping/deploy/backup.sh >> /var/log/bk-backup.log 2>&1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "${SCRIPT_DIR}/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  source "${SCRIPT_DIR}/.env"
  set +a
fi

POSTGRES_USER="${POSTGRES_USER:-bookkeeping}"
POSTGRES_DB="${POSTGRES_DB:-bookkeeping}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/bookkeeping}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
STAMP="$(TZ=Asia/Shanghai date +%F_%H%M%S)"
if [ -n "${BACKUP_GPG_RECIPIENT:-}" ]; then
  OUT_FILE="${BACKUP_DIR}/bk_${STAMP}.dump.gz.gpg"
else
  OUT_FILE="${BACKUP_DIR}/bk_${STAMP}.dump.gz"
fi

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

echo "[$(TZ=Asia/Shanghai date --iso-8601=seconds)] Starting PostgreSQL backup -> ${OUT_FILE}"
if [ -n "${BACKUP_GPG_RECIPIENT:-}" ]; then
  docker exec bk-postgres pg_dump -U "${POSTGRES_USER}" -Fc "${POSTGRES_DB}" \
    | gzip -9 \
    | gpg --batch --yes --trust-model always --encrypt --recipient "${BACKUP_GPG_RECIPIENT}" -o "${OUT_FILE}"
else
  docker exec bk-postgres pg_dump -U "${POSTGRES_USER}" -Fc "${POSTGRES_DB}" | gzip -9 > "${OUT_FILE}"
fi

if [ ! -s "${OUT_FILE}" ]; then
  echo "ERROR: Backup file is empty: ${OUT_FILE}" >&2
  rm -f "${OUT_FILE}"
  exit 1
fi
chmod 600 "${OUT_FILE}"

echo "[$(TZ=Asia/Shanghai date --iso-8601=seconds)] Cleaning backups older than ${RETENTION_DAYS} days"
find "${BACKUP_DIR}" -type f -name 'bk_*.dump.gz*' -mtime "+${RETENTION_DAYS}" -delete

echo "[$(TZ=Asia/Shanghai date --iso-8601=seconds)] Cleaning expired idempotency keys and preview batches"
docker exec bk-backend python -m app.cli cleanup-expired

if [ "${VERIFY_RESTORE:-0}" = "1" ]; then
  "${SCRIPT_DIR}/verify-restore.sh" "${OUT_FILE}"
fi

echo "[$(TZ=Asia/Shanghai date --iso-8601=seconds)] Backup completed: ${OUT_FILE}"
