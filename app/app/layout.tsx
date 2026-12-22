import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";
import { getUser } from "@/lib/supabase/server";
import SignOutButton from "@/components/SignOutButton";

const APP = process.env.NEXT_PUBLIC_APP_NAME || "Zazamu";

export const metadata: Metadata = {
  title: `${APP}: generative media API`,
  description: "One API for image and video generation models. Pay per use, no subscription.",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const user = await getUser();
  return (
    <html lang="en">
      <body>
        <header className="border-b border-neutral-200 bg-white">
          <nav className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
            <Link href="/" className="text-xl font-extrabold tracking-tight">{APP}</Link>
            <div className="flex items-center gap-5 text-sm font-medium">
              <Link href="/models">Models</Link>
              <Link href="/docs">Docs</Link>
              {user ? (
                <>
                  <Link href="/dashboard" className="btn-primary py-2">Dashboard</Link>
                  <SignOutButton />
                </>
              ) : (
                <Link href="/login" className="btn-primary py-2">Sign in</Link>
              )}
            </div>
          </nav>
        </header>
        {children}
      </body>
    </html>
  );
}
