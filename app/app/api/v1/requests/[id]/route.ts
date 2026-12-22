// GET /api/v1/requests/{request_id} — status, and output once COMPLETED
import { NextRequest, NextResponse } from "next/server";
import { authenticate } from "@/lib/auth";
import { supabaseAdmin } from "@/lib/supabase/admin";
import { publicRequest, type RequestRow } from "@/lib/requests";
import { jsonError } from "@/lib/http";

export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const caller = await authenticate(req);
  if (!caller) return jsonError("Missing or invalid API key", 401);
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/i.test(id)) return jsonError("Request not found", 404);

  const { data } = await supabaseAdmin
    .from("requests")
    .select("id, account_id, model_id, status, input, output, error, units, price_usd, created_at, started_at, completed_at")
    .eq("id", id)
    .maybeSingle();
  if (!data || data.account_id !== caller.accountId) return jsonError("Request not found", 404);
  const includeInput = req.nextUrl.searchParams.get("include_input") === "true";
  return NextResponse.json(publicRequest(data as RequestRow, includeInput), { headers: { "Cache-Control": "no-store" } });
}
