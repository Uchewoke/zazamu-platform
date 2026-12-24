-- Fifth self-hosted model: Real-ESRGAN x4plus image upscaling (BSD-3, xinntao) on our own RunPod GPUs.
-- Same image as the other GPU workers (repo-root Dockerfile) with WORKER=esrgan; weights baked in, hash-checked.
-- Added DISABLED: once the endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/real-esrgan';
-- cost_usd is an estimate; measure it.

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort) values
(
  'zazamu/real-esrgan', 'Real-ESRGAN upscaler',
  'Upscale a photo 2x or 4x with sharper detail (up to 4096 px on the longest side). JPEG or PNG, transparency kept in PNG. Runs on our own GPUs.',
  'image-to-image', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', 'request', 0.005, 0.001,
  '{
    "type": "object", "additionalProperties": false, "required": ["image_url"],
    "properties": {
      "image_url": {"type": "string", "format": "uri", "maxLength": 2048},
      "scale": {"type": "integer", "enum": [2, 4], "default": 4},
      "output_format": {"type": "string", "enum": ["jpeg","png"], "default": "jpeg"}
    }
  }',
  '{}',
  '{"image_url": "https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg", "scale": 2}',
  false, 15
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort;
  -- upstream_id and enabled are deliberately not overwritten on re-run
