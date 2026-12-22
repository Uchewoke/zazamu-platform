// Dashboard: GET list my API keys, POST create one (the full key is returned only this once)
import { NextRequest, NextResponse } from "next/server";
import { z } from "zod";
import { getUser } from "@/lib/supabase/server";
import { supabaseAdmin } from "@/lib/supabase/admin";
import { generateKey } from "@/lib/auth";
import { handleError, jsonError } from "@/lib/http";

const MAX_KEYS = 20;

export async function GET() {
  const user = await getUser();
  if (!user) return jsonError("Not logged in", 401);
  const { data } = await supabaseAdmin
    .from("api_keys")
    .select("id, name, prefix, last_used_at, created_at")
    .eq("account_id", user.id)
    .is("revoked_at", null)
    .order("created_at", { ascending: false });
  return NextResponse.json({ keys: data ?? [] });
}

export async function POST(req: NextRequest) {
  const user = await getUser();
  if (!user) return jsonError("Not logged in", 401);
  try {
    const { name } = z.object({ name: z.string().trim().min(1).max(60) }).parse(await req.json());
    const { count } = await supabaseAdmin
      .from("api_keys").select("id", { count: "exact", head: true })
      .eq("account_id", user.id).is("revoked_at", null);
    if ((count ?? 0) >= MAX_KEYS) return jsonError(`You can have at most ${MAX_KEYS} active keys`, 409);

    const { key, hash, prefix } = generateKey();
    const { data, error } = await supabaseAdmin
      .from("api_keys")
      .insert({ account_id: user.id, name, prefix, key_hash: hash })
      .select("id, name, prefix, created_at")
      .single();
    if (error) throw error;
    return NextResponse.json({ ...data, key });
  } catch (err) {
    return handleError(err);
  }
}
