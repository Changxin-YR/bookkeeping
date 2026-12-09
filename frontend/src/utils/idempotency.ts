export function generateIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const random = () => Math.floor(Math.random() * 0xffffffff).toString(16).padStart(8, "0");
  return `${Date.now().toString(16)}-${random()}-${random()}`;
}

export class FormIdempotencyTracker {
  private currentKey: string | null = null;
  private lastSignature: string | null = null;

  getKey(signature: string): string {
    if (this.currentKey === null || this.lastSignature !== signature) {
      this.currentKey = generateIdempotencyKey();
      this.lastSignature = signature;
    }
    return this.currentKey;
  }

  reset(): void {
    this.currentKey = null;
    this.lastSignature = null;
  }
}
