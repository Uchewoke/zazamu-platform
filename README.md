# Zazamu Platform

A generative media API: developers get an API key, call image and video models over one REST API, and pay per use from a prepaid balance.

We run every model ourselves. Each model in the catalog runs on one provider:

| Provider | What it is | When to use it |
|---|---|---|
| `runpod` | Your own model on RunPod Serverless GPUs | Open models (image, background removal, video…) that need a GPU; you pay only while a request runs |
| `local` | Runs inside the worker on CPU | Cheap utilities (FFmpeg, image processing); also lets you test end to end with no GPU spend |

Customers never see which provider ran their request, and output files are copied to your own storage.

```
zazamu-platform/
├── app/        Next.js (deploy to Vercel): public API /api/v1, dashboard, playground, docs, Stripe top-ups
├── worker/     Node worker (Docker; Railway/Fly/Render): runs queued requests on RunPod / local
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
  5. provider.run(): RunPod job / local handler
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

For RunPod models, set `RUNPOD_API_KEY` in `worker/.env`.

## Add or change a model

Models are rows in the `models` table; see `supabase/migrations/002_seed_models.sql`. For each model you set:

- `id`: the public id customers call (`/api/v1/queue/<id>`)
- `provider` + `upstream_id`: where it runs (RunPod endpoint id, or local handler name)
- `price_unit` + `price_usd`: what customers pay (`request`, `image`, `megapixel`, `second`, `1k_characters`, `1k_tokens` — text models are billed up front for input characters / 4 + `max_tokens`); `cost_usd`: what it costs you (for margin reports)
- `input_schema`: JSON Schema with `additionalProperties: false`, so customers can't pass upstream options you don't sell
- `fixed_input`: values always sent upstream (e.g. a setting customers may not change)

Margin check:
```sql
select model_id, count(*), sum(price_usd) revenue, sum(cost_usd) cost
from requests where status = 'COMPLETED' group by 1;
```

## Self-hosting a model on RunPod

GPU worker code lives in `gpu/<worker>/` (`handler.py`, `requirements.txt`, `download.py`). The `Dockerfile` at the repo root (RunPod's default path) builds **one image containing every worker**; each RunPod endpoint picks its worker with the `WORKER` environment variable.

| Catalog id | `WORKER` | GPU | Weights |
|---|---|---|---|
| `zazamu/birefnet` | `birefnet` (default) | 16 GB | Baked into the image |
| `zazamu/flux-schnell` | `flux-schnell` | 48 GB | RunPod model cache (endpoint **Model** field) |
| `zazamu/wan-2.2-5b` | `wan-2.2-5b` | 48 GB | RunPod model cache (no token needed); endpoint execution timeout 30 min |
| `zazamu/kokoro-tts` | `kokoro` | 16 GB | Baked into the image |
| `zazamu/real-esrgan` | `esrgan` | 16 GB | Baked into the image (GitHub release, SHA-256 checked) |
| `zazamu/whisper` | `whisper` | 16 GB | Baked into the image |
| `zazamu/ace-step` | `ace-step` | 24 GB | RunPod cached model `ACE-Music/acestep-v15-xl-turbo-diffusers` (no token needed) |
| `zazamu/qwen-text` | `qwen-text` | 16 GB | RunPod cached model `Qwen/Qwen3-4B-Instruct-2507` (no token needed) |
| `zazamu/qwen-image-edit` | `qwen-image-edit` | 80 GB | RunPod cached model `Qwen/Qwen-Image-Edit-2511` (no token needed); 4-step Lightning LoRA baked in |

Handler contract:
- Receives `job["input"]`: the customer input, already validated by the API.
- Returns output JSON in the shape customers get, e.g. `{"image": {"url": "…"}}`. File URLs may be `https://` or inline `data:<type>;base64,…`. The platform worker copies both to our storage, so GPU workers need no storage keys.
- For bad customer input, return `{"user_error": "message"}`. The customer sees the message and is refunded. Don't use an `error` key: RunPod treats that as a crash.
- An optional `timings` object is logged by the platform worker and not returned to customers.
- Pin every Hugging Face model to a commit (`*_REVISION` in the Dockerfile).
- Long-running models set `models.timeout_seconds` (e.g. 1800 for video). The platform worker sends a heartbeat every minute so stuck-request recovery never retries a job that is still running.

Deploy a GPU worker:
1. RunPod → Serverless → New Endpoint → **GitHub repo** → this repo, branch `main`, Dockerfile path `Dockerfile` (the default). RunPod rebuilds every endpoint on pushes to `main` and on new GitHub releases.
2. Environment variable `WORKER` (see the table). Active (min) workers 0, max workers 2, idle timeout about 5 s, **FlashBoot on** (cuts restarts from ~75 s to ~1–11 s). With 0 active workers you pay nothing while idle.
3. Large gated models (FLUX): set the endpoint's **Model** field to the Hugging Face id (e.g. `black-forest-labs/FLUX.1-schnell`) and give it a Hugging Face token whose account has accepted the model's terms. RunPod caches the weights on its GPU hosts for free; they are mounted at `/runpod-volume/huggingface-cache/hub`. The token never goes in this repo.
4. Copy the endpoint id, then enable the model:
   ```sql
   update public.models set upstream_id = '<endpoint id>', enabled = true where id = '<catalog id>';
   ```
5. `RUNPOD_API_KEY` in `worker/.env` needs Read/Write on every endpoint (a restricted key is fine). Restart the worker.

Check each model's license before selling it (BiRefNet, FLUX.1 [schnell] and Wan 2.x allow commercial use; FLUX.1 [dev] does not without a license). FLUX output passes through an NSFW classifier; flagged images are returned black with `has_nsfw_concepts: true`.

## Safeguards

- API keys are stored only as SHA-256 hashes and shown once.
- Charging, concurrency limits and queueing happen in one locked SQL transaction, so two simultaneous requests can't overspend a balance.
- Refunds are idempotent: a request can never be refunded twice.
- Customer inputs are validated against the model's schema; unknown fields are rejected.
- The worker refuses to fetch private/internal URLs (customer images, webhooks).
- Upstream account errors (e.g. your RunPod balance running out) are never shown to customers. They see a generic failure and a refund, and the worker log has the details.
- Each account has a concurrency limit (`accounts.max_concurrent`, default 10) and can be suspended (`accounts.suspended`).

## Roadmap

- Ad studio (Zazamu) calls this API for its image and video steps
- Signed webhooks, sync `/run` endpoint, file upload endpoint
- Per-key spend limits, usage export, invoices
