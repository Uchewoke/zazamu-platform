"use client";
import { useState } from "react";

export default function AddFunds() {
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function go(amount: number) {
    setBusy(amount);
    setError(null);
    const res = await fetch("/api/billing/checkout", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ amount }),
    });
    const data = await res.json().catch(() => ({}));
    if (res.ok && data.url) window.location.href = data.url;
    else {
      setError(data.error || "Could not start checkout");
      setBusy(null);
    }
  }

  return (
    <div>
      <div className="flex flex-wrap gap-2">
        {[10, 25, 100].map((a) => (
          <button key={a} className="btn-secondary py-2" disabled={busy !== null} onClick={() => go(a)}>
            {busy === a ? "…" : `+ $${a}`}
          </button>
        ))}
      </div>
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
    </div>
  );
}
