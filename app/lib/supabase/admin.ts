// Server-only Supabase client with the service role key (bypasses RLS).
// NEVER import this file from a "use client" component.
import { createClient } from "@supabase/supabase-js";

export const supabaseAdmin = createClient(
  // Placeholders keep the build and public pages working before keys are set; calls fail until then.
  process.env.NEXT_PUBLIC_SUPABASE_URL || "http://supabase-not-configured.invalid",
  process.env.SUPABASE_SERVICE_ROLE_KEY || "not-configured",
  { auth: { persistSession: false } }
);
