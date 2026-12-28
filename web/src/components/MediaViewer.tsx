import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogContent,
  DialogTitle,
  IconButton,
  LinearProgress,
  Paper,
  Typography,
} from "@mui/material";
import CloseIcon from "@mui/icons-material/Close";
import SaveAltIcon from "@mui/icons-material/SaveAlt";
import { useEffect, useState, type ReactNode } from "react";

import type { ApiClient } from "../api/client";
import type { ItemRow } from "../api/types";
import { formatBytes } from "../format";
import { useI18n } from "../i18n";

interface MediaViewerProps {
  client: ApiClient;
  item: ItemRow | null;
  open: boolean;
  onClose: () => void;
  detailContent?: ReactNode;
}

interface CompressInfo {
  current_format: string;
  current_size: number;
  estimated_format: string;
  estimated_size: number;
  compression_ratio: number;
  savings_bytes: number;
}

/**
 * Full-screen media viewer dialog: displays images or plays videos,
 * with an optional WebP compression estimate panel for images.
 */
export default function MediaViewer({ client, item, open, onClose, detailContent }: MediaViewerProps) {
  const { t } = useI18n();
  const [compressInfo, setCompressInfo] = useState<CompressInfo | null>(null);
  const [loadingCompress, setLoadingCompress] = useState(false);
  const [compressing, setCompressing] = useState(false);
  const [compressMsg, setCompressMsg] = useState<{ ok: boolean; text: string } | null>(null);
  // Image source fallback chain: the original /file URL first (browsers render
  // it natively, or the backend transcodes HEIC/TIFF), then the cached
  // thumbnail endpoint, then a friendly error state instead of a broken icon.
  const [imgStage, setImgStage] = useState<"file" | "thumb" | "failed">("file");

  const isVideo = item?.media_type === "video";
  const isImage = !isVideo;
  // Files that are already WebP must not be offered for WebP compression:
  // the backend rejects them (422) and re-encoding a lossy WebP only loses
  // more quality, so the estimate panel is hidden entirely.
  const isWebp = !!item && item.path.toLowerCase().endsWith(".webp");

  const handleCompress = async () => {
    if (!item) return;
    setCompressing(true);
    setCompressMsg(null);
    try {
      const result = await client.compressItem(item.item_id);
      setCompressMsg({
        ok: true,
        text: t("compressDone", {
          path: result.output_path.split(/[\\/]/).pop() ?? result.output_path,
          size: formatBytes(result.compressed_size),
        }),
      });
    } catch (err) {
      setCompressMsg({ ok: false, text: `${t("compressFailed")} ${String(err)}` });
    } finally {
      setCompressing(false);
    }
  };

  // Reset the image fallback chain whenever a different item is opened.
  useEffect(() => {
    setImgStage("file");
  }, [item?.item_id, open]);

  // Load compression estimate when an image is opened (never for WebP files).
  useEffect(() => {
    if (!open || !item || isVideo || isWebp || detailContent) {
      setCompressInfo(null);
      return;
    }
    setLoadingCompress(true);
    client
      .compressEstimate(item.item_id)
      .then(setCompressInfo)
      .catch(() => setCompressInfo(null))
      .finally(() => setLoadingCompress(false));
  }, [open, item, isVideo, isWebp, detailContent, client]);

  if (!item) return null;

  const fileUrl = client.fileUrl(item.item_id);

  return (
    <Dialog
      open={open}
      onClose={onClose}
      maxWidth="lg"
      fullWidth
      fullScreen
      sx={{ "& .MuiDialog-paper": { bgcolor: "black", m: 0 } }}
    >
      <DialogTitle
        sx={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          bgcolor: "rgba(0,0,0,0.7)",
          color: "white",
          py: 1,
        }}
      >
        <Typography variant="subtitle2" noWrap sx={{ maxWidth: "70%" }}>
          {item.path}
        </Typography>
        <Box sx={{ display: "flex", gap: 1, alignItems: "center" }}>
          <Chip
            size="small"
            label={formatBytes(item.size_bytes)}
            sx={{ bgcolor: "rgba(255,255,255,0.2)", color: "white" }}
          />
          <IconButton onClick={onClose} sx={{ color: "white" }}>
            <CloseIcon />
          </IconButton>
        </Box>
      </DialogTitle>

      <DialogContent
        sx={{
          p: 0,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          bgcolor: "black",
          minHeight: 0,
        }}
      >
        {isVideo ? (
          <video
            src={fileUrl}
            controls
            autoPlay
            style={{
              maxWidth: "100%",
              maxHeight: "calc(100vh - 120px)",
              outline: "none",
            }}
          >
            {t("videoNotSupported")}
          </video>
        ) : imgStage === "failed" ? (
          <Alert severity="warning" sx={{ bgcolor: "rgba(255,152,0,0.16)", color: "white" }}>
            {t("previewUnavailable")}
          </Alert>
        ) : (
          <img
            src={imgStage === "file" ? fileUrl : client.thumbnailUrl(item.item_id)}
            alt={item.path}
            onError={() => setImgStage(imgStage === "file" ? "thumb" : "failed")}
            style={{
              maxWidth: "100%",
              maxHeight: "calc(100vh - 120px)",
              objectFit: "contain",
            }}
          />
        )}

        {detailContent ? (
          <Paper
            sx={{
              mt: 1,
              mx: 2,
              mb: 2,
              p: 1.5,
              bgcolor: "rgba(24,26,31,0.95)",
              border: "1px solid rgba(255,255,255,0.14)",
              width: "100%",
              maxWidth: 700,
            }}
          >
            {detailContent}
          </Paper>
        ) : isImage && !isWebp && (
          /* Compression estimate panel for images (never for files already in WebP). */
          <Paper
            sx={{
              mt: 1,
              mx: 2,
              mb: 2,
              p: 1.5,
              // Dark surface matching the viewer theme; a light panel made the
              // dark-theme text nearly unreadable.
              bgcolor: "rgba(24,26,31,0.95)",
              border: "1px solid rgba(255,255,255,0.14)",
              width: "100%",
              maxWidth: 500,
            }}
          >
            <Typography variant="subtitle2" gutterBottom>
              {t("compressionEstimate")}
            </Typography>
            {loadingCompress ? (
              <LinearProgress />
            ) : compressInfo ? (
              <Box sx={{ display: "flex", gap: 2, flexWrap: "wrap", alignItems: "center" }}>
                <Box>
                  <Typography variant="caption" color="text.secondary">
                    {t("currentFormat")}
                  </Typography>
                  <Typography variant="body2" fontWeight={600}>
                    {compressInfo.current_format} · {formatBytes(compressInfo.current_size)}
                  </Typography>
                </Box>
                <Box>
                  <Typography variant="caption" color="text.secondary">
                    {t("estimatedFormat")}
                  </Typography>
                  <Typography variant="body2" fontWeight={600}>
                    {compressInfo.estimated_format} · {formatBytes(compressInfo.estimated_size)}
                  </Typography>
                </Box>
                <Box>
                  <Typography variant="caption" color="text.secondary">
                    {t("compressionRatio")}
                  </Typography>
                  <Typography
                    variant="body2"
                    fontWeight={600}
                    color={compressInfo.compression_ratio > 0 ? "success.main" : "error.main"}
                  >
                    {compressInfo.compression_ratio > 0 ? "-" : "+"}
                    {Math.abs(compressInfo.compression_ratio * 100).toFixed(1)}% (
                    {formatBytes(Math.abs(compressInfo.savings_bytes))})
                  </Typography>
                </Box>
              </Box>
            ) : (
              <Typography variant="body2" color="text.secondary">
                {t("compressionUnavailable")}
              </Typography>
            )}

            {compressInfo && (
              <Box sx={{ mt: 1.5, display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
                <Button
                  size="small"
                  variant="contained"
                  startIcon={<SaveAltIcon />}
                  disabled={compressing || loadingCompress}
                  onClick={handleCompress}
                >
                  {compressing ? t("compressing") : t("compress")}
                </Button>
                <Typography variant="caption" color="text.secondary">
                  {t("writePermissionHint")}
                </Typography>
              </Box>
            )}
            {compressMsg && (
              <Alert severity={compressMsg.ok ? "success" : "error"} sx={{ mt: 1 }}>
                {compressMsg.text}
              </Alert>
            )}
          </Paper>
        )}
      </DialogContent>
    </Dialog>
  );
}