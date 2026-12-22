import Link from "next/link";
import { listModels } from "@/lib/models";
import { supabaseConfigured } from "@/lib/supabase/server";
import { formatPrice } from "@/lib/format";

export const dynamic = "force-dynamic";

export default async function ModelsPage() {
  const models = supabaseConfigured ? await listModels() : [];
  const categories = [...new Set(models.map((m) => m.category))];
  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <h1 className="text-3xl font-bold">Models</h1>
      <p className="mt-1 text-neutral-600">Every model takes JSON input and returns JSON output with file URLs. Prices are per unit, charged when you submit and refunded if the run fails.</p>
      {categories.map((c) => (
        <section key={c} className="mt-10">
          <h2 className="mb-4 text-sm font-bold uppercase tracking-wide text-neutral-500">{c}</h2>
          <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
            {models.filter((m) => m.category === c).map((m) => (
              <Link key={m.id} href={`/models/${m.id}`} className="card block hover:shadow-md">
                <h3 className="font-bold">{m.name}</h3>
                <p className="mt-1 font-mono text-xs text-neutral-500">{m.id}</p>
                <p className="mt-3 text-sm text-neutral-600">{m.description}</p>
                <p className="mt-3 text-sm font-semibold">{formatPrice(m)}</p>
              </Link>
            ))}
          </div>
        </section>
      ))}
      {!models.length && <p className="mt-10 text-neutral-500">No models available yet.</p>}
    </main>
  );
}
