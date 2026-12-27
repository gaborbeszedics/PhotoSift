/**
 * Minimal i18n foundation (ADR-0010): message-catalog based with EN and HU
 * catalogs at launch. Components translate via `useI18n().t("key")`.
 */

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export const LOCALE_STORAGE_KEY = "spmanager.locale";

export const en = {
  appTitle: "PhotoSift",
  navDashboard: "Dashboard",
  navBrowser: "Browse",
  navSettings: "Settings",
  navLogs: "Logs",
  logout: "Sign out",

  // Dashboard
  totalItems: "Total items",
  byCategory: "By category",
  keep: "Keep",
  review: "Review",
  discardCandidate: "Discard candidates",
  unscored: "Unscored",
  scan: "Scan",
  startScan: "Start scan",
  scanIdle: "Idle",
  scanRunning: "Running…",
  scanDone: "Last scan finished",
  scanError: "Scan failed",
  scanProgress: "Progress",
  scanEta: "ETA",
  lastReport: "Last report",
  exportCsv: "Export CSV",

  // Browser
  search: "Search path…",
  allCategories: "All categories",
  allReviewStates: "All review states",
  columnPath: "Path",
  columnType: "Type",
  columnSize: "Size",
  columnScore: "Score",
  columnCategory: "Category",
  columnReview: "Review",
  previous: "Previous",
  next: "Next",
  noItems: "No items match the current filters.",

  // Detail
  back: "Back",
  scoreBreakdown: "Score breakdown",
  technicalChecks: "Technical checks",
  semanticAnalysis: "Semantic analysis",
  duplicates: "Duplicate group",
  markReviewed: "Mark reviewed",
  markIgnored: "Mark ignored",
  resetReview: "Reset review",
  hardRule: "Hard rule",
  passed: "Passed",
  failed: "Failed",

  // Settings
  dsmConnection: "Synology Photos connection",
  dsmSourceType: "Media source",
  dsmSourceTypeHelp:
    "API uses the DSM FileStation endpoint; Local scans a mounted folder without any login.",
  dsmSourceTypeApi: "DSM API",
  dsmSourceTypeLocal: "Local folder (SMB mount)",
  dsmLocalFolder: "Local folder path",
  dsmLocalFolderHelp:
    "Absolute path of the mounted photo library, e.g. /volume1/photo or an SMB mount point.",
  dsmHost: "NAS host or address",
  dsmAccount: "Account",
  dsmPassword: "Password",
  dsmFolderId: "Photos folder ID",
  dsmFolderIdHelp:
    "Shared folder name, e.g. \"photo\" (the default Synology Photos library) or any other share.",
  dsmPort: "DSM port (optional)",
  dsmHttps: "Use HTTPS",
  dsmTest: "Test connection",
  dsmTestOk: "Connection OK — {count} items found.",
  dsmTestFailed: "Connection failed.",
  visionTest: "Test connection",
  visionTestOk: "Vision endpoint OK — {count} models available.",
  visionTestFailed: "Vision test failed.",
  togglePasswordVisibility: "Show or hide password",

  // Logs
  logsTitle: "Service log",
  logsAutoRefresh: "Auto refresh",
  logsRefresh: "Refresh",
  logsEmpty: "No log entries yet.",
  visionEndpoint: "Vision endpoint",
  baseUrl: "Base URL",
  apiKey: "API key (optional)",
  model: "Model name",
  scoring: "Scoring",
  keepThreshold: "Keep threshold",
  reviewThreshold: "Review threshold",
  semanticWeight: "Semantic weight",
  save: "Save",
  saved: "Settings saved.",

  // Auth
  signIn: "Sign in",
  setUp: "Create admin account",
  username: "Username",
  password: "Password",
  invalidCredentials: "Invalid username or password.",
  setupDone: "Account created — you are signed in.",
} as const;

export const hu: Readonly<Record<keyof typeof en, string>> = {
  appTitle: "PhotoSift",
  navDashboard: "Áttekintés",
  navBrowser: "Böngészés",
  navSettings: "Beállítások",
  navLogs: "Logok",
  logout: "Kijelentkezés",

  // Dashboard
  totalItems: "Összes elem",
  byCategory: "Kategóriák szerint",
  keep: "Megtartandó",
  review: "Átnézendő",
  discardCandidate: "Eltávolítási jelöltek",
  unscored: "Pontozatlan",
  scan: "Vizsgálat",
  startScan: "Vizsgálat indítása",
  scanIdle: "Tétlen",
  scanRunning: "Folyamat…",
  scanDone: "Az utolsó vizsgálat befejeződött",
  scanError: "A vizsgálat sikertelen",
  scanProgress: "Haladás",
  scanEta: "Becsült hátralévő idő",
  lastReport: "Legutóbbi jelentés",
  exportCsv: "CSV export",

  // Browser
  search: "Keresés útvonalra…",
  allCategories: "Összes kategória",
  allReviewStates: "Összes áttekintési állapot",
  columnPath: "Útvonal",
  columnType: "Típus",
  columnSize: "Méret",
  columnScore: "Pontszám",
  columnCategory: "Kategória",
  columnReview: "Áttekintés",
  previous: "Előző",
  next: "Következő",
  noItems: "Nincs a szűrőknek megfelelő elem.",

  // Detail
  back: "Vissza",
  scoreBreakdown: "Pontszám bontása",
  technicalChecks: "Technikai ellenőrzések",
  semanticAnalysis: "Szemantikai elemzés",
  duplicates: "Duplikáscsoport",
  markReviewed: "Áttekintettnek jelölés",
  markIgnored: "Kihagyás jelölése",
  resetReview: "Áttekintés visszaállítása",
  hardRule: "Kötött szabály",
  passed: "Sikeres",
  failed: "Sikertelen",

  // Settings
  dsmConnection: "Synology Photos kapcsolat",
  dsmSourceType: "Média forrás",
  dsmSourceTypeHelp:
    "Az API a DSM FileStation végpontot használja; a Lokális bejelentkezés nélkül, csatolt mappát szkennel.",
  dsmSourceTypeApi: "DSM API",
  dsmSourceTypeLocal: "Lokális mappa (SMB csatolás)",
  dsmLocalFolder: "Lokális mappa útvonala",
  dsmLocalFolderHelp:
    "A csatolt fényképtár abszolút útvonala, pl. /volume1/photo vagy egy SMB csatolási pont.",
  dsmHost: "NAS host vagy cím",
  dsmAccount: "Fiók",
  dsmPassword: "Jelszó",
  dsmFolderId: "Photos mappaazonosító",
  dsmFolderIdHelp:
    "Megosztott mappa neve, pl. \"photo\" (az alapértelmezett Synology Photos könyvtár) vagy bármilyen másik megosztás.",
  dsmPort: "DSM port (opcionális)",
  dsmHttps: "HTTPS használata",
  dsmTest: "Kapcsolat tesztelése",
  dsmTestOk: "A kapcsolat működik — {count} elem található.",
  dsmTestFailed: "A kapcsolat sikertelen.",
  visionTest: "Kapcsolat tesztelése",
  visionTestOk: "A Vision végpont működik — {count} modell érhető el.",
  visionTestFailed: "A Vision teszt sikertelen.",
  togglePasswordVisibility: "Jelszó megjelenítése vagy elrejtése",

  // Logs
  logsTitle: "Szolgáltatás napló",
  logsAutoRefresh: "Automatikus frissítés",
  logsRefresh: "Frissítés",
  logsEmpty: "Még nincs naplóbejegyzés.",
  visionEndpoint: "Vision végpont",
  baseUrl: "Alap URL",
  apiKey: "API kulcs (opcionális)",
  model: "Modell neve",
  scoring: "Pontozás",
  keepThreshold: "Megtartási küszöb",
  reviewThreshold: "Átnézési küszöb",
  semanticWeight: "Szemantikai súly",
  save: "Mentés",
  saved: "A beállítások mentése kész.",

  // Auth
  signIn: "Bejelentkezés",
  setUp: "Adminisztrátor fiók létrehozása",
  username: "Felhasználónév",
  password: "Jelszó",
  invalidCredentials: "Érvénytelen felhasználónév vagy jelszó.",
  setupDone: "A fiók létrejött — bejelentkeztünk.",
};

export type MessageKey = keyof typeof en;

const catalogs: Record<string, Readonly<Record<MessageKey, string>>> = { en, hu };

/** Locales offered in the language menu; extend here when adding languages. */
export const LOCALES: ReadonlyArray<{ code: string; label: string }> = [
  { code: "en", label: "English" },
  { code: "hu", label: "Magyar" },
];

interface I18nValue {
  locale: string;
  setLocale: (locale: string) => void;
  t: (key: MessageKey, params?: Record<string, string>) => string;
}

const I18nContext = createContext<I18nValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<string>(
    () => localStorage.getItem(LOCALE_STORAGE_KEY) ?? "en"
  );

  const setLocale = useCallback((next: string) => {
    setLocaleState(next);
    localStorage.setItem(LOCALE_STORAGE_KEY, next);
  }, []);

  const t = useCallback(
    (key: MessageKey, params?: Record<string, string>): string => {
      let text = catalogs[locale]?.[key] ?? en[key];
      if (params) {
        for (const [name, value] of Object.entries(params)) {
          text = text.replaceAll(`{${name}}`, value);
        }
      }
      return text;
    },
    [locale]
  );

  const value = useMemo(() => ({ locale, setLocale, t }), [locale, setLocale, t]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nValue {
  const context = useContext(I18nContext);
  if (!context) throw new Error("useI18n must be used within I18nProvider");
  return context;
}
