/**
 * Visual folder picker dialog. Lists readable subdirectories via the backend
 * browse endpoint so users can navigate the NAS filesystem and choose a media
 * folder without typing a path. Hidden and Synology housekeeping folders are
 * filtered out server-side.
 */
import {
  Alert,
  Box,
  Breadcrumbs,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Link,
  List,
  ListItemButton,
  ListItemText,
  Typography,
} from "@mui/material";
import FolderIcon from "@mui/icons-material/Folder";
import FolderOpenIcon from "@mui/icons-material/FolderOpen";
import { useCallback, useEffect, useState } from "react";

import type { ApiClient } from "../api/client";
import type { BrowseResult } from "../api/types";
import { useI18n } from "../i18n";

interface FolderPickerProps {
  client: ApiClient;
  open: boolean;
  /** Starting path; defaults to the filesystem root. */
  initialPath?: string;
  onClose: () => void;
  onSelect: (path: string) => void;
}

export default function FolderPicker({
  client,
  open,
  initialPath = "/",
  onClose,
  onSelect,
}: FolderPickerProps) {
  const { t } = useI18n();
  const [current, setCurrent] = useState<BrowseResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(
    (path: string) => {
      setLoading(true);
      client
        .browseDir(path)
        .then((result) => {
          setCurrent(result);
          setError(null);
        })
        .catch((err) => setError(String(err)))
        .finally(() => setLoading(false));
    },
    [client],
  );

  useEffect(() => {
    if (open) load(initialPath || "/");
  }, [open, initialPath, load]);

  const segments = current ? current.path.split("/").filter(Boolean) : [];

  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{t("folderPickerTitle")}</DialogTitle>
      <DialogContent>
        {error && (
          <Alert severity="error" sx={{ mb: 1 }}>
            {error}
          </Alert>
        )}

        <Breadcrumbs aria-label="breadcrumb" sx={{ mb: 1, flexWrap: "wrap" }}>
          <Link
            component="button"
            underline="hover"
            onClick={() => load("/")}
            sx={{ cursor: "pointer" }}
          >
            /
          </Link>
          {segments.map((seg, idx) => {
            const path = `/${segments.slice(0, idx + 1).join("/")}`;
            const isLast = idx === segments.length - 1;
            return isLast ? (
              <Typography key={path} color="text.primary">
                {seg}
              </Typography>
            ) : (
              <Link
                key={path}
                component="button"
                underline="hover"
                onClick={() => load(path)}
                sx={{ cursor: "pointer" }}
              >
                {seg}
              </Link>
            );
          })}
        </Breadcrumbs>

        {current?.parent && (
          <Button
            size="small"
            startIcon={<FolderOpenIcon />}
            onClick={() => load(current.parent as string)}
            sx={{ mb: 1 }}
          >
            {t("parentDir")}
          </Button>
        )}

        <Box
          sx={{
            maxHeight: 320,
            overflowY: "auto",
            border: 1,
            borderColor: "divider",
            borderRadius: 1,
          }}
        >
          {loading && (
            <Typography sx={{ p: 2 }} color="text.secondary">
              …
            </Typography>
          )}
          {!loading && current && current.dirs.length === 0 && (
            <Typography sx={{ p: 2 }} color="text.secondary">
              {t("emptyFolder")}
            </Typography>
          )}
          {!loading &&
            current?.dirs.map((dir) => (
              <ListItemButton key={dir.path} onClick={() => load(dir.path)}>
                <FolderIcon fontSize="small" sx={{ mr: 1 }} />
                <ListItemText primary={dir.name} />
              </ListItemButton>
            ))}
        </Box>

        {current && (
          <List disablePadding>
            <ListItemButton selected onClick={() => onSelect(current.path)}>
              <FolderIcon fontSize="small" sx={{ mr: 1 }} />
              <ListItemText
                primary={t("selectFolder")}
                secondary={current.path}
                slotProps={{ secondary: { sx: { wordBreak: "break-all" } } }}
              />
            </ListItemButton>
          </List>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{t("close")}</Button>
        <Button
          variant="contained"
          disabled={!current}
          onClick={() => current && onSelect(current.path)}
        >
          {t("selectFolder")}
        </Button>
      </DialogActions>
    </Dialog>
  );
}