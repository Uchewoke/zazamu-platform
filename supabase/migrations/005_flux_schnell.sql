-- Second self-hosted model: FLUX.1 [schnell] text-to-image (Apache 2.0) on our own RunPod GPUs.
-- Same image as BiRefNet (repo-root Dockerfile) with WORKER=flux-schnell; weights come from RunPod's
-- model cache. Added DISABLED: once the endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/flux-schnell';
-- cost_usd is an estimate per megapixel (48 GB GPU, ~1-2 s per 1 MP image); measure after the first requests.

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort) values
(
  'zazamu/flux-schnell', 'FLUX.1 [schnell]',
  'Fast text-to-image in 1–4 steps. Great for product scenes, drafts and backgrounds. Runs on our own GPUs.',
  'text-to-image', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', 'megapixel', 0.004, 0.002,
  '{
    "type": "object", "additionalProperties": false, "required": ["prompt"],
    "properties": {
      "prompt": {"type": "string", "minLength": 1, "maxLength": 2000},
      "image_size": {"anyOf": [
        {"type": "string", "enum": ["square_hd","square","portrait_4_3","portrait_16_9","landscape_4_3","landscape_16_9"]},
        {"type": "object", "additionalProperties": false, "required": ["width","height"],
         "properties": {"width": {"type": "integer", "minimum": 256, "maximum": 2048}, "height": {"type": "integer", "minimum": 256, "maximum": 2048}}}
      ], "default": "landscape_4_3"},
      "num_images": {"type": "integer", "minimum": 1, "maximum": 4, "default": 1},
      "num_inference_steps": {"type": "integer", "minimum": 1, "maximum": 12, "default": 4},
      "seed": {"type": "integer", "minimum": 0, "maximum": 4294967295}
    }
  }',
  '{}',
  '{"prompt": "A ceramic coffee mug on a sunlit wooden table, soft morning light, product photography", "image_size": "landscape_4_3"}',
  false, 5
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort;
  -- upstream_id and enabled are deliberately not overwritten on re-run
