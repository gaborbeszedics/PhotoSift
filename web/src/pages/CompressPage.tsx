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
import PaginationControls from "../components/PaginationControls";
import { formatBytes, middleEllipsis } from "../format";
import { useI18n } from "../i18n";

interface CompressPageProps {
  client: ApiClient;
}

const PAGE_SIZE = 50;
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
 * Dedicated WebP compression workspace: lists compressible images one page at a
 * time (server-side ``compressible`` filter), lets the user select any subset
 * (per page or globally across all pages), shows per-item estimates and the total
 * savings for the selection, and compresses the selected items in bulk.
 */
export default function CompressPage({ client }: CompressPageProps) {
  const { t } = useI18n();
  const [items, setItems] = useState<ItemRow[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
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

  // Load one page of compressible images; the backend applies the extension filter.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await client.getItems({
          compressible: true,
          limit: PAGE_SIZE,
          offset,
        });
        if (!cancelled) {
          setItems(res.items);
          setTotal(res.total);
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
  }, [client, offset]);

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

  // Header checkbox toggles every row on the current page.
  const pageAllSelected = items.length > 0 && items.every((i) => selected.has(i.item_id));
  const togglePage = () => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (pageAllSelected) {
        for (const item of items) next.delete(item.item_id);
      } else {
        for (const item of items) next.add(item.item_id);
      }
      return next;
    });
  };

  // "Select all" selects every compressible image across all pages by fetching
  // ids in bulk; clicking it again clears the selection.
  const allGloballySelected = total > 0 && selected.size >= total;
  const [selectingAll, setSelectingAll] = useState(false);
  const toggleSelectAll = useCallback(async () => {
    if (allGloballySelected) {
      setSelected(new Set());
      return;
    }
    setSelectingAll(true);
    try {
      const ids: string[] = [];
      let fetchOffset = 0;
      for (;;) {
        const res = await client.getItems({ compressible: true, limit: 500, offset: fetchOffset });
        for (const item of res.items) ids.push(item.item_id);
        fetchOffset += res.items.length;
        if (res.items.length === 0 || fetchOffset >= res.total) break;
      }
      setSelected(new Set(ids));
    } catch (err) {
      setSnack({ ok: false, text: String(err) });
    } finally {
      setSelectingAll(false);
    }
  }, [allGloballySelected, client]);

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

  if (loading && items.length === 0) {
    return <LinearProgress />;
  }
  if (error) {
    return <Alert severity="error">{error}</Alert>;
  }
  if (total === 0) {
    return <Alert severity="info">{t("compressNoItems")}</Alert>;
  }

  return (
    <Box sx={{ display: "grid", gap: 2 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 2, flexWrap: "wrap" }}>
        <Typography variant="h5">{t("navCompress")}</Typography>
        <Chip label={t("compressSelectedCount", { count: String(selected.size) })} size="small" />
        <Box sx={{ flexGrow: 1 }} />
        <Button disabled={selectingAll} onClick={() => void toggleSelectAll()} size="small">
          {allGloballySelected ? t("compressClearSelection") : t("compressSelectAll")}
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
                  checked={pageAllSelected}
                  indeterminate={!pageAllSelected && items.some((i) => selected.has(i.item_id))}
                  onChange={togglePage}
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

      <PaginationControls
        page={Math.floor(offset / PAGE_SIZE) + 1}
        pageCount={Math.max(1, Math.ceil(total / PAGE_SIZE))}
        onChange={(page) => setOffset((page - 1) * PAGE_SIZE)}
      />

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