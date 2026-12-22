"use client";
import { useEffect, useState } from "react";

type Key = { id: string; name: string; prefix: string; last_used_at: string | null; created_at: string };

export default function KeysManager() {
  const [keys, setKeys] = useState<Key[]>([]);
  const [name, setName] = useState("");
  const [created, setCreated] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const res = await fetch("/api/keys", { cache: "no-store" });
    if (res.ok) setKeys((await res.json()).keys);
  }
  useEffect(() => { load(); }, []);

  async function create() {
    setError(null);
    const res = await fetch("/api/keys", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: name || "Default" }),
    });
    const data = await res.json();
    if (!res.ok) return setError(data.error);
    setCreated(data.key);
    setCopied(false);
    setName("");
    load();
  }

  async function revoke(k: Key) {
    if (!confirm(`Revoke "${k.name}"? Apps using it stop working immediately.`)) return;
    await fetch(`/api/keys/${k.id}`, { method: "DELETE" });
    load();
  }

  return (
    <div className="card">
      <h2 className="text-lg font-bold">API keys</h2>
      {created && (
        <div className="mt-4 rounded-lg border border-amber-300 bg-amber-50 p-4">
          <p className="text-sm font-semibold text-amber-900">Copy your new key now. It won&apos;t be shown again.</p>
          <div className="mt-2 flex gap-2">
            <code className="flex-1 overflow-x-auto rounded bg-white px-3 py-2 font-mono text-sm">{created}</code>
            <button className="btn-secondary py-2" onClick={() => { navigator.clipboard.writeText(created); setCopied(true); }}>
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <button className="mt-2 text-xs text-amber-800 underline" onClick={() => setCreated(null)}>I saved it</button>
        </div>
      )}
      <div className="mt-4 flex gap-2">
        <input className="input" placeholder="Key name, e.g. Production" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} />
        <button className="btn-primary whitespace-nowrap" onClick={create}>Create key</button>
      </div>
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
      <table className="mt-4 w-full">
        <thead><tr><th className="th">Name</th><th className="th">Key</th><th className="th">Last used</th><th className="th" /></tr></thead>
        <tbody>
          {keys.map((k) => (
            <tr key={k.id}>
              <td className="td">{k.name}</td>
              <td className="td font-mono text-xs">{k.prefix}…</td>
              <td className="td text-neutral-500">{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "Never"}</td>
              <td className="td text-right"><button className="text-sm text-red-600 hover:underline" onClick={() => revoke(k)}>Revoke</button></td>
            </tr>
          ))}
          {!keys.length && <tr><td className="td text-neutral-500" colSpan={4}>No keys yet.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}
