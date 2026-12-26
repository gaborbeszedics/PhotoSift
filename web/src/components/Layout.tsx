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
          <Typography variant="h6" sx={{ flexGrow: 1 }} noWrap>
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
            const views: ViewName[] = ["dashboard", "browser", "settings"];
            onNavigate(views[index]);
          }}
        >
          <Tab label={t("navDashboard")} />
          <Tab label={t("navBrowser")} />
          <Tab label={t("navSettings")} />
        </Tabs>
      </AppBar>
      <Container maxWidth="lg" sx={{ py: { xs: 2, sm: 3 }, px: { xs: 1.5, sm: 3 } }}>
        {children}
      </Container>
    </Box>
  );
}
