import { notFound } from "next/navigation";
import { getModel } from "@/lib/models";
import { getUser } from "@/lib/supabase/server";
import { formatPrice } from "@/lib/format";
import Playground from "@/components/Playground";

export const dynamic = "force-dynamic";

export default async function ModelPage({ params }: { params: Promise<{ id: string[] }> }) {
  const { id } = await params;
  const modelId = id.map(decodeURIComponent).join("/");
  const [model, user] = await Promise.all([getModel(modelId), getUser()]);
  if (!model) notFound();

  const site = process.env.NEXT_PUBLIC_SITE_URL || "https://your-domain";
  const example = JSON.stringify(model.example_input, null, 2);

  return (
    <main className="mx-auto max-w-6xl px-6 py-10">
      <p className="text-xs font-semibold uppercase tracking-wide text-neutral-500">{model.category}</p>
      <h1 className="mt-1 text-3xl font-bold">{model.name}</h1>
      <p className="mt-1 font-mono text-sm text-neutral-500">{model.id}</p>
      <p className="mt-4 max-w-3xl text-neutral-700">{model.description}</p>
      <p className="mt-2 font-semibold">{formatPrice(model)}</p>

      <div className="mt-8 grid gap-8 lg:grid-cols-2">
        <Playground modelId={model.id} example={example} signedIn={!!user} />

        <div className="space-y-6">
          <div>
            <h2 className="mb-2 font-bold">Call it from your code</h2>
            <pre className="code">{`curl -X POST ${site}/api/v1/queue/${model.id} \\
  -H "Authorization: Key $ZAZAMU_KEY" \\
  -H "Content-Type: application/json" \\
  -d '${JSON.stringify(model.example_input)}'

# → {"request_id": "…", "status": "IN_QUEUE", "status_url": "…"}

curl ${site}/api/v1/requests/<request_id> \\
  -H "Authorization: Key $ZAZAMU_KEY"`}</pre>
          </div>
          <div>
            <h2 className="mb-2 font-bold">Input schema</h2>
            <pre className="code max-h-96">{JSON.stringify(model.input_schema, null, 2)}</pre>
          </div>
          <div>
            <h2 className="mb-2 font-bold">Example input</h2>
            <pre className="code">{example}</pre>
          </div>
        </div>
      </div>
    </main>
  );
}
