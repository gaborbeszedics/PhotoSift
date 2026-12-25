import { describe, expect, it } from "vitest";

import {
  categoryColor,
  categoryLabel,
  formatBytes,
  formatScore,
  hardRuleLabel,
} from "./format";

describe("formatBytes", () => {
  it("formats bytes below a kilobyte", () => {
    expect(formatBytes(512)).toBe("512 B");
  });

  it("formats kilobytes and megabytes", () => {
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
  });

  it("formats gigabytes", () => {
    expect(formatBytes(3 * 1024 * 1024 * 1024)).toBe("3.0 GB");
  });
});

describe("formatScore", () => {
  it("formats with two decimals", () => {
    expect(formatScore(0.856)).toBe("0.86");
  });

  it("shows a dash for unscored items", () => {
    expect(formatScore(null)).toBe("—");
  });
});

describe("categoryColor", () => {
  it("maps categories to MUI colors", () => {
    expect(categoryColor("keep")).toBe("success");
    expect(categoryColor("review")).toBe("warning");
    expect(categoryColor("discard-candidate")).toBe("error");
    expect(categoryColor(null)).toBe("default");
  });
});

describe("categoryLabel", () => {
  it("maps categories to human labels", () => {
    expect(categoryLabel("keep")).toBe("Keep");
    expect(categoryLabel("discard-candidate")).toBe("Discard candidate");
    expect(categoryLabel(null)).toBe("Unscored");
  });
});

describe("hardRuleLabel", () => {
  it("replaces underscores with spaces", () => {
    expect(hardRuleLabel("too_short_video")).toBe("too short video");
  });

  it("returns empty string for null", () => {
    expect(hardRuleLabel(null)).toBe("");
  });
});
