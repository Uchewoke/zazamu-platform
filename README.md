# Zazamu Platform

A generative media API, in the same spirit as fal.ai: developers get an API key, call image and video models over one REST API, and pay per use from a prepaid balance.

It's a **hybrid** platform. Each model in the catalog runs on one provider:

| Provider | What it is | When to use it |
|---|---|---|
| `fal` | Resell a model hosted on fal.ai | Brand-name or closed models (Kling, Seedream…), or anything before you have volume |
| `runpod` | Your own model on RunPod Serverless GPUs | Open models with steady volume, where self-hosting beats fal's price |
| `local` | Runs inside the worker on CPU | Cheap utilities (FFmpeg, image processing); also lets you test end to end with no GPU spend |

Customers never see which provider ran their request, and output files are copied to your own storage.

```
zazamu-platform/
├── app/        Next.js (deploy to Vercel): public API /api/v1, dashboard, playground, docs, Stripe top-ups
├── worker/     Node worker (Docker; Railway/Fly/Render): runs queued requests on fal / RunPod / local
└── supabase/   Schema + model catalog
```

## How a request flows

```
POST /api/v1/queue/{model}   (Authorization: Key zz_live_…)
  1. key → account; input validated against the model's JSON Schema (defaults filled in)
  2. price = units × price_usd (units: per request / image / megapixel / second)
  3. submit_request(): checks concurrency + balance, charges, inserts IN_QUEUE   ← one atomic SQL call
  ← 202 { request_id, status_url }

worker (polls the requests table)
  4. claim_next_request() → IN_PROGRESS
  5. provider.run(): fal queue / RunPod job / local handler
  6. copy every output file URL to our storage, mark COMPLETED, record our upstream cost
     on failure → FAILED + automatic refund; worker crash → retried, failed + refunded after 3 tries
  7. optional webhook POST {request_id, status}

GET /api/v1/requests/{id}  → status + output
```

## Run it locally

You need Node 22 and FFmpeg.

1. **Supabase:** create a project, then apply the schema and catalog:
   ```bash
   supabase link --project-ref <ref>
   supabase db push
   ```
   Create a **public** Storage bucket named `outputs`. In Authentication → URL Configuration, set Site URL to `http://localhost:3000` and add `http://localhost:3000/auth/callback` as a redirect URL.
2. `cp app/.env.example app/.env.local` and `cp worker/.env.example worker/.env`, then fill them in.
3. In two terminals:
   ```bash
   cd app && npm install && npm run dev
   cd worker && npm install && npm run dev
   ```
4. Sign in at http://localhost:3000, create an API key, and run **Ken Burns zoom** in the playground. It runs on the `local` provider, so it works without any GPU provider keys.

To enable fal models, put `FAL_KEY` in `worker/.env` (with balance on your fal account). For RunPod models, set `RUNPOD_API_KEY`.

## Add or change a model

Models are rows in the `models` table; see `supabase/migrations/002_seed_models.sql`. For each model you set:

- `id`: the public id customers call (`/api/v1/queue/<id>`)
- `provider` + `upstream_id`: where it runs (fal endpoint id, RunPod endpoint id, or local handler name)
- `price_unit` + `price_usd`: what customers pay; `cost_usd`: what it costs you (for margin reports)
- `input_schema`: JSON Schema with `additionalProperties: false`, so customers can't pass upstream options you don't sell
- `fixed_input`: values always sent upstream (e.g. `{"enable_safety_checker": true}`)

Margin check:
```sql
select model_id, count(*), sum(price_usd) revenue, sum(cost_usd) cost
from requests where status = 'COMPLETED' group by 1;
```

## Self-hosting a model on RunPod

GPU workers live in `gpu/<model>/` (Dockerfile + `handler.py`). The first one is `gpu/birefnet`: BiRefNet background removal (MIT license), catalog id `zazamu/birefnet`.

Handler contract:
- Receives `job["input"]`: the customer input, already validated by the API.
- Returns output JSON in the shape customers get, e.g. `{"image": {"url": "…"}}`. File URLs may be `https://` or inline `data:<type>;base64,…`. The platform worker copies both to our storage, so GPU workers need no storage keys.
- For bad customer input, return `{"user_error": "message"}`. The customer sees the message and is refunded. Don't use an `error` key: RunPod treats that as a crash.
- An optional `timings` object is logged by the platform worker and not returned to customers.

Deploy a GPU worker:
1. RunPod → Serverless → New Endpoint → **GitHub repo** → this repo, branch `main`, Dockerfile path `gpu/birefnet/Dockerfile`. GPU Dockerfiles work whether the build context is the repo root or their own folder. RunPod builds only on a new **GitHub release** (not on push): `gh release create vX.Y.Z --generate-notes`.
2. GPU: 16 GB (e.g. RTX A4000 / 4000 Ada) is plenty. Active (min) workers 0, max workers 2, idle timeout about 5 s. With 0 active workers you pay nothing while idle.
3. Copy the endpoint id, then enable the model:
   ```sql
   update public.models set upstream_id = '<endpoint id>', enabled = true where id = 'zazamu/birefnet';
   ```
4. Put `RUNPOD_API_KEY` in `worker/.env` and restart the worker.

Check each model's license before selling it (FLUX.1 [schnell], BiRefNet and Wan 2.x allow commercial use; FLUX.1 [dev] does not without a license).

## Safeguards

- API keys are stored only as SHA-256 hashes and shown once.
- Charging, concurrency limits and queueing happen in one locked SQL transaction, so two simultaneous requests can't overspend a balance.
- Refunds are idempotent: a request can never be refunded twice.
- Customer inputs are validated against the model's schema; unknown fields are rejected.
- The worker refuses to fetch private/internal URLs (customer images, webhooks).
- Upstream account errors (e.g. your fal balance running out) are never shown to customers. They see a generic failure and a refund, and the worker log has the details.
- Each account has a concurrency limit (`accounts.max_concurrent`, default 10) and can be suspended (`accounts.suspended`).

## Roadmap

- Ad studio (Zazamu) calls this API instead of fal directly
- Signed webhooks, sync `/run` endpoint, file upload endpoint
- Per-key spend limits, usage export, invoices
