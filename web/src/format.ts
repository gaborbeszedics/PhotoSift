/** Pure display helpers — unit-testable without a DOM. */

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(1)} ${units[unit]}`;
}

export function formatDate(epochSeconds: number): string {
  return new Date(epochSeconds * 1000).toLocaleString();
}

export function formatScore(score: number | null): string {
  if (score === null) return "—";
  return score.toFixed(2);
}

export type CategoryColor = "success" | "warning" | "error" | "default";

export function categoryColor(category: string | null): CategoryColor {
  switch (category) {
    case "keep":
      return "success";
    case "review":
      return "warning";
    case "discard-candidate":
      return "error";
    default:
      return "default";
  }
}

export function categoryLabel(category: string | null): string {
  switch (category) {
    case "keep":
      return "Keep";
    case "review":
      return "Review";
    case "discard-candidate":
      return "Discard candidate";
    default:
      return "Unscored";
  }
}

export function hardRuleLabel(rule: string | null): string {
  if (!rule) return "";
  return rule.replace(/_/g, " ");
}
