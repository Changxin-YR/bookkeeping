const UTC8_OFFSET_MS = 8 * 60 * 60 * 1000;

function toUtc8Parts(date: Date = new Date()) {
  const shifted = new Date(date.getTime() + UTC8_OFFSET_MS);
  const year = shifted.getUTCFullYear();
  const month = String(shifted.getUTCMonth() + 1).padStart(2, "0");
  const day = String(shifted.getUTCDate()).padStart(2, "0");
  const hours = String(shifted.getUTCHours()).padStart(2, "0");
  const minutes = String(shifted.getUTCMinutes()).padStart(2, "0");
  const seconds = String(shifted.getUTCSeconds()).padStart(2, "0");
  return { year, month, day, hours, minutes, seconds };
}

export function currentUtc8Month(): string {
  const { year, month } = toUtc8Parts();
  return `${year}-${month}`;
}

export function shiftMonth(yearMonth: string, delta: number): string {
  const [y, m] = yearMonth.split("-").map(Number);
  const total = y * 12 + (m - 1) + delta;
  const nextYear = Math.floor(total / 12);
  const nextMonth = ((total % 12) + 12) % 12;
  return `${String(nextYear).padStart(4, "0")}-${String(nextMonth + 1).padStart(2, "0")}`;
}

export function nowUtc8LocalInput(): string {
  const { year, month, day, hours, minutes } = toUtc8Parts();
  return `${year}-${month}-${day}T${hours}:${minutes}`;
}

export function isoToUtc8LocalInput(iso: string): string {
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return nowUtc8LocalInput();
  }
  const { year, month, day, hours, minutes } = toUtc8Parts(parsed);
  return `${year}-${month}-${day}T${hours}:${minutes}`;
}

export function localInputToUtc8Iso(localValue: string): string {
  const normalized = localValue.trim();
  if (!normalized) {
    const { year, month, day, hours, minutes, seconds } = toUtc8Parts();
    return `${year}-${month}-${day}T${hours}:${minutes}:${seconds}+08:00`;
  }
  if (normalized.length === 16) {
    return `${normalized}:00+08:00`;
  }
  return normalized.includes("+") ? normalized : `${normalized}+08:00`;
}

export function formatUtc8Day(iso: string): string {
  const parsed = new Date(iso);
  const { year, month, day } = toUtc8Parts(parsed);
  return `${year}-${month}-${day}`;
}

export function formatUtc8Time(iso: string): string {
  const parsed = new Date(iso);
  const { hours, minutes } = toUtc8Parts(parsed);
  return `${hours}:${minutes}`;
}
