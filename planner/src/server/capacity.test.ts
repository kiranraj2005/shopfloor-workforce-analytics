import { describe, expect, it } from "vitest";

import { decide, spareCapacity } from "./capacity";

describe("spareCapacity", () => {
  it("rounds down, so the plan never relies on part of a person", () => {
    expect(spareCapacity(512.9, 500)).toBe(12);
  });
  it("is negative when the forecast is already below minimum", () => {
    expect(spareCapacity(480, 495.5)).toBe(-16);
  });
});

describe("decide", () => {
  it("approves when the request fits into the remaining capacity", () => {
    const d = decide(12, 5, 7);
    expect(d.status).toBe("approved");
    expect(d.remainingAfter).toBe(0);
  });
  it("declines when the request would drop the shop below minimum", () => {
    const d = decide(12, 5, 8);
    expect(d.status).toBe("declined");
    expect(d.message).toContain("1 below minimum");
  });
  it("declines everything once a week is already short", () => {
    expect(decide(-3, 0, 1).status).toBe("declined");
  });
  it("rejects nonsense input", () => {
    expect(() => decide(10, 0, 0)).toThrow();
    expect(() => decide(10, 0, 2.5)).toThrow();
  });
});
