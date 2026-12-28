/** Shared pagination controls: page numbers, first/last jump, and a go-to field. */

import { Box, IconButton, Pagination, TextField, Typography } from "@mui/material";
import FirstPageIcon from "@mui/icons-material/FirstPage";
import LastPageIcon from "@mui/icons-material/LastPage";
import { useState } from "react";

import { useI18n } from "../i18n";

interface PaginationControlsProps {
  /** Current page, 1-based. */
  page: number;
  /** Total number of pages (>= 1). */
  pageCount: number;
  onChange: (page: number) => void;
}

/**
 * Pagination bar for large tables: MUI's numbered pagination (with ellipsis
 * for many pages), first/last buttons, and a "go to page" field so 50+ page
 * lists do not have to be clicked through one page at a time.
 */
export default function PaginationControls({ page, pageCount, onChange }: PaginationControlsProps) {
  const { t } = useI18n();
  const [jump, setJump] = useState("");

  const commitJump = () => {
    const target = Number(jump);
    if (Number.isInteger(target) && target >= 1 && target <= pageCount) {
      onChange(target);
    }
    setJump("");
  };

  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
      <IconButton
        size="small"
        disabled={page <= 1}
        onClick={() => onChange(1)}
        aria-label={t("paginationFirst")}
      >
        <FirstPageIcon fontSize="small" />
      </IconButton>
      <Pagination
        count={pageCount}
        page={page}
        onChange={(_event, value) => onChange(value)}
        size="small"
        color="primary"
      />
      <IconButton
        size="small"
        disabled={page >= pageCount}
        onClick={() => onChange(pageCount)}
        aria-label={t("paginationLast")}
      >
        <LastPageIcon fontSize="small" />
      </IconButton>
      <TextField
        size="small"
        sx={{ width: 120 }}
        value={jump}
        onChange={(event) => setJump(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter") commitJump();
        }}
        onBlur={commitJump}
        placeholder={t("paginationGoTo")}
        inputProps={{
          "aria-label": t("paginationGoTo"),
          type: "number",
          min: 1,
          max: pageCount,
        }}
      />
      <Typography variant="caption" color="text.secondary" sx={{ whiteSpace: "nowrap" }}>
        {t("paginationOf", { page: String(page), count: String(pageCount) })}
      </Typography>
    </Box>
  );
}