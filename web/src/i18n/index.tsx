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
  navDuplicates: "Duplicates",
  navCompress: "Compress",
  navSettings: "Settings",
  navLogs: "Logs",
  logout: "Sign out",

  // Dashboard
  totalItems: "Total items",
  dsmNotConfigured:
    "No media source is connected yet — link your Synology Photos library (or a local folder) in Settings, then start a scan.",
  openSettings: "Open settings",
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
  scanEnumerating: "Reading the folder tree…",
  scanActiveFiles: "Files in progress",
  scanActiveFilesMore: "+{count} more…",
  stageEnumerate: "Folder read",
  stageProbe: "FFprobe",
  stageChecks: "Checks",
  stageFrame: "Frame",
  stageVision: "Vision AI",
  stageScoring: "Scoring",
  lastReport: "Last report",
  exportCsv: "Export CSV",

  // Review queue
  reviewQueue: "Review queue",
  reviewQueueEmpty: "Nothing waiting for your decision — every item is already reviewed or kept.",
  reviewQueueEnd: "That's all the pending items.",
  deleteItem: "Delete item",
  deleteNotImplemented:
    "Deleting media from the NAS is not implemented yet — PhotoSift never modifies your files. Use File Station to remove items manually for now.",
  close: "Close",

  // Media viewer
  viewMedia: "View media",
  videoNotSupported: "Your browser does not support video playback.",
  compressionEstimate: "WebP compression estimate",
  currentFormat: "Current",
  estimatedFormat: "Estimated WebP",
  compressionRatio: "Savings",
  compressionUnavailable: "Compression estimate unavailable for this file.",

  // Compression & deletion (write-permission-gated, user-initiated)
  compress: "Compress to WebP",
  compressing: "Compressing…",
  compressDone: "WebP created: {path} ({size}). The original was kept — delete it separately to free space.",
  compressFailed: "Compression failed.",

  // Compress tab (bulk workspace)
  compressSelectedCount: "{count} selected",
  compressSelectAll: "Select all",
  compressClearSelection: "Clear selection",
  compressBulkButton: "Compress selected",
  compressBulkRunning: "Compressing {done}/{total}…",
  compressBulkDone: "{ok} of {total} compressed.",
  compressEstimating: "Estimating {done}/{total}…",
  compressNoItems: "No compressible images found. Run a scan first.",
  compressFile: "File",
  compressCurrent: "Current",
  compressEstimated: "Estimated",
  compressStatus: "Status",
  compressEstimateFailed: "Estimate unavailable",
  compressCompressed: "Compressed",
  compressTotalSavings: "Estimated savings for selection",
  compressSummaryDetail:
    "{counted} of {selected} selected items estimated · {original} → {estimated}",

  deleteItem2: "Delete file",
  deleteConfirmTitle: "Delete this file?",
  deleteConfirmText:
    "This permanently removes the file from disk and its analysis record. This cannot be undone. The PhotoSift service account needs write permission on the folder.",
  deleteConfirmAction: "Delete permanently",
  deleting: "Deleting…",
  deleteDone: "File deleted.",
  deleteFailed: "Deletion failed.",

  // Duplicates comparison workspace
  duplicatesEmpty: "No duplicate groups found. Run a scan first.",
  duplicatesGroupCount: "{count} groups",
  duplicatesGroupLabel: "Group {n}",
  duplicatesMemberCount: "{count} items",
  compareLayered: "Layered mode",
  compareSlider: "Slider mode",
  layeredOpacity: "Top image opacity",
  sliderPosition: "Comparison position",
  sideLeft: "Left",
  sideRight: "Right",
  dupDimensions: "Dimensions",
  dupDate: "Date",
  dupScoreLabel: "Score",
  keepLeft: "Keep left",
  keepRight: "Keep right",
  keepBoth: "Keep both",
  keptBoth: "Both copies kept.",
  deletedOk: "Deleted: {path}",
  writePermissionHint:
    "Compression and deletion require write permission on the media folder for the PhotoSift service account (sc-photosift). Grant it before using these features.",

  // Folder picker
  browseFolder: "Browse…",
  folderPickerTitle: "Choose a folder",
  selectFolder: "Select this folder",
  parentDir: "Up one level",
  emptyFolder: "No readable subfolders here.",

  // Folder switch confirmation
  folderSwitchConfirmTitle: "Switch source folder?",
  folderSwitchConfirmBody:
    "Changing the folder discards all results from the previous scan. Export them first if you need to keep them — cancelling keeps the current folder and its results.",
  folderSwitchCancel: "Keep current folder",
  folderSwitchConfirmOk: "Exported, switch folder",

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
  columnThumb: "Preview",
  columnName: "File",
  columnChecks: "Checks",
  checksNone: "No checks yet",
  checkVision: "AI",

  // Shared pagination controls
  paginationFirst: "First page",
  paginationLast: "Last page",
  paginationGoTo: "Go to page…",
  paginationOf: "Page {page} of {count}",
  previous: "Previous",
  next: "Next",
  noItems: "No items match the current filters.",

  // Category / review-state / media-type labels (table cells, chips, filters)
  categoryKeep: "Keep",
  categoryReview: "Review",
  categoryDiscard: "Discard candidate",
  categoryUnscored: "Unscored",
  reviewNone: "Waiting",
  reviewReviewed: "Reviewed",
  reviewIgnored: "Ignored",
  typePhoto: "Photo",
  typeVideo: "Video",

  // Detail
  back: "Back",
  scoreBreakdown: "Score breakdown",
  technicalChecks: "Technical checks",
  columnCheck: "Check",
  columnContribution: "Contribution",
  columnStatus: "Status",
  columnMeaning: "What it means",
  meaningBlackFrame: "Share of dark or black frames; 1.00 means no black frames.",
  meaningBlur: "Sharpness from Laplacian variance; higher means sharper.",
  meaningCorruption: "File integrity (decode errors); 1.00 means intact.",
  meaningExposure: "Brightness balance; 1.00 means well exposed.",
  meaningResolution: "Pixel count vs. the minimum requirement; 1.00 means sufficient resolution.",
  meaningVideoDuration: "Video length vs. the minimum; 1.00 means long enough.",
  meaningSemantic: "AI assessment of content relevance and subject quality.",
  meaningAchieved: "achieved score {score} — {status}",
  infoPanelHelp: "Explain this panel",
  scoreBreakdownInfoTitle: "About the score breakdown",
  scoreBreakdownInfoBody:
    "Each row shows how much one analysis step contributed to the item's total score. The contribution is the check's own score (0–1) multiplied by its weight, so a higher value means that step judged the photo more favorably. The 'What it means' column explains each check in plain words and repeats the achieved score with its pass/fail status. A step missing from this table was not measured, which makes the total score partial (see the orange 'Partial score' chip).",
  technicalChecksInfoTitle: "About the technical checks",
  technicalChecksInfoBody:
    "Each technical check re-examines one aspect of the file: resolution, corruption, black frames, blur, exposure and video duration. The score column shows the raw 0–1 result; the status chip tells whether the check passed or failed, and an orange 'Not performed' chip means the check could not run (for example FFmpeg could not decode the file). If a check fails: compare its value with the explanation in the score breakdown's 'What it means' column, then use the refresh button on the row to re-run just that check after fixing the underlying issue (for example re-exporting a corrupted file), or press 'Full re-analysis' at the top to redo everything. A failed corruption or black-frame check usually marks the item as a discard candidate — review it and delete it if you agree.",
  semanticAnalysis: "Semantic analysis",
  semanticDescription: "Description",
  semanticTags: "Tags (comma separated)",
  semanticIssues: "Issues (comma separated)",
  semanticQuality: "Quality (0–1)",
  semanticRelevance: "Relevance (0–1)",
  saveSemantic: "Save corrections",
  semanticSaved: "Semantic analysis corrections saved.",
  duplicates: "Duplicate group",
  markReviewed: "Mark reviewed",
  markIgnored: "Mark ignored",
  resetReview: "Reset review",
  reviewSetReviewed: "Item marked as reviewed.",
  reviewSetIgnored: "Item marked as ignored.",
  reviewResetDone: "Review status reset — the item is waiting again.",
  hardRule: "Hard rule",
  passed: "Passed",
  failed: "Failed",
  checkPartial: "Not performed",
  checkNotPerformed: "This check could not be performed ({reason}) — the score is partial.",
  rerunCheck: "Re-run this check",
  rerunSemantic: "Re-run semantic analysis",
  semanticFailed:
    "Semantic analysis failed for this item — the score is partial. Re-run it when the vision endpoint is reachable.",
  semanticUnavailable: "No semantic analysis yet — the score is partial.",
  partialScore: "Partial score",
  partialScoreDetail: "{count} check(s) not performed: {names}",
  reanalyzeDone: "Re-analysis finished — the score was recalculated.",
  reanalyzePartial:
    "Re-analysis finished, but {count} analysis step(s) could not be completed — see the check rows and the service log.",
  previewUnavailable:
    "No preview available for this file — FFmpeg could not decode it.",
  fullReanalyze: "Full re-analysis",
  rescanAll: "Re-scan all",
  rescanAllConfirmTitle: "Re-analyze everything?",
  rescanAllConfirmBody:
    "Every stored item will be analyzed from scratch, ignoring cached results. This can take a long time on large libraries.",
  rescanAllConfirmOk: "Start full re-scan",
  cancel: "Cancel",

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
  dsmPortHelp:
    "Leave empty to use the standard port (HTTP 80 / HTTPS 443). The DSM web API also listens on 5000 (HTTP) / 5001 (HTTPS).",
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
  aiResponseLanguage: "AI response language",
  aiResponseLanguageHelp:
    "The language the vision model uses for descriptions and tags. \"Auto\" follows the interface language chosen in the menu; pick a fixed language to override it.",
  aiLangAuto: "Auto — follow interface language",
  scoring: "Scoring",
  keepThreshold: "Keep threshold",
  keepThresholdHelp:
    "Items whose total score reaches this value are classified as \"keep\" (provided no hard rule fired). Raise it to be more selective about what counts as a keeper; lower it to accept more items. Default: 0.65.",
  reviewThreshold: "Review threshold",
  reviewThresholdHelp:
    "This is the boundary between \"review\" and \"discard candidate\": items scoring below it are flagged for possible deletion, items between this value and the keep threshold go to the review queue. Default: 0.40.",
  semanticWeight: "Semantic weight",
  semanticWeightHelp:
    "How much the AI vision analysis (content relevance + subject quality) contributes to the total score relative to the technical checks. Higher values let the AI opinion dominate; 0 ignores the semantic layer entirely. Default: 0.30.",
  scanWorkers: "Parallel analysis workers",
  scanWorkersHelp:
    "How many items are analyzed at the same time during a scan. More workers finish scans faster but use more CPU; lower it if the NAS feels busy while scanning. Valid range: 1–32. Default: 4.",
  blurThreshold: "Blur sharpness threshold",
  blurThresholdHelp:
    "Laplacian-variance cutoff for the blur check, measured on a downscaled 480x360 frame. Lower values flag fewer images as blurry; raise it if genuinely soft photos still pass. The per-item measured value is shown in the item's check details — tune from there. Default: 100.",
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
  navDuplicates: "Duplikátumok",
  navCompress: "Tömörítés",
  navSettings: "Beállítások",
  navLogs: "Logok",
  logout: "Kijelentkezés",

  // Dashboard
  totalItems: "Összes elem",
  dsmNotConfigured:
    "Még nincs csatlakoztatott médiaforrás — kösd össze a Synology Photos könyvtáradat (vagy egy helyi mappát) a Beállításokban, majd indíts szkennelést.",
  openSettings: "Beállítások megnyitása",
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
  scanEnumerating: "Mappa struktúrájának beolvasása…",
  scanActiveFiles: "Feldolgozás alatt lévő fájlok",
  scanActiveFilesMore: "+még {count}…",
  stageEnumerate: "Mappaolvasás",
  stageProbe: "FFprobe",
  stageChecks: "Ellenőrzések",
  stageFrame: "Keret",
  stageVision: "Vision AI",
  stageScoring: "Pontozás",
  lastReport: "Legutóbbi jelentés",
  exportCsv: "CSV export",

  // Review queue
  reviewQueue: "Átnézési sor",
  reviewQueueEmpty:
    "Nincs várakozó elem a döntéshez — minden elem már átnézett vagy megtartott.",
  reviewQueueEnd: "Ennyit tartalmaz a függő elemek listája.",
  deleteItem: "Elem törlése",
  deleteNotImplemented:
    "A média törlése a NAS-ról még nincs megvalósítva — a PhotoSift soha nem módosítja a fájljaidat. Egyelőre manuálisan a File Stationból törölheted az elemeket.",
  close: "Bezárás",

  // Media viewer
  viewMedia: "Média megtekintése",
  videoNotSupported: "A böngésződ nem támogatja a videolejátszást.",
  compressionEstimate: "WebP tömörítés becslés",
  currentFormat: "Jelenlegi",
  estimatedFormat: "Becsült WebP",
  compressionRatio: "Megtakarítás",
  compressionUnavailable: "A tömörítés becslése nem érhető el ennél a fájlnál.",

  // Compression & deletion (write-permission-gated, user-initiated)
  compress: "Tömörítés WebP-be",
  compressing: "Tömörítés…",
  compressDone: "WebP létrehozva: {path} ({size}). Az eredeti megmaradt — a hely felszabadításához töröld külön.",
  compressFailed: "A tömörítés sikertelen.",

  // Compress tab (bulk workspace)
  compressSelectedCount: "{count} kiválasztva",
  compressSelectAll: "Összes kijelölése",
  compressClearSelection: "Kijelölés törlése",
  compressBulkButton: "Kijelöltek tömörítése",
  compressBulkRunning: "Tömörítés {done}/{total}…",
  compressBulkDone: "{total} bből {ok} tömörült.",
  compressEstimating: "Becslés {done}/{total}…",
  compressNoItems: "Nem található tömöríthető kép. Futtass előbb vizsgálatot.",
  compressFile: "Fájl",
  compressCurrent: "Jelenlegi",
  compressEstimated: "Becsült",
  compressStatus: "Állapot",
  compressEstimateFailed: "A becslés nem érhető el",
  compressCompressed: "Tömörítve",
  compressTotalSavings: "Becsült megtakarítás a kijelölésre",
  compressSummaryDetail:
    "A kijelöltek közül {counted} becsült · {selected} kiválasztva · {original} → {estimated}",

  deleteItem2: "Fájl törlése",
  deleteConfirmTitle: "Törlöd a fájlt?",
  deleteConfirmText:
    "Ez véglegesen eltávolítja a fájlt a lemezről és az elemzési rekordját. A művelet nem vonható vissza. A PhotoSift szolgáltatásfióknak írásjogra van szüksége a mappához.",
  deleteConfirmAction: "Végleges törlés",
  deleting: "Törlés…",
  deleteDone: "A fájl törölve.",
  deleteFailed: "A törlés sikertelen.",

  // Duplicates comparison workspace
  duplicatesEmpty: "Nincs duplikátum-csoport. Futtass először szkennelést.",
  duplicatesGroupCount: "{count} csoport",
  duplicatesGroupLabel: "{n}. csoport",
  duplicatesMemberCount: "{count} elem",
  compareLayered: "Réteges mód",
  compareSlider: "Csúszka mód",
  layeredOpacity: "Felső kép átlátszósága",
  sliderPosition: "Összehasonlítás pozíciója",
  sideLeft: "Bal",
  sideRight: "Jobb",
  dupDimensions: "Méretek",
  dupDate: "Dátum",
  dupScoreLabel: "Pontszám",
  keepLeft: "Bal oldali megtartása",
  keepRight: "Jobb oldali megtartása",
  keepBoth: "Mindkettő megtartása",
  keptBoth: "Mindkét másolat megtartva.",
  deletedOk: "Törölve: {path}",
  writePermissionHint:
    "A tömörítés és a törlés írásjogot igényel a média mappára a PhotoSift szolgáltatásfióknál (sc-photosift). Engedélyezd ezeket mielőtt használod a funkciókat.",

  // Folder picker
  browseFolder: "Böngészés…",
  folderPickerTitle: "Válassz mappát",
  selectFolder: "A mappa kiválasztása",
  parentDir: "Egy szinttel feljebb",
  emptyFolder: "Nincs olvasható almappa itt.",

  // Folder switch confirmation
  folderSwitchConfirmTitle: "Forrásmappa cseréje?",
  folderSwitchConfirmBody:
    "A mappa váltása törli az előző vizsgálat összes eredményét. Exportáld őket, ha meg akarod tartani — a Mégse esetén a jelenlegi mappa és eredményei megmaradnak.",
  folderSwitchCancel: "Jelenlegi mappa megtartása",
  folderSwitchConfirmOk: "Exportáltam, mappa váltása",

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
  columnThumb: "Előnézet",
  columnName: "Fájl",
  columnChecks: "Vizsgálatok",
  checksNone: "Még nincs vizsgálat",
  checkVision: "AI",

  // Megosztott lapozás-vezérlés
  paginationFirst: "Első oldal",
  paginationLast: "Utolsó oldal",
  paginationGoTo: "Ugrás oldalra…",
  paginationOf: "{page} / {count}. oldal",
  previous: "Előző",
  next: "Következő",
  noItems: "Nincs a szűrőknek megfelelő elem.",

  // Category / review-state / media-type labels (table cells, chips, filters)
  categoryKeep: "Megtartandó",
  categoryReview: "Vizsgálandó",
  categoryDiscard: "Törlésre jelölt",
  categoryUnscored: "Pontozatlan",
  reviewNone: "Várakozik",
  reviewReviewed: "Átnézve",
  reviewIgnored: "Kihagyva",
  typePhoto: "Fotó",
  typeVideo: "Videó",

  // Detail
  back: "Vissza",
  scoreBreakdown: "Pontszám bontása",
  technicalChecks: "Technikai ellenőrzések",
  columnCheck: "Ellenőrzés",
  columnContribution: "Hozzájárulás",
  columnStatus: "Állapot",
  columnMeaning: "Jelentés",
  meaningBlackFrame: "Sötét vagy fekete képkockák aránya; az 1,00 azt jelenti, nincs fekete keret.",
  meaningBlur: "Élesség a Laplacian-varianciából; a magasabb érték élesebb képet jelent.",
  meaningCorruption: "Fájlsérülés-vizsgálat (dekódolási hibák); az 1,00 sértetlen fájlt jelent.",
  meaningExposure: "Expozíció-egyensúly; az 1,00 jól expozíciózott felvételt jelent.",
  meaningResolution: "Felbontás a minimumigénnyel összevetve; az 1,00 elegendő felbontást jelent.",
  meaningVideoDuration: "Videó hossza a minimumhoz képest; az 1,00 elég hosszú videót jelent.",
  meaningSemantic: "AI-minősítés: tartalmi relevancia és tárgyminőség.",
  meaningAchieved: "elért pontszám: {score} — {status}",
  infoPanelHelp: "A panel magyarázata",
  scoreBreakdownInfoTitle: "A pontszám bontásáról",
  scoreBreakdownInfoBody:
    "Minden sor megmutatja, hogy az egyes elemzési lépések mennyivel járultak hozzá az elem teljes pontszámához. A hozzájárulás az adott ellenőrzés saját pontszámát (0–1) szorozza a súlyával, tehát a magasabb érték azt jelenti, hogy a lépés kedvezőbbnek ítélte a felvételt. A 'Jelentés' oszlop szavakkal magyarázza el az egyes ellenőrzéseket, és megismétli az elért pontszámot a sikeres/sikertelen állapottal. Ha egy lépés nincs benne a táblázatban, azt nem mértük fel, ezért a teljes pontszám csak részleges (lásd a narancssárga 'Részleges pontszám' jelvényt).",
  technicalChecksInfoTitle: "A technikai ellenőrzésekről",
  technicalChecksInfoBody:
    "Mindegyik technikai ellenőrzés a fájl egy tulajdonságát vizsgálja: felbontás, fájlsérülés, fekete keretek, élesség, expozíció és videóhossz. A Pontszám oszlop a nyers 0–1-es eredményt mutatja; az Állapot jelvény elmondja, sikeres volt-e az ellenőrzés, a narancssárga 'Nem hajtották végre' jelvény pedig azt jelenti, hogy az ellenőrzés nem futott le (például az FFmpeg nem tudta dekódolni a fájlt). Ha valamelyik ellenőrzés bukik: hasonlítsd össze az értékét a pontszám-bontás 'Jelentés' oszlopának magyarázatával, majd csak azt az ellenőrzést futtasd újra a sor melletti frissítés gombbal, miután kijavítottad a hiba okát (például sérült fájl újbóli exportálása), vagy használj a fent látható 'Teljes újramelemzés' gombot minden újraszámításához. A sikertelen fájlsérülés- vagy fekete-keret ellenőrzés általában 'Törlésre jelölt' kategóriába sorolja az elemet — nézd át, és töröld, ha Te is egyetértesz.",
  semanticAnalysis: "Szemantikai elemzés",
  semanticDescription: "Leírás",
  semanticTags: "Tag-ek (vesszővel elválasztva)",
  semanticIssues: "Problémák (vesszővel elválasztva)",
  semanticQuality: "Minőség (0–1)",
  semanticRelevance: "Relevancia (0–1)",
  saveSemantic: "Javítások mentése",
  semanticSaved: "A szemantikai elemzés javításai mentve.",
  duplicates: "Duplikáscsoport",
  markReviewed: "Áttekintettnek jelölés",
  markIgnored: "Kihagyás jelölése",
  resetReview: "Áttekintés visszaállítása",
  reviewSetReviewed: "Az elem áttekintettnek lett jelölve.",
  reviewSetIgnored: "Az elem kihagyásnak lett jelölve.",
  reviewResetDone: "Az áttekintési állapot visszaállítva — az elem újra várakozik.",
  hardRule: "Kötött szabály",
  passed: "Sikeres",
  failed: "Sikertelen",
  checkPartial: "Nem végezhető el",
  checkNotPerformed:
    "Ezt a vizsgálatot nem tudtuk elvégezni ({reason}) — a pontszám részleges.",
  rerunCheck: "Vizsgálat újrafuttatása",
  rerunSemantic: "Szemantikai elemzés újrafuttatása",
  semanticFailed:
    "A szemantikai elemzés hibával futott le — a pontszám részleges. Futtasd újra, amikor a vision végpont elérhető.",
  semanticUnavailable: "Még nincs szemantikai elemzés — a pontszám részleges.",
  partialScore: "Részleges pontszám",
  partialScoreDetail: "{count} vizsgálat nem futott le: {names}",
  reanalyzeDone: "Az újraellemzés befejeződött — a pontszám újraértékelésre került.",
  reanalyzePartial:
    "Az újraellemzés befejeződött, de {count} elemzési lépés nem hajtható végre — nézd meg a vizsgálat sorokat és a szolgáltatás naplóját.",
  previewUnavailable:
    "Nincs előnézet ennél a fájlnál — az FFmpeg nem tudta dekódolni.",
  fullReanalyze: "Teljes újravizsgálás",
  rescanAll: "Mindent újravizsgál",
  rescanAllConfirmTitle: "Minden média újravizsgálása?",
  rescanAllConfirmBody:
    "Minden tárolt elem előlről lesz elemezve, a cache-elt eredmények figyelmen kívül hagyásával. Nagy könyvtáraknál ez hosszú ideig eltarthat.",
  rescanAllConfirmOk: "Teljes újrovizsgálás indítása",
  cancel: "Mégse",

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
  dsmPortHelp:
    "Hagyd üresen az alapértelmezett porthoz (HTTP 80 / HTTPS 443). A DSM webapi a 5000 (HTTP) / 5001 (HTTPS) porton is figyel.",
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
  aiResponseLanguage: "AI válasz nyelve",
  aiResponseLanguageHelp:
    "Az a nyelv, amelyet a vision modell a leírásokhoz és címkékhez használ. Az „Auto” a menüben kiválasztott felületi nyelvhez igazodik; válassz rögzített nyelvet, ha felül akarod írni.",
  aiLangAuto: "Auto – a felület nyelve szerint",
  scoring: "Pontozás",
  keepThreshold: "Megtartási küszöb",
  keepThresholdHelp:
    "Azok az elemek, amelyek teljes pontszáma eléri ezt az értéket, \"megtartandó\" besorolást kapnak (feltéve, hogy egyik kemény szabály sem érvényesült). Magasabbra állítva válogatósabb a rendszer, alacsonyabbra engedékenyebb. Alapértelmezés: 0,65.",
  reviewThreshold: "Átnézési küszöb",
  reviewThresholdHelp:
    "Ez a határ az \"átnézendő\" és az \"eltávolítási jelölt\" között: az e érték alatti elemek potenciális törlésnek jelölődnek, az e érték és a megtartási küszöb közötti elemek az átnézési sorba kerülnek. Alapértelmezés: 0,40.",
  semanticWeight: "Szemantikai súly",
  semanticWeightHelp:
    "Megadja, hogy az AI-elemzés (tartalmi relevancia + tárgyminőség) mennyire befolyásolja a teljes pontszámot a technikai ellenőrzésekhez képest. A magasabb érték az AI véleményét erősíti; 0 esetén a szemantikai réteg teljesen figyelmen kívül marad. Alapértelmezés: 0,30.",
  scanWorkers: "Párhuzamos elemzési szálak",
  scanWorkersHelp:
    "Hány elemet elemez egyszerre egy vizsgálat közben. Több szál gyorsabb vizsgálatot ad, de nagyobb a CPU-terhelés; csökkentsd, ha a NAS terhesnek tűnik szkennelés közben. Érvényes tartomány: 1–32. Alapértelmezés: 4.",
  blurThreshold: "Homályélességi küszöb",
  blurThresholdHelp:
    "A Laplacian-variancia küszöb a homály-ellenőrzéshez, 480x360-as átméretezett kereten mérve. Alacsonyabb érték kevesebb képet jelöl homályosnak; emeld meg, ha valóban lágy fotók mégis átmennek. Az egyes elemek mért értéke a check részleteiben látszik — onnan hangold. Alapértelmezés: 100.",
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
