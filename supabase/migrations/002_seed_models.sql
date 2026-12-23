-- Starter catalog. price_usd is what customers pay; cost_usd is what one unit costs us.
-- Add or reprice models by editing rows here (or in the Table Editor). Upserts, so safe to re-run.
-- Self-hosted GPU models are added in their own migrations (003: zazamu/birefnet on RunPod).

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, sort) values
(
  'zazamu/ken-burns', 'Ken Burns zoom', 'Turns a still image into a smooth slow-zoom MP4. Runs on our own servers, no GPU needed.',
  'image-to-video', 'local', 'ken-burns', 'request', 0.002, 0,
  '{
    "type": "object", "additionalProperties": false, "required": ["image_url"],
    "properties": {
      "image_url": {"type": "string", "format": "uri", "maxLength": 2048},
      "duration": {"type": "number", "minimum": 2, "maximum": 10, "default": 5},
      "aspect_ratio": {"type": "string", "enum": ["9:16","1:1","16:9"], "default": "9:16"},
      "zoom": {"type": "number", "minimum": 1.02, "maximum": 1.3, "default": 1.08}
    }
  }',
  '{}',
  '{"image_url": "https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg", "duration": 5, "aspect_ratio": "16:9"}',
  40
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, upstream_id = excluded.upstream_id, price_unit = excluded.price_unit,
  price_usd = excluded.price_usd, cost_usd = excluded.cost_usd, input_schema = excluded.input_schema,
  fixed_input = excluded.fixed_input, example_input = excluded.example_input, sort = excluded.sort;
