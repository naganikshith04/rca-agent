export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(message, status, code) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

// fetch with an abort timeout; turns every failure into an ApiError with a readable message
export async function api(path, { method = "GET", body, timeoutMs = 70000 } = {}) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const res = await fetch(API_BASE + path, {
      method,
      signal: ctl.signal,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const detail = typeof data.detail === "string" ? data.detail : `Request failed (${res.status})`;
      throw new ApiError(detail, res.status, data.code);
    }
    return data;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err.name === "AbortError") throw new ApiError("The request timed out.", 0, "timeout");
    throw new ApiError(`Backend unreachable: is the service running on ${API_BASE.replace("http://", "")}?`, 0, "unreachable");
  } finally {
    clearTimeout(timer);
  }
}
