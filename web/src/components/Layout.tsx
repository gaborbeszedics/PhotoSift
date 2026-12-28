import {
  AppBar,
  Box,
  Button,
  Container,
  IconButton,
  ListItemIcon,
  ListItemText,
  Menu,
  MenuItem,
  Tab,
  Tabs,
  Toolbar,
  Typography,
} from "@mui/material";
import TranslateIcon from "@mui/icons-material/Translate";
import CheckIcon from "@mui/icons-material/Check";
import { useEffect, useState, type ReactNode } from "react";

import { type ApiClient } from "../api/client";
import { LOCALES, useI18n } from "../i18n";

export type ViewName =
  | "dashboard"
  | "browser"
  | "duplicates"
  | "compress"
  | "item"
  | "settings"
  | "logs";

interface LayoutProps {
  client: ApiClient;
  activeView: ViewName;
  onNavigate: (view: ViewName) => void;
  onLogout: () => void;
  children: ReactNode;
}

export default function Layout({
  client,
  activeView,
  onNavigate,
  onLogout,
  children,
}: LayoutProps) {
  const { t, locale, setLocale } = useI18n();
  const [langAnchor, setLangAnchor] = useState<HTMLElement | null>(null);
  const [versionLabel, setVersionLabel] = useState<string>("");

  useEffect(() => {
    let cancelled = false;
    client
      .getVersion()
      .then((info) => {
        if (cancelled) return;
        let label = info.version;
        if (info.build > 0) label += ` · build ${info.build}`;
        if (info.built_at) label += ` · ${info.built_at}`;
        setVersionLabel(label);
      })
      .catch(() => {
        // Version is decorative; ignore failures.
      });
    return () => {
      cancelled = true;
    };
  }, [client]);
  const tabIndex =
    activeView === "logs"
      ? 5
      : activeView === "settings"
        ? 4
        : activeView === "compress"
          ? 3
          : activeView === "duplicates"
            ? 2
            : activeView === "browser" || activeView === "item"
              ? 1
              : 0;

  return (
    <Box sx={{ minHeight: "100vh", bgcolor: "background.default" }}>
      <AppBar position="static">
        <Toolbar sx={{ px: { xs: 1.5, sm: 2 }, minHeight: { xs: 56, sm: 64 } }}>
          <Box
            sx={{
              width: 10,
              height: 10,
              borderRadius: "50%",
              bgcolor: "primary.main",
              mr: 1.5,
              flexShrink: 0,
            }}
            aria-hidden
          />
          <Box
            sx={{
              flexGrow: 1,
              display: "flex",
              alignItems: "baseline",
              gap: 1,
              minWidth: 0,
            }}
          >
            <Typography variant="h6" noWrap>
              {t("appTitle")}
            </Typography>
            {versionLabel && (
              <Typography
                variant="body2"
                sx={{ opacity: 0.75, whiteSpace: "nowrap" }}
                noWrap
              >
                ({versionLabel})
              </Typography>
            )}
          </Box>
          <IconButton
            color="inherit"
            aria-label="language menu"
            onClick={(event) => setLangAnchor(event.currentTarget)}
          >
            <TranslateIcon />
          </IconButton>
          <Menu
            anchorEl={langAnchor}
            open={langAnchor !== null}
            onClose={() => setLangAnchor(null)}
          >
            {LOCALES.map(({ code, label }) => (
              <MenuItem
                key={code}
                selected={locale === code}
                onClick={() => {
                  setLocale(code);
                  setLangAnchor(null);
                }}
              >
                <ListItemIcon sx={{ minWidth: 32 }}>
                  {locale === code ? <CheckIcon fontSize="small" /> : null}
                </ListItemIcon>
                <ListItemText>{label}</ListItemText>
              </MenuItem>
            ))}
          </Menu>
          <Button color="inherit" size="small" onClick={onLogout}>
            {t("logout")}
          </Button>
        </Toolbar>
        <Tabs
          value={tabIndex}
          textColor="inherit"
          indicatorColor="secondary"
          variant="fullWidth"
          scrollButtons="auto"
          allowScrollButtonsMobile
          onChange={(_, index: number) => {
            const views: ViewName[] = [
              "dashboard",
              "browser",
              "duplicates",
              "compress",
              "settings",
              "logs",
            ];
            onNavigate(views[index]);
          }}
        >
          <Tab label={t("navDashboard")} />
          <Tab label={t("navBrowser")} />
          <Tab label={t("navDuplicates")} />
          <Tab label={t("navCompress")} />
          <Tab label={t("navSettings")} />
          <Tab label={t("navLogs")} />
        </Tabs>
      </AppBar>
      <Container maxWidth="lg" sx={{ py: { xs: 2, sm: 3 }, px: { xs: 1.5, sm: 3 } }}>
        {children}
      </Container>
    </Box>
  );
}
