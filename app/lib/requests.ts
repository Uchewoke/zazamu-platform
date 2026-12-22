// Submitting requests and shaping them for API responses.
import { supabaseAdmin } from "./supabase/admin";
import { getModel, priceFor, unitsFor, validateInput } from "./models";
import type { Caller } from "./auth";

const SITE = () => process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000";

export type RequestRow = {
  id: string; model_id: string; status: string; input: unknown; output: unknown; error: string | null;
  units: number; price_usd: number; created_at: string; started_at: string | null; completed_at: string | null;
};

export function publicRequest(r: RequestRow, includeInput = false) {
  const base = `${SITE()}/api/v1/requests/${r.id}`;
  return {
    request_id: r.id,
    model_id: r.model_id,
    status: r.status,
    ...(includeInput ? { input: r.input } : {}),
    output: r.output ?? null,
    error: r.error,
    billing: { units: Number(r.units), price_usd: Number(r.price_usd), refunded: r.status === "FAILED" || r.status === "CANCELLED" },
    created_at: r.created_at,
    started_at: r.started_at,
    completed_at: r.completed_at,
    status_url: base,
    cancel_url: `${base}/cancel`,
  };
}

const ERRORS: Record<string, [number, string]> = {
  insufficient_balance: [402, "Insufficient balance. Add funds in your dashboard."],
  too_many_requests: [429, "Too many requests in progress. Wait for some to finish."],
  account_suspended: [403, "This account is suspended. Contact support."],
  account_not_found: [403, "Account not found."],
};

export type SubmitResult = { ok: true; request: ReturnType<typeof publicRequest> } | { ok: false; status: number; error: string };

export async function submitRequest(
  caller: Caller, modelId: string, body: unknown, opts: { webhook?: string | null; source: "api" | "playground" }
): Promise<SubmitResult> {
  const model = await getModel(modelId);
  if (!model) return { ok: false, status: 404, error: `Model "${modelId}" not found. See GET /api/v1/models` };

  const v = validateInput(model, body);
  if (!v.ok) return { ok: false, status: 422, error: v.error };

  if (opts.webhook && !/^https:\/\/[^\s]+$/i.test(opts.webhook)) {
    return { ok: false, status: 422, error: "webhook must be an https URL" };
  }

  const units = unitsFor(model, v.input);
  const price = priceFor(model, units);

  const { data: id, error } = await supabaseAdmin.rpc("submit_request", {
    p_account: caller.accountId, p_api_key: caller.apiKeyId, p_model: model.id, p_input: v.input,
    p_units: units, p_price: price, p_provider: model.provider, p_webhook: opts.webhook ?? null, p_source: opts.source,
  });
  if (error) {
    const known = Object.keys(ERRORS).find((k) => error.message.includes(k));
    if (known) return { ok: false, status: ERRORS[known][0], error: ERRORS[known][1] };
    console.error("submit_request failed", error);
    return { ok: false, status: 500, error: "Could not queue the request" };
  }

  const { data: row } = await supabaseAdmin
    .from("requests")
    .select("id, model_id, status, input, output, error, units, price_usd, created_at, started_at, completed_at")
    .eq("id", id as string)
    .single();
  return { ok: true, request: publicRequest(row as RequestRow) };
}
