import {
  Alert,
  Box,
  Button,
  Card,
  CardActionArea,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Grid,
  IconButton,
  LinearProgress,
  Paper,
  Snackbar,
  Typography,
} from "@mui/material";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import MovieIcon from "@mui/icons-material/Movie";
import VisibilityIcon from "@mui/icons-material/Visibility";
import { useCallback, useEffect, useRef, useState } from "react";

import type { ApiClient } from "../api/client";
import { invalidateThumbnail } from "../api/thumbnailCache";
import type { ItemRow } from "../api/types";
import { useI18n } from "../i18n";
import MediaViewer from "./MediaViewer";
import Thumbnail from "./Thumbnail";

interface ReviewQueueProps {
  client: ApiClient;
  onOpenItem: (itemId: string) => void;
  /** Incremented by the dashboard when a scan completes; resets and reloads. */
  reloadKey?: number;
}

const PAGE_SIZE = 24;

function scoreColor(score: number): "success" | "warning" | "error" {
  if (score >= 0.65) return "success";
  if (score >= 0.4) return "warning";
  return "error";
}

/**
 * Visual review queue: thumbnail cards for items awaiting a human decision
 * (review + discard-candidate categories). Cards load lazily while scrolling;
 * clicking one opens the full item detail view.
 */
export default function ReviewQueue({ client, onOpenItem, reloadKey = 0 }: ReviewQueueProps) {
  const { t } = useI18n();
  const [items, setItems] = useState<ItemRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<ItemRow | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [snack, setSnack] = useState<{ ok: boolean; text: string } | null>(null);
  const [viewingItem, setViewingItem] = useState<ItemRow | null>(null);

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await client.deleteItem(deleteTarget.item_id);
      invalidateThumbnail(deleteTarget.item_id);
      setItems((prev) => prev.filter((i) => i.item_id !== deleteTarget.item_id));
      setDeleteTarget(null);
      setSnack({ ok: true, text: t("deleteDone") });
    } catch (err) {
      setSnack({ ok: false, text: `${t("deleteFailed")} ${String(err)}` });
    } finally {
      setDeleting(false);
    }
  };
  const sentinelRef = useRef<HTMLDivElement | null>(null);
  // Per-category pagination state lives in refs so loadMore stays stable and
  // never re-fetches a page it already consumed (infinite request loop).
  const offsetsRef = useRef({ review: 0, discard: 0 });
  const doneRef = useRef({ review: false, discard: false });
  const loadingRef = useRef(false);

  const loadMore = useCallback(async () => {
    if (loadingRef.current) return;
    if (doneRef.current.review && doneRef.current.discard) return;
    loadingRef.current = true;
    setLoading(true);
    try {
      // Fetch the next page of both decision categories, merged by score.
      const [review, discard] = await Promise.all([
        doneRef.current.review
          ? Promise.resolve(null)
          : client.getItems({
              review_status: "none",
              category: "review",
              limit: PAGE_SIZE,
              offset: offsetsRef.current.review,
            }),
        doneRef.current.discard
          ? Promise.resolve(null)
          : client.getItems({
              review_status: "none",
              category: "discard-candidate",
              limit: PAGE_SIZE,
              offset: offsetsRef.current.discard,
            }),
      ]);
      if (review) {
        offsetsRef.current.review += review.items.length;
        if (review.items.length < PAGE_SIZE) doneRef.current.review = true;
      }
      if (discard) {
        offsetsRef.current.discard += discard.items.length;
        if (discard.items.length < PAGE_SIZE) doneRef.current.discard = true;
      }
      setItems((prev) => {
        const seen = new Set(prev.map((i) => i.item_id));
        const merged = [...(review?.items ?? []), ...(discard?.items ?? [])].filter(
          (i) => !seen.has(i.item_id)
        );
        return prev.length === 0 ? merged : [...prev, ...merged];
      });
    } catch {
      // Keep the queue usable; the dashboard error banner covers hard failures.
    } finally {
      loadingRef.current = false;
      setLoading(false);
    }
  }, [client]);

  // Reload on mount and whenever the dashboard signals fresh scan results —
  // otherwise the queue keeps showing a stale count after a scan completes.
  useEffect(() => {
    offsetsRef.current = { review: 0, discard: 0 };
    doneRef.current = { review: false, discard: false };
    setItems([]);
    loadMore();
  }, [reloadKey, loadMore]);

  // Lazy loading: fetch the next page when the sentinel scrolls into view.
  useEffect(() => {
    const node = sentinelRef.current;
    if (!node) return;
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && !doneRef.current.review && !doneRef.current.discard) {
          loadMore();
        }
      },
      { rootMargin: "200px" }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [items.length, loadMore]);

  const hasMore = !doneRef.current.review || !doneRef.current.discard;

  return (
    <Paper sx={{ p: 2 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, mb: 2 }}>
        <Typography variant="h6">{t("reviewQueue")}</Typography>
        <Chip size="small" label={items.length} color="warning" />
      </Box>

      {items.length === 0 && !loading && (
        <Typography color="text.secondary">{t("reviewQueueEmpty")}</Typography>
      )}

      <Grid container spacing={2}>
        {items.map((item) => {
          const score = item.total_score ?? 0;
          return (
            <Grid item xs={12} sm={6} md={4} lg={3} key={item.item_id}>
              <Card
                sx={{
                  height: "100%",
                  display: "flex",
                  flexDirection: "column",
                  borderRadius: 2,
                  boxShadow: 3,
                  transition: "transform .15s ease, box-shadow .15s ease",
                  "&:hover": { transform: "translateY(-3px)", boxShadow: 6 },
                }}
              >
                <CardActionArea onClick={() => onOpenItem(item.item_id)} sx={{ flexGrow: 1 }}>
                  <Box sx={{ position: "relative" }}>
                    <Thumbnail
                      client={client}
                      itemId={item.item_id}
                      alt={item.path}
                      height={160}
                      sx={{ width: "100%" }}
                    />
                    {item.media_type === "video" && (
                      <MovieIcon
                        sx={{
                          position: "absolute",
                          top: 8,
                          left: 8,
                          color: "common.white",
                          filter: "drop-shadow(0 1px 2px rgba(0,0,0,.6))",
                        }}
                      />
                    )}
                    <Chip
                      size="small"
                      label={item.category === "review" ? t("review") : t("discardCandidate")}
                      color={item.category === "review" ? "warning" : "error"}
                      sx={{ position: "absolute", top: 8, right: 8 }}
                    />
                  </Box>
                </CardActionArea>
                <Box sx={{ px: 1.5, pb: 1.5 }}>
                  <Box sx={{ display: "flex", alignItems: "center", gap: 1 }}>
                    <LinearProgress
                      variant="determinate"
                      value={score * 100}
                      color={scoreColor(score)}
                      sx={{ flexGrow: 1, height: 8, borderRadius: 4 }}
                    />
                    <Typography variant="body2" fontWeight={600}>
                      {score.toFixed(2)}
                    </Typography>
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
                      onClick={() => setDeleteTarget(item)}
                      sx={{ color: "error.main" }}
                    >
                      <DeleteOutlineIcon fontSize="small" />
                    </IconButton>
                  </Box>
                  <Typography
                    variant="caption"
                    color="text.secondary"
                    sx={{ display: "block", mt: 0.5, wordBreak: "break-all" }}
                  >
                    {item.path}
                  </Typography>
                </Box>
              </Card>
            </Grid>
          );
        })}
      </Grid>

      <Box ref={sentinelRef} sx={{ height: 1 }} />
      {loading && (
        <Box sx={{ mt: 1 }}>
          <LinearProgress />
        </Box>
      )}
      {!hasMore && items.length > 0 && (
        <Typography variant="caption" color="text.secondary" sx={{ display: "block", mt: 1 }}>
          {t("reviewQueueEnd")}
        </Typography>
      )}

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
    </Paper>
  );
}