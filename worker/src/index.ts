// Worker: claims queued requests, runs them on their provider, re-hosts outputs, settles, notifies.
import { createServer } from "http";
import { mkdtemp, rm } from "fs/promises";
import { tmpdir } from "os";
import { join } from "path";
import { config } from "./config.js";
import { claimNext, getModel, heartbeat, refund, requeueStuck, updateRequest, type RequestRow } from "./db.js";
import { assertPublicUrl, fetchBytes, upload, UserError } from "./storage.js";
import type { Provider } from "./providers/types.js";
import { runpodProvider } from "./providers/runpod.js";
import { localProvider } from "./providers/local.js";

const PROVIDERS: Record<string, Provider> = { runpod: runpodProvider, local: localProvider };

const EXT: Record<string, string> = {
  "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp", "image/gif": "gif",
  "video/mp4": "mp4", "video/webm": "webm", "audio/mpeg": "mp3", "audio/wav": "wav", "model/gltf-binary": "glb",
};

/** Copy every upstream file URL in the output to our storage, so customers only see our URLs. */
async function rehost(value: unknown, requestId: string, counter = { n: 0 }): Promise<unknown> {
  // Self-hosted GPU workers return files inline as data URLs (they hold no storage keys)
  const dataUrl = typeof value === "string" ? value.match(/^data:([\w.+-]+\/[\w.+-]+);base64,(.*)$/s) : null;
  if (dataUrl) {
    const buf = Buffer.from(dataUrl[2], "base64");
    if (buf.length > config.maxOutputBytes) throw new Error("Output file too large");
    return upload(`${requestId}/${counter.n++}.${EXT[dataUrl[1]] ?? "bin"}`, buf, dataUrl[1]);
  }
  if (typeof value === "string" && /^https?:\/\//.test(value) && !value.startsWith(config.storage.publicUrl)) {
    const { buf, contentType } = await fetchBytes(value);
    const ext = EXT[contentType] ?? value.split("?")[0].split(".").pop()?.slice(0, 5) ?? "bin";
    return upload(`${requestId}/${counter.n++}.${ext}`, buf, contentType);
  }
  if (Array.isArray(value)) {
    const out = [];
    for (const v of value) out.push(await rehost(v, requestId, counter));
    return out;
  }
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(value)) out[k] = await rehost(v, requestId, counter);
    return out;
  }
  return value;
}

async function notify(req: RequestRow, status: string) {
  if (!req.webhook_url) return;
  try {
    assertPublicUrl(req.webhook_url);
    const res = await fetch(req.webhook_url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "User-Agent": "zazamu-webhooks/1" },
      // Status only: the customer fetches the result with their API key (nothing sensitive in transit).
      body: JSON.stringify({ request_id: req.id, model_id: req.model_id, status }),
      signal: AbortSignal.timeout(10_000),
    });
    await updateRequest(req.id, { webhook_status: res.status });
  } catch {
    await updateRequest(req.id, { webhook_status: 0 });
  }
}

async function processRequest(req: RequestRow) {
  const log = (m: string) => console.log(`[req ${req.id.slice(0, 8)} ${req.model_id}] ${m}`);
  const dir = await mkdtemp(join(tmpdir(), `req-${req.id.slice(0, 8)}-`));
  const timeout = new AbortController();
  let timer: NodeJS.Timeout | undefined;
  // Stuck-request recovery requeues IN_PROGRESS rows untouched for 20 min; long jobs check in every minute
  const beat = setInterval(() => void heartbeat(req.id), 60_000);
  const started = Date.now();
  try {
    const model = await getModel(req.model_id);
    timer = setTimeout(() => timeout.abort(), model.timeout_seconds ? model.timeout_seconds * 1000 : config.jobTimeoutMs);
    const provider = PROVIDERS[model.provider];
    if (!provider) throw new Error(`Unknown provider ${model.provider}`);
    log(`running on ${model.provider} (attempt ${req.attempts})`);

    const input = { ...req.input, ...model.fixed_input };
    const raw = await provider.run(model, input, {
      requestId: req.id, dir, log, signal: timeout.signal,
      setUpstreamId: (id) => updateRequest(req.id, { upstream_request_id: id }),
    });
    const output = model.provider === "local" ? raw : await rehost(raw, req.id);

    await updateRequest(req.id, {
      status: "COMPLETED", output, error: null, completed_at: new Date().toISOString(),
      cost_usd: Number(model.cost_usd) * Number(req.units),
    });
    log(`completed in ${((Date.now() - started) / 1000).toFixed(1)}s`);
    await notify(req, "COMPLETED");
  } catch (e) {
    const err = e as Error;
    const userMessage = e instanceof UserError ? err.message
      : timeout.signal.aborted ? "Request timed out"
      : "The model failed to run. You were not charged.";
    log(`FAILED: ${err.message}`);
    await updateRequest(req.id, { status: "FAILED", error: userMessage, completed_at: new Date().toISOString() });
    await refund(req.id);
    await notify(req, "FAILED");
  } finally {
    clearTimeout(timer);
    clearInterval(beat);
    await rm(dir, { recursive: true, force: true });
  }
}

let active = 0;
let stopping = false;

async function tick() {
  while (!stopping && active < config.concurrency) {
    const req = await claimNext();
    if (!req) return;
    active++;
    processRequest(req).finally(() => active--);
  }
}

async function main() {
  for (const k of ["supabaseUrl", "supabaseServiceKey"] as const) {
    if (!config[k]) throw new Error(`Missing config: ${k}. Fill in worker/.env`);
  }
  const enabled = ["local", config.runpodKey && "runpod"].filter(Boolean).join(", ");
  console.log(`Worker started (concurrency ${config.concurrency}; providers: ${enabled})`);

  setInterval(() => {
    requeueStuck().then((n) => n && console.log(`Requeued ${n} stuck request(s)`)).catch((e) => console.error("requeue", e.message));
  }, 60_000);

  const port = Number(process.env.PORT || 8080);
  createServer((_req, res) => {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ ok: true, active }));
  }).listen(port);

  while (!stopping) {
    try {
      await tick();
    } catch (e) {
      console.error("tick error", (e as Error).message);
    }
    await new Promise((r) => setTimeout(r, config.pollMs));
  }
}

for (const sig of ["SIGINT", "SIGTERM"]) {
  process.on(sig, () => {
    console.log(`${sig}: finishing ${active} active request(s), then exiting`);
    stopping = true;
    setInterval(() => { if (active === 0) process.exit(0); }, 500);
    setTimeout(() => process.exit(0), 5 * 60_000).unref();
  });
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
