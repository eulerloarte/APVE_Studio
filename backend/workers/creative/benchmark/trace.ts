import { createHash } from "node:crypto";
import { performance } from "node:perf_hooks";
import type { ProductionBrief } from "@apve/contracts";
import type { CreativeBudget } from "../src/budget.js";
import { ProviderError, type ObservedUsage, type Receipt } from "../src/provider.js";

type Runner = Pick<CreativeBudget, "run">;
type Operation = Parameters<Runner["run"]>[0];
type Limits = NonNullable<ProductionBrief["budget"]>;

export const hash = (value: string | Buffer) => createHash("sha256").update(value).digest("hex");

const privateKey = /^(authorization|cookie|password|secret|api[-_]?key|token|access[-_]?token|refresh[-_]?token|credential|creativeSettings|importedAudio|voiceProfileId)$/i;
const privateValue = /(?:Bearer\s+[\w.~-]+|sk-[\w-]{12,}|\b[a-z][a-z+.-]*:\/\/[^/\s]+:[^/\s]+@)/i;

function sanitizedPrompt(prompt: string) {
  const boundary = prompt.lastIndexOf("\n");
  const instructions = prompt.slice(0, boundary);
  const context: unknown = JSON.parse(prompt.slice(boundary + 1));
  return {
    instructions: privateValue.test(instructions) ? "[redacted]" : instructions,
    context: JSON.parse(JSON.stringify(context, (key, value: unknown) => {
      if (privateKey.test(key) || (typeof value === "string" && privateValue.test(value))) return "[redacted]";
      return value;
    })) as unknown,
  };
}

type Call = {
  operation: Operation;
  estimatedContextTokens: number;
  candidates: number;
  providerInvoked: boolean;
  status: "rejected" | "succeeded" | "failed";
  usage: ObservedUsage | null;
  elapsedMs: number | null;
  promptBytes?: number;
  schemaBytes?: number;
  prompt?: ReturnType<typeof sanitizedPrompt> & { outputSchemaSha256: string };
};

export class BenchmarkTrace implements Runner {
  readonly calls: Call[] = [];
  private active = new Set<Call>();
  private simulatedElapsedMs = 0;
  private chargedTokens = 0;

  constructor(readonly limits: Limits, private readonly captureSizes = false) {}

  estimateContext(prompt: string, schema: object, skillSize: number) {
    return Math.max(1, Math.ceil((Buffer.byteLength(prompt) + Buffer.byteLength(JSON.stringify(schema)) + skillSize) / 3));
  }

  async run<T>(
    operation: Operation, estimatedContextTokens: number, candidates: number, signal: AbortSignal,
    invoke: (signal: AbortSignal) => Promise<Receipt<T>>,
  ): Promise<Receipt<T>> {
    signal.throwIfAborted();
    const accepted = this.calls.filter((call) => call.status !== "rejected");
    const remainingMs = this.limits.maxSeconds * 1000 - this.simulatedElapsedMs;
    const call: Call = {
      operation, estimatedContextTokens, candidates, providerInvoked: false,
      status: "rejected", usage: null, elapsedMs: null,
    };
    this.calls.push(call);
    if (accepted.length >= this.limits.maxCalls || this.active.size >= this.limits.maxConcurrency
      || remainingMs < 1 || candidates > this.limits.maxCandidates
      || estimatedContextTokens > this.limits.maxContextTokens
      || this.chargedTokens + estimatedContextTokens > this.limits.targetTokens
      || (operation === "repair" && accepted.filter((item) => item.operation === "repair").length >= this.limits.maxRepairs)) {
      throw new ProviderError("WAITING_FOR_QUOTA", "CREATIVE_BUDGET_EXHAUSTED");
    }

    call.status = "failed";
    this.chargedTokens += estimatedContextTokens;
    this.active.add(call);
    const deadline = AbortSignal.timeout(Math.floor(remainingMs / this.limits.maxConcurrency));
    const started = performance.now();
    try {
      const receipt = await invoke(AbortSignal.any([deadline, signal]));
      deadline.throwIfAborted();
      call.usage = receipt.usage;
      call.status = "succeeded";
      return receipt;
    } finally {
      call.elapsedMs = performance.now() - started;
      this.simulatedElapsedMs += call.elapsedMs;
      const reportedTokens = (call.usage?.input_tokens ?? 0) + (call.usage?.output_tokens ?? 0);
      this.chargedTokens += Math.max(0, reportedTokens - estimatedContextTokens);
      this.active.delete(call);
    }
  }

  receipt<T>(
    operation: Operation, prompt: string, schema: object, decode: () => T, signal: AbortSignal,
  ): Receipt<T> {
    signal.throwIfAborted();
    const call = [...this.active].find((item) => item.operation === operation && !item.providerInvoked);
    if (!call) throw new Error("Reserva simulada ausente");
    call.providerInvoked = true;
    call.prompt = { ...sanitizedPrompt(prompt), outputSchemaSha256: hash(JSON.stringify(schema)) };
    if (this.captureSizes) {
      call.promptBytes = Buffer.byteLength(prompt);
      call.schemaBytes = Buffer.byteLength(JSON.stringify(schema));
    }
    // Usage is a controlled receipt, distinct from the planner's context estimate.
    const usage = operation === "repair" ? null : {
      input_tokens: 120, cached_input_tokens: 0, output_tokens: 45,
    };
    return { value: decode(), usage, sessionId: null, model: "cp-00-fixture" };
  }
}
