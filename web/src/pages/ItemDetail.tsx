import {
  Alert,
  Box,
  Button,
  Chip,
  Divider,
  IconButton,
  Paper,
  Popover,
  Snackbar,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import RefreshIcon from "@mui/icons-material/Refresh";
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import type { ItemDetail as ItemDetailData, ReviewStatus } from "../api/types";
import { categoryColor, categoryLabelT, formatBytes, formatDate, formatScore, hardRuleLabel } from "../format";
import { useI18n, type MessageKey } from "../i18n";
import MediaViewer from "../components/MediaViewer";
import Thumbnail from "../components/Thumbnail";

interface ItemDetailProps {
  client: ApiClient;
  itemId: string;
  onBack: () => void;
}

/** i18n key with the short explanation of each check's meaning. */
const MEANING_KEYS: Record<string, MessageKey> = {
  black_frame: "meaningBlackFrame",
  blur: "meaningBlur",
  corruption: "meaningCorruption",
  exposure: "meaningExposure",
  resolution: "meaningResolution",
  video_duration: "meaningVideoDuration",
  semantic: "meaningSemantic",
};

/** Info icon in a panel's top-right corner opening a short explanation popover. */
function InfoHelp({ label, title, body }: { label: string; title: string; body: string }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  return (
    <>
      <IconButton size="small" aria-label={label} onClick={(event) => setAnchor(event.currentTarget)}>
        <InfoOutlinedIcon fontSize="small" />
      </IconButton>
      <Popover
        open={anchor !== null}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "right" }}
        transformOrigin={{ vertical: "top", horizontal: "right" }}
      >
        <Box sx={{ p: 2, maxWidth: 420 }}>
          <Typography variant="subtitle2">{title}</Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
            {body}
          </Typography>
        </Box>
      </Popover>
    </>
  );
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
  const [previewOpen, setPreviewOpen] = useState(false);
  const [semanticDraft, setSemanticDraft] = useState<{
    quality_score: number;
    relevance_score: number;
    description: string;
    tags: string[];
    issues: string[];
  } | null>(null);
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

  useEffect(() => {
    if (!detail?.semantic) {
      setSemanticDraft(null);
      return;
    }
    setSemanticDraft({
      quality_score: detail.semantic.quality_score ?? 0,
      relevance_score: detail.semantic.relevance_score ?? 0,
      description: detail.semantic.description ?? "",
      tags: detail.semantic.tags ?? [],
      issues: detail.semantic.issues ?? [],
    });
  }, [detail?.semantic]);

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

  const saveSemantic = async () => {
    if (!semanticDraft) return;
    try {
      const updated = await client.updateSemantic(itemId, semanticDraft);
      setDetail(updated);
      setError(null);
      setNotice(t("semanticSaved"));
    } catch (err) {
      setError(String(err));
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
  // Lookup by check name so the breakdown table can join contributions with
  // the measured scores shown in the technical-checks panel.
  const checkByName = new Map(checks.map((check) => [check.check_name, check]));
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
        <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Typography variant="h6">{t("scoreBreakdown")}</Typography>
          <InfoHelp
            label={t("infoPanelHelp")}
            title={t("scoreBreakdownInfoTitle")}
            body={t("scoreBreakdownInfoBody")}
          />
        </Box>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>{t("columnCheck")}</TableCell>
              <TableCell align="right">{t("columnContribution")}</TableCell>
              <TableCell>{t("columnMeaning")}</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {Object.entries(contributions).map(([name, value]) => {
              const meaningKey = MEANING_KEYS[name];
              const check = checkByName.get(name);
              const partial = check ? partialReason(check.details_json) : null;
              let meaning = meaningKey ? t(meaningKey) : "—";
              if (check && partial === null) {
                meaning += ` · ${t("meaningAchieved", {
                  score: check.score.toFixed(2),
                  status: check.passed ? t("passed") : t("failed"),
                })}`;
              }
              return (
                <TableRow key={name}>
                  <TableCell>{name}</TableCell>
                  <TableCell align="right">{value.toFixed(3)}</TableCell>
                  <TableCell>{meaning}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ p: 2 }}>
        <Box sx={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Typography variant="h6">{t("technicalChecks")}</Typography>
          <InfoHelp
            label={t("infoPanelHelp")}
            title={t("technicalChecksInfoTitle")}
            body={t("technicalChecksInfoBody")}
          />
        </Box>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>{t("columnCheck")}</TableCell>
              <TableCell>{t("columnScore")}</TableCell>
              <TableCell>{t("columnStatus")}</TableCell>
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
        {semantic && semanticDraft ? (
          <Box sx={{ display: "flex", gap: 2, alignItems: "flex-start", flexWrap: "wrap" }}>
            <Box
              sx={{ cursor: "pointer", flexShrink: 0 }}
              onClick={() => setPreviewOpen(true)}
              role="button"
              aria-label={t("viewMedia")}
            >
              <Thumbnail
                client={client}
                itemId={itemId}
                alt={item.path}
                height={120}
                sx={{ width: 160, borderRadius: 1, display: "block" }}
              />
              <Typography variant="caption" color="primary" sx={{ display: "block", textAlign: "center", mt: 0.5 }}>
                {t("viewMedia")}
              </Typography>
            </Box>
            <Box sx={{ display: "grid", gap: 1, flex: "1 1 420px" }}>
              <TextField
                label={t("semanticDescription")}
                value={semanticDraft.description}
                onChange={(event) => setSemanticDraft((draft) => draft ? { ...draft, description: event.target.value } : draft)}
                multiline
                minRows={2}
                size="small"
              />
              <TextField
                label={t("semanticTags")}
                value={semanticDraft.tags.join(", ")}
                onChange={(event) => setSemanticDraft((draft) => draft ? { ...draft, tags: event.target.value.split(",").map((tag) => tag.trim()).filter(Boolean) } : draft)}
                size="small"
              />
              <TextField
                label={t("semanticIssues")}
                value={semanticDraft.issues.join(", ")}
                onChange={(event) => setSemanticDraft((draft) => draft ? { ...draft, issues: event.target.value.split(",").map((issue) => issue.trim()).filter(Boolean) } : draft)}
                size="small"
              />
              <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
                <TextField
                  label={t("semanticQuality")}
                  type="number"
                  inputProps={{ min: 0, max: 1, step: 0.01 }}
                  value={semanticDraft.quality_score}
                  onChange={(event) => setSemanticDraft((draft) => draft ? { ...draft, quality_score: Math.max(0, Math.min(1, Number(event.target.value))) } : draft)}
                  size="small"
                  sx={{ width: 160 }}
                />
                <TextField
                  label={t("semanticRelevance")}
                  type="number"
                  inputProps={{ min: 0, max: 1, step: 0.01 }}
                  value={semanticDraft.relevance_score}
                  onChange={(event) => setSemanticDraft((draft) => draft ? { ...draft, relevance_score: Math.max(0, Math.min(1, Number(event.target.value))) } : draft)}
                  size="small"
                  sx={{ width: 160 }}
                />
                <Button variant="contained" size="small" onClick={saveSemantic}>
                  {t("saveSemantic")}
                </Button>
              </Box>
            </Box>
          </Box>
        ) : (
          <Alert severity="warning" variant="outlined">
            {visionFailed ? t("semanticFailed") : t("semanticUnavailable")}
          </Alert>
        )}
      </Paper>

      {semanticDraft && (
        <MediaViewer
          client={client}
          item={{ ...item, item_id: itemId }}
          open={previewOpen}
          onClose={() => setPreviewOpen(false)}
          detailContent={
            <Box sx={{ display: "grid", gap: 1 }}>
              <TextField
                label={t("semanticDescription")}
                value={semanticDraft.description}
                onChange={(event) => setSemanticDraft((draft) => draft ? { ...draft, description: event.target.value } : draft)}
                multiline
                minRows={2}
                size="small"
                sx={{ "& .MuiInputBase-input": { color: "white" }, "& .MuiInputLabel-root": { color: "rgba(255,255,255,0.7)" } }}
              />
              <TextField
                label={t("semanticTags")}
                value={semanticDraft.tags.join(", ")}
                onChange={(event) => setSemanticDraft((draft) => draft ? { ...draft, tags: event.target.value.split(",").map((tag) => tag.trim()).filter(Boolean) } : draft)}
                size="small"
                sx={{ "& .MuiInputBase-input": { color: "white" }, "& .MuiInputLabel-root": { color: "rgba(255,255,255,0.7)" } }}
              />
              <TextField
                label={t("semanticIssues")}
                value={semanticDraft.issues.join(", ")}
                onChange={(event) => setSemanticDraft((draft) => draft ? { ...draft, issues: event.target.value.split(",").map((issue) => issue.trim()).filter(Boolean) } : draft)}
                size="small"
                sx={{ "& .MuiInputBase-input": { color: "white" }, "& .MuiInputLabel-root": { color: "rgba(255,255,255,0.7)" } }}
              />
              <Button variant="contained" size="small" onClick={saveSemantic} sx={{ justifySelf: "start" }}>
                {t("saveSemantic")}
              </Button>
            </Box>
          }
        />
      )}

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
