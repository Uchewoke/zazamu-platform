-- Third self-hosted model: Wan 2.2 TI2V-5B text/image-to-video (Apache 2.0) on our own RunPod GPUs.
-- Same image as the other GPU workers (repo-root Dockerfile) with WORKER=wan-2.2-5b; weights from
-- RunPod's model cache. Added DISABLED: once the endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/wan-2.2-5b';
-- Priced per second of video. cost_usd is an estimate (48 GB GPU, a few minutes per 5 s clip); measure it.

-- Per-model job time limit for long-running models (null = the worker's JOB_TIMEOUT_MS, 15 min)
alter table public.models add column if not exists timeout_seconds int check (timeout_seconds > 0);

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort, timeout_seconds) values
(
  'zazamu/wan-2.2-5b', 'Wan 2.2 (5B) video',
  'Text-to-video, or animate a still image (pass image_url). 720p, 24 fps, 2–5 seconds. Takes a few minutes. Runs on our own GPUs.',
  'image-to-video', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', 'second', 0.05, 0.025,
  '{
    "type": "object", "additionalProperties": false, "required": ["prompt"],
    "properties": {
      "prompt": {"type": "string", "minLength": 1, "maxLength": 2000},
      "image_url": {"type": "string", "format": "uri", "maxLength": 2048},
      "negative_prompt": {"type": "string", "maxLength": 2000},
      "duration": {"type": "integer", "minimum": 2, "maximum": 5, "default": 5},
      "aspect_ratio": {"type": "string", "enum": ["16:9","9:16","1:1"], "default": "16:9"},
      "num_inference_steps": {"type": "integer", "minimum": 20, "maximum": 50, "default": 40},
      "seed": {"type": "integer", "minimum": 0, "maximum": 4294967295}
    }
  }',
  '{}',
  '{"prompt": "Slow cinematic push-in, soft light sweeps across the product", "image_url": "https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg", "duration": 5}',
  false, 30, 1800
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort, timeout_seconds = excluded.timeout_seconds;
  -- upstream_id and enabled are deliberately not overwritten on re-run
