import {
  Alert,
  Box,
  Button,
  FormControlLabel,
  IconButton,
  Paper,
  Stack,
  Switch,
  Typography,
} from "@mui/material";
import RefreshIcon from "@mui/icons-material/Refresh";
import { useCallback, useEffect, useRef, useState } from "react";

import type { ApiClient } from "../api/client";
import { useI18n } from "../i18n";

interface LogsPageProps {
  client: ApiClient;
}

const POLL_INTERVAL_MS = 5000;

export default function LogsPage({ client }: LogsPageProps) {
  const { t } = useI18n();
  const [lines, setLines] = useState<string[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(async () => {
    try {
      const response = await client.getLogs(300);
      setLines(response.lines ?? []);
      setNote(response.note ?? null);
      setError(null);
    } catch (err) {
      setError(String(err));
    }
  }, [client]);

  useEffect(() => {
    void load();
    if (!autoRefresh) return;
    const timer = setInterval(() => void load(), POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [load, autoRefresh]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [lines]);

  return (
    <Box sx={{ display: "grid", gap: 2 }}>
      <Stack direction="row" spacing={1} alignItems="center">
        <Typography variant="h6" sx={{ flexGrow: 1 }}>
          {t("logsTitle")}
        </Typography>
        <FormControlLabel
          control={
            <Switch checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)} />
          }
          label={t("logsAutoRefresh")}
        />
        <IconButton aria-label={t("logsRefresh")} onClick={() => void load()}>
          <RefreshIcon />
        </IconButton>
      </Stack>

      {note && <Alert severity="info">{note}</Alert>}
      {error && <Alert severity="error">{error}</Alert>}

      <Paper
        sx={{
          p: 2,
          bgcolor: "grey.900",
          color: "grey.100",
          fontFamily: "monospace",
          fontSize: "0.8rem",
          lineHeight: 1.5,
          whiteSpace: "pre-wrap",
          wordBreak: "break-all",
          maxHeight: "70vh",
          overflow: "auto",
        }}
      >
        {lines.length === 0 ? t("logsEmpty") : lines.join("\n")}
        <div ref={bottomRef} />
      </Paper>

      <Button variant="outlined" onClick={() => void load()} sx={{ justifySelf: "start" }}>
        {t("logsRefresh")}
      </Button>
    </Box>
  );
}