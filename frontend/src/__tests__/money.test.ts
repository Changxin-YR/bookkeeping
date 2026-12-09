import { describe, expect, it } from "vitest";
import {
  centsToYuanInput,
  formatTxAmount,
  formatYuan,
  parseSignedYuanToCents,
  parseYuanToCents,
} from "@/utils/money";

describe("money utils (integer cents, zero float)", () => {
  it("parses valid positive yuan strings into exact integer cents", () => {
    expect(parseYuanToCents("0.01")).toBe(1);
    expect(parseYuanToCents("12.34")).toBe(1234);
    expect(parseYuanToCents("1999.99")).toBe(199999);
    expect(parseYuanToCents("100")).toBe(10000);
    expect(parseYuanToCents("¥1,234.5")).toBe(123450);
    // Classic IEEE 754 float trap: 19.99 * 100 = 1998.9999999999998
    expect(parseYuanToCents("19.99")).toBe(1999);
    expect(parseYuanToCents("2.3")).toBe(230);
  });

  it("rejects zero, negative, or >2 decimal places", () => {
    expect(parseYuanToCents("0")).toBeNull();
    expect(parseYuanToCents("0.00")).toBeNull();
    expect(parseYuanToCents("-10.00")).toBeNull();
    expect(parseYuanToCents("1.234")).toBeNull();
    expect(parseYuanToCents("abc")).toBeNull();
  });

  it("parses signed initial balances", () => {
    expect(parseSignedYuanToCents("0.00")).toBe(0);
    expect(parseSignedYuanToCents("-500.25")).toBe(-50025);
    expect(parseSignedYuanToCents("1.239")).toBeNull();
  });

  it("formats cents cleanly including negative net expense", () => {
    expect(formatYuan(123456)).toBe("¥1,234.56");
    expect(formatYuan(-12000)).toBe("-¥120.00");
    expect(centsToYuanInput(105)).toBe("1.05");
    expect(formatTxAmount("EXPENSE", 3500)).toBe("-¥35.00");
    expect(formatTxAmount("INCOME", 50000)).toBe("+¥500.00");
    expect(formatTxAmount("REFUND", 1200)).toBe("+¥12.00");
    expect(formatTxAmount("TRANSFER", 8000)).toBe("¥80.00");
  });
});
