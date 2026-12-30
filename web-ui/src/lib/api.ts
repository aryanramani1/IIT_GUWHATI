import type {
  BootstrapResponse,
  CachedDemoV4,
  EngineState,
  HealthResponse,
  PlanPick,
  PlanRequest,
  PlanResponse,
  PushbackResponse,
  RevealFutureResponse,
} from "./types";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function requestJson<T>(
  url: string,
  init?: RequestInit,
  options?: {
    retries?: number;
    onColdStart?: (status: string) => void;
    slowThresholdMs?: number;
  }
): Promise<T> {
  const retries = options?.retries ?? 0;
  const slowMs = options?.slowThresholdMs ?? 1800;

  let lastErr: unknown;
  for (let attempt = 0; attempt <= retries; attempt++) {
    let slowTimer: ReturnType<typeof setTimeout> | null = null;
    if (options?.onColdStart) {
      slowTimer = setTimeout(() => {
        options.onColdStart?.(
          attempt > 0
            ? `Waking up backend API… (retry ${attempt}/${retries})`
            : "Waking up backend API…"
        );
      }, attempt > 0 ? 50 : slowMs);
    }

    try {
      const res = await fetch(url, {
        ...init,
        headers: {
          "Content-Type": "application/json",
          ...(init?.headers ?? {}),
        },
        cache: "no-store",
      });
      if (slowTimer) clearTimeout(slowTimer);

      // Retry transient cold-start gateway codes
      if ([502, 503, 504].includes(res.status) && attempt < retries) {
        options?.onColdStart?.(`Waking up backend API… (HTTP ${res.status}, retry ${attempt + 1}/${retries})`);
        await sleep(1600 * (attempt + 1));
        continue;
      }

      const text = await res.text();
      let data: Record<string, unknown> | null = null;
      if (text) {
        try {
          data = JSON.parse(text) as Record<string, unknown>;
        } catch {
          data = { error: text };
        }
      }

      if (!res.ok) {
        const errMsg =
          typeof data?.error === "string"
            ? data.error
            : typeof data?.detail === "string"
              ? data.detail
              : `Request failed with HTTP ${res.status}`;
        throw new ApiError(errMsg, res.status);
      }

      if (data && typeof data.error === "string" && !("action" in data)) {
        throw new ApiError(data.error, res.status);
      }

      return data as unknown as T;
    } catch (err) {
      if (slowTimer) clearTimeout(slowTimer);
      lastErr = err;
      // Don't retry 4xx client validation errors
      if (err instanceof ApiError && err.status >= 400 && err.status < 500) {
        throw err;
      }
      if (attempt < retries) {
        options?.onColdStart?.(`Waking up backend API… (retry ${attempt + 1}/${retries})`);
        await sleep(1500 * (attempt + 1));
        continue;
      }
    }
  }
  throw lastErr instanceof Error ? lastErr : new Error("Network request failed");
}

export function fetchHealth(onColdStart?: (status: string) => void): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/health", { method: "GET" }, { retries: 2, onColdStart, slowThresholdMs: 1400 });
}

export function fetchBootstrap(onColdStart?: (status: string) => void): Promise<BootstrapResponse> {
  return requestJson<BootstrapResponse>(
    "/api/bootstrap",
    { method: "GET" },
    { retries: 2, onColdStart, slowThresholdMs: 1600 }
  );
}

export function solvePlan(payload: PlanRequest): Promise<PlanResponse> {
  return requestJson<PlanResponse>("/api/plan", {
    method: "POST",
    body: JSON.stringify(payload),
  }, { retries: 1, slowThresholdMs: 3000 });
}

export function sendPushback(
  message: string,
  state: EngineState,
  confirmOverride = false
): Promise<PushbackResponse> {
  return requestJson<PushbackResponse>("/api/pushback", {
    method: "POST",
    body: JSON.stringify({ message, state, confirm_override: confirmOverride }),
  });
}

export function revealFutureWindow(params: {
  picks: PlanPick[];
  budget_inr: number;
  max_budget_share: number;
}): Promise<RevealFutureResponse> {
  return requestJson<RevealFutureResponse>("/api/reveal-future", {
    method: "POST",
    body: JSON.stringify(params),
  });
}

export async function loadCachedDemoV4(): Promise<CachedDemoV4> {
  const res = await fetch("/cached_demo_v4.json", { cache: "no-store" });
  if (!res.ok) {
    throw new ApiError(`Cached demo unavailable (HTTP ${res.status})`, res.status);
  }
  return (await res.json()) as CachedDemoV4;
}
