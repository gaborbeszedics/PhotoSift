/**
 * Session-lifetime thumbnail cache.
 *
 * The overview and browse views re-mount on every navigation; without this
 * cache each visit re-requested every card's thumbnail endpoint one by one.
 * Thumbnails are fetched once as blobs and kept as object URLs for the rest of
 * the browser session, so navigating back is instant and costs no backend
 * work. The backend also sends Cache-Control, which covers full page reloads.
 */

import type { ApiClient } from "./client";

const cache = new Map<string, string>();
const pending = new Map<string, Promise<string | null>>();

/** Fetch (once) and return an object URL for the item's thumbnail. */
export function getCachedThumbnail(
  client: ApiClient,
  itemId: string
): Promise<string | null> {
  const hit = cache.get(itemId);
  if (hit !== undefined) return Promise.resolve(hit);
  const inflight = pending.get(itemId);
  if (inflight !== undefined) return inflight;

  const promise = fetch(client.thumbnailUrl(itemId))
    .then((response) => {
      if (!response.ok) throw new Error(`thumbnail ${response.status}`);
      return response.blob();
    })
    .then((blob) => {
      const url = URL.createObjectURL(blob);
      cache.set(itemId, url);
      return url;
    })
    .catch(() => null)
    .finally(() => {
      pending.delete(itemId);
    });
  pending.set(itemId, promise);
  return promise;
}

/** Drop one cached thumbnail (e.g. after the item changed or was deleted). */
export function invalidateThumbnail(itemId: string): void {
  const url = cache.get(itemId);
  if (url !== undefined) {
    URL.revokeObjectURL(url);
    cache.delete(itemId);
  }
}