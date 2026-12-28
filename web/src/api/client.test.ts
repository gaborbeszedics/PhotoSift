import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiClient, ApiError } from "./client";

function mockFetch(response: { status?: number; body?: unknown }) {
  const status = response.status ?? 200;
  const text =
    typeof response.body === "string" ? response.body : JSON.stringify(response.body ?? {});
  const fetchMock = vi.fn(
    async (_url: string, _init?: RequestInit) =>
      new Response(text, { status, headers: { "Content-Type": "application/json" } })
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("ApiClient", () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends the bearer token when set", async () => {
    const fetchMock = mockFetch({ body: { status: "ok" } });
    const client = new ApiClient("", "tok123");
    await client.authStatus();
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Record<string, string>;
    expect(headers["Authorization"]).toBe("Bearer tok123");
  });

  it("omits the auth header when no token", async () => {
    const fetchMock = mockFetch({ body: {} });
    const client = new ApiClient();
    await client.authStatus();
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = init.headers as Record<string, string>;
    expect(headers["Authorization"]).toBeUndefined();
  });

  it("throws ApiError with the server message on failure", async () => {
    mockFetch({ status: 401, body: { error: "authentication required" } });
    const client = new ApiClient();
    await expect(client.getItems()).rejects.toThrow(ApiError);
    try {
      await client.getItems();
    } catch (error) {
      expect((error as ApiError).status).toBe(401);
      expect((error as ApiError).message).toBe("authentication required");
    }
  });

  it("builds item query strings, skipping empty values", async () => {
    const fetchMock = mockFetch({ body: { items: [], total: 0 } });
    const client = new ApiClient();
    await client.getItems({ category: "keep", q: "", limit: 25 });
    const url = fetchMock.mock.calls[0][0] as string;
    expect(url).toContain("/api/items?");
    expect(url).toContain("category=keep");
    expect(url).toContain("limit=25");
    expect(url).not.toContain("q=");
  });

  it("encodes item ids in detail and review paths", async () => {
    const fetchMock = mockFetch({ body: {} });
    const client = new ApiClient();
    await client.getItem("a/b c");
    expect(fetchMock.mock.calls[0][0]).toContain("/api/items/a%2Fb%20c");
    await client.setReview("x", "reviewed");
    const init = fetchMock.mock.calls[1][1] as RequestInit;
    expect(fetchMock.mock.calls[1][0]).toContain("/api/items/x/review");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body as string)).toEqual({ status: "reviewed" });
  });

  it("posts settings under the section key", async () => {
    const fetchMock = mockFetch({ body: { settings: {} } });
    const client = new ApiClient();
    await client.saveSettings("vision", { model: "m1" });
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(JSON.parse(init.body as string)).toEqual({ vision: { model: "m1" } });
  });

  it("passes the interface locale to startScan when provided", async () => {
    const fetchMock = mockFetch({ body: { started: true } });
    const client = new ApiClient();
    await client.startScan("hu");
    const url = fetchMock.mock.calls[0][0] as string;
    expect(url).toContain("/api/scan?lang=hu");
  });

  it("omits the lang query when startScan has no locale", async () => {
    const fetchMock = mockFetch({ body: { started: true } });
    const client = new ApiClient();
    await client.startScan();
    expect(fetchMock.mock.calls[0][0]).toBe("/api/scan");
  });

  it("adds the full flag to startScan for a full re-scan", async () => {
    const fetchMock = mockFetch({ body: { started: true } });
    const client = new ApiClient();
    await client.startScan("hu", true);
    const url = fetchMock.mock.calls[0][0] as string;
    expect(url).toContain("lang=hu");
    expect(url).toContain("full=1");
  });

  it("posts to the scan reset endpoint", async () => {
    const fetchMock = mockFetch({ body: { cleared: true, removed: 3 } });
    const client = new ApiClient();
    const result = await client.resetScan();
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect(fetchMock.mock.calls[0][0]).toBe("/api/scan/reset");
    expect(init.method).toBe("POST");
    expect(result).toEqual({ cleared: true, removed: 3 });
  });

  it("exports CSV as a blob with the auth header and category filter", async () => {
    const blob = new Blob(["a,b\n1,2\n"], { type: "text/csv" });
    const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => ({
      ok: true,
      status: 200,
      blob: async () => blob,
      text: async () => "",
    }));
    vi.stubGlobal("fetch", fetchMock);
    const client = new ApiClient("", "tok123");
    const result = await client.exportCsv("discard-candidate");
    expect(result).toBe(blob);
    const url = fetchMock.mock.calls[0][0] as string;
    expect(url).toContain("/api/export?category=discard-candidate");
    const init = fetchMock.mock.calls[0][1] as RequestInit;
    expect((init.headers as Record<string, string>)["Authorization"]).toBe("Bearer tok123");
  });

  it("exportCsv throws ApiError on failure", async () => {
    mockFetch({ body: {}, status: 401 });
    const client = new ApiClient();
    await expect(client.exportCsv()).rejects.toThrow(/401/);
  });

  it("login returns the token payload", async () => {
    mockFetch({ body: { token: "abc" } });
    const client = new ApiClient();
    const result = await client.login("admin", "longpassword1");
    expect(result.token).toBe("abc");
  });
});
