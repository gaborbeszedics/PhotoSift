import { describe, expect, it } from "vitest";

import { en, hu } from "./index";

describe("message catalogs", () => {
  it("HU catalog covers every EN key", () => {
    const enKeys = Object.keys(en);
    const huKeys = Object.keys(hu);
    expect(huKeys.sort()).toEqual(enKeys.sort());
  });

  it("no catalog value is empty", () => {
    for (const [key, value] of Object.entries(hu)) {
      expect(value.trim(), `HU message "${key}" must not be empty`).not.toBe("");
    }
  });

  it("EN catalog has no empty values", () => {
    for (const [key, value] of Object.entries(en)) {
      expect(value.trim(), `EN message "${key}" must not be empty`).not.toBe("");
    }
  });
});