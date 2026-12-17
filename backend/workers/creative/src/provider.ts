import { execFile, spawn } from "node:child_process";
import { createRequire } from "node:module";
import { dirname, isAbsolute, join } from "node:path";
import { createInterface } from "node:readline";
import { promisify } from "node:util";
import { Codex, type Thread, type Usage, type UserInput } from "@openai/codex-sdk";
import {validateContract,type CreativeNarrative,type CreativePlan,type CreativeProviderSettings,type CreativeScene,type QualityReport} from "@apve/contracts";
import type {ModelAvailability} from "@apve/messaging";
import { creativeOutput, type Output } from "./structured.js";

export type ProviderStatus = "WAITING_FOR_AUTH" | "WAITING_FOR_QUOTA" | "NEEDS_REPAIR" | "FAILED";
export type ObservedUsage = Pick<Usage,"input_tokens"|"output_tokens"> & Partial<Pick<Usage,"cached_input_tokens">>;
export type ObservedRun = { usage: ObservedUsage | null; sessionId: string | null; model: string | null };
export type Receipt<T> = ObservedRun & { value: T };

export class ProviderError extends Error {
  constructor(readonly status: ProviderStatus, readonly code: string, readonly observed?: ObservedRun) {
    super(code);
    this.name = "ProviderError";
  }
}

export interface NarrativeProvider {
  generateNarrative(prompt: string, signal: AbortSignal): Promise<Receipt<CreativeNarrative>>;
}

export interface AudiovisualProvider {
  generatePlan(prompt: string, signal: AbortSignal): Promise<Receipt<CreativePlan>>;
  repairScene(prompt: string, signal: AbortSignal): Promise<Receipt<CreativeScene>>;
}

export interface VisualReviewer {
  reviewVisual(prompt: string, images: string[], signal: AbortSignal): Promise<Receipt<QualityReport>>;
}

export type CreativeProvider = AudiovisualProvider & VisualReviewer;

type AdapterOptions = {
  home: string; workspace: string; model?: string; executable?: string;
  reasoningEffort?: CreativeProviderSettings["reasoningEffort"]; timeoutSeconds?: number;
};
const supportedCodexVersion = "0.172.0";
const execFileAsync = promisify(execFile);
const unprivilegedEnvironment = [
  "PATH", "Path", "SystemRoot", "SYSTEMROOT", "WINDIR", "COMSPEC", "ComSpec", "SystemDrive",
  "TEMP", "TMP", "TMPDIR", "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "LANG", "LC_ALL",
];

function cliEnvironment(home: string): Record<string, string> {
  return Object.fromEntries([
    ...unprivilegedEnvironment.flatMap((key) => {
      const value = process.env[key];
      return value === undefined ? [] : [[key, value]];
    }),
    ["CODEX_HOME", home], ["NO_COLOR", "1"], ["TERM", "dumb"],
  ]);
}

function cliInvocation(executable?: string): [command: string, args: string[]] {
  if (executable) return [executable, []];
  const projectRequire = createRequire(import.meta.url);
  const packageRoot = dirname(projectRequire.resolve("@openai/codex/package.json"));
  return [process.execPath, [join(packageRoot, "bin", "codex.js")]];
}

export function configuredCodex(workspace: string, settings?: CreativeProviderSettings): AdapterOptions {
  const home = process.env.APVE_CODEX_HOME;
  if (!home || !isAbsolute(home)) throw new ProviderError("WAITING_FOR_AUTH", "CODEX_AUTH_REQUIRED");
  const executable = process.env.APVE_CODEX_EXECUTABLE;
  if (executable && !isAbsolute(executable)) throw new ProviderError("FAILED", "CODEX_EXECUTABLE_CONFIGURATION");
  const model = settings ? settings.codexSelection?.model ?? settings.model : process.env.APVE_CODEX_MODEL;
  const effort = settings?.codexSelection ? settings.codexSelection.reasoningEffort : settings?.reasoningEffort;
  if (model && !/^[A-Za-z0-9_.:-]{1,128}$/.test(model)) throw new ProviderError("FAILED", "CODEX_MODEL_CONFIGURATION");
  return {
    home, workspace, ...(model ? { model } : {}), ...(executable ? { executable } : {}),
    ...(effort ? {reasoningEffort:effort} : {}),
    ...(settings ? {timeoutSeconds:settings.timeoutSeconds} : {}),
  };
}

export async function codexSession(options: AdapterOptions, action: "login" | "logout") {
  const [command, args] = cliInvocation(options.executable);
  const child = spawn(command, [
    ...args, "--config", 'cli_auth_credentials_store="file"', "--config", 'forced_login_method="chatgpt"', action,
  ], { env: cliEnvironment(options.home), cwd: options.workspace, stdio: "inherit" });
  await new Promise<void>((resolve, reject) => {
    child.once("error", reject);
    child.once("exit", (code) => {
      if (code === 0) resolve();
      else reject(new ProviderError("WAITING_FOR_AUTH", "CODEX_LOGIN_INCOMPLETE"));
    });
  });
}

export const loginWithChatGPT = (options:AdapterOptions) => codexSession(options, "login");

export async function verifyCodexVersion(options: AdapterOptions, signal: AbortSignal): Promise<void> {
  const [command,args]=cliInvocation(options.executable);
  const result=await execFileAsync(command,[...args,"--version"],{
    env:cliEnvironment(options.home),cwd:options.workspace,windowsHide:true,signal,timeout:5_000,maxBuffer:4096,
  }).catch(() => {
    signal.throwIfAborted();
    throw new ProviderError("FAILED", "CODEX_UNAVAILABLE");
  });
  if (result.stdout.trim().split(/\s+/).at(-1)!==supportedCodexVersion) {
    throw new ProviderError("FAILED", "CODEX_VERSION_INCOMPATIBLE");
  }
}

export async function verifyChatGPTLogin(options: AdapterOptions, signal: AbortSignal): Promise<void> {
  const [command, args] = cliInvocation(options.executable);
  const result = await execFileAsync(command, [...args, "--config", 'cli_auth_credentials_store="file"', "login", "status"], {
    env: cliEnvironment(options.home), cwd: options.workspace, timeout: 8_000,
    maxBuffer: 16_384, windowsHide: true, signal,
  }).catch((error: unknown) => {
    signal.throwIfAborted();
    if (error instanceof Error && "code" in error && error.code === 1) return null;
    throw new ProviderError("FAILED", "CODEX_LOGIN_STATUS_FAILED");
  });
  signal.throwIfAborted();
  if (!result || !/logged in using chatgpt/i.test(`${result.stdout}\n${result.stderr}`)) {
    throw new ProviderError("WAITING_FOR_AUTH", "CODEX_AUTH_REQUIRED");
  }
}

function classify(message: string): ProviderError {
  if (/\b401\b|\bunauthori[sz]ed\b|not logged in|authentication|session expired|invalid refresh token/i.test(message)) {
    return new ProviderError("WAITING_FOR_AUTH", "CODEX_AUTH_REQUIRED");
  }
  if (/\b429\b|too many requests|usage limit|rate limit|quota|capacity exceeded/i.test(message)) {
    return new ProviderError("WAITING_FOR_QUOTA", "CODEX_QUOTA_EXHAUSTED");
  }
  return new ProviderError("FAILED", "CODEX_PROVIDER_FAILED");
}

type CatalogEntry = {
  model?: string; displayName?: string; hidden?: boolean; defaultReasoningEffort?: string;
  supportedReasoningEfforts?: {reasoningEffort:string}[];
};

function appendModels(models:Map<string,ModelAvailability>,entries:CatalogEntry[]) {
  for(const {model,displayName,hidden,supportedReasoningEfforts,defaultReasoningEffort} of entries){
    if(hidden || !model || models.has(model) || !validateContract("codex-model-selection",{model}))continue;
    const reasoningEfforts=[...new Set((supportedReasoningEfforts ?? []).map(({reasoningEffort})=>reasoningEffort)
      .filter((reasoningEffort)=>validateContract("codex-model-selection",{model,reasoningEffort})))];
    models.set(model,{
      slug:model,displayName:displayName?.trim().slice(0,200) || model,reasoningEfforts,
      ...(defaultReasoningEffort && reasoningEfforts.includes(defaultReasoningEffort) ? {defaultReasoningEffort} : {}),
    });
  }
}

export async function checkCodexAvailability(
  options:AdapterOptions,signal:AbortSignal,{listModels=false}:{listModels?:boolean}={},
):Promise<ModelAvailability[]> {
  const [command, args] = cliInvocation(options.executable);
  const child = spawn(command, [
    ...args, "--config", 'cli_auth_credentials_store="file"', "--config", 'forced_login_method="chatgpt"',
    "--config", 'model_provider="openai"', "--config", "mcp_servers={}",
    "--config", "features={shell_tool=false,multi_agent=false,apps=false,plugins=false}",
    "app-server", "--listen", "stdio://",
  ], {
    env: cliEnvironment(options.home), cwd: options.workspace,
    stdio: ["pipe", "pipe", "ignore"], signal, windowsHide: true,
  });
  const closed = new Promise<void>((resolve) => child.once("close", resolve));
  const lines = createInterface({ input: child.stdout });
  try {
    return await new Promise<ModelAvailability[]>((resolve, reject) => {
      const send = (message: object) => child.stdin.write(`${JSON.stringify(message)}\n`);
      const models=new Map<string,ModelAvailability>();
      const cursors=new Set<string>();
      child.once("error", reject);
      child.stdin.once("error", reject);
      child.once("exit", () => reject(new ProviderError("FAILED", "CODEX_UNAVAILABLE")));
      lines.on("line", (line) => {
        try {
          const response = JSON.parse(line) as {
            id?: number;
            error?: { message?: string };
            result?: {
              account?: {type?:string}; rateLimits?: {rateLimitReachedType?:string};
              data?:CatalogEntry[]; nextCursor?:string|null;
            };
          };
          if(response.id===4){
            if(response.error || !Array.isArray(response.result?.data)){resolve([]);return;}
            appendModels(models,response.result.data);
            const cursor=response.result.nextCursor;
            if(cursor && models.size<100 && cursors.size<8 && !cursors.has(cursor)){
              cursors.add(cursor);
              send({id:4,method:"model/list",params:{includeHidden:false,limit:100,cursor}});
            }else resolve([...models.values()].slice(0,100));
            return;
          }
          if (response.id !== 1 && response.id !== 2 && response.id !== 3) return;
          if (response.error) {
            reject(classify(response.error.message ?? ""));
          } else if (response.id === 1) {
            send({ method: "initialized" });
            send({ id: 2, method: "account/read", params: { refreshToken: false } });
          } else if (response.id === 2) {
            if (response.result?.account?.type !== "chatgpt") {
              reject(new ProviderError("WAITING_FOR_AUTH", "CODEX_AUTH_REQUIRED"));
            } else {
              send({ id: 3, method: "account/rateLimits/read" });
            }
          } else if (!response.result?.rateLimits) {
            reject(new ProviderError("FAILED", "CODEX_UNAVAILABLE"));
          } else if (response.result.rateLimits.rateLimitReachedType) {
            reject(new ProviderError("WAITING_FOR_QUOTA", "CODEX_QUOTA_EXHAUSTED"));
          } else {
            if(listModels)send({id:4,method:"model/list",params:{includeHidden:false,limit:100}});
            else resolve([]);
          }
        } catch (error) {
          reject(error);
        }
      });
      send({ id: 1, method: "initialize", params: { clientInfo: { name: "apve-readiness", version: "1.0.0" } } });
    });
  } finally {
    lines.close();
    child.stdin.end();
    const terminate = setTimeout(() => child.kill(), 2_000);
    try {
      await closed;
    } finally {
      clearTimeout(terminate);
    }
  }
}

export class CodexSdkAdapter implements CreativeProvider, NarrativeProvider {
  private readonly thread: Thread;
  private readonly model: string | null;
  private readonly timeoutSeconds: number | undefined;

  constructor(options: AdapterOptions, private readonly narrativePlan?: CreativePlan) {
    const codex = new Codex({
      env: cliEnvironment(options.home),
      ...(options.executable ? { codexPathOverride: options.executable } : {}),
      config: {
        model_provider: "openai", forced_login_method: "chatgpt", default_permissions: "apve-read",
        cli_auth_credentials_store: "file",
        features: { shell_tool: false, multi_agent: false, apps: false, plugins: false },
      },
      configOverrides: [
        'permissions.apve-read.filesystem={":root"="deny", ":minimal"="read", ":workspace_roots"={"."="read"}}',
        "permissions.apve-read.network.enabled=false", "mcp_servers={}",
      ],
    });
    this.model = options.model ?? null;
    this.timeoutSeconds = options.timeoutSeconds;
    this.thread = codex.startThread({
      workingDirectory: options.workspace, skipGitRepoCheck: true, approvalPolicy: "never",
      ...(options.reasoningEffort ? {modelReasoningEffort:options.reasoningEffort} : {}),
      webSearchMode: "disabled", ...(options.model ? { model: options.model } : {}),
    });
  }

  private async run<T>(input: string | UserInput[], contract: Output<T>, signal: AbortSignal): Promise<Receipt<T>> {
    const stop = new AbortController();
    const timeout=this.timeoutSeconds ? AbortSignal.timeout(this.timeoutSeconds*1000) : undefined;
    const turnSignal = AbortSignal.any([signal, stop.signal, ...(timeout ? [timeout] : [])]);
    let final: string | undefined;
    let completed=false;
    let usage: Usage | null = null;
    try {
      const { events } = await this.thread.runStreamed(input, { outputSchema: contract.schema, signal: turnSignal });
      for await (const event of events) {
        if (event.type === "error") throw classify(event.message);
        if (event.type === "turn.failed") throw classify(event.error.message);
        if (event.type === "turn.completed") {
          completed=true;
          usage = event.usage;
        }
        if (
          (event.type === "item.started" || event.type === "item.completed")
          && ["command_execution", "file_change", "mcp_tool_call", "web_search"].includes(event.item.type)
        ) {
          stop.abort();
          throw new ProviderError("FAILED", "CODEX_TOOL_DISALLOWED");
        }
        if (event.type === "item.completed" && event.item.type === "agent_message") final = event.item.text;
      }
    } catch (error) {
      signal.throwIfAborted();
      const failure = timeout?.aborted ? new ProviderError("FAILED","CODEX_TURN_TIMEOUT")
        : error instanceof ProviderError ? error : classify(error instanceof Error ? error.message : "");
      throw new ProviderError(failure.status, failure.code, { usage, sessionId: this.thread.id, model: this.model });
    } finally {
      stop.abort();
    }
    const observed = { usage, sessionId: this.thread.id, model: this.model };
    if (!completed || !final || final.length > 2_000_000) throw new ProviderError("NEEDS_REPAIR", "CODEX_OUTPUT_INVALID", observed);
    try {
      return { value: contract.decode(JSON.parse(final)), ...observed };
    } catch {
      throw new ProviderError("NEEDS_REPAIR", "CODEX_OUTPUT_INVALID", observed);
    }
  }

  generatePlan(prompt: string, signal: AbortSignal) {
    return this.run(prompt, this.narrativePlan ? creativeOutput.composition(this.narrativePlan) : creativeOutput.plan, signal);
  }

  generateNarrative(prompt: string, signal: AbortSignal) {
    return this.run(prompt, creativeOutput.narrative, signal);
  }

  repairScene(prompt: string, signal: AbortSignal) {
    return this.run(prompt, this.narrativePlan ? creativeOutput.compositionRepair(this.narrativePlan) : creativeOutput.repair, signal);
  }

  reviewVisual(prompt: string, images: string[], signal: AbortSignal) {
    if (images.length < 1 || images.length > 4) throw new ProviderError("FAILED", "CODEX_IMAGE_LIMIT");
    return this.run([
      { type: "text", text: prompt }, ...images.map((path) => ({ type: "local_image", path }) as const),
    ], creativeOutput.review, signal);
  }
}
