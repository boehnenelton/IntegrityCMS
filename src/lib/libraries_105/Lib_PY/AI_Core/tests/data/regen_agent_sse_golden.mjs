// Regenerates agent_sse_golden.json by running the TypeScript reference (remix-ai-talk-radio server/lib/agentClient.ts).
// Usage: node --experimental-strip-types regen_agent_sse_golden.mjs <path/to/agentClient.ts> <cases.json> <out.json>
// Library: regen_agent_sse_golden.mjs | Family: AI_Core | Version: 1.0.0 | Release_Version: 320 | Date: 2026-12-17
// Author: Elton Boehnen · boehnenelton2024@gmail.com · boehnenelton2024.pages.dev · github.com/boehnenelton
// RELATIONAL_ID: 5f0c8a27-93d1-4e6b-b248-7a1d94e3c06f
import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
const [, , refPath, casesPath, outPath] = process.argv;
const { streamInteraction } = await import(pathToFileURL(refPath).href);
const cases = JSON.parse(readFileSync(casesPath, "utf8"));
const quiet = { log() {}, warn() {}, error() {} };
const realConsole = globalThis.console;
const results = [];
for (const c of cases) {
  const chunks = c.chunks_b64.map((b) => Uint8Array.from(Buffer.from(b, "base64")));
  const stream = new ReadableStream({ start(ctl) { for (const ch of chunks) ctl.enqueue(ch); ctl.close(); } });
  const events = [];
  globalThis.console = quiet;
  try { for await (const e of streamInteraction(new Response(stream))) events.push(e); }
  finally { globalThis.console = realConsole; }
  results.push({ ...c, events: JSON.parse(JSON.stringify(events)) });
}
writeFileSync(outPath, JSON.stringify({
  _meta: { source: "remix-ai-talk-radio server/lib/agentClient.ts (streamInteraction)", node: process.version, generated: new Date().toISOString().slice(0, 10), note: "expected events are TypeScript reference output; chunks are base64 bytes" },
  cases: results,
}, null, 1));
console.log("cases:", results.length, "events:", results.reduce((n, r) => n + r.events.length, 0));
