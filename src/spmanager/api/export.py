"""CSV export of scored items for the human cleanup workflow (Q19).

Columns are chosen for spreadsheet friendliness: identity, location, score,
category, and the hard rule that forced a discard candidate.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from datetime import UTC, datetime

EXPORT_COLUMNS = [
    "item_id",
    "path",
    "media_type",
    "size_bytes",
    "modified_at",
    "total_score",
    "category",
    "hard_rule",
    "review_status",
]


def build_csv_export(rows: list[sqlite3.Row]) -> str:
    """Render item rows (as returned by :meth:`ScanStore.list_items`) as CSV text."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=EXPORT_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        modified = row["modified_at"]
        iso = (
            datetime.fromtimestamp(float(modified), tz=UTC).isoformat()
            if modified is not None
            else ""
        )
        writer.writerow(
            {
                "item_id": row["item_id"],
                "path": row["path"],
                "media_type": row["media_type"],
                "size_bytes": row["size_bytes"],
                "modified_at": iso,
                "total_score": row["total_score"] if row["total_score"] is not None else "",
                "category": row["category"] or "",
                "hard_rule": row["hard_rule"] or "",
                "review_status": row["review_status"],
            }
        )
    return buffer.getvalue()
