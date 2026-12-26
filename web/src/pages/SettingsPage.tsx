import {
  Alert,
  Box,
  Button,
  FormControlLabel,
  IconButton,
  InputAdornment,
  Paper,
  Stack,
  Switch,
  TextField,
  Typography,
} from "@mui/material";
import VisibilityOffIcon from "@mui/icons-material/VisibilityOff";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import { useI18n } from "../i18n";

interface SettingsPageProps {
  client: ApiClient;
}

interface DsmForm {
  host: string;
  account: string;
  password: string;
  folder_id: string;
  https: boolean;
  port: string;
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
  const [dsm, setDsm] = useState<DsmForm>({
    host: "",
    account: "",
    password: "",
    folder_id: "",
    https: true,
    port: "",
  });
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
        const d = (stored["dsm"] ?? {}) as Record<string, unknown>;
        const v = (stored["vision"] ?? {}) as Record<string, unknown>;
        const s = (stored["scoring"] ?? {}) as Record<string, unknown>;
        setDsm({
          host: typeof d["host"] === "string" ? d["host"] : "",
          account: typeof d["account"] === "string" ? d["account"] : "",
          password: typeof d["password"] === "string" ? d["password"] : "",
          folder_id: typeof d["folder_id"] === "string" ? d["folder_id"] : "",
          https: d["https"] !== false,
          port: d["port"] != null ? String(d["port"]) : "",
        });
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

  const [showPassword, setShowPassword] = useState(false);
  const [dsmTest, setDsmTest] = useState<{ ok: boolean; text: string } | null>(null);

  const saveDsm = async () => {
    setError(null);
    setMessage(null);
    try {
      await client.saveSettings("dsm", {
        host: dsm.host,
        account: dsm.account,
        password: dsm.password,
        folder_id: dsm.folder_id,
        https: dsm.https,
        port: dsm.port.trim() === "" ? null : Number(dsm.port),
      });
      setMessage(t("saved"));
    } catch (err) {
      setError(String(err));
    }
  };

  const testDsmConnection = async () => {
    setError(null);
    setMessage(null);
    setDsmTest(null);
    try {
      const result = await client.testDsm({
        host: dsm.host,
        account: dsm.account,
        password: dsm.password,
        folder_id: dsm.folder_id,
        https: dsm.https,
        port: dsm.port.trim() === "" ? null : Number(dsm.port),
      });
      if (result.ok) {
        setDsmTest({ ok: true, text: t("dsmTestOk", { count: String(result.items ?? 0) }) });
      } else {
        setDsmTest({ ok: false, text: result.error ?? t("dsmTestFailed") });
      }
    } catch (err) {
      setError(String(err));
    }
  };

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
          {t("dsmConnection")}
        </Typography>
        <Box sx={{ display: "grid", gap: 2, mt: 1 }}>
          <TextField
            label={t("dsmHost")}
            value={dsm.host}
            onChange={(e) => setDsm({ ...dsm, host: e.target.value })}
            placeholder="192.168.1.100"
            fullWidth
          />
          <TextField
            label={t("dsmAccount")}
            value={dsm.account}
            onChange={(e) => setDsm({ ...dsm, account: e.target.value })}
            autoComplete="off"
            fullWidth
          />
          <TextField
            label={t("dsmPassword")}
            value={dsm.password}
            onChange={(e) => setDsm({ ...dsm, password: e.target.value })}
            type={showPassword ? "text" : "password"}
            autoComplete="new-password"
            fullWidth
            slotProps={{
              input: {
                endAdornment: (
                  <InputAdornment position="end">
                    <IconButton
                      aria-label={t("togglePasswordVisibility")}
                      edge="end"
                      onClick={() => setShowPassword((visible) => !visible)}
                    >
                      {showPassword ? <VisibilityOffIcon /> : <VisibilityIcon />}
                    </IconButton>
                  </InputAdornment>
                ),
              },
            }}
          />
          <TextField
            label={t("dsmFolderId")}
            helperText={t("dsmFolderIdHelp")}
            value={dsm.folder_id}
            onChange={(e) => setDsm({ ...dsm, folder_id: e.target.value })}
            fullWidth
          />
          <TextField
            label={t("dsmPort")}
            value={dsm.port}
            onChange={(e) => setDsm({ ...dsm, port: e.target.value })}
            type="number"
            placeholder="5001"
            fullWidth
          />
          <FormControlLabel
            control={<Switch checked={dsm.https} onChange={(e) => setDsm({ ...dsm, https: e.target.checked })} />}
            label={t("dsmHttps")}
          />
          {dsmTest && (
            <Alert severity={dsmTest.ok ? "success" : "error"}>{dsmTest.text}</Alert>
          )}
          <Stack direction="row" spacing={1}>
            <Button variant="contained" onClick={saveDsm}>
              {t("save")}
            </Button>
            <Button variant="outlined" onClick={testDsmConnection}>
              {t("dsmTest")}
            </Button>
          </Stack>
        </Box>
      </Paper>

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
