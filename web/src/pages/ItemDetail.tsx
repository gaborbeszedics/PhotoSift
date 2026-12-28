import {
  Alert,
  Box,
  Button,
  Chip,
  Divider,
  IconButton,
  Paper,
  Snackbar,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import RefreshIcon from "@mui/icons-material/Refresh";
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import type { ItemDetail as ItemDetailData, ReviewStatus } from "../api/types";
import { categoryColor, categoryLabelT, formatBytes, formatDate, formatScore, hardRuleLabel } from "../format";
import { useI18n } from "../i18n";

interface ItemDetailProps {
  client: ApiClient;
  itemId: string;
  onBack: () => void;
}

/** Reasons that mean "the check could not be performed" (partial analysis). */
const PARTIAL_REASONS = new Set([
  "not_measured",
  "unknown_duration",
  "unknown_resolution",
  "not_probed",
]);

/** Return the partial-analysis reason from a check row's details, or null. */
function partialReason(detailsJson: string): string | null {
  try {
    const details = JSON.parse(detailsJson) as { reason?: unknown };
    if (typeof details.reason === "string" && PARTIAL_REASONS.has(details.reason)) {
      return details.reason;
    }
  } catch {
    // Unparseable details: treat as fully analyzed.
  }
  return null;
}

export default function ItemDetail({ client, itemId, onBack }: ItemDetailProps) {
  const { t } = useI18n();
  const [detail, setDetail] = useState<ItemDetailData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  /** Check target currently being re-analyzed (disables its button). */
  const [rerunning, setRerunning] = useState<string | null>(null);

  const load = useCallback(() => {
    client
      .getItem(itemId)
      .then((data) => {
        setDetail(data);
        setError(null);
      })
      .catch((err) => setError(String(err)));
  }, [client, itemId]);

  useEffect(() => {
    load();
  }, [load]);

  /** Re-run one analysis target; the backend rescores the item afterwards. */
  const rerun = async (target: string) => {
    setRerunning(target);
    try {
      const updated = await client.reanalyzeItem(itemId, target);
      setDetail(updated);
      setError(null);
      // Honest feedback: a 200 response does not mean the analysis actually
      // improved. Warn when the requested step could not be completed —
      // "not_measured" rows are the unimplemented pixel checks and do not
      // count as failures here.
      const failed = updated.checks.filter((check) => {
        const reason = partialReason(check.details_json);
        return reason !== null && reason !== "not_measured";
      });
      const wantsSemantic = target === "vision" || target === "all";
      const missing = failed.length + (wantsSemantic && !updated.semantic ? 1 : 0);
      setNotice(missing > 0 ? t("reanalyzePartial", { count: String(missing) }) : t("reanalyzeDone"));
    } catch (err) {
      setError(String(err));
    } finally {
      setRerunning(null);
    }
  };

  const setReview = async (status: ReviewStatus) => {
    try {
      await client.setReview(itemId, status);
      load();
      setNotice(
        status === "reviewed"
          ? t("reviewSetReviewed")
          : status === "ignored"
            ? t("reviewSetIgnored")
            : t("reviewResetDone")
      );
    } catch (err) {
      setError(String(err));
    }
  };

  if (error) return <Alert severity="error">{error}</Alert>;
  if (!detail) return <Typography>…</Typography>;

  const { item, score, checks, semantic, duplicates } = detail;
  // A check that could not be performed (or a missing semantic verdict) means
  // the stored score only covers part of the analysis.
  const partialChecks = checks.filter((check) => partialReason(check.details_json) !== null);
  const visionFailed = checks.some(
    (check) => check.check_name === "vision" && partialReason(check.details_json) === null
  );
  const isPartial = partialChecks.length > 0 || !semantic;
  let contributions: Record<string, number> = {};
  if (score?.details_json) {
    try {
      contributions = JSON.parse(score.details_json) as Record<string, number>;
    } catch {
      contributions = {};
    }
  }

  return (
    <Box sx={{ display: "grid", gap: 2 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 2 }}>
        <Button startIcon={<ArrowBackIcon />} onClick={onBack}>
          {t("back")}
        </Button>
        <Typography variant="h6" sx={{ wordBreak: "break-all" }}>
          {item.path}
        </Typography>
        <Tooltip title={t("fullReanalyze")}>
          <span>
            <Button
              startIcon={<RefreshIcon />}
              variant="outlined"
              size="small"
              disabled={rerunning !== null}
              onClick={() => rerun("all")}
            >
              {t("fullReanalyze")}
            </Button>
          </span>
        </Tooltip>
      </Box>

      <Paper sx={{ p: 2 }}>
        <Box sx={{ display: "flex", gap: 2, alignItems: "center", flexWrap: "wrap" }}>
          <Typography variant="h4">{formatScore(score?.total_score ?? null)}</Typography>
          <Chip
            label={categoryLabelT(t, score?.category ?? null)}
            color={categoryColor(score?.category ?? null)}
          />
          {score?.hard_rule && (
            <Chip label={`${t("hardRule")}: ${hardRuleLabel(score.hard_rule)}`} color="error" variant="outlined" />
          )}
          {isPartial && (
            <Tooltip
              title={
                partialChecks.length > 0
                  ? t("partialScoreDetail", {
                      count: String(partialChecks.length),
                      names: partialChecks.map((c) => c.check_name).join(", "),
                    }) + (!semantic ? ` · ${t("semanticUnavailable")}` : "")
                  : t("semanticUnavailable")
              }
            >
              <Chip label={t("partialScore")} color="warning" variant="outlined" size="small" />
            </Tooltip>
          )}
        </Box>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          {item.media_type === "video" ? t("typeVideo") : t("typePhoto")} ·{" "}
          {formatBytes(item.size_bytes)} · {formatDate(item.modified_at)}
          {item.width && item.height ? ` · ${item.width}×${item.height}` : ""}
        </Typography>

        <Box sx={{ mt: 2, display: "flex", gap: 1 }}>
          <Button size="small" variant="outlined" onClick={() => setReview("reviewed")}>
            {t("markReviewed")}
          </Button>
          <Button size="small" variant="outlined" onClick={() => setReview("ignored")}>
            {t("markIgnored")}
          </Button>
          <Button size="small" onClick={() => setReview("none")}>
            {t("resetReview")}
          </Button>
        </Box>
      </Paper>

      <Paper sx={{ p: 2 }}>
        <Typography variant="h6" gutterBottom>
          {t("scoreBreakdown")}
        </Typography>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Check</TableCell>
              <TableCell align="right">Contribution</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {Object.entries(contributions).map(([name, value]) => (
              <TableRow key={name}>
                <TableCell>{name}</TableCell>
                <TableCell align="right">{value.toFixed(3)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ p: 2 }}>
        <Typography variant="h6" gutterBottom>
          {t("technicalChecks")}
        </Typography>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Check</TableCell>
              <TableCell>{t("columnScore")}</TableCell>
              <TableCell>Status</TableCell>
              <TableCell align="center" sx={{ width: 48 }} />
            </TableRow>
          </TableHead>
          <TableBody>
            {checks
              .filter((check) => check.check_name !== "vision")
              .map((check) => {
                const partial = partialReason(check.details_json);
                return (
                  <TableRow key={check.check_name}>
                    <TableCell>{check.check_name}</TableCell>
                    <TableCell>{check.score.toFixed(2)}</TableCell>
                    <TableCell>
                      {partial !== null ? (
                        <Tooltip title={t("checkNotPerformed", { reason: partial })}>
                          <Chip
                            size="small"
                            label={t("checkPartial")}
                            color="warning"
                            variant="outlined"
                          />
                        </Tooltip>
                      ) : (
                        <Chip
                          size="small"
                          label={check.passed ? t("passed") : t("failed")}
                          color={check.passed ? "success" : "error"}
                          variant="outlined"
                        />
                      )}
                    </TableCell>
                    <TableCell align="center">
                      <Tooltip title={t("rerunCheck")}>
                        <span>
                          <IconButton
                            size="small"
                            aria-label={t("rerunCheck")}
                            disabled={rerunning !== null}
                            onClick={() => rerun(check.check_name)}
                          >
                            <RefreshIcon fontSize="small" />
                          </IconButton>
                        </span>
                      </Tooltip>
                    </TableCell>
                  </TableRow>
                );
              })}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ p: 2 }}>
        <Box sx={{ display: "flex", alignItems: "center", gap: 1, mb: 1 }}>
          <Typography variant="h6">{t("semanticAnalysis")}</Typography>
          <Tooltip title={t("rerunSemantic")}>
            <span>
              <IconButton
                size="small"
                aria-label={t("rerunSemantic")}
                disabled={rerunning !== null}
                onClick={() => rerun("vision")}
              >
                <RefreshIcon fontSize="small" />
              </IconButton>
            </span>
          </Tooltip>
        </Box>
        {semantic ? (
          <>
            {semantic.description && <Typography>{semantic.description}</Typography>}
            <Box sx={{ mt: 1, display: "flex", gap: 1, flexWrap: "wrap" }}>
              {(semantic.tags ?? []).map((tag) => (
                <Chip key={tag} size="small" label={tag} />
              ))}
              {(semantic.issues ?? []).map((issue) => (
                <Chip key={issue} size="small" color="warning" variant="outlined" label={issue} />
              ))}
            </Box>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
              quality {formatScore(semantic.quality_score ?? null)} · relevance{" "}
              {formatScore(semantic.relevance_score ?? null)}
            </Typography>
          </>
        ) : (
          <Alert severity="warning" variant="outlined">
            {visionFailed ? t("semanticFailed") : t("semanticUnavailable")}
          </Alert>
        )}
      </Paper>

      {duplicates.length > 0 && (
        <Paper sx={{ p: 2 }}>
          <Typography variant="h6" gutterBottom>
            {t("duplicates")}
          </Typography>
          <Divider sx={{ mb: 1 }} />
          {duplicates.map((duplicateId) => (
            <Typography key={duplicateId} variant="body2">
              {duplicateId}
            </Typography>
          ))}
        </Paper>
      )}

      <Snackbar
        open={notice !== null}
        autoHideDuration={3000}
        onClose={() => setNotice(null)}
        message={notice ?? ""}
      />
    </Box>
  );
}
