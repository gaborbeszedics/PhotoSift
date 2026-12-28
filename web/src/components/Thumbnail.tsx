import { Box, Skeleton, type SxProps } from "@mui/material";
import { useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import { getCachedThumbnail } from "../api/thumbnailCache";

interface ThumbnailProps {
  client: ApiClient;
  itemId: string;
  alt: string;
  /** MUI sizing props for the <img> (e.g. height="160"). */
  height?: number | string;
  sx?: SxProps;
}

/**
 * Item thumbnail backed by the session-lifetime blob cache.
 *
 * Never points an <img> at the endpoint URL directly: that would re-fetch the
 * frame on every mount. Shows a skeleton while loading and a neutral
 * placeholder when extraction fails.
 */
export default function Thumbnail({ client, itemId, alt, height, sx }: ThumbnailProps) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    setSrc(null);
    setFailed(false);
    getCachedThumbnail(client, itemId).then((url) => {
      if (!alive) return;
      if (url === null) setFailed(true);
      else setSrc(url);
    });
    return () => {
      alive = false;
    };
  }, [client, itemId]);

  if (failed) {
    return (
      <Box
        sx={{
          height: height ?? "100%",
          bgcolor: "grey.900",
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          color: "text.disabled",
          ...sx,
        }}
      >
        ?
      </Box>
    );
  }

  if (src === null) {
    return <Skeleton variant="rectangular" height={height ?? 160} sx={{ ...sx }} />;
  }

  return (
    <Box
      component="img"
      src={src}
      alt={alt}
      loading="lazy"
      sx={{ bgcolor: "grey.900", objectFit: "cover", display: "block", ...sx }}
      height={height}
    />
  );
}