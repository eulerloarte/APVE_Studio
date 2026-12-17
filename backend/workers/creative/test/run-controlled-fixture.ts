import { text } from "node:stream/consumers";
import { runControlledContext } from "./controlled-context.js";

const { input, fixture } = JSON.parse(await text(process.stdin)) as {
  input: Parameters<typeof runControlledContext>[0];
  fixture: unknown;
};
process.stdout.write(JSON.stringify(await runControlledContext(input, fixture, new AbortController().signal)));
