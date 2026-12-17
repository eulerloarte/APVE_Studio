import { spawn } from "node:child_process";
import { EventEmitter } from "node:events";
import { PassThrough, Writable } from "node:stream";
import { expect, test, vi } from "vitest";
import { checkCodexAvailability, configuredCodex } from "../src/provider.js";

vi.mock("node:child_process", async (original) => ({
  ...await original<typeof import("node:child_process")>(),
  spawn: vi.fn(),
}));

test.each([
  { account: "chatgpt", limit: null, error: null },
  { account: null, limit: null, error: "CODEX_AUTH_REQUIRED" },
  { account: "chatgpt", limit: "rate_limit_reached", error: "CODEX_QUOTA_EXHAUSTED" },
])("checks account and service metadata for $account with quota status $limit", async ({ account, limit, error }) => {
  const methods: string[] = [];
  const stdout = new PassThrough();
  const stdin = new Writable({
    write(chunk: Buffer, _encoding, callback) {
      const message = JSON.parse(chunk.toString()) as { method: string; id?: number; params?: object };
      methods.push(message.method);
      if (message.method === "account/read") expect(message.params).toEqual({ refreshToken: false });
      if (message.id !== undefined) {
        const result = message.method === "account/read" ? { account: account ? { type: account } : null } :
          message.method === "account/rateLimits/read" ? { rateLimits: { rateLimitReachedType: limit } } :
          message.method === "model/list" ? {data:[
            {model:"private-model",hidden:true},
            {model:"sol",displayName:"Sol",defaultReasoningEffort:"low",
              supportedReasoningEfforts:["low","high","ultra"].map((reasoningEffort)=>({reasoningEffort}))},
          ]} : {};
        queueMicrotask(() => stdout.write(`${JSON.stringify({ id: message.id, result })}\n`));
      }
      callback();
    },
  });
  const child = Object.assign(new EventEmitter(), { stdin, stdout, kill: vi.fn() });
  stdin.once("finish", () => child.emit("close"));
  vi.mocked(spawn).mockReturnValueOnce(child as unknown as ReturnType<typeof spawn>);

  const check = checkCodexAvailability({ home: ".", workspace: ".", executable: "fixture" }, AbortSignal.timeout(500),{listModels:true});
  if (error) await expect(check).rejects.toMatchObject({ code: error });
  else await expect(check).resolves.toEqual([
    {slug:"sol",displayName:"Sol",reasoningEfforts:["low","high"],defaultReasoningEffort:"low"},
  ]);
  expect(methods).toEqual([
    "initialize", "initialized", "account/read", ...(account ? ["account/rateLimits/read"] : []),
    ...(!error ? ["model/list"] : []),
  ]);
  expect(stdin.writableEnded).toBe(true);
  expect(child.kill).not.toHaveBeenCalled();
});

test("has separate model and effort for Codex when ChatGPT supplies the narrative",()=>{
  vi.stubEnv("APVE_CODEX_HOME",process.cwd());
  try{
    const base={
      schemaVersion:"1.0.0",narrativeProvider:"CHATGPT",audiovisualProvider:"CODEX_SDK",
      model:"legacy",reasoningEffort:"xhigh",timeoutSeconds:60,concurrency:1,
      chatgptNarrative:{model:"chatgpt-model",reasoningEffort:"max"},
    } as const;
    expect(configuredCodex(".",{...base,codexSelection:{model:"sol",reasoningEffort:"high"}}))
      .toMatchObject({model:"sol",reasoningEffort:"high"});
    expect(configuredCodex(".",{...base,codexSelection:{model:"sol"}}))
      .not.toHaveProperty("reasoningEffort");
  }finally{vi.unstubAllEnvs();}
});
