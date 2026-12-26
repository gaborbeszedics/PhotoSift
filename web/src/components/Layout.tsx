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
import { useState, type ReactNode } from "react";

import { LOCALES, useI18n } from "../i18n";

export type ViewName = "dashboard" | "browser" | "item" | "settings" | "logs";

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
  const [langAnchor, setLangAnchor] = useState<HTMLElement | null>(null);
  const tabIndex =
    activeView === "logs"
      ? 3
      : activeView === "settings"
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
          <Typography variant="h6" sx={{ flexGrow: 1 }} noWrap>
            {t("appTitle")}
          </Typography>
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
            const views: ViewName[] = ["dashboard", "browser", "settings", "logs"];
            onNavigate(views[index]);
          }}
        >
          <Tab label={t("navDashboard")} />
          <Tab label={t("navBrowser")} />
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
