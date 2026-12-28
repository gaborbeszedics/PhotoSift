/** Typed fetch wrapper for the PhotoSift backend API. */

import type {
  BrowseResult,
  CompressEstimate,
  CompressResult,
  DuplicateGroup,
  ItemDetail,
  ItemListResponse,
  ReviewStatus,
  ScanStatus,
  SettingsResponse,
  StatsResponse,
} from "./types";

export const TOKEN_STORAGE_KEY = "spmanager.token";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

export interface ItemQuery {
  category?: string;
  min_score?: number;
  max_score?: number;
  review_status?: ReviewStatus;
  q?: string;
  /** Restrict to images the WebP converter can handle (compression workspace). */
  compressible?: boolean;
  limit?: number;
  offset?: number;
  sort?: "path" | "type" | "size" | "score" | "category" | "review" | "modified";
  order?: "asc" | "desc";
}

export class ApiClient {
  private readonly baseUrl: string;
  private token: string | null;

  constructor(baseUrl = "", token: string | null = null) {
    this.baseUrl = baseUrl;
    this.token = token;
  }

  setToken(token: string | null): void {
    this.token = token;
  }

  private async request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = {};
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (this.token) headers["Authorization"] = `Bearer ${this.token}`;
    const response = await fetch(`${this.baseUrl}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const text = await response.text();
    let payload: unknown = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = null;
      }
    }
    if (!response.ok) {
      const message =
        payload && typeof payload === "object" && "error" in payload
          ? String((payload as { error: unknown }).error)
          : `request failed (${response.status})`;
      throw new ApiError(response.status, message);
    }
    return payload as T;
  }

  // -- auth ----------------------------------------------------------------

  authStatus(): Promise<{ configured: boolean; authenticated: boolean }> {
    return this.request("GET", "/api/auth/status");
  }

  setup(username: string, password: string): Promise<{ token: string }> {
    return this.request("POST", "/api/auth/setup", { username, password });
  }

  login(username: string, password: string): Promise<{ token: string }> {
    return this.request("POST", "/api/auth/login", { username, password });
  }

  logout(): Promise<{ ok: boolean }> {
    return this.request("POST", "/api/auth/logout");
  }

  // -- meta ------------------------------------------------------------------

  /** Running package version and build metadata (shown in the header). */
  getVersion(): Promise<{ version: string; build: number; built_at: string }> {
    return this.request("GET", "/api/version");
  }

  // -- items -----------------------------------------------------------------

  getItems(query: ItemQuery = {}): Promise<ItemListResponse> {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        params.set(key, String(value));
      }
    }
    const qs = params.toString();
    return this.request("GET", `/api/items${qs ? `?${qs}` : ""}`);
  }

  getItem(itemId: string): Promise<ItemDetail> {
    return this.request("GET", `/api/items/${encodeURIComponent(itemId)}`);
  }

  /**
   * Re-run analysis for one item and rescore it. ``target`` is "all",
   * "vision" (semantic only), or a technical check name; any technical target
   * re-runs the whole technical set (they share one FFprobe pass).
   */
  reanalyzeItem(itemId: string, target = "all"): Promise<ItemDetail> {
    return this.request("POST", `/api/items/${encodeURIComponent(itemId)}/reanalyze`, {
      target,
    });
  }

  /**
   * URL for an item's JPEG preview frame. Image requests cannot carry
   * Authorization headers, so the token travels as a query parameter.
   */
  thumbnailUrl(itemId: string): string {
    const qs = this.token ? `&token=${encodeURIComponent(this.token)}` : "";
    return `${this.baseUrl}/api/items/${encodeURIComponent(itemId)}/thumbnail?${qs}`;
  }

  /**
   * URL for the original media file (full-screen viewing). Token rides in
   * the query string because <img>/<video> tags cannot send auth headers.
   */
  fileUrl(itemId: string): string {
    const qs = this.token ? `&token=${encodeURIComponent(this.token)}` : "";
    return `${this.baseUrl}/api/items/${encodeURIComponent(itemId)}/file?${qs}`;
  }

  /** Estimate WebP compression for an image item. */
  compressEstimate(itemId: string): Promise<CompressEstimate> {
    return this.request(
      "GET",
      `/api/items/${encodeURIComponent(itemId)}/compress-estimate`
    );
  }

  /** Actually compress an image to WebP (written alongside the original). */
  compressItem(itemId: string): Promise<CompressResult> {
    return this.request(
      "POST",
      `/api/items/${encodeURIComponent(itemId)}/compress`
    );
  }

  /** Permanently delete an item's file and database rows. */
  deleteItem(itemId: string): Promise<{ ok: boolean; deleted: string }> {
    return this.request("DELETE", `/api/items/${encodeURIComponent(itemId)}`);
  }

  /** Duplicate groups with full member details (comparison workspace). */
  getDuplicates(): Promise<{ groups: DuplicateGroup[] }> {
    return this.request("GET", "/api/duplicates");
  }

  /** List readable subdirectories for the visual folder picker. */
  browseDir(path: string): Promise<BrowseResult> {
    const params = new URLSearchParams({ path });
    return this.request("GET", `/api/fs/browse?${params.toString()}`);
  }

  updateSemantic(
    itemId: string,
    payload: {
      quality_score: number;
      relevance_score: number;
      description: string;
      tags: string[];
      issues: string[];
    }
  ): Promise<ItemDetail> {
    return this.request("PUT", `/api/items/${encodeURIComponent(itemId)}/semantic`, payload);
  }

  setReview(itemId: string, status: ReviewStatus): Promise<{ ok: boolean }> {
    return this.request("PUT", `/api/items/${encodeURIComponent(itemId)}/review`, {
      status,
    });
  }

  // -- stats / scan ------------------------------------------------------------

  getStats(): Promise<StatsResponse> {
    return this.request("GET", "/api/stats");
  }

  startScan(lang?: string, full = false): Promise<{ started: boolean }> {
    const params = new URLSearchParams();
    if (lang) params.set("lang", lang);
    if (full) params.set("full", "1");
    const query = params.toString() ? `?${params.toString()}` : "";
    return this.request("POST", `/api/scan${query}`);
  }

  /** Discard all stored scan results (used when switching source folders). */
  resetScan(): Promise<{ cleared: boolean; removed: number }> {
    return this.request("POST", "/api/scan/reset");
  }

  getScanStatus(): Promise<ScanStatus> {
    return this.request("GET", "/api/scan/status");
  }

  /**
   * Open the SSE scan-event stream used for live UI updates. EventSource
   * cannot send Authorization headers, so the session token rides in the
   * query string (the router accepts `?token=` for exactly this reason).
   * The backend emits *named* events (`status`, `item`, `done`, `error`),
   * so each type needs its own listener; every frame is forwarded to
   * `onEvent` as a parsed object. Returns the source so callers can close it.
   */
  openScanEvents(onEvent: (event: Record<string, unknown>) => void): EventSource {
    const query = this.token ? `?token=${encodeURIComponent(this.token)}` : "";
    const source = new EventSource(`${this.baseUrl}/api/scan/events${query}`);
    for (const type of ["status", "item", "done", "error"] as const) {
      source.addEventListener(type, (message) => {
        try {
          onEvent(JSON.parse((message as MessageEvent).data) as Record<string, unknown>);
        } catch {
          // Ignore malformed frames.
        }
      });
    }
    return source;
  }

  // -- settings -------------------------------------------------------------------

  getSettings(): Promise<SettingsResponse> {
    return this.request("GET", "/api/settings");
  }

  saveSettings(section: string, value: Record<string, unknown>): Promise<SettingsResponse> {
    return this.request("PUT", "/api/settings", { [section]: value });
  }

  /** Validate a DSM connection without persisting it. */
  testDsm(values: Record<string, unknown>): Promise<{ ok: boolean; items?: number; error?: string }> {
    return this.request("POST", "/api/settings/dsm/test", values);
  }

  /** Query the vision endpoint's model list to verify connectivity. */
  testVision(values: Record<string, unknown>): Promise<{ ok: boolean; models?: string[]; error?: string }> {
    return this.request("POST", "/api/settings/vision/test", values);
  }

  /** Tail of the service log file (empty when running outside the SPK wrapper). */
  getLogs(lines = 200): Promise<{ lines: string[]; path?: string; note?: string }> {
    return this.request("GET", `/api/logs?lines=${lines}`);
  }

  /**
   * Download the CSV export as a Blob. The backend authenticates via the
   * ``Authorization`` header only, so a plain link would always get 401 —
   * fetch with credentials and let the caller trigger the browser download.
   */
  async exportCsv(category?: string): Promise<Blob> {
    const params = new URLSearchParams();
    if (category) params.set("category", category);
    const qs = params.toString();
    const headers: Record<string, string> = {};
    if (this.token) headers["Authorization"] = `Bearer ${this.token}`;
    const response = await fetch(`${this.baseUrl}/api/export${qs ? `?${qs}` : ""}`, {
      method: "GET",
      headers,
    });
    if (!response.ok) {
      throw new ApiError(response.status, `export failed (${response.status})`);
    }
    return response.blob();
  }
}
