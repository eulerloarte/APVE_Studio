import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { createInterface } from "node:readline";

type Pending = { accept: (value: unknown) => void; reject: (error: Error) => void };

/** One deterministic Python subprocess per batch, with one request in flight. */
export class BenchmarkBridge {
  private readonly child: ChildProcessWithoutNullStreams;
  private readonly closed: Promise<void>;
  private pending: Pending | undefined;
  private failure: Error | undefined;

  constructor(python: string, script: string) {
    this.child = spawn(python, ["-B", "-X", "utf8", script, "--lines"], { windowsHide: true });
    this.child.stderr.resume();
    this.child.on("error", () => this.fail("No se pudo iniciar el ejecutor de checkpoints"));
    this.closed = new Promise((resolve) => this.child.once("close", () => {
      this.fail("El ejecutor de checkpoints terminó");
      resolve();
    }));
    const lines = createInterface({ input: this.child.stdout, crlfDelay: Infinity });
    lines.on("line", (line) => {
      const request = this.pending;
      this.pending = undefined;
      if (!request) {
        this.fail("El ejecutor devolvió una respuesta inesperada");
        return;
      }
      try {
        const payload = JSON.parse(line) as { ok: boolean; value: unknown; error?: string };
        if (!payload.ok) request.reject(new Error(payload.error ?? "Falló un checkpoint"));
        else request.accept(payload.value);
      } catch {
        request.reject(new Error("Respuesta de checkpoint inválida"));
      }
    });
  }

  private fail(reason: string) {
    this.failure = new Error(reason);
    this.pending?.reject(this.failure);
    this.pending = undefined;
  }

  async request<T>(data: object): Promise<T> {
    if (this.failure) throw this.failure;
    if (this.pending) throw new Error("Los checkpoints se ejecutan en serie");
    return await new Promise<T>((resolve, reject) => {
      const timeout = setTimeout(() => {
        this.fail("Se agotó el plazo del checkpoint");
        this.child.kill();
      }, 25000);
      this.pending = {
        accept: (value) => { clearTimeout(timeout); resolve(value as T); },
        reject: (error) => { clearTimeout(timeout); reject(error); },
      };
      this.child.stdin.write(JSON.stringify(data) + "\n", (error) => {
        if (error) this.fail("Falló la escritura al ejecutor de checkpoints");
      });
    });
  }

  async [Symbol.asyncDispose]() {
    this.child.stdin.end();
    await this.closed;
  }
}
