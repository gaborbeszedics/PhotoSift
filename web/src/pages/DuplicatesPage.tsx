import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  LinearProgress,
  MenuItem,
  Paper,
  Select,
  Snackbar,
  Slider,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import type { DuplicateGroup, DuplicateMember } from "../api/types";
import {
  categoryColor,
  categoryLabelT,
  formatBytes,
  formatDate,
  formatScore,
  middleEllipsis,
} from "../format";
import { useI18n } from "../i18n";

interface DuplicatesPageProps {
  client: ApiClient;
}

type CompareMode = "layered" | "slider";

/** One side of the comparison: image with a file → thumbnail → error fallback. */
function CompareImage({
  client,
  member,
  style,
}: {
  client: ApiClient;
  member: DuplicateMember;
  style?: React.CSSProperties;
}) {
  const { t } = useI18n();
  const [stage, setStage] = useState<"file" | "thumb" | "failed">("file");

  // Reset the fallback chain whenever a different candidate is loaded.
  useEffect(() => {
    setStage("file");
  }, [member.item_id]);

  if (stage === "failed") {
    return (
      <Box sx={{ display: "flex", alignItems: "center", justifyContent: "center", height: "100%" }}>
        <Alert severity="warning" sx={{ bgcolor: "rgba(255,152,0,0.16)", color: "white" }}>
          {t("previewUnavailable")}
        </Alert>
      </Box>
    );
  }
  return (
    <img
      src={stage === "file" ? client.fileUrl(member.item_id) : client.thumbnailUrl(member.item_id)}
      alt={member.path}
      onError={() => setStage(stage === "file" ? "thumb" : "failed")}
      style={{ width: "100%", height: "100%", objectFit: "contain", ...style }}
    />
  );
}

/** Thin metadata panel shown beside the comparison viewer. */
function SidePanel({ member, side }: { member: DuplicateMember; side: string }) {
  const { t } = useI18n();
  return (
    <Paper sx={{ p: 1.5, width: { xs: "100%", md: 230 }, flexShrink: 0 }}>
      <Typography variant="overline" color="text.secondary">
        {side}
      </Typography>
      <Typography variant="body2" sx={{ wordBreak: "break-all", mb: 1 }}>
        {middleEllipsis(member.path, 34)}
      </Typography>
      <Typography variant="caption" display="block" color="text.secondary">
        {t("columnSize")}: {formatBytes(member.size_bytes)}
      </Typography>
      <Typography variant="caption" display="block" color="text.secondary">
        {t("dupDimensions")}:{" "}
        {member.width && member.height ? `${member.width}×${member.height}` : "—"}
      </Typography>
      <Typography variant="caption" display="block" color="text.secondary">
        {t("dupDate")}: {formatDate(member.modified_at)}
      </Typography>
      <Box sx={{ mt: 1, display: "flex", gap: 0.5, flexWrap: "wrap" }}>
        <Chip size="small" label={t("dupScoreLabel") + ": " + formatScore(member.total_score)} />
        <Chip
          size="small"
          color={categoryColor(member.category)}
          label={categoryLabelT(t, member.category)}
        />
      </Box>
    </Paper>
  );
}

/**
 * Duplicate review workspace: pick a group, compare two candidates side by
 * side (layered overlay or slider wipe), and decide which copy to keep.
 * "Keep left/right" permanently deletes the other file after confirmation;
 * "keep both" simply moves on to the next group.
 */
export default function DuplicatesPage({ client }: DuplicatesPageProps) {
  const { t } = useI18n();
  const [groups, setGroups] = useState<DuplicateGroup[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [groupIndex, setGroupIndex] = useState(0);
  const [leftId, setLeftId] = useState<string | null>(null);
  const [rightId, setRightId] = useState<string | null>(null);
  const [mode, setMode] = useState<CompareMode>("layered");
  const [sliderPos, setSliderPos] = useState(50);
  const [layeredOpacity, setLayeredOpacity] = useState(50);
  const [confirmVictim, setConfirmVictim] = useState<DuplicateMember | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [snack, setSnack] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await client.getDuplicates();
        if (!cancelled) setGroups(res.groups);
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

  const group = groups?.[groupIndex] ?? null;
  const members = group?.members ?? [];

  // Reset the comparison whenever a different group is selected.
  useEffect(() => {
    setLeftId(members[0]?.item_id ?? null);
    setRightId(members[1]?.item_id ?? null);
    setSliderPos(50);
    setLayeredOpacity(50);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [group?.anchor_id]);

  // After a deletion the selected ids may no longer exist; fall back to the
  // first two surviving members.
  useEffect(() => {
    if (members.length === 0) return;
    if (!members.some((m) => m.item_id === leftId)) setLeftId(members[0].item_id);
    const rightOk = members.some((m) => m.item_id === rightId) && rightId !== leftId;
    if (!rightOk) {
      const fallback = members.find((m) => m.item_id !== leftId);
      setRightId(fallback?.item_id ?? null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [members, leftId, rightId]);

  const left = members.find((m) => m.item_id === leftId) ?? null;
  const right = members.find((m) => m.item_id === rightId) ?? null;

  const advance = useCallback(() => {
    setGroupIndex((i) => (groups && i + 1 < groups.length ? i + 1 : i));
  }, [groups]);

  const doDelete = useCallback(async () => {
    if (!confirmVictim) return;
    setDeleting(true);
    try {
      await client.deleteItem(confirmVictim.item_id);
      setGroups((prev) =>
        prev
          ? prev
              .map((g) => ({
                ...g,
                members: g.members.filter((m) => m.item_id !== confirmVictim.item_id),
              }))
              .filter((g) => g.members.length >= 2)
          : prev
      );
      setSnack({ ok: true, text: t("deletedOk", { path: middleEllipsis(confirmVictim.path, 40) }) });
    } catch (err) {
      setSnack({ ok: false, text: `${t("deleteFailed")} ${String(err)}` });
    } finally {
      setDeleting(false);
      setConfirmVictim(null);
    }
  }, [confirmVictim, client, t]);

  if (loading) return <LinearProgress />;
  if (error) return <Alert severity="error">{error}</Alert>;
  if (!groups || groups.length === 0) {
    return <Alert severity="info">{t("duplicatesEmpty")}</Alert>;
  }

  const viewerHeight = 420;

  return (
    <Box sx={{ display: "grid", gap: 2 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 2, flexWrap: "wrap" }}>
        <Typography variant="h5">{t("navDuplicates")}</Typography>
        <Chip label={t("duplicatesGroupCount", { count: String(groups.length) })} size="small" />
      </Box>

      {/* Group selector */}
      <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap" }}>
        {groups.map((g, i) => (
          <Chip
            key={g.anchor_id}
            label={t("duplicatesGroupLabel", { n: String(i + 1) }) + " · " + t("duplicatesMemberCount", { count: String(g.members.length) })}
            color={i === groupIndex ? "primary" : "default"}
            onClick={() => setGroupIndex(i)}
          />
        ))}
      </Box>

      {group && left && right && (
        <>
          <Box
            sx={{
              display: "flex",
              gap: 1.5,
              flexDirection: { xs: "column", md: "row" },
              alignItems: "stretch",
            }}
          >
            <SidePanel member={left} side={t("sideLeft")} />

            <Box sx={{ flex: 1, minWidth: 0, display: "grid", gap: 1 }}>
              {/* Candidate pickers (only needed when a group has more than two members) */}
              {members.length > 2 && (
                <Box sx={{ display: "flex", gap: 1.5, flexWrap: "wrap" }}>
                  <Select
                    size="small"
                    value={leftId ?? ""}
                    onChange={(e) => setLeftId(e.target.value)}
                    sx={{ minWidth: 220 }}
                  >
                    {members
                      .filter((m) => m.item_id !== rightId)
                      .map((m) => (
                        <MenuItem key={m.item_id} value={m.item_id}>
                          {middleEllipsis(m.path, 30)}
                        </MenuItem>
                      ))}
                  </Select>
                  <Select
                    size="small"
                    value={rightId ?? ""}
                    onChange={(e) => setRightId(e.target.value)}
                    sx={{ minWidth: 220 }}
                  >
                    {members
                      .filter((m) => m.item_id !== leftId)
                      .map((m) => (
                        <MenuItem key={m.item_id} value={m.item_id}>
                          {middleEllipsis(m.path, 30)}
                        </MenuItem>
                      ))}
                  </Select>
                </Box>
              )}

              {/* Mode toggle */}
              <ToggleButtonGroup
                size="small"
                exclusive
                value={mode}
                onChange={(_, v: CompareMode | null) => v && setMode(v)}
              >
                <ToggleButton value="layered">{t("compareLayered")}</ToggleButton>
                <ToggleButton value="slider">{t("compareSlider")}</ToggleButton>
              </ToggleButtonGroup>

              {/* Viewer */}
              <Box
                sx={{
                  position: "relative",
                  width: "100%",
                  height: viewerHeight,
                  bgcolor: "black",
                  overflow: "hidden",
                }}
              >
                {mode === "layered" ? (
                  <>
                    <Box sx={{ position: "absolute", inset: 0 }}>
                      <CompareImage client={client} member={left} />
                    </Box>
                    <Box
                      sx={{
                        position: "absolute",
                        inset: 0,
                        opacity: layeredOpacity / 100,
                      }}
                    >
                      <CompareImage client={client} member={right} />
                    </Box>
                  </>
                ) : (
                  <>
                    <Box sx={{ position: "absolute", inset: 0 }}>
                      <CompareImage client={client} member={right} />
                    </Box>
                    <Box
                      sx={{
                        position: "absolute",
                        inset: 0,
                        clipPath: `inset(0 ${100 - sliderPos}% 0 0)`,
                      }}
                    >
                      <CompareImage client={client} member={left} />
                    </Box>
                    <Box
                      sx={{
                        position: "absolute",
                        top: 0,
                        bottom: 0,
                        left: `${sliderPos}%`,
                        width: 2,
                        bgcolor: "rgba(255,255,255,0.85)",
                        pointerEvents: "none",
                      }}
                    />
                  </>
                )}
              </Box>

              {/* Mode controls */}
              {mode === "layered" ? (
                <Box sx={{ px: 1 }}>
                  <Typography variant="caption" color="text.secondary">
                    {t("layeredOpacity")}: {layeredOpacity}%
                  </Typography>
                  <Slider
                    size="small"
                    value={layeredOpacity}
                    onChange={(_, v) => setLayeredOpacity(v as number)}
                    min={0}
                    max={100}
                  />
                </Box>
              ) : (
                <Box sx={{ px: 1 }}>
                  <Typography variant="caption" color="text.secondary">
                    {t("sliderPosition")}: {sliderPos}%
                  </Typography>
                  <Slider
                    size="small"
                    value={sliderPos}
                    onChange={(_, v) => setSliderPos(v as number)}
                    min={0}
                    max={100}
                  />
                </Box>
              )}
            </Box>

            <SidePanel member={right} side={t("sideRight")} />
          </Box>

          {/* Actions */}
          <Box sx={{ display: "flex", gap: 1.5, flexWrap: "wrap" }}>
            <Button
              variant="contained"
              onClick={() => setConfirmVictim(right)}
              disabled={deleting || right.item_id === left.item_id}
            >
              {t("keepLeft")}
            </Button>
            <Button
              variant="contained"
              onClick={() => setConfirmVictim(left)}
              disabled={deleting || right.item_id === left.item_id}
            >
              {t("keepRight")}
            </Button>
            <Button
              onClick={() => {
                setSnack({ ok: true, text: t("keptBoth") });
                advance();
              }}
            >
              {t("keepBoth")}
            </Button>
          </Box>
        </>
      )}

      {/* Delete confirmation — deletion is permanent and permission-gated. */}
      <Dialog open={confirmVictim !== null} onClose={() => !deleting && setConfirmVictim(null)}>
        <DialogTitle>{t("deleteConfirmTitle")}</DialogTitle>
        <DialogContent>
          <Typography variant="body2">{t("deleteConfirmText")}</Typography>
          <Typography variant="body2" sx={{ mt: 1, wordBreak: "break-all", fontWeight: 600 }}>
            {confirmVictim?.path}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setConfirmVictim(null)} disabled={deleting}>
            {t("cancel")}
          </Button>
          <Button color="error" variant="contained" onClick={doDelete} disabled={deleting}>
            {deleting ? t("deleting") : t("deleteConfirmAction")}
          </Button>
        </DialogActions>
      </Dialog>

      <Snackbar
        open={snack !== null}
        autoHideDuration={5000}
        onClose={() => setSnack(null)}
        message={snack?.text}
      />
    </Box>
  );
}