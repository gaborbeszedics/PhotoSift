/** Types mirroring the backend API payloads (spmanager.api). */

/** Compact per-item check summary attached to list rows (GET /api/items). */
export interface ItemCheckSummary {
  check_name: string;
  passed: boolean;
}

export interface ItemRow {
  item_id: string;
  path: string;
  media_type: string;
  size_bytes: number;
  modified_at: number;
  width: number | null;
  height: number | null;
  duration_seconds: number | null;
  review_status: string;
  total_score: number | null;
  category: string | null;
  hard_rule: string | null;
  /** Check status summary; present on list responses (may be empty). */
  checks?: ItemCheckSummary[];
}

export interface ItemListResponse {
  items: ItemRow[];
  total: number;
  limit: number;
  offset: number;
}

/** One member of a duplicate group (GET /api/duplicates). */
export interface DuplicateMember {
  item_id: string;
  path: string;
  media_type: string;
  size_bytes: number;
  modified_at: number;
  width: number | null;
  height: number | null;
  duration_seconds: number | null;
  review_status: string;
  total_score: number | null;
  category: string | null;
  hard_rule: string | null;
}

/** A duplicate group with its surviving members (GET /api/duplicates). */
export interface DuplicateGroup {
  anchor_id: string;
  members: DuplicateMember[];
}

export interface CheckRow {
  check_name: string;
  passed: number;
  score: number;
  details_json: string;
  checked_at: number;
}

export interface SemanticPayload {
  quality_score?: number;
  relevance_score?: number;
  description?: string;
  tags?: string[];
  issues?: string[];
}

export interface ItemDetail {
  item: ItemRow & { first_seen_at: number; last_seen_at: number };
  score: {
    total_score: number;
    category: string;
    hard_rule: string | null;
    details_json: string;
  } | null;
  checks: CheckRow[];
  semantic: SemanticPayload | null;
  duplicates: string[];
}

/** Result of an actual WebP compression (POST /api/items/{id}/compress). */
export interface CompressResult {
  ok: boolean;
  output_path: string;
  original_size: number;
  compressed_size: number;
  compression_ratio: number;
  savings_bytes: number;
}

/** Result of a WebP compression estimate (GET /api/items/{id}/compress-estimate). */
export interface CompressEstimate {
  current_format: string;
  current_size: number;
  estimated_format: string;
  estimated_size: number;
  compression_ratio: number;
  savings_bytes: number;
}

/** One selectable directory in the folder picker (GET /api/fs/browse). */
export interface DirEntry {
  name: string;
  path: string;
}

export interface BrowseResult {
  path: string;
  parent: string | null;
  dirs: DirEntry[];
}

export interface ScanReport {
  total_items: number;
  new_items: number;
  changed_items: number;
  unchanged_items: number;
  removed_items: number;
  duplicate_groups: number;
  analyzed_item_ids: string[];
}

export type ScanState = "idle" | "running" | "done" | "error";

export interface ScanProgress {
  processed: number;
  total: number;
  remaining: number;
  stage: string | null;
  current_path: string | null;
  eta_seconds: number | null;
  /** "enumerate" while the folder tree is being read, "analyze" afterwards. */
  phase?: "enumerate" | "analyze";
}

export interface ItemStage {
  stage: string | null;
  path: string | null;
}

export interface ScanStatus {
  state: ScanState;
  last_report: ScanReport | null;
  error: string | null;
  progress: ScanProgress | null;
  /** item_id -> current analysis stage while a parallel scan is running. */
  item_stages?: Record<string, ItemStage>;
}

export interface StatsResponse {
  by_category: Record<string, number>;
  total_items: number;
  scan: ScanStatus;
}

export interface SettingsResponse {
  settings: Record<string, Record<string, unknown>>;
}

export type ReviewStatus = "none" | "reviewed" | "ignored";
