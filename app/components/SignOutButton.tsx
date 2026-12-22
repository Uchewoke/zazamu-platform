"use client";
import { createSupabaseBrowser } from "@/lib/supabase/client";

export default function SignOutButton() {
  return (
    <button
      className="text-neutral-500 hover:text-neutral-900"
      onClick={async () => {
        await createSupabaseBrowser().auth.signOut();
        window.location.href = "/";
      }}
    >
      Sign out
    </button>
  );
}
