"use client";
// Try a model from the browser (uses your dashboard session; billed like an API call).
import { useEffect, useRef, useState } from "react";
import Link from "next/link";

type Req = { request_id: string; status: string; output: unknown; error: string | null; billing: { price_usd: number; refunded: boolean } };

function mediaUrls(value: unknown, out: string[] = []): string[] {
  if (typeof value === "string" && /^https?:\/\//.test(value)) out.push(value);
  else if (Array.isArray(value)) value.forEach((v) => mediaUrls(v, out));
  else if (value && typeof value === "object") Object.values(value).forEach((v) => mediaUrls(v, out));
  return out;
}
const isVideo = (u: string) => /\.(mp4|webm|mov)(\?|$)/i.test(u);
const isImage = (u: string) => /\.(png|jpe?g|webp|gif)(\?|$)/i.test(u);

export default function Playground({ modelId, example, signedIn }: { modelId: string; example: string; signedIn: boolean }) {
  const [input, setInput] = useState(example);
  const [req, setReq] = useState<Req | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  async function poll(id: string) {
    let res: Response;
    try {
      res = await fetch(`/api/v1/requests/${id}`, { cache: "no-store" });
    } catch {
      timer.current = setTimeout(() => poll(id), 3000); // network blip: keep polling
      return;
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(data.error || `Status check failed (${res.status})`);
      setBusy(false);
      return;
    }
    setReq(data);
    if (data.status === "IN_QUEUE" || data.status === "IN_PROGRESS") timer.current = setTimeout(() => poll(id), 1500);
    else setBusy(false);
  }

  async function run() {
    setError(null);
    setReq(null);
    let body: unknown;
    try {
      body = JSON.parse(input);
    } catch {
      setError("Input is not valid JSON");
      return;
    }
    setBusy(true);
    const res = await fetch(`/api/v1/queue/${modelId}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setError(data.error || `Request failed (${res.status})`);
      setBusy(false);
      return;
    }
    setReq(data);
    poll(data.request_id);
  }

  const urls = req?.status === "COMPLETED" ? mediaUrls(req.output) : [];

  return (
    <div className="card h-fit space-y-4">
      <h2 className="font-bold">Playground</h2>
      <textarea className="input font-mono text-sm" rows={10} value={input} onChange={(e) => setInput(e.target.value)} spellCheck={false} />
      {signedIn ? (
        <button className="btn-primary" disabled={busy} onClick={run}>{busy ? "Running…" : "Run"}</button>
      ) : (
        <Link href="/login" className="btn-primary">Sign in to run</Link>
      )}
      {error && <p className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {req && (
        <div className="space-y-3">
          <p className="text-sm">
            <span className="font-semibold">{req.status}</span>
            <span className="text-neutral-500"> · {req.billing.refunded ? "refunded" : `$${Number(req.billing.price_usd).toFixed(4)}`} · {req.request_id}</span>
          </p>
          {req.error && <p className="rounded-lg bg-red-50 p-3 text-sm text-red-700">{req.error}</p>}
          {urls.map((u) =>
            isVideo(u) ? <video key={u} src={u} controls playsInline className="w-full rounded-lg bg-black" />
            : isImage(u) ? <img key={u} src={u} alt="" className="w-full rounded-lg bg-[conic-gradient(#eee_25%,#fff_0_50%,#eee_0_75%,#fff_0)] bg-[length:16px_16px]" />
            : null
          )}
          {req.status === "COMPLETED" && <pre className="code max-h-72">{JSON.stringify(req.output, null, 2)}</pre>}
        </div>
      )}
    </div>
  );
}
