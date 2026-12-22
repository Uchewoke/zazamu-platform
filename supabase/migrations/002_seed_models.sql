-- Starter catalog. Prices are what customers pay; cost_usd is fal's list price (Dec 2026).
-- Add or reprice models by editing rows here (or in the Table Editor). Upserts, so safe to re-run.

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, sort) values
(
  'flux/schnell', 'FLUX.1 [schnell]', 'Fast text-to-image in 1–4 steps. Great for drafts and backgrounds.',
  'text-to-image', 'fal', 'fal-ai/flux/schnell', 'megapixel', 0.004, 0.003,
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
      "seed": {"type": "integer"}
    }
  }',
  '{"enable_safety_checker": true}',
  '{"prompt": "A ceramic coffee mug on a sunlit wooden table, soft morning light, product photography", "image_size": "landscape_4_3"}',
  10
),
(
  'birefnet', 'BiRefNet background removal', 'Removes the background from an image and returns a transparent PNG.',
  'image-to-image', 'fal', 'fal-ai/birefnet', 'request', 0.005, 0.003,
  '{
    "type": "object", "additionalProperties": false, "required": ["image_url"],
    "properties": {
      "image_url": {"type": "string", "format": "uri", "maxLength": 2048},
      "model": {"type": "string", "enum": ["General Use (Light)","General Use (Heavy)","Portrait"], "default": "General Use (Light)"},
      "refine_foreground": {"type": "boolean", "default": true}
    }
  }',
  '{}',
  '{"image_url": "https://storage.googleapis.com/falserverless/model_tests/remove_background/elephant.jpg"}',
  20
),
(
  'kling/v2.5-turbo/image-to-video', 'Kling 2.5 Turbo (image to video)', 'Animates a still image into a 5 or 10 second video. Output follows the input image''s shape.',
  'image-to-video', 'fal', 'fal-ai/kling-video/v2.5-turbo/standard/image-to-video', 'second', 0.056, 0.042,
  '{
    "type": "object", "additionalProperties": false, "required": ["prompt","image_url"],
    "properties": {
      "prompt": {"type": "string", "minLength": 1, "maxLength": 2500},
      "image_url": {"type": "string", "format": "uri", "maxLength": 2048},
      "duration": {"type": "string", "enum": ["5","10"], "default": "5"},
      "negative_prompt": {"type": "string", "maxLength": 2500},
      "cfg_scale": {"type": "number", "minimum": 0, "maximum": 1, "default": 0.5}
    }
  }',
  '{}',
  '{"prompt": "Slow cinematic push-in, soft light sweeps across the scene", "image_url": "https://storage.googleapis.com/falserverless/model_tests/remove_background/elephant.jpg", "duration": "5"}',
  30
),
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
  '{"image_url": "https://storage.googleapis.com/falserverless/model_tests/remove_background/elephant.jpg", "duration": 5, "aspect_ratio": "16:9"}',
  40
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, upstream_id = excluded.upstream_id, price_unit = excluded.price_unit,
  price_usd = excluded.price_usd, cost_usd = excluded.cost_usd, input_schema = excluded.input_schema,
  fixed_input = excluded.fixed_input, example_input = excluded.example_input, sort = excluded.sort;
