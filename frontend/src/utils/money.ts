const POSITIVE_YUAN_REGEX = /^\d+(\.\d{1,2})?$/;

/**
 * Parse a positive yuan string (up to 2 decimal places) into exact integer cents.
 * Never uses floating-point arithmetic.
 */
export function parseYuanToCents(raw: string): number | null {
  const cleaned = raw.trim().replace(/[¥￥,\s]/g, "");
  if (!cleaned || !POSITIVE_YUAN_REGEX.test(cleaned)) {
    return null;
  }
  const [wholePart, fracPart = ""] = cleaned.split(".");
  const paddedFrac = (fracPart + "00").slice(0, 2);
  const cents = Number.parseInt(wholePart, 10) * 100 + Number.parseInt(paddedFrac, 10);
  if (!Number.isSafeInteger(cents) || cents <= 0) {
    return null;
  }
  return cents;
}

/**
 * Parse an integer-cent string that may be zero or negative (for account initial balance).
 */
export function parseSignedYuanToCents(raw: string): number | null {
  const cleaned = raw.trim().replace(/[¥￥,\s]/g, "");
  if (!cleaned) {
    return 0;
  }
  const negative = cleaned.startsWith("-");
  const unsigned = negative ? cleaned.slice(1) : cleaned;
  if (!POSITIVE_YUAN_REGEX.test(unsigned)) {
    return null;
  }
  const [wholePart, fracPart = ""] = unsigned.split(".");
  const paddedFrac = (fracPart + "00").slice(0, 2);
  const absCents = Number.parseInt(wholePart, 10) * 100 + Number.parseInt(paddedFrac, 10);
  if (!Number.isSafeInteger(absCents)) {
    return null;
  }
  return negative ? -absCents : absCents;
}

/**
 * Format integer cents to plain decimal yuan string without symbol, e.g. 1234 -> "12.34".
 */
export function centsToYuanInput(cents: number): string {
  const negative = cents < 0;
  const abs = Math.abs(Math.trunc(cents));
  const whole = Math.floor(abs / 100);
  const frac = String(abs % 100).padStart(2, "0");
  return `${negative ? "-" : ""}${whole}.${frac}`;
}

/**
 * Format integer cents with thousands separator and currency symbol: "¥1,234.56" or "-¥120.00".
 */
export function formatYuan(cents: number, options?: { signed?: boolean }): string {
  if (!Number.isFinite(cents)) {
    return "¥0.00";
  }
  const truncated = Math.trunc(cents);
  const negative = truncated < 0;
  const abs = Math.abs(truncated);
  const whole = Math.floor(abs / 100)
    .toString()
    .replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const frac = String(abs % 100).padStart(2, "0");
  if (negative) {
    return `-¥${whole}.${frac}`;
  }
  if (options?.signed && truncated > 0) {
    return `+¥${whole}.${frac}`;
  }
  return `¥${whole}.${frac}`;
}

export function formatTxAmount(txType: "EXPENSE" | "INCOME" | "REFUND" | "TRANSFER", amountCents: number): string {
  const base = formatYuan(Math.abs(amountCents));
  if (txType === "EXPENSE") return `-${base}`;
  if (txType === "INCOME" || txType === "REFUND") return `+${base}`;
  return base;
}
