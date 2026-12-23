import { createClient } from "@supabase/supabase-js";
import { config } from "./config.js";

export type ModelRow = {
  id: string;
  provider: "runpod" | "local";
  upstream_id: string;
  price_unit: string;
  cost_usd: number;
  fixed_input: Record<string, unknown>;
  timeout_seconds: number | null; // per-model job limit (long video models); null = JOB_TIMEOUT_MS
};

export type RequestRow = {
  id: string;
  account_id: string;
  model_id: string;
  status: string;
  input: Record<string, unknown>;
  units: number;
  provider: string;
  webhook_url: string | null;
  attempts: number;
};

export const db = createClient(config.supabaseUrl, config.supabaseServiceKey, { auth: { persistSession: false } });

export async function claimNext(): Promise<RequestRow | null> {
  const { data, error } = await db.rpc("claim_next_request");
  if (error) throw error;
  return (data as RequestRow[] | null)?.[0] ?? null;
}

export async function requeueStuck(): Promise<number> {
  const { data, error } = await db.rpc("requeue_stuck_requests", { p_minutes: 20 });
  if (error) throw error;
  return (data as number) ?? 0;
}

const modelCache = new Map<string, { row: ModelRow; at: number }>();
export async function getModel(id: string): Promise<ModelRow> {
  const hit = modelCache.get(id);
  if (hit && Date.now() - hit.at < 60_000) return hit.row;
  const { data, error } = await db
    .from("models")
    .select("id, provider, upstream_id, price_unit, cost_usd, fixed_input, timeout_seconds")
    .eq("id", id)
    .single();
  if (error || !data) throw new Error(`Model ${id} not found`);
  modelCache.set(id, { row: data as ModelRow, at: Date.now() });
  return data as ModelRow;
}

export async function updateRequest(id: string, patch: Record<string, unknown>) {
  const { error } = await db.from("requests").update(patch).eq("id", id);
  if (error) console.error(`[req ${id.slice(0, 8)}] update failed: ${error.message}`);
}

/** Keep a long-running request from looking stuck (the updated_at trigger fires); never revives a cancelled one. */
export async function heartbeat(id: string) {
  const { error } = await db.from("requests").update({ status: "IN_PROGRESS" }).eq("id", id).eq("status", "IN_PROGRESS");
  if (error) console.error(`[req ${id.slice(0, 8)}] heartbeat failed: ${error.message}`);
}

export async function refund(id: string) {
  const { error } = await db.rpc("refund_request", { p_request: id });
  if (error) console.error(`[req ${id.slice(0, 8)}] refund failed: ${error.message}`);
}
