import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  FormControlLabel,
  IconButton,
  InputAdornment,
  Paper,
  MenuItem,
  Slider,
  Stack,
  Switch,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import VisibilityOffIcon from "@mui/icons-material/VisibilityOff";
import VisibilityIcon from "@mui/icons-material/Visibility";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import FolderIcon from "@mui/icons-material/Folder";
import { useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import FolderPicker from "../components/FolderPicker";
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
  source_type: "api" | "local";
}

interface VisionForm {
  base_url: string;
  api_key: string;
  model: string;
  response_language: string;
}

interface ScoringForm {
  keep_threshold: string;
  review_threshold: string;
  semantic_weight: string;
  scan_workers: string;
  blur_variance_threshold: string;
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
    source_type: "api",
  });
  const [vision, setVision] = useState<VisionForm>({
    base_url: "",
    api_key: "",
    model: "",
    response_language: "auto",
  });
  const [scoring, setScoring] = useState<ScoringForm>({
    keep_threshold: "0.65",
    review_threshold: "0.40",
    semantic_weight: "0.30",
    scan_workers: "4",
    blur_variance_threshold: "100",
  });
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pickerOpen, setPickerOpen] = useState(false);
  // Folder-switch confirmation: the folder_id as last persisted, and whether a
  // switch that would discard existing results is awaiting user confirmation.
  const [originalFolderId, setOriginalFolderId] = useState<string>("");
  const [pendingFolderSwitch, setPendingFolderSwitch] = useState(false);

  useEffect(() => {
    client
      .getSettings()
      .then((response) => {
        const stored = response.settings ?? {};
        const d = (stored["dsm"] ?? {}) as Record<string, unknown>;
        const v = (stored["vision"] ?? {}) as Record<string, unknown>;
        const s = (stored["scoring"] ?? {}) as Record<string, unknown>;
        const folderId = typeof d["folder_id"] === "string" ? d["folder_id"] : "";
        setDsm({
          host: typeof d["host"] === "string" ? d["host"] : "",
          account: typeof d["account"] === "string" ? d["account"] : "",
          password: typeof d["password"] === "string" ? d["password"] : "",
          folder_id: folderId,
          https: d["https"] !== false,
          port: d["port"] != null ? String(d["port"]) : "",
          source_type: d["source_type"] === "local" ? "local" : "api",
        });
        setOriginalFolderId(folderId);
        setVision({
          base_url: typeof v["base_url"] === "string" ? v["base_url"] : "",
          api_key: typeof v["api_key"] === "string" ? v["api_key"] : "",
          model: typeof v["model"] === "string" ? v["model"] : "",
          response_language:
            typeof v["response_language"] === "string" ? v["response_language"] : "auto",
        });
        setScoring({
          keep_threshold: String(s["keep_threshold"] ?? "0.65"),
          review_threshold: String(s["review_threshold"] ?? "0.40"),
          semantic_weight: String(s["semantic_weight"] ?? "0.30"),
          scan_workers: String(s["scan_workers"] ?? "4"),
          blur_variance_threshold: String(s["blur_variance_threshold"] ?? "100"),
        });
      })
      .catch((err) => setError(String(err)));
  }, [client]);

  const [showPassword, setShowPassword] = useState(false);
  const [dsmTest, setDsmTest] = useState<{ ok: boolean; text: string } | null>(null);

  const persistDsm = async () => {
    await client.saveSettings("dsm", {
      host: dsm.host,
      account: dsm.account,
      password: dsm.password,
      folder_id: dsm.folder_id,
      https: dsm.https,
      port: dsm.port.trim() === "" ? null : Number(dsm.port),
      source_type: dsm.source_type,
    });
    setMessage(t("saved"));
  };

  const saveDsm = async () => {
    setError(null);
    setMessage(null);
    // Switching between two real source folders discards the previous scan
    // results, so warn the user (and offer a chance to export first) when
    // results exist. Initial folder setup (nothing configured before) is not a
    // "switch" and must not nag.
    if (originalFolderId !== "" && dsm.folder_id !== originalFolderId) {
      try {
        const stats = await client.getStats();
        if ((stats.total_items ?? 0) > 0) {
          setPendingFolderSwitch(true);
          return;
        }
      } catch {
        // If the result count cannot be determined, fall through to a plain save.
      }
    }
    try {
      await persistDsm();
      setOriginalFolderId(dsm.folder_id);
    } catch (err) {
      setError(String(err));
    }
  };

  const confirmFolderSwitch = async () => {
    setPendingFolderSwitch(false);
    setError(null);
    setMessage(null);
    try {
      await client.resetScan();
      await persistDsm();
      setOriginalFolderId(dsm.folder_id);
    } catch (err) {
      setError(String(err));
    }
  };

  const cancelFolderSwitch = () => {
    setPendingFolderSwitch(false);
    // Revert to the previously persisted folder so nothing changes.
    setDsm((current) => ({ ...current, folder_id: originalFolderId }));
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
        source_type: dsm.source_type,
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
        response_language: vision.response_language,
      });
      setMessage(t("saved"));
    } catch (err) {
      setError(String(err));
    }
  };

  const [visionTest, setVisionTest] = useState<{ ok: boolean; text: string } | null>(null);

  const testVisionConnection = async () => {
    setError(null);
    setMessage(null);
    setVisionTest(null);
    try {
      const result = await client.testVision({
        base_url: vision.base_url,
        api_key: vision.api_key,
        model: vision.model,
      });
      if (result.ok) {
        const models = result.models ?? [];
        // Auto-fill the model field with the first available model when the
        // current value is empty or not offered by the endpoint.
        if (models.length > 0 && !models.includes(vision.model)) {
          setVision((current) => ({ ...current, model: models[0] }));
        }
        setVisionTest({
          ok: true,
          text: t("visionTestOk", { count: String(models.length) }),
        });
      } else {
        setVisionTest({ ok: false, text: result.error ?? t("visionTestFailed") });
      }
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
        scan_workers: Number(scoring.scan_workers),
        blur_variance_threshold: Number(scoring.blur_variance_threshold),
      });
      setMessage(t("saved"));
    } catch (err) {
      setError(String(err));
    }
  };

  return (
    <Box sx={{ display: "grid", gap: 3 }}>
      {message && <Alert severity="success">{message}</Alert>}
      {error && <Alert severity="error">{error}</Alert>}

      <Box
        sx={{
          display: "grid",
          gap: 3,
          gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" },
        }}
      >
      <Paper sx={{ p: 2 }}>
        <Typography variant="h6" gutterBottom>
          {t("dsmConnection")}
        </Typography>
        <Box sx={{ display: "grid", gap: 2, mt: 1 }}>
          <TextField
            select
            label={t("dsmSourceType")}
            value={dsm.source_type}
            onChange={(e) =>
              setDsm({ ...dsm, source_type: e.target.value as DsmForm["source_type"] })
            }
            helperText={t("dsmSourceTypeHelp")}
            fullWidth
          >
            <MenuItem value="api">{t("dsmSourceTypeApi")}</MenuItem>
            <MenuItem value="local">{t("dsmSourceTypeLocal")}</MenuItem>
          </TextField>
          {dsm.source_type === "api" && (
            <>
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
            </>
          )}
          <TextField
            label={dsm.source_type === "local" ? t("dsmLocalFolder") : t("dsmFolderId")}
            helperText={dsm.source_type === "local" ? t("dsmLocalFolderHelp") : t("dsmFolderIdHelp")}
            value={dsm.folder_id}
            onChange={(e) => setDsm({ ...dsm, folder_id: e.target.value })}
            placeholder={dsm.source_type === "local" ? "/volume1/photo" : undefined}
            fullWidth
            InputProps={
              dsm.source_type === "local"
                ? {
                    endAdornment: (
                      <InputAdornment position="end">
                        <Tooltip title={t("browseFolder")} arrow>
                          <IconButton
                            aria-label={t("browseFolder")}
                            edge="end"
                            onClick={() => setPickerOpen(true)}
                          >
                            <FolderIcon />
                          </IconButton>
                        </Tooltip>
                      </InputAdornment>
                    ),
                  }
                : undefined
            }
          />
          {dsm.source_type === "api" && (
            <>
              <TextField
                label={t("dsmPort")}
                value={dsm.port}
                onChange={(e) => setDsm({ ...dsm, port: e.target.value })}
                type="number"
                placeholder="5001"
                helperText={t("dsmPortHelp")}
                fullWidth
              />
              <FormControlLabel
                control={<Switch checked={dsm.https} onChange={(e) => setDsm({ ...dsm, https: e.target.checked })} />}
                label={t("dsmHttps")}
              />
            </>
          )}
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
          <TextField
            select
            label={t("aiResponseLanguage")}
            helperText={t("aiResponseLanguageHelp")}
            value={vision.response_language}
            onChange={(e) => setVision({ ...vision, response_language: e.target.value })}
            fullWidth
          >
            <MenuItem value="auto">{t("aiLangAuto")}</MenuItem>
            <MenuItem value="en">English</MenuItem>
            <MenuItem value="hu">Magyar</MenuItem>
          </TextField>
          {visionTest && (
            <Alert severity={visionTest.ok ? "success" : "error"}>{visionTest.text}</Alert>
          )}
          <Stack direction="row" spacing={1}>
            <Button variant="contained" onClick={saveVision}>
              {t("save")}
            </Button>
            <Button variant="outlined" onClick={testVisionConnection}>
              {t("visionTest")}
            </Button>
          </Stack>
        </Box>
      </Paper>

      <Paper sx={{ p: 2 }}>
        <Typography variant="h6" gutterBottom>
          {t("scoring")}
        </Typography>
        <Box sx={{ display: "grid", gap: 2, mt: 1 }}>
          <Slider
            valueLabelDisplay="auto"
            value={Number(scoring.keep_threshold)}
            onChange={(_e, value) =>
              setScoring({ ...scoring, keep_threshold: String(value as number) })
            }
            min={0}
            max={1}
            step={0.05}
            getAriaLabel={() => t("keepThreshold")}
          />
          <Typography variant="body2" color="text.secondary">
            {t("keepThreshold")}: {Number(scoring.keep_threshold).toFixed(2)}{" "}
            <Tooltip title={t("keepThresholdHelp")} arrow>
              <InfoOutlinedIcon
                fontSize="small"
                sx={{ verticalAlign: "text-bottom", color: "text.disabled" }}
              />
            </Tooltip>
          </Typography>
          <Slider
            valueLabelDisplay="auto"
            value={Number(scoring.review_threshold)}
            onChange={(_e, value) =>
              setScoring({ ...scoring, review_threshold: String(value as number) })
            }
            min={0}
            max={1}
            step={0.05}
            getAriaLabel={() => t("reviewThreshold")}
          />
          <Typography variant="body2" color="text.secondary">
            {t("reviewThreshold")}: {Number(scoring.review_threshold).toFixed(2)}{" "}
            <Tooltip title={t("reviewThresholdHelp")} arrow>
              <InfoOutlinedIcon
                fontSize="small"
                sx={{ verticalAlign: "text-bottom", color: "text.disabled" }}
              />
            </Tooltip>
          </Typography>
          <Slider
            valueLabelDisplay="auto"
            value={Number(scoring.semantic_weight)}
            onChange={(_e, value) =>
              setScoring({ ...scoring, semantic_weight: String(value as number) })
            }
            min={0}
            max={1}
            step={0.05}
            getAriaLabel={() => t("semanticWeight")}
          />
          <Typography variant="body2" color="text.secondary">
            {t("semanticWeight")}: {Number(scoring.semantic_weight).toFixed(2)}{" "}
            <Tooltip title={t("semanticWeightHelp")} arrow>
              <InfoOutlinedIcon
                fontSize="small"
                sx={{ verticalAlign: "text-bottom", color: "text.disabled" }}
              />
            </Tooltip>
          </Typography>
          <Slider
            valueLabelDisplay="auto"
            value={Number(scoring.scan_workers)}
            onChange={(_e, value) =>
              setScoring({ ...scoring, scan_workers: String(value as number) })
            }
            min={1}
            max={32}
            step={1}
            marks
            getAriaLabel={() => t("scanWorkers")}
          />
          <Typography variant="body2" color="text.secondary">
            {t("scanWorkers")}: {Number(scoring.scan_workers)}{" "}
            <Tooltip title={t("scanWorkersHelp")} arrow>
              <InfoOutlinedIcon
                fontSize="small"
                sx={{ verticalAlign: "text-bottom", color: "text.disabled" }}
              />
            </Tooltip>
          </Typography>
          <Slider
            valueLabelDisplay="auto"
            value={Number(scoring.blur_variance_threshold)}
            onChange={(_e, value) =>
              setScoring({ ...scoring, blur_variance_threshold: String(value as number) })
            }
            min={10}
            max={1000}
            step={10}
            getAriaLabel={() => t("blurThreshold")}
          />
          <Typography variant="body2" color="text.secondary">
            {t("blurThreshold")}: {Number(scoring.blur_variance_threshold)}{" "}
            <Tooltip title={t("blurThresholdHelp")} arrow>
              <InfoOutlinedIcon
                fontSize="small"
                sx={{ verticalAlign: "text-bottom", color: "text.disabled" }}
              />
            </Tooltip>
          </Typography>
          <Button variant="contained" onClick={saveScoring} sx={{ justifySelf: "start" }}>
            {t("save")}
          </Button>
        </Box>
      </Paper>

      <FolderPicker
        client={client}
        open={pickerOpen}
        initialPath={dsm.folder_id || "/"}
        onClose={() => setPickerOpen(false)}
        onSelect={(path) => {
          setDsm({ ...dsm, folder_id: path });
          setPickerOpen(false);
        }}
      />

      <Dialog open={pendingFolderSwitch} onClose={cancelFolderSwitch}>
        <DialogTitle>{t("folderSwitchConfirmTitle")}</DialogTitle>
        <DialogContent>
          <DialogContentText>{t("folderSwitchConfirmBody")}</DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={cancelFolderSwitch}>{t("folderSwitchCancel")}</Button>
          <Button onClick={confirmFolderSwitch} variant="contained" color="warning">
            {t("folderSwitchConfirmOk")}
          </Button>
        </DialogActions>
      </Dialog>
      </Box>
    </Box>
  );
}
