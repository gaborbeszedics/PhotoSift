/** React hook for consuming the backend's SSE scan-event stream. */

import { useEffect, useRef } from "react";

import type { ApiClient } from "./client";

export type ScanEventHandler = (event: Record<string, unknown>) => void;

/**
 * Opens the SSE stream while the component is mounted and forwards every
 * parsed event to `onEvent`. The handler lives in a ref so re-renders never
 * reconnect the stream; the connection closes on unmount.
 */
export function useScanEvents(client: ApiClient, onEvent: ScanEventHandler): void {
  const handlerRef = useRef(onEvent);
  handlerRef.current = onEvent;

  useEffect(() => {
    const source = client.openScanEvents((event) => handlerRef.current(event));
    return () => source.close();
  }, [client]);
}