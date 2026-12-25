-- Ninth self-hosted model: Qwen-Image-Edit-2511 instruction-based image editing (Apache 2.0, Qwen), run in
-- 4 steps with the Qwen-Image-Edit-2511-Lightning LoRA (Apache 2.0, lightx2v).
-- Same image as the other GPU workers (repo-root Dockerfile) with WORKER=qwen-image-edit; base weights (~58 GB)
-- come from RunPod's model cache (endpoint "Model" field = Qwen/Qwen-Image-Edit-2511, ungated); needs 80 GB GPUs.
-- Added DISABLED: once the endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/qwen-image-edit';
-- price is provisional and cost_usd an estimate (80 GB GPU, ~10 s per edit); measure both.

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort) values
(
  'zazamu/qwen-image-edit', 'Qwen Image Edit',
  'Edit a photo with an instruction: new backgrounds and scenes, swap colours or materials, add or remove objects, change text on labels. Combine up to 3 images (for example a product and a scene). Output about 1 megapixel at the aspect ratio of the last image. Runs on our own GPUs.',
  'image-to-image', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', 'request', 0.03, 0.01,
  '{
    "type": "object", "additionalProperties": false, "required": ["prompt", "image_urls"],
    "properties": {
      "prompt": {"type": "string", "minLength": 1, "maxLength": 1000},
      "image_urls": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "string", "format": "uri", "maxLength": 2048}},
      "seed": {"type": "integer", "minimum": 0, "maximum": 4294967295},
      "output_format": {"type": "string", "enum": ["jpeg","png"], "default": "jpeg"}
    }
  }',
  '{}',
  '{"prompt": "Place this product on a sunlit marble kitchen counter with soft morning light. Keep the product and its label exactly the same.", "image_urls": ["https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg"]}',
  false, 16
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort;
  -- upstream_id and enabled are deliberately not overwritten on re-run
