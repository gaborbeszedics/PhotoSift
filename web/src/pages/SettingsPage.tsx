import {
  Alert,
  Box,
  Button,
  Paper,
  TextField,
  Typography,
} from "@mui/material";
import { useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import { useI18n } from "../i18n";

interface SettingsPageProps {
  client: ApiClient;
}

interface VisionForm {
  base_url: string;
  api_key: string;
  model: string;
}

interface ScoringForm {
  keep_threshold: string;
  review_threshold: string;
  semantic_weight: string;
}

export default function SettingsPage({ client }: SettingsPageProps) {
  const { t } = useI18n();
  const [vision, setVision] = useState<VisionForm>({ base_url: "", api_key: "", model: "" });
  const [scoring, setScoring] = useState<ScoringForm>({
    keep_threshold: "0.65",
    review_threshold: "0.40",
    semantic_weight: "0.30",
  });
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    client
      .getSettings()
      .then((response) => {
        const stored = response.settings ?? {};
        const v = (stored["vision"] ?? {}) as Record<string, unknown>;
        const s = (stored["scoring"] ?? {}) as Record<string, unknown>;
        setVision({
          base_url: typeof v["base_url"] === "string" ? v["base_url"] : "",
          api_key: typeof v["api_key"] === "string" ? v["api_key"] : "",
          model: typeof v["model"] === "string" ? v["model"] : "",
        });
        setScoring({
          keep_threshold: String(s["keep_threshold"] ?? "0.65"),
          review_threshold: String(s["review_threshold"] ?? "0.40"),
          semantic_weight: String(s["semantic_weight"] ?? "0.30"),
        });
      })
      .catch((err) => setError(String(err)));
  }, [client]);

  const saveVision = async () => {
    setError(null);
    setMessage(null);
    try {
      await client.saveSettings("vision", {
        base_url: vision.base_url,
        api_key: vision.api_key,
        model: vision.model,
      });
      setMessage(t("saved"));
    } catch (err) {
      setError(String(err));
    }
  };

  const saveScoring = async () => {
    setError(null);
    setMessage(null);
    try {
      await client.saveSettings("scoring", {
        keep_threshold: Number(scoring.keep_threshold),
        review_threshold: Number(scoring.review_threshold),
        semantic_weight: Number(scoring.semantic_weight),
      });
      setMessage(t("saved"));
    } catch (err) {
      setError(String(err));
    }
  };

  return (
    <Box sx={{ display: "grid", gap: 3, maxWidth: 560 }}>
      {message && <Alert severity="success">{message}</Alert>}
      {error && <Alert severity="error">{error}</Alert>}

      <Paper sx={{ p: 2 }}>
        <Typography variant="h6" gutterBottom>
          {t("visionEndpoint")}
        </Typography>
        <Box sx={{ display: "grid", gap: 2, mt: 1 }}>
          <TextField
            label={t("baseUrl")}
            value={vision.base_url}
            onChange={(e) => setVision({ ...vision, base_url: e.target.value })}
            placeholder="http://localhost:8080/v1"
            fullWidth
          />
          <TextField
            label={t("apiKey")}
            value={vision.api_key}
            onChange={(e) => setVision({ ...vision, api_key: e.target.value })}
            type="password"
            fullWidth
          />
          <TextField
            label={t("model")}
            value={vision.model}
            onChange={(e) => setVision({ ...vision, model: e.target.value })}
            fullWidth
          />
          <Button variant="contained" onClick={saveVision} sx={{ justifySelf: "start" }}>
            {t("save")}
          </Button>
        </Box>
      </Paper>

      <Paper sx={{ p: 2 }}>
        <Typography variant="h6" gutterBottom>
          {t("scoring")}
        </Typography>
        <Box sx={{ display: "grid", gap: 2, mt: 1 }}>
          <TextField
            label={t("keepThreshold")}
            value={scoring.keep_threshold}
            onChange={(e) => setScoring({ ...scoring, keep_threshold: e.target.value })}
            fullWidth
          />
          <TextField
            label={t("reviewThreshold")}
            value={scoring.review_threshold}
            onChange={(e) => setScoring({ ...scoring, review_threshold: e.target.value })}
            fullWidth
          />
          <TextField
            label={t("semanticWeight")}
            value={scoring.semantic_weight}
            onChange={(e) => setScoring({ ...scoring, semantic_weight: e.target.value })}
            fullWidth
          />
          <Button variant="contained" onClick={saveScoring} sx={{ justifySelf: "start" }}>
            {t("save")}
          </Button>
        </Box>
      </Paper>
    </Box>
  );
}
