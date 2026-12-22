// Upstream: fal.ai queue API (resold models).
import { fal, ApiError, ValidationError } from "@fal-ai/client";
import { config } from "../config.js";
import { UserError } from "../storage.js";
import { sleep, type Provider } from "./types.js";

fal.config({ credentials: config.falKey });

export const falProvider: Provider = {
  async run(model, input, ctx) {
    if (!config.falKey) throw new Error("fal provider is not configured (FAL_KEY)");
    let requestId: string | null = null;
    try {
      ({ request_id: requestId } = await fal.queue.submit(model.upstream_id, { input }));
      await ctx.setUpstreamId(requestId);
      while (true) {
        await sleep(1500, ctx.signal);
        const st = await fal.queue.status(model.upstream_id, { requestId });
        if (st.status === "COMPLETED") break;
      }
      const result = await fal.queue.result(model.upstream_id, { requestId });
      return result.data as Record<string, unknown>;
    } catch (e) {
      if (ctx.signal.aborted && requestId) {
        await fal.queue.cancel(model.upstream_id, { requestId }).catch(() => {});
      }
      // Input problems (422) are the customer's to fix: pass fal's explanation through.
      if (e instanceof ValidationError) {
        const detail = e.fieldErrors?.map((f) => `${f.loc?.slice(1).join(".")}: ${f.msg}`).join("; ");
        throw new UserError(`Invalid input${detail ? `: ${detail}` : ""}`);
      }
      // Account problems on OUR side (no balance, bad key) must never leak to customers.
      if (e instanceof ApiError) {
        ctx.log(`fal error ${e.status}: ${JSON.stringify(e.body).slice(0, 300)}`);
        throw new Error(`Upstream error ${e.status}`);
      }
      throw e;
    }
  },
};
