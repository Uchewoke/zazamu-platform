import Link from "next/link";
import { redirect } from "next/navigation";
import { getUser } from "@/lib/supabase/server";
import { supabaseAdmin } from "@/lib/supabase/admin";
import { usd } from "@/lib/format";
import KeysManager from "@/components/KeysManager";
import AddFunds from "@/components/AddFunds";

export const dynamic = "force-dynamic";

const STATUS_STYLE: Record<string, string> = {
  IN_QUEUE: "bg-amber-100 text-amber-800",
  IN_PROGRESS: "bg-blue-100 text-blue-800",
  COMPLETED: "bg-green-100 text-green-800",
  FAILED: "bg-red-100 text-red-800",
  CANCELLED: "bg-neutral-100 text-neutral-600",
};

export default async function Dashboard({ searchParams }: { searchParams: Promise<{ topup?: string }> }) {
  const user = await getUser();
  if (!user) redirect("/login");
  const { topup } = await searchParams;

  const since = new Date(Date.now() - 30 * 86400_000).toISOString();
  const [{ data: account }, { data: requests }, { data: usage }] = await Promise.all([
    supabaseAdmin.from("accounts").select("balance_usd").eq("id", user.id).single(),
    supabaseAdmin
      .from("requests")
      .select("id, model_id, status, price_usd, created_at, completed_at, started_at, source")
      .eq("account_id", user.id)
      .order("created_at", { ascending: false })
      .limit(50),
    supabaseAdmin.from("requests").select("price_usd, status").eq("account_id", user.id).gte("created_at", since),
  ]);
  const spent30 = (usage ?? [])
    .filter((r) => r.status !== "FAILED" && r.status !== "CANCELLED")
    .reduce((a, r) => a + Number(r.price_usd), 0);

  return (
    <main className="mx-auto max-w-6xl space-y-8 px-6 py-10">
      {topup === "success" && (
        <div className="rounded-lg bg-green-50 p-4 text-green-800">Payment received. Your balance updates in a few seconds (refresh if needed).</div>
      )}

      <div className="grid gap-6 md:grid-cols-3">
        <div className="card">
          <p className="text-sm text-neutral-500">Balance</p>
          <p className="mt-1 text-3xl font-bold">{usd(Number(account?.balance_usd ?? 0))}</p>
          <div className="mt-4"><AddFunds /></div>
        </div>
        <div className="card">
          <p className="text-sm text-neutral-500">Spent, last 30 days</p>
          <p className="mt-1 text-3xl font-bold">{usd(spent30)}</p>
          <p className="mt-4 text-sm text-neutral-500">Failed and cancelled requests are refunded.</p>
        </div>
        <div className="card">
          <p className="text-sm text-neutral-500">Get started</p>
          <p className="mt-2 text-sm">Create a key below, then try a model in the <Link className="underline" href="/models">playground</Link> or follow the <Link className="underline" href="/docs">docs</Link>.</p>
        </div>
      </div>

      <KeysManager />

      <div className="card">
        <h2 className="text-lg font-bold">Recent requests</h2>
        <table className="mt-4 w-full">
          <thead><tr><th className="th">Model</th><th className="th">Status</th><th className="th">Price</th><th className="th">Time</th><th className="th">Created</th></tr></thead>
          <tbody>
            {(requests ?? []).map((r) => {
              const secs = r.started_at && r.completed_at ? (new Date(r.completed_at).getTime() - new Date(r.started_at).getTime()) / 1000 : null;
              const refunded = r.status === "FAILED" || r.status === "CANCELLED";
              return (
                <tr key={r.id}>
                  <td className="td">
                    <a href={`/api/v1/requests/${r.id}`} className="font-mono text-xs hover:underline">{r.model_id}</a>
                    {r.source === "playground" && <span className="ml-2 text-xs text-neutral-400">playground</span>}
                  </td>
                  <td className="td"><span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${STATUS_STYLE[r.status]}`}>{r.status}</span></td>
                  <td className="td">{refunded ? <span className="text-neutral-400 line-through">{usd(Number(r.price_usd))}</span> : usd(Number(r.price_usd))}</td>
                  <td className="td text-neutral-500">{secs !== null ? `${secs.toFixed(1)}s` : "–"}</td>
                  <td className="td text-neutral-500">{new Date(r.created_at).toLocaleString()}</td>
                </tr>
              );
            })}
            {!requests?.length && <tr><td className="td text-neutral-500" colSpan={5}>No requests yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </main>
  );
}
