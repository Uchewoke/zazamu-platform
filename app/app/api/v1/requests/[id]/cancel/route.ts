// POST /api/v1/requests/{request_id}/cancel — only while IN_QUEUE; the price is refunded
import { NextRequest, NextResponse } from "next/server";
import { authenticate } from "@/lib/auth";
import { supabaseAdmin } from "@/lib/supabase/admin";
import { jsonError } from "@/lib/http";

export async function POST(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const caller = await authenticate(req);
  if (!caller) return jsonError("Missing or invalid API key", 401);
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/i.test(id)) return jsonError("Request not found", 404);

  const { data, error } = await supabaseAdmin.rpc("cancel_request", { p_request: id, p_account: caller.accountId });
  if (error) return jsonError("Could not cancel", 500);
  if (!data) return jsonError("Only queued requests can be cancelled", 409);
  return NextResponse.json({ request_id: id, status: "CANCELLED" });
}
