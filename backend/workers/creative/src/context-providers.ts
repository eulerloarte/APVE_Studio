import type { AudiovisualProvider, NarrativeProvider } from "./provider.js";
import { ProviderError } from "./provider.js";

type Provider = "CODEX_SDK" | "CHATGPT";
export interface DeterministicExecutor<TInput, TOutput> {
  execute(input: TInput, signal: AbortSignal): Promise<TOutput>;
}

export function selectNarrativeProvider(
  available: Partial<Record<Provider, NarrativeProvider>>, explicit?: Provider,
): NarrativeProvider {
  return resolve(available, explicit ?? "CHATGPT");
}

export function selectAudiovisualProvider<T = AudiovisualProvider>(
  available: Partial<Record<Provider, T>>, explicit?: Provider,
): T {
  return resolve(available, explicit ?? "CODEX_SDK");
}

function resolve<T>(available: Partial<Record<Provider, T>>, chosen: Provider): T {
  const provider = available[chosen];
  if (!provider) throw new ProviderError("WAITING_FOR_AUTH", "CREATIVE_SELECTED_PROVIDER_UNAVAILABLE");
  return provider;
}
