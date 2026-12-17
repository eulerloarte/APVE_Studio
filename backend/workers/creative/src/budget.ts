import { randomUUID } from "node:crypto";
import { ProviderError, type ObservedRun, type ObservedUsage, type Receipt } from "./provider.js";

type Operation = "narrative" | "plan" | "repair" | "review";
type Reservation = { id: string; expiresAt: string };
type CallStatus = "succeeded" | "failed" | "auth" | "quota" | "cancelled";

export type PlannerBudget = Pick<CreativeBudget, "run"> & {
  estimateContext?: (prompt: string, schema: object, skillSize: number) => number;
};

export class CreativeBudget {
  private readonly base: URL;
  private readonly token: string;
  readonly counts = { calls: 0, repairs: 0 };
  readonly usages: (ObservedUsage | null)[] = [];

  constructor(
    job: string,
    private readonly fencingToken: number,
    private readonly context?: {provider:"CODEX_SDK" | "CHATGPT"; planVersion:number; attempt:number},
  ) {
    const base = new URL(process.env.APVE_API_URL ?? "http://127.0.0.1:8000");
    if (!/^https?:$/.test(base.protocol) || base.username || base.password || base.search || base.hash) {
      throw new ProviderError("FAILED", "CREATIVE_BUDGET_URL");
    }
    const token = process.env.APVE_INTERNAL_TOKEN;
    if (!token) throw new ProviderError("FAILED", "CREATIVE_BUDGET_TOKEN");
    this.token = token;
    this.base = new URL(`/internal/v1/creative/${encodeURIComponent(job)}/`, base.origin);
  }

  private async post(path: string, data: object, signal?: AbortSignal) {
    const timeout = AbortSignal.timeout(10_000);
    return fetch(new URL(path, this.base), {
      method: "POST", redirect: "error", body: JSON.stringify(data),
      headers: { Authorization: `Bearer ${this.token}`, "Content-Type": "application/json" },
      signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
    });
  }

  async run<T>(
    operation: Operation, _contextTokens: number | undefined, candidates: number, signal: AbortSignal,
    invoke: (callSignal: AbortSignal) => Promise<Receipt<T>>,
  ): Promise<Receipt<T>> {
    const id = randomUUID();
    const reserved = await this.post("reserve", {
      id, fencingToken: this.fencingToken, operation, candidateCount: candidates,
    }, signal);
    if (reserved.status === 429) throw new ProviderError("WAITING_FOR_QUOTA", "CREATIVE_BUDGET_EXHAUSTED");
    if (!reserved.ok) throw new ProviderError("FAILED", "CREATIVE_RESERVATION_FAILED");
    const reservation = await reserved.json() as Reservation;
    const remaining = Date.parse(reservation.expiresAt) - Date.now();
    if (reservation.id !== id || !Number.isFinite(remaining) || remaining < 1) {
      throw new ProviderError("WAITING_FOR_QUOTA", "CREATIVE_DEADLINE_EXPIRED");
    }

    this.counts.calls += 1;
    if (operation === "repair") this.counts.repairs += 1;
    const started = performance.now();
    const callSignal = AbortSignal.any([signal, AbortSignal.timeout(remaining)]);
    let receipt: Receipt<T> | undefined;
    let observed: ObservedRun | undefined;
    let status: CallStatus = "failed";
    try {
      receipt = await invoke(callSignal);
      observed = receipt;
      status = "succeeded";
      return receipt;
    } catch (error) {
      if (error instanceof ProviderError) observed = error.observed;
      if (callSignal.aborted) status = "cancelled";
      else if (error instanceof ProviderError && error.status === "WAITING_FOR_AUTH") status = "auth";
      else if (error instanceof ProviderError && error.status === "WAITING_FOR_QUOTA") status = "quota";
      if (callSignal.aborted && !signal.aborted) throw new ProviderError("WAITING_FOR_QUOTA", "CREATIVE_DEADLINE_EXPIRED");
      throw error;
    } finally {
      const usage = observed?.usage ?? null;
      this.usages.push(usage);
      const report = await this.post("report", {
        id, fencingToken: this.fencingToken, status,
        durationMs: Math.round(performance.now() - started),
        inputTokens: usage?.input_tokens ?? null, cachedInputTokens: usage?.cached_input_tokens ?? null,
        outputTokens: usage?.output_tokens ?? null, sessionId: observed?.sessionId ?? null, model: observed?.model ?? null,
        ...this.context,
      }).catch(() => null);
      if (!report?.ok && receipt) throw new ProviderError("NEEDS_REPAIR", "CREATIVE_TELEMETRY_REJECTED");
    }
  }
}
