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
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import type { ItemRow, ReviewStatus } from "../api/types";
import {
  categoryColor,
  categoryLabelT,
  formatBytes,
  formatScore,
  middleEllipsis,
  reviewStatusLabel,
} from "../format";
import { useI18n } from "../i18n";
import MediaViewer from "../components/MediaViewer";

interface BrowserProps {
  client: ApiClient;
  onOpenItem: (itemId: string) => void;
}

const PAGE_SIZE = 25;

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
              <TableCell>{t("columnPath")}</TableCell>
              <TableCell>{t("columnType")}</TableCell>
              <TableCell align="right">{t("columnSize")}</TableCell>
              <TableCell align="right">{t("columnScore")}</TableCell>
              <TableCell>{t("columnCategory")}</TableCell>
              <TableCell>{t("columnReview")}</TableCell>
              <TableCell align="center" sx={{ width: 48 }} />
            </TableRow>
          </TableHead>
          <TableBody>
            {items.length === 0 && (
              <TableRow>
                <TableCell colSpan={7}>
                  <Typography color="text.secondary">{t("noItems")}</Typography>
                </TableCell>
              </TableRow>
            )}
            {items.map((item) => (
              <TableRow
                key={item.item_id}
                hover
                sx={{ cursor: "pointer" }}
                onClick={() => onOpenItem(item.item_id)}
              >
                <TableCell sx={{ maxWidth: 380 }}>
                  <Tooltip title={item.path} arrow>
                    <Typography
                      component="span"
                      sx={{ display: "inline-block", maxWidth: "100%", verticalAlign: "bottom" }}
                    >
                      {middleEllipsis(item.path)}
                    </Typography>
                  </Tooltip>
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
                <TableCell align="center">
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
            ))}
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
