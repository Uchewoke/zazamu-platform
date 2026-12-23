import Link from "next/link";
import { listModels } from "@/lib/models";
import { supabaseConfigured } from "@/lib/supabase/server";
import { formatPrice } from "@/lib/format";

export const dynamic = "force-dynamic";

export default async function Home() {
  const models = supabaseConfigured ? await listModels() : [];
  return (
    <main>
      <section className="mx-auto max-w-4xl px-6 py-24 text-center">
        <h1 className="text-5xl font-extrabold tracking-tight md:text-6xl">
          Generative media,<br />one API.
        </h1>
        <p className="mx-auto mt-6 max-w-2xl text-lg text-neutral-600">
          Image and video models behind a single key. Queue a job, get a webhook, download the result.
          Pay only for what you generate.
        </p>
        <div className="mt-10 flex justify-center gap-4">
          <Link href="/login" className="btn-primary px-8 py-3 text-lg">Get an API key</Link>
          <Link href="/docs" className="btn-secondary px-8 py-3 text-lg">Read the docs</Link>
        </div>
      </section>

      <section className="mx-auto max-w-5xl px-6 pb-16">
        <pre className="code">{`curl -X POST ${process.env.NEXT_PUBLIC_SITE_URL || "https://your-domain"}/api/v1/queue/zazamu/ken-burns \\
  -H "Authorization: Key $ZAZAMU_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"image_url": "https://example.com/product.jpg"}'`}</pre>
      </section>

      {models.length > 0 && (
        <section className="mx-auto max-w-5xl px-6 pb-24">
          <h2 className="mb-6 text-2xl font-bold">Models</h2>
          <div className="grid gap-6 md:grid-cols-2">
            {models.map((m) => (
              <Link key={m.id} href={`/models/${m.id}`} className="card block hover:shadow-md">
                <p className="text-xs font-semibold uppercase tracking-wide text-neutral-500">{m.category}</p>
                <h3 className="mt-1 font-bold">{m.name}</h3>
                <p className="mt-2 text-sm text-neutral-600">{m.description}</p>
                <p className="mt-3 text-sm font-semibold">{formatPrice(m)}</p>
              </Link>
            ))}
          </div>
        </section>
      )}
    </main>
  );
}
