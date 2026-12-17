import { mkdtempDisposable } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { checkCodexAvailability, codexSession, configuredCodex, loginWithChatGPT, ProviderError, verifyChatGPTLogin, verifyCodexVersion } from "./provider.js";

await using workspace = await mkdtempDisposable(join(tmpdir(), "apve-login-"));
try {
  const options = configuredCodex(workspace.path);
  const action=process.argv[2] ?? "login";
  await verifyCodexVersion(options,AbortSignal.timeout(8_000));
  if(action==="logout"){
    await codexSession(options,"logout");
    process.stdout.write("Sesión dedicada de Codex desconectada.\n");
  }else if(action==="login" || action==="status"){
    if(action==="login")await loginWithChatGPT(options);
    await verifyChatGPTLogin(options, AbortSignal.timeout(10_000));
    if(action==="status")await checkCodexAvailability(options,AbortSignal.timeout(12_000));
    process.stdout.write("Sesión de ChatGPT verificada por la CLI de Codex del Creative Worker.\n");
  }else{
    throw new ProviderError("FAILED","CODEX_SESSION_ACTION_INVALID");
  }
}catch(error){
  process.stderr.write(`${error instanceof ProviderError ? error.code : "CODEX_SESSION_CHECK_FAILED"}\n`);
  process.exitCode=1;
}
