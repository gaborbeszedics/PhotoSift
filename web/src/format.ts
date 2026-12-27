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

/** Category label resolved through an i18n translator (MessageKey-based). */
export function categoryLabelT<K extends string>(
  t: (key: K) => string,
  category: string | null
): string {
  switch (category) {
    case "keep":
      return t("categoryKeep" as K);
    case "review":
      return t("categoryReview" as K);
    case "discard-candidate":
      return t("categoryDiscard" as K);
    default:
      return t("categoryUnscored" as K);
  }
}

/** Review-status label resolved through an i18n translator. */
export function reviewStatusLabel<K extends string>(
  t: (key: K) => string,
  status: string | null
): string {
  switch (status) {
    case "none":
      return t("reviewNone" as K);
    case "reviewed":
      return t("reviewReviewed" as K);
    case "ignored":
      return t("reviewIgnored" as K);
    default:
      return status ?? "";
  }
}

export function hardRuleLabel(rule: string | null): string {
  if (!rule) return "";
  return rule.replace(/_/g, " ");
}

/**
 * Shorten a long path by replacing its middle with an ellipsis, keeping the
 * head (root folder) and the tail (file name) visible. Strings no longer than
 * ``maxLength`` are returned unchanged.
 */
export function middleEllipsis(text: string, maxLength = 48): string {
  if (text.length <= maxLength) return text;
  const keep = Math.max(2, maxLength - 1);
  const head = Math.ceil(keep / 2);
  const tail = keep - head;
  return `${text.slice(0, head)}…${text.slice(text.length - tail)}`;
}
