-- First self-hosted model: BiRefNet on our own RunPod Serverless GPUs (gpu/birefnet).
-- Added DISABLED: once the RunPod endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/birefnet';
-- cost_usd is an estimate (warm ~1–2 s of GPU time); measure real cost after the first requests.

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort) values
(
  'zazamu/birefnet', 'BiRefNet background removal (Zazamu GPU)',
  'Removes the background from an image and returns a transparent PNG. Runs on our own GPUs.',
  'image-to-image', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', 'request', 0.003, 0.0006,
  '{
    "type": "object", "additionalProperties": false, "required": ["image_url"],
    "properties": {
      "image_url": {"type": "string", "format": "uri", "maxLength": 2048}
    }
  }',
  '{}',
  '{"image_url": "https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg"}',
  false, 15
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort;
  -- upstream_id and enabled are deliberately not overwritten on re-run
