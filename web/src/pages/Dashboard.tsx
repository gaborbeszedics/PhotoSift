import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Grid,
  LinearProgress,
  Paper,
  Typography,
} from "@mui/material";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import DownloadIcon from "@mui/icons-material/Download";
import RefreshIcon from "@mui/icons-material/Refresh";
import { useCallback, useEffect, useRef, useState } from "react";

import type { ApiClient } from "../api/client";
import type { StatsResponse } from "../api/types";
import { useScanEvents } from "../api/useScanEvents";
import ReviewQueue from "../components/ReviewQueue";
import { useI18n, type MessageKey } from "../i18n";

interface DashboardProps {
  client: ApiClient;
  onOpenItem: (itemId: string) => void;
  onNavigateSettings: () => void;
}

const POLL_INTERVAL_MS = 2000;

/** i18n key for each scanner stage; unknown stages fall back to the raw name. */
const STAGE_KEYS: Record<string, MessageKey> = {
  enumerate: "stageEnumerate",
  probe: "stageProbe",
  checks: "stageChecks",
  frame: "stageFrame",
  vision: "stageVision",
  scoring: "stageScoring",
};

function stageLabel(t: (key: MessageKey) => string, stage: string): string {
  const key = STAGE_KEYS[stage];
  return key ? t(key) : stage;
}

function formatDuration(seconds: number): string {
  const total = Math.round(seconds);
  if (total < 60) return `${total}s`;
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  if (minutes < 60) return rest > 0 ? `${minutes}m ${rest}s` : `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  return `${hours}h ${minutes % 60}m`;
}

export default function Dashboard({ client, onOpenItem, onNavigateSettings }: DashboardProps) {
  const { t, locale } = useI18n();
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmRescan, setConfirmRescan] = useState(false);
  // First-run guidance: when no media source is connected yet the dashboard
  // would otherwise look empty with no clue what to do next (J1).
  const [dsmMissing, setDsmMissing] = useState(false);
  // Bumped when a scan transitions to a finished state so the review queue
  // reloads with the fresh results instead of keeping its stale count.
  const [queueReloadKey, setQueueReloadKey] = useState(0);
  const prevScanStateRef = useRef<string | null>(null);

  const refresh = useCallback(() => {
    client
      .getStats()
      .then((data) => {
        setStats(data);
        setError(null);
      })
      .catch((err) => setError(String(err)));
  }, [client]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Detect "no media source configured" once so the guidance banner can point
  // the user at Settings instead of leaving them with an empty dashboard.
  useEffect(() => {
    client
      .getSettings()
      .then((data) => {
        const d = data.settings["dsm"] ?? {};
        const sourceType = typeof d["source_type"] === "string" ? d["source_type"] : "api";
        const host = typeof d["host"] === "string" ? d["host"].trim() : "";
        setDsmMissing(sourceType !== "local" && host === "");
      })
      .catch(() => setDsmMissing(false));
  }, [client]);

  // Live review-queue updates: each analyzed item bumps the queue's reload
  // key on a short trailing debounce, so cards appear while the scan runs
  // instead of only when it finishes.
  const queueTimer = useRef<number | null>(null);
  useScanEvents(client, (event) => {
    if (event["type"] !== "item") return;
    if (queueTimer.current !== null) window.clearTimeout(queueTimer.current);
    queueTimer.current = window.setTimeout(() => {
      queueTimer.current = null;
      setQueueReloadKey((k) => k + 1);
    }, 1000);
  });
  useEffect(
    () => () => {
      if (queueTimer.current !== null) window.clearTimeout(queueTimer.current);
    },
    []
  );

  // Poll while a scan is running so progress stays live.
  useEffect(() => {
    if (stats?.scan.state !== "running") return;
    const timer = setInterval(refresh, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [stats?.scan.state, refresh]);

  // Detect the running -> finished transition and reload the review queue.
  useEffect(() => {
    const state = stats?.scan.state ?? null;
    if (prevScanStateRef.current === "running" && state !== "running") {
      setQueueReloadKey((k) => k + 1);
    }
    prevScanStateRef.current = state;
  }, [stats]);

  const startScan = async () => {
    try {
      await client.startScan(locale);
      refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  // Full re-scan: re-analyzes every stored item from scratch (repair path for
  // wrong results). Expensive, so it is hidden behind a confirmation dialog.
  const rescanAll = async () => {
    setConfirmRescan(false);
    try {
      await client.startScan(locale, true);
      refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  const exportCsv = async () => {
    try {
      const blob = await client.exportCsv("discard-candidate");
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "spmanager-export.csv";
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(String(err));
    }
  };

  if (!stats) {
    return error ? <Alert severity="error">{error}</Alert> : <Typography>…</Typography>;
  }

  const { by_category: byCategory, total_items: totalItems, scan } = stats;
  const report = scan.last_report;
  // While a scan is running the stored-item count climbs as items are indexed,
  // which looks like a slowly ticking total. Prefer the inventory total the
  // scanner announces up front so the full count is visible immediately.
  const displayTotal =
    scan.state === "running" && scan.progress?.total != null
      ? scan.progress.total
      : totalItems;

  return (
    <Box sx={{ display: "grid", gap: 3 }}>
      {error && <Alert severity="error">{error}</Alert>}
      {dsmMissing && (
        <Alert
          severity="info"
          action={
            <Button color="inherit" size="small" onClick={onNavigateSettings}>
              {t("openSettings")}
            </Button>
          }
        >
          {t("dsmNotConfigured")}
        </Alert>
      )}

      <Grid container spacing={2}>
        <Grid item xs={6} sm={3}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h4">{displayTotal}</Typography>
            <Typography color="text.secondary">{t("totalItems")}</Typography>
          </Paper>
        </Grid>
        <Grid item xs={6} sm={3}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h4" color="success.main">
              {byCategory["keep"] ?? 0}
            </Typography>
            <Typography color="text.secondary">{t("keep")}</Typography>
          </Paper>
        </Grid>
        <Grid item xs={6} sm={3}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h4" color="warning.main">
              {byCategory["review"] ?? 0}
            </Typography>
            <Typography color="text.secondary">{t("review")}</Typography>
          </Paper>
        </Grid>
        <Grid item xs={6} sm={3}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h4" color="error.main">
              {byCategory["discard-candidate"] ?? 0}
            </Typography>
            <Typography color="text.secondary">{t("discardCandidate")}</Typography>
          </Paper>
        </Grid>
      </Grid>

      <Paper sx={{ p: 2 }}>
        <Box sx={{ display: "flex", alignItems: "center", gap: 2, flexWrap: "wrap" }}>
          <Typography variant="h6">{t("scan")}</Typography>
          <Chip
            label={
              scan.state === "running"
                ? t("scanRunning")
                : scan.state === "error"
                  ? t("scanError")
                  : scan.state === "done"
                    ? t("scanDone")
                    : t("scanIdle")
            }
            color={
              scan.state === "running"
                ? "info"
                : scan.state === "error"
                  ? "error"
                  : "default"
            }
          />
          <Button
            startIcon={<PlayArrowIcon />}
            variant="contained"
            onClick={startScan}
            disabled={scan.state === "running"}
          >
            {t("startScan")}
          </Button>
          <Button
            startIcon={<DownloadIcon />}
            variant="outlined"
            onClick={exportCsv}
          >
            {t("exportCsv")}
          </Button>
          <Button
            startIcon={<RefreshIcon />}
            variant="outlined"
            color="warning"
            onClick={() => setConfirmRescan(true)}
            disabled={scan.state === "running"}
          >
            {t("rescanAll")}
          </Button>
        </Box>
        {scan.error && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {scan.error}
          </Alert>
        )}
        {scan.state === "running" && scan.progress && (
          <Box sx={{ mt: 2 }}>
            {scan.progress.phase === "enumerate" ? (
              <>
                {/* Folder tree is still being read: the total is unknown, so
                    show an indeterminate bar instead of a stuck 0/N. */}
                <Typography variant="body2">{t("scanEnumerating")}</Typography>
                <LinearProgress sx={{ mt: 0.5 }} />
              </>
            ) : (
              <>
                <Box sx={{ display: "flex", alignItems: "center", gap: 1, mb: 0.5 }}>
                  <Typography variant="body2">
                    {t("scanProgress")}: {scan.progress.processed}/{scan.progress.total}
                  </Typography>
                  {scan.progress.stage && (
                    <Chip size="small" label={stageLabel(t, scan.progress.stage)} color="info" />
                  )}
                  {scan.progress.eta_seconds !== null && (
                    <Typography variant="body2" color="text.secondary">
                      {t("scanEta")}: ~{formatDuration(scan.progress.eta_seconds)}
                    </Typography>
                  )}
                </Box>
                <LinearProgress
                  variant="determinate"
                  value={
                    scan.progress.total > 0
                      ? (scan.progress.processed / scan.progress.total) * 100
                      : 0
                  }
                />
                {scan.progress.current_path && (
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{ display: "block", mt: 0.5, wordBreak: "break-all" }}
                  >
                    {scan.progress.current_path}
                  </Typography>
                )}
              </>
            )}
          </Box>
        )}
        {/* Per-file stage tracker: with parallel workers several files are in
            flight at once, so list each one's current analysis phase. */}
        {scan.state === "running" && scan.item_stages && Object.keys(scan.item_stages).length > 0 && (
          <Box sx={{ mt: 2 }}>
            <Typography variant="body2" color="text.secondary">
              {t("scanActiveFiles")} ({Object.keys(scan.item_stages).length})
            </Typography>
            {Object.entries(scan.item_stages)
              .slice(0, 10)
              .map(([itemId, stage]) => (
                <Box
                  key={itemId}
                  sx={{ display: "flex", alignItems: "center", gap: 1, mt: 0.5 }}
                >
                  <Chip
                    size="small"
                    variant="outlined"
                    color="info"
                    label={stageLabel(t, stage.stage ?? "")}
                  />
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    noWrap
                    sx={{ maxWidth: 480 }}
                  >
                    {stage.path}
                  </Typography>
                </Box>
              ))}
            {Object.keys(scan.item_stages).length > 10 && (
              <Typography variant="caption" color="text.disabled" sx={{ display: "block", mt: 0.5 }}>
                {t("scanActiveFilesMore", { count: String(Object.keys(scan.item_stages).length - 10) })}
              </Typography>
            )}
          </Box>
        )}
        {report && (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>
            {t("lastReport")}: {report.total_items} total · {report.new_items} new ·{" "}
            {report.changed_items} changed · {report.unchanged_items} unchanged ·{" "}
            {report.removed_items} removed · {report.duplicate_groups} duplicate groups
          </Typography>
        )}
      </Paper>

      <ReviewQueue client={client} onOpenItem={onOpenItem} reloadKey={queueReloadKey} />

      <Dialog open={confirmRescan} onClose={() => setConfirmRescan(false)}>
        <DialogTitle>{t("rescanAllConfirmTitle")}</DialogTitle>
        <DialogContent>
          <DialogContentText>{t("rescanAllConfirmBody")}</DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmRescan(false)}>{t("cancel")}</Button>
          <Button variant="contained" color="warning" onClick={rescanAll}>
            {t("rescanAllConfirmOk")}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
