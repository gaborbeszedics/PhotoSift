import {
  Alert,
  Box,
  Button,
  Chip,
  Grid,
  Paper,
  Typography,
} from "@mui/material";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import DownloadIcon from "@mui/icons-material/Download";
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import type { StatsResponse } from "../api/types";
import { useI18n } from "../i18n";

interface DashboardProps {
  client: ApiClient;
}

const POLL_INTERVAL_MS = 2000;

export default function Dashboard({ client }: DashboardProps) {
  const { t } = useI18n();
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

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

  // Poll while a scan is running so progress stays live.
  useEffect(() => {
    if (stats?.scan.state !== "running") return;
    const timer = setInterval(refresh, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [stats?.scan.state, refresh]);

  const startScan = async () => {
    try {
      await client.startScan();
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

  return (
    <Box sx={{ display: "grid", gap: 3 }}>
      {error && <Alert severity="error">{error}</Alert>}

      <Grid container spacing={2}>
        <Grid item xs={6} sm={3}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h4">{totalItems}</Typography>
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
        </Box>
        {scan.error && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {scan.error}
          </Alert>
        )}
        {report && (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 2 }}>
            {t("lastReport")}: {report.total_items} total · {report.new_items} new ·{" "}
            {report.changed_items} changed · {report.unchanged_items} unchanged ·{" "}
            {report.removed_items} removed · {report.duplicate_groups} duplicate groups
          </Typography>
        )}
      </Paper>
    </Box>
  );
}
