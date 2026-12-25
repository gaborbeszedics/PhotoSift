import { CssBaseline, ThemeProvider, createTheme } from "@mui/material";
import { createRoot } from "react-dom/client";

import App from "./App";
import { I18nProvider } from "./i18n";

const theme = createTheme({
  palette: { mode: "light" },
});

const rootElement = document.getElementById("root");
if (!rootElement) throw new Error("root element missing");

createRoot(rootElement).render(
  <ThemeProvider theme={theme}>
    <CssBaseline />
    <I18nProvider>
      <App />
    </I18nProvider>
  </ThemeProvider>
);
