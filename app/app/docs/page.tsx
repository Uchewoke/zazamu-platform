const site = () => process.env.NEXT_PUBLIC_SITE_URL || "https://your-domain";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-3">
      <h2 className="text-xl font-bold">{title}</h2>
      {children}
    </section>
  );
}

export default function Docs() {
  const base = `${site()}/api/v1`;
  return (
    <main className="mx-auto max-w-3xl space-y-10 px-6 py-10">
      <div>
        <h1 className="text-3xl font-bold">API docs</h1>
        <p className="mt-2 text-neutral-600">Base URL: <code className="font-mono">{base}</code></p>
      </div>

      <Section title="Authentication">
        <p>Create a key in your dashboard and send it in the <code>Authorization</code> header. Keep keys on your server; never ship them in a browser or mobile app.</p>
        <pre className="code">{`Authorization: Key zz_live_…`}</pre>
      </Section>

      <Section title="1. Submit a request">
        <p>POST the model&apos;s input as JSON. The price is charged from your balance now and refunded automatically if the run fails. You get a <code>request_id</code> back right away.</p>
        <pre className="code">{`curl -X POST ${base}/queue/zazamu/ken-burns \\
  -H "Authorization: Key $ZAZAMU_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"image_url": "https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg", "aspect_ratio": "9:16"}'`}</pre>
        <pre className="code">{`HTTP/1.1 202 Accepted
{
  "request_id": "6f1c…",
  "model_id": "zazamu/ken-burns",
  "status": "IN_QUEUE",
  "output": null,
  "error": null,
  "billing": { "units": 1, "price_usd": 0.002, "refunded": false },
  "status_url": "${base}/requests/6f1c…",
  "cancel_url": "${base}/requests/6f1c…/cancel"
}`}</pre>
      </Section>

      <Section title="2. Get the result">
        <p>Poll <code>status_url</code> every 1–2 seconds until <code>status</code> is <code>COMPLETED</code> or <code>FAILED</code>. Statuses: <code>IN_QUEUE</code> → <code>IN_PROGRESS</code> → <code>COMPLETED</code> | <code>FAILED</code> | <code>CANCELLED</code>.</p>
        <pre className="code">{`curl ${base}/requests/6f1c… -H "Authorization: Key $ZAZAMU_KEY"

{
  "request_id": "6f1c…",
  "status": "COMPLETED",
  "output": { "video": { "url": "https://…/outputs/6f1c…/video.mp4", "width": 1080, "height": 1920, "duration": 5 } },
  …
}`}</pre>
        <p className="text-sm text-neutral-600">Output file URLs are permanent and public (unguessable). Download and store them if you need them long term.</p>
      </Section>

      <Section title="Webhooks (optional)">
        <p>Add <code>?webhook=https://your-server/hook</code> when submitting. When the request finishes we POST:</p>
        <pre className="code">{`{ "request_id": "6f1c…", "model_id": "zazamu/ken-burns", "status": "COMPLETED" }`}</pre>
        <p className="text-sm text-neutral-600">The webhook carries no output on purpose: fetch it from <code>/requests/{"{id}"}</code> with your key. That way a forged webhook can&apos;t feed you fake results.</p>
      </Section>

      <Section title="JavaScript / TypeScript">
        <pre className="code">{`const BASE = "${base}";
const headers = { Authorization: \`Key \${process.env.ZAZAMU_KEY}\`, "Content-Type": "application/json" };

export async function run(model: string, input: object) {
  const res = await fetch(\`\${BASE}/queue/\${model}\`, { method: "POST", headers, body: JSON.stringify(input) });
  let req = await res.json();
  if (!res.ok) throw new Error(req.error);
  while (req.status === "IN_QUEUE" || req.status === "IN_PROGRESS") {
    await new Promise((r) => setTimeout(r, 1500));
    req = await (await fetch(req.status_url, { headers })).json();
  }
  if (req.status !== "COMPLETED") throw new Error(req.error ?? req.status);
  return req.output;
}

const out = await run("zazamu/ken-burns", { image_url: "https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg" });
console.log(out.video.url);`}</pre>
      </Section>

      <Section title="Python">
        <pre className="code">{`import os, time, requests

BASE = "${base}"
H = {"Authorization": f"Key {os.environ['ZAZAMU_KEY']}"}

def run(model, inp):
    r = requests.post(f"{BASE}/queue/{model}", json=inp, headers=H)
    req = r.json()
    if not r.ok: raise RuntimeError(req["error"])
    while req["status"] in ("IN_QUEUE", "IN_PROGRESS"):
        time.sleep(1.5)
        req = requests.get(req["status_url"], headers=H).json()
    if req["status"] != "COMPLETED": raise RuntimeError(req.get("error") or req["status"])
    return req["output"]

print(run("zazamu/ken-burns", {"image_url": "https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg"})["video"]["url"])`}</pre>
      </Section>

      <Section title="Other endpoints">
        <ul className="list-disc space-y-1 pl-5">
          <li><code>GET /models</code>: every model with its price and input schema (no key needed)</li>
          <li><code>GET /models/{"{model_id}"}</code>: one model</li>
          <li><code>POST /requests/{"{id}"}/cancel</code>: cancel while still <code>IN_QUEUE</code> (refunded)</li>
          <li><code>GET /requests/{"{id}"}?include_input=true</code>: include the input you sent</li>
        </ul>
      </Section>

      <Section title="Errors">
        <table className="w-full">
          <thead><tr><th className="th">Status</th><th className="th">Meaning</th></tr></thead>
          <tbody>
            {[
              ["401", "Missing, wrong or revoked API key"],
              ["402", "Balance too low for this request"],
              ["404", "Unknown model or request"],
              ["422", "Input doesn't match the model's schema (the message says which field)"],
              ["429", "Too many requests in progress for your account (default 10)"],
            ].map(([s, m]) => <tr key={s}><td className="td font-mono">{s}</td><td className="td">{m}</td></tr>)}
          </tbody>
        </table>
        <p className="text-sm text-neutral-600">Errors are JSON: <code>{`{"error": "…"}`}</code>. A request that fails while running is refunded and has <code>status: "FAILED"</code> with an <code>error</code> message.</p>
      </Section>
    </main>
  );
}
