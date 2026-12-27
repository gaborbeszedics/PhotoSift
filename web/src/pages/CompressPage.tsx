import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  LinearProgress,
  Paper,
  Snackbar,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from "@mui/material";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { ApiClient } from "../api/client";
import type { CompressEstimate, ItemRow } from "../api/types";
import { formatBytes, middleEllipsis } from "../format";
import { useI18n } from "../i18n";

interface CompressPageProps {
  client: ApiClient;
}

/** Extensions the backend can convert to WebP (mirrors IMAGE_EXTS in app.py). */
const COMPRESSIBLE_EXTS = new Set([".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".gif"]);
const PAGE_SIZE = 500;
const ESTIMATE_CONCURRENCY = 4;
const COMPRESS_CONCURRENCY = 2;

type EstimateState =
  | { status: "done"; estimate: CompressEstimate }
  | { status: "failed" };

function extOf(path: string): string {
  const idx = path.lastIndexOf(".");
  return idx === -1 ? "" : path.slice(idx).toLowerCase();
}

/**
 * Dedicated WebP compression workspace: lists every compressible image, lets the
 * user select any subset (or all), shows per-item estimates and the total savings
 * for the selection, and compresses the selected items in bulk.
 */
export default function CompressPage({ client }: CompressPageProps) {
  const { t } = useI18n();
  const [items, setItems] = useState<ItemRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [estimateStates, setEstimateStates] = useState<Record<string, EstimateState>>({});
  const [estimating, setEstimating] = useState<{ done: number; total: number } | null>(null);
  const [compressing, setCompressing] = useState<{ done: number; total: number } | null>(null);
  const [compressed, setCompressed] = useState<Set<string>>(new Set());
  const [snack, setSnack] = useState<{ ok: boolean; text: string } | null>(null);

  // Refs mirror state so the async estimate workers can dedupe synchronously.
  const estimateStatesRef = useRef(estimateStates);
  estimateStatesRef.current = estimateStates;
  const inFlightEstimate = useRef<Set<string>>(new Set());

  // Load every compressible image, paginating past the 500-item API cap.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const all: ItemRow[] = [];
        let offset = 0;
        for (;;) {
          const res = await client.getItems({ limit: PAGE_SIZE, offset });
          all.push(...res.items);
          offset += res.items.length;
          if (res.items.length === 0 || offset >= res.total) break;
        }
        if (!cancelled) {
          setItems(all.filter((i) => COMPRESSIBLE_EXTS.has(extOf(i.path))));
        }
      } catch (err) {
        if (!cancelled) setError(String(err));
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [client]);

  // Fetch estimates for selected items that do not have one yet. Ids are reserved
  // in ``inFlightEstimate`` synchronously so overlapping runs never duplicate work.
  const runEstimates = useCallback(
    async (ids: string[]) => {
      const queue: string[] = [];
      for (const id of ids) {
        if (estimateStatesRef.current[id] || inFlightEstimate.current.has(id)) continue;
        inFlightEstimate.current.add(id);
        queue.push(id);
      }
      if (queue.length === 0) return;
      setEstimating({ done: 0, total: queue.length });
      let done = 0;
      let cursor = 0;
      const worker = async () => {
        while (cursor < queue.length) {
          const id = queue[cursor++];
          try {
            const estimate = await client.compressEstimate(id);
            setEstimateStates((prev) => ({ ...prev, [id]: { status: "done", estimate } }));
          } catch {
            setEstimateStates((prev) => ({ ...prev, [id]: { status: "failed" } }));
          } finally {
            inFlightEstimate.current.delete(id);
            done += 1;
            setEstimating({ done, total: queue.length });
          }
        }
      };
      await Promise.all(
        Array.from({ length: Math.min(ESTIMATE_CONCURRENCY, queue.length) }, worker)
      );
      setEstimating(null);
    },
    [client]
  );

  useEffect(() => {
    void runEstimates(Array.from(selected));
  }, [selected, runEstimates]);

  const toggle = (id: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const allSelected = items.length > 0 && selected.size === items.length;
  const toggleAll = () => {
    setSelected(allSelected ? new Set() : new Set(items.map((i) => i.item_id)));
  };

  // Aggregate savings over the selected items that have a successful estimate.
  const summary = useMemo(() => {
    let savings = 0;
    let original = 0;
    let estimated = 0;
    let counted = 0;
    for (const id of selected) {
      const state = estimateStates[id];
      if (state?.status === "done") {
        savings += state.estimate.savings_bytes;
        original += state.estimate.current_size;
        estimated += state.estimate.estimated_size;
        counted += 1;
      }
    }
    return { savings, original, estimated, counted };
  }, [selected, estimateStates]);

  const bulkCompress = useCallback(async () => {
    const ids = Array.from(selected).filter((id) => !compressed.has(id));
    if (ids.length === 0) return;
    setCompressing({ done: 0, total: ids.length });
    let done = 0;
    let ok = 0;
    let cursor = 0;
    const worker = async () => {
      while (cursor < ids.length) {
        const id = ids[cursor++];
        try {
          await client.compressItem(id);
          ok += 1;
          setCompressed((prev) => new Set(prev).add(id));
        } catch {
          // Aggregate the outcome below; individual failures are non-fatal.
        } finally {
          done += 1;
          setCompressing({ done, total: ids.length });
        }
      }
    };
    await Promise.all(
      Array.from({ length: Math.min(COMPRESS_CONCURRENCY, ids.length) }, worker)
    );
    setCompressing(null);
    setSnack({
      ok: ok === ids.length,
      text: t("compressBulkDone", { ok: String(ok), total: String(ids.length) }),
    });
  }, [selected, compressed, client, t]);

  if (loading) {
    return <LinearProgress />;
  }
  if (error) {
    return <Alert severity="error">{error}</Alert>;
  }
  if (items.length === 0) {
    return <Alert severity="info">{t("compressNoItems")}</Alert>;
  }

  return (
    <Box sx={{ display: "grid", gap: 2 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 2, flexWrap: "wrap" }}>
        <Typography variant="h5">{t("navCompress")}</Typography>
        <Chip label={t("compressSelectedCount", { count: String(selected.size) })} size="small" />
        <Box sx={{ flexGrow: 1 }} />
        <Button onClick={toggleAll} size="small">
          {allSelected ? t("compressClearSelection") : t("compressSelectAll")}
        </Button>
        <Button
          variant="contained"
          onClick={bulkCompress}
          disabled={selected.size === 0 || compressing !== null}
        >
          {compressing
            ? t("compressBulkRunning", {
                done: String(compressing.done),
                total: String(compressing.total),
              })
            : t("compressBulkButton")}
        </Button>
      </Box>

      {estimating && (
        <Box>
          <Typography variant="caption" color="text.secondary">
            {t("compressEstimating", { done: String(estimating.done), total: String(estimating.total) })}
          </Typography>
          <LinearProgress
            variant="determinate"
            value={(estimating.done / estimating.total) * 100}
          />
        </Box>
      )}

      <Paper sx={{ overflow: "auto" }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell padding="checkbox">
                <Checkbox
                  size="small"
                  checked={allSelected}
                  indeterminate={selected.size > 0 && !allSelected}
                  onChange={toggleAll}
                  inputProps={{ "aria-label": t("compressSelectAll") }}
                />
              </TableCell>
              <TableCell>{t("compressFile")}</TableCell>
              <TableCell align="right">{t("compressCurrent")}</TableCell>
              <TableCell align="right">{t("compressEstimated")}</TableCell>
              <TableCell align="right">{t("compressionRatio")}</TableCell>
              <TableCell>{t("compressStatus")}</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {items.map((item) => {
              const state = estimateStates[item.item_id];
              const isSelected = selected.has(item.item_id);
              const isCompressed = compressed.has(item.item_id);
              return (
                <TableRow key={item.item_id} selected={isSelected} hover>
                  <TableCell padding="checkbox">
                    <Checkbox size="small" checked={isSelected} onChange={() => toggle(item.item_id)} />
                  </TableCell>
                  <TableCell sx={{ maxWidth: 280 }}>
                    {middleEllipsis(item.path, 40)}
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                    {extOf(item.path).replace(".", "").toUpperCase()} ·{" "}
                    {formatBytes(item.size_bytes)}
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                    {state?.status === "done" ? (
                      <>
                        {state.estimate.estimated_format} ·{" "}
                        {formatBytes(state.estimate.estimated_size)}
                      </>
                    ) : state?.status === "failed" ? (
                      <Typography variant="caption" color="text.disabled">
                        {t("compressEstimateFailed")}
                      </Typography>
                    ) : (
                      "…"
                    )}
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                    {state?.status === "done" ? (
                      <Typography
                        variant="body2"
                        color={state.estimate.savings_bytes >= 0 ? "success.main" : "error.main"}
                      >
                        {formatBytes(Math.abs(state.estimate.savings_bytes))}
                      </Typography>
                    ) : (
                      "—"
                    )}
                  </TableCell>
                  <TableCell>
                    {isCompressed ? (
                      <Chip size="small" color="success" label={t("compressCompressed")} />
                    ) : (
                      "—"
                    )}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </Paper>

      <Paper sx={{ p: 2 }}>
        <Typography variant="subtitle1">
          {t("compressTotalSavings")}:{" "}
          <Box component="span" sx={{ color: "success.main", fontWeight: 600 }}>
            {formatBytes(summary.savings)}
          </Box>
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {t("compressSummaryDetail", {
            counted: String(summary.counted),
            selected: String(selected.size),
            original: formatBytes(summary.original),
            estimated: formatBytes(summary.estimated),
          })}
        </Typography>
      </Paper>

      <Snackbar
        open={snack !== null}
        autoHideDuration={5000}
        onClose={() => setSnack(null)}
        message={snack?.text}
      />
    </Box>
  );
}