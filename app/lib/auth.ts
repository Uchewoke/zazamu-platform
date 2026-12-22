// Who is calling? An API key (Authorization: Key zz_…) or a signed-in dashboard session.
import { createHash, randomBytes } from "crypto";
import type { NextRequest } from "next/server";
import { supabaseAdmin } from "./supabase/admin";
import { getUser } from "./supabase/server";

export type Caller = { accountId: string; apiKeyId: string | null; via: "key" | "session" };

const KEY_PREFIX = "zz_live_";

export const hashKey = (key: string) => createHash("sha256").update(key).digest("hex");

/** A new random API key. Only its hash is stored; the full key is shown to the user once. */
export function generateKey() {
  const key = KEY_PREFIX + randomBytes(24).toString("base64url");
  return { key, hash: hashKey(key), prefix: key.slice(0, KEY_PREFIX.length + 6) };
}

function keyFromHeader(req: NextRequest): string | null {
  const h = req.headers.get("authorization")?.trim();
  if (!h) return null;
  const m = h.match(/^(?:Key|Bearer)\s+(\S+)$/i);
  return m ? m[1] : null;
}

export async function authenticate(req: NextRequest): Promise<Caller | null> {
  const key = keyFromHeader(req);
  if (key) {
    if (!key.startsWith(KEY_PREFIX)) return null;
    const { data } = await supabaseAdmin
      .from("api_keys")
      .select("id, account_id, revoked_at")
      .eq("key_hash", hashKey(key))
      .maybeSingle();
    if (!data || data.revoked_at) return null;
    void supabaseAdmin.from("api_keys").update({ last_used_at: new Date().toISOString() }).eq("id", data.id).then(() => {});
    return { accountId: data.account_id, apiKeyId: data.id, via: "key" };
  }
  const user = await getUser();
  return user ? { accountId: user.id, apiKeyId: null, via: "session" } : null;
}
