import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Paper,
  TextField,
  Typography,
} from "@mui/material";
import { useEffect, useState, type FormEvent } from "react";

import type { ApiClient } from "../api/client";
import { useI18n } from "../i18n";

interface AuthGateProps {
  client: ApiClient;
  onAuthenticated: (token: string) => void;
}

export default function AuthGate({ client, onAuthenticated }: AuthGateProps) {
  const { t } = useI18n();
  const [configured, setConfigured] = useState<boolean | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    client
      .authStatus()
      .then((status) => setConfigured(status.configured))
      .catch(() => setConfigured(false));
  }, [client]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = configured
        ? await client.login(username, password)
        : await client.setup(username, password);
      onAuthenticated(result.token);
    } catch (err) {
      setError(configured ? t("invalidCredentials") : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (configured === null) {
    return (
      <Box sx={{ display: "flex", justifyContent: "center", pt: 8 }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box
      sx={{
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        minHeight: "100vh",
      }}
    >
      <Paper sx={{ p: 4, width: 380 }} elevation={3}>
        <Typography variant="h5" gutterBottom>
          {t("appTitle")}
        </Typography>
        <Typography variant="subtitle1" color="text.secondary" gutterBottom>
          {configured ? t("signIn") : t("setUp")}
        </Typography>
        <Box component="form" onSubmit={submit} sx={{ mt: 2, display: "grid", gap: 2 }}>
          {error && <Alert severity="error">{error}</Alert>}
          <TextField
            label={t("username")}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            required
          />
          <TextField
            label={t("password")}
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={configured ? "current-password" : "new-password"}
            required
          />
          <Button type="submit" variant="contained" disabled={busy}>
            {configured ? t("signIn") : t("setUp")}
          </Button>
        </Box>
      </Paper>
    </Box>
  );
}
