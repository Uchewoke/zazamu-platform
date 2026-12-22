// Self-hosted GPU models on RunPod Serverless. model.upstream_id = the RunPod endpoint id.
// Your endpoint's handler receives {input} and should return output JSON in the same shape
// customers get (e.g. {"images":[{"url":...}]} or {"video":{"url":...}}). http(s) and data: URLs are
// re-hosted to our storage. Bad customer input: return {"user_error": "..."}. A "timings" key is logged, not returned.
import { config } from "../config.js";
import { UserError } from "../storage.js";
import { sleep, type Provider } from "./types.js";

const BASE = "https://api.runpod.ai/v2";

async function call(path: string, init?: RequestInit) {
  const res = await fetch(`${BASE}/${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${config.runpodKey}`, "Content-Type": "application/json" },
  });
  if (!res.ok) throw new Error(`RunPod HTTP ${res.status}: ${(await res.text()).slice(0, 200)}`);
  return res.json() as Promise<{ id: string; status: string; output?: unknown; error?: string }>;
}

export const runpodProvider: Provider = {
  async run(model, input, ctx) {
    if (!config.runpodKey) throw new Error("RunPod provider is not configured (RUNPOD_API_KEY)");
    const job = await call(`${model.upstream_id}/run`, { method: "POST", body: JSON.stringify({ input }) });
    await ctx.setUpstreamId(job.id);
    try {
      while (true) {
        await sleep(1500, ctx.signal);
        const st = await call(`${model.upstream_id}/status/${job.id}`);
        if (st.status === "COMPLETED") {
          const out = st.output as Record<string, unknown> | undefined;
          // Handlers report bad customer input as {"user_error": "..."} (a plain "error" key makes RunPod fail the job)
          if (out && typeof out === "object" && "user_error" in out) throw new UserError(String(out.user_error));
          const { timings, ...rest } = (out ?? {}) as Record<string, unknown>;
          if (timings) ctx.log(`gpu timings ${JSON.stringify(timings)}`);
          return rest;
        }
        if (st.status === "FAILED") throw new Error(`RunPod job failed: ${st.error ?? "unknown"}`);
        if (st.status === "CANCELLED" || st.status === "TIMED_OUT") throw new Error(`RunPod job ${st.status}`);
      }
    } catch (e) {
      // Don't leave a GPU running for a job nobody will collect
      if (ctx.signal.aborted) await call(`${model.upstream_id}/cancel/${job.id}`, { method: "POST" }).catch(() => {});
      throw e;
    }
  },
};
