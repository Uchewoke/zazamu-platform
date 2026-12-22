// Dashboard: DELETE revoke an API key (takes effect immediately)
import { NextRequest, NextResponse } from "next/server";
import { getUser } from "@/lib/supabase/server";
import { supabaseAdmin } from "@/lib/supabase/admin";
import { jsonError } from "@/lib/http";

export async function DELETE(_req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const user = await getUser();
  if (!user) return jsonError("Not logged in", 401);
  const { id } = await params;
  const { data } = await supabaseAdmin
    .from("api_keys")
    .update({ revoked_at: new Date().toISOString() })
    .eq("id", id).eq("account_id", user.id).is("revoked_at", null)
    .select("id").maybeSingle();
  if (!data) return jsonError("Key not found", 404);
  return NextResponse.json({ ok: true });
}
