import {
  AppBar,
  Box,
  Button,
  Container,
  IconButton,
  Tab,
  Tabs,
  Toolbar,
  Tooltip,
  Typography,
} from "@mui/material";
import TranslateIcon from "@mui/icons-material/Translate";
import type { ReactNode } from "react";

import { useI18n } from "../i18n";

export type ViewName = "dashboard" | "browser" | "item" | "settings";

interface LayoutProps {
  activeView: ViewName;
  onNavigate: (view: ViewName) => void;
  onLogout: () => void;
  children: ReactNode;
}

export default function Layout({
  activeView,
  onNavigate,
  onLogout,
  children,
}: LayoutProps) {
  const { t, locale, setLocale } = useI18n();
  const tabIndex =
    activeView === "settings" ? 2 : activeView === "browser" || activeView === "item" ? 1 : 0;

  return (
    <Box sx={{ minHeight: "100vh", bgcolor: "background.default" }}>
      <AppBar position="static">
        <Toolbar>
          <Typography variant="h6" sx={{ flexGrow: 1 }}>
            {t("appTitle")}
          </Typography>
          <Tooltip title={locale === "hu" ? "English" : "Magyar"}>
            <IconButton
              color="inherit"
              aria-label="toggle language"
              onClick={() => setLocale(locale === "hu" ? "en" : "hu")}
            >
              <TranslateIcon />
            </IconButton>
          </Tooltip>
          <Button color="inherit" onClick={onLogout}>
            {t("logout")}
          </Button>
        </Toolbar>
        <Tabs
          value={tabIndex}
          textColor="inherit"
          indicatorColor="secondary"
          onChange={(_, index: number) => {
            const views: ViewName[] = ["dashboard", "browser", "settings"];
            onNavigate(views[index]);
          }}
        >
          <Tab label={t("navDashboard")} />
          <Tab label={t("navBrowser")} />
          <Tab label={t("navSettings")} />
        </Tabs>
      </AppBar>
      <Container maxWidth="lg" sx={{ py: 3 }}>
        {children}
      </Container>
    </Box>
  );
}
