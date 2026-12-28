import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  IconButton,
  MenuItem,
  Paper,
  Snackbar,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import ArrowForwardIcon from "@mui/icons-material/ArrowForward";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { useCallback, useEffect, useRef, useState } from "react";

import type { ApiClient } from "../api/client";
import { invalidateThumbnail } from "../api/thumbnailCache";
import { useScanEvents } from "../api/useScanEvents";
import type { ItemRow, ReviewStatus } from "../api/types";
import {
  categoryColor,
  categoryLabelT,
  formatBytes,
  formatScore,
  reviewStatusLabel,
} from "../format";
import { useI18n } from "../i18n";
import MediaViewer from "../components/MediaViewer";
import Thumbnail from "../components/Thumbnail";

interface BrowserProps {
  client: ApiClient;
  onOpenItem: (itemId: string) => void;
}

const PAGE_SIZE = 25;

/** Split a stored path into its file name and parent directory name. */
function splitPath(path: string): { name: string; parent: string } {
  const parts = path.split(/[\\/]/).filter(Boolean);
  const name = parts.length > 0 ? parts[parts.length - 1] : path;
  const parent = parts.length > 1 ? parts[parts.length - 2] : "/";
  return { name, parent };
}

export default function Browser({ client, onOpenItem }: BrowserProps) {
  const { t } = useI18n();
  const [items, setItems] = useState<ItemRow[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [category, setCategory] = useState("");
  const [reviewStatus, setReviewStatus] = useState("");
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [viewingItem, setViewingItem] = useState<ItemRow | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ItemRow | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [snack, setSnack] = useState<{ ok: boolean; text: string } | null>(null);

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await client.deleteItem(deleteTarget.item_id);
      invalidateThumbnail(deleteTarget.item_id);
      setItems((prev) => prev.filter((i) => i.item_id !== deleteTarget.item_id));
      setTotal((prev) => Math.max(0, prev - 1));
      setDeleteTarget(null);
      setSnack({ ok: true, text: t("deleteDone") });
    } catch (err) {
      setSnack({ ok: false, text: `${t("deleteFailed")} ${String(err)}` });
    } finally {
      setDeleting(false);
    }
  };

  const load = useCallback(() => {
    client
      .getItems({
        category: category || undefined,
        review_status: (reviewStatus || undefined) as ReviewStatus | undefined,
        q: search || undefined,
        limit: PAGE_SIZE,
        offset,
      })
      .then((response) => {
        setItems(response.items);
        setTotal(response.total);
        setError(null);
      })
      .catch((err) => setError(String(err)));
  }, [client, category, reviewStatus, search, offset]);

  useEffect(() => {
    load();
  }, [load]);

  // Live updates: while a scan runs (or right after it finishes) the SSE
  // stream reports each analyzed item; refetch the table on a short trailing
  // debounce so rows gain scores/checks without a manual reload.
  const refreshTimer = useRef<number | null>(null);
  useScanEvents(client, (event) => {
    const type = event["type"];
    if (type !== "item" && type !== "done") return;
    if (refreshTimer.current !== null) window.clearTimeout(refreshTimer.current);
    refreshTimer.current = window.setTimeout(() => {
      refreshTimer.current = null;
      load();
    }, 800);
  });
  useEffect(
    () => () => {
      if (refreshTimer.current !== null) window.clearTimeout(refreshTimer.current);
    },
    []
  );

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <Box sx={{ display: "grid", gap: 2 }}>
      {error && <Alert severity="error">{error}</Alert>}

      <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap" }}>
        <TextField
          size="small"
          label={t("search")}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setOffset(0);
          }}
        />
        <TextField
          size="small"
          select
          label={t("columnCategory")}
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setOffset(0);
          }}
          sx={{ minWidth: 180 }}
        >
          <MenuItem value="">{t("allCategories")}</MenuItem>
          <MenuItem value="keep">{t("categoryKeep")}</MenuItem>
          <MenuItem value="review">{t("categoryReview")}</MenuItem>
          <MenuItem value="discard-candidate">{t("categoryDiscard")}</MenuItem>
        </TextField>
        <TextField
          size="small"
          select
          label={t("columnReview")}
          value={reviewStatus}
          onChange={(e) => {
            setReviewStatus(e.target.value);
            setOffset(0);
          }}
          sx={{ minWidth: 180 }}
        >
          <MenuItem value="">{t("allReviewStates")}</MenuItem>
          <MenuItem value="none">{t("reviewNone")}</MenuItem>
          <MenuItem value="reviewed">{t("reviewReviewed")}</MenuItem>
          <MenuItem value="ignored">{t("reviewIgnored")}</MenuItem>
        </TextField>
      </Box>

      <Paper sx={{ overflowX: "auto" }}>
        <Table size="small" sx={{ minWidth: 640 }}>
          <TableHead>
            <TableRow>
              <TableCell sx={{ width: 56 }}>{t("columnThumb")}</TableCell>
              <TableCell>{t("columnName")}</TableCell>
              <TableCell>{t("columnChecks")}</TableCell>
              <TableCell>{t("columnType")}</TableCell>
              <TableCell align="right">{t("columnSize")}</TableCell>
              <TableCell align="right">{t("columnScore")}</TableCell>
              <TableCell>{t("columnCategory")}</TableCell>
              <TableCell>{t("columnReview")}</TableCell>
              <TableCell align="center" sx={{ width: 96, whiteSpace: "nowrap" }} />
            </TableRow>
          </TableHead>
          <TableBody>
            {items.length === 0 && (
              <TableRow>
                <TableCell colSpan={9}>
                  <Typography color="text.secondary">{t("noItems")}</Typography>
                </TableCell>
              </TableRow>
            )}
            {items.map((item) => {
              const { name, parent } = splitPath(item.path);
              return (
                <TableRow
                  key={item.item_id}
                  hover
                  sx={{ cursor: "pointer" }}
                  onClick={() => onOpenItem(item.item_id)}
                >
                  <TableCell sx={{ width: 56, py: 0.5 }}>
                    <Thumbnail
                      client={client}
                      itemId={item.item_id}
                      alt={name}
                      height={40}
                      sx={{ width: 40, borderRadius: 1 }}
                    />
                  </TableCell>
                  <TableCell sx={{ maxWidth: 320 }}>
                    <Tooltip title={item.path} arrow>
                      <Box sx={{ minWidth: 0 }}>
                        <Typography
                          variant="body2"
                          noWrap
                          sx={{ fontWeight: 600, maxWidth: "100%" }}
                        >
                          {name}
                        </Typography>
                        <Typography variant="caption" color="text.secondary" noWrap>
                          {parent}
                        </Typography>
                      </Box>
                    </Tooltip>
                  </TableCell>
                  <TableCell sx={{ maxWidth: 260 }}>
                    {(item.checks ?? []).length === 0 ? (
                      <Typography variant="caption" color="text.disabled">
                        {t("checksNone")}
                      </Typography>
                    ) : (
                      <Box sx={{ display: "flex", gap: 0.5, flexWrap: "wrap" }}>
                        {(item.checks ?? []).map((check) => (
                          <Chip
                            key={check.check_name}
                            size="small"
                            variant="outlined"
                            label={
                              check.check_name === "vision"
                                ? t("checkVision")
                                : check.check_name
                            }
                            color={check.passed ? "success" : "error"}
                            sx={{ height: 20, fontSize: "0.68rem" }}
                          />
                        ))}
                      </Box>
                    )}
                  </TableCell>
                  <TableCell>
                    {item.media_type === "video" ? t("typeVideo") : t("typePhoto")}
                  </TableCell>
                  <TableCell align="right">{formatBytes(item.size_bytes)}</TableCell>
                  <TableCell align="right">{formatScore(item.total_score)}</TableCell>
                  <TableCell>
                    <Chip
                      size="small"
                      label={categoryLabelT(t, item.category)}
                      color={categoryColor(item.category)}
                      variant="outlined"
                    />
                  </TableCell>
                  <TableCell>{reviewStatusLabel(t, item.review_status)}</TableCell>
                  <TableCell align="center" sx={{ whiteSpace: "nowrap" }}>
                    <IconButton
                      size="small"
                      aria-label={t("viewMedia")}
                      onClick={(e) => {
                        e.stopPropagation();
                        setViewingItem(item);
                      }}
                    >
                      <VisibilityIcon fontSize="small" />
                    </IconButton>
                    <IconButton
                      size="small"
                      aria-label={t("deleteItem")}
                      onClick={(e) => {
                        e.stopPropagation();
                        setDeleteTarget(item);
                      }}
                      sx={{ color: "error.main" }}
                    >
                      <DeleteOutlineIcon fontSize="small" />
                    </IconButton>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </Paper>

      <MediaViewer
        client={client}
        item={viewingItem}
        open={viewingItem !== null}
        onClose={() => setViewingItem(null)}
      />

      <Dialog open={deleteTarget !== null} onClose={() => setDeleteTarget(null)}>
        <DialogTitle>{t("deleteConfirmTitle")}</DialogTitle>
        <DialogContent>
          <DialogContentText>{t("deleteConfirmText")}</DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteTarget(null)} disabled={deleting}>
            {t("close")}
          </Button>
          <Button
            onClick={handleDelete}
            disabled={deleting}
            variant="contained"
            color="error"
          >
            {deleting ? t("deleting") : t("deleteConfirmAction")}
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={snack !== null}
        autoHideDuration={4000}
        onClose={() => setSnack(null)}
        anchorOrigin={{ vertical: "bottom", horizontal: "center" }}
      >
        <Alert
          onClose={() => setSnack(null)}
          severity={snack?.ok ? "success" : "error"}
          variant="filled"
          sx={{ width: "100%" }}
        >
          {snack?.text}
        </Alert>
      </Snackbar>

      <Box sx={{ display: "flex", alignItems: "center", gap: 1, justifyContent: "flex-end" }}>
        <Typography variant="body2" color="text.secondary">
          {currentPage} / {pageCount}
        </Typography>
        <IconButton
          disabled={offset === 0}
          onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
        >
          <ArrowBackIcon />
        </IconButton>
        <IconButton
          disabled={offset + PAGE_SIZE >= total}
          onClick={() => setOffset(offset + PAGE_SIZE)}
        >
          <ArrowForwardIcon />
        </IconButton>
      </Box>
    </Box>
  );
}
