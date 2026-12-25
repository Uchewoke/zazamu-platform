-- Eighth self-hosted model: Qwen3-4B-Instruct-2507 text generation (Apache 2.0) for ad copy and scripts.
-- Same image as the other GPU workers (repo-root Dockerfile) with WORKER=qwen-text; weights come from RunPod's
-- model cache (endpoint "Model" field = Qwen/Qwen3-4B-Instruct-2507, ungated).
-- Added DISABLED: once the endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/qwen-text';
-- New category 'text' and price unit '1k_tokens': billed up front for the most a request can use
-- (input characters / 4 + max_tokens). cost_usd is an estimate; measure it.

alter table public.models drop constraint if exists models_price_unit_check;
alter table public.models add constraint models_price_unit_check
  check (price_unit in ('request','image','megapixel','second','1k_characters','1k_tokens'));

alter table public.models drop constraint if exists models_category_check;
alter table public.models add constraint models_category_check
  check (category in ('text-to-image','image-to-image','image-to-video','text-to-video','audio','text','utility'));

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort) values
(
  'zazamu/qwen-text', 'Qwen text (ad copy)',
  'Write ad copy, video scripts, headlines and product descriptions from a prompt or a chat. Up to 2,048 tokens out. Billed for input plus max_tokens. Runs on our own GPUs.',
  'text', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', '1k_tokens', 0.002, 0.001,
  '{
    "type": "object", "additionalProperties": false,
    "properties": {
      "prompt": {"type": "string", "minLength": 1, "maxLength": 20000},
      "system": {"type": "string", "maxLength": 4000},
      "messages": {"type": "array", "minItems": 1, "maxItems": 50, "items": {
        "type": "object", "additionalProperties": false, "required": ["role", "content"],
        "properties": {"role": {"type": "string", "enum": ["system","user","assistant"]}, "content": {"type": "string", "maxLength": 20000}}
      }},
      "max_tokens": {"type": "integer", "minimum": 1, "maximum": 2048, "default": 512},
      "temperature": {"type": "number", "minimum": 0, "maximum": 2, "default": 0.7},
      "top_p": {"type": "number", "minimum": 0.05, "maximum": 1, "default": 0.8},
      "seed": {"type": "integer", "minimum": 0, "maximum": 2147483647}
    },
    "oneOf": [{"required": ["prompt"], "not": {"required": ["messages"]}}, {"required": ["messages"], "not": {"anyOf": [{"required": ["prompt"]}, {"required": ["system"]}]}}]
  }',
  '{}',
  '{"system": "You are an expert direct-response copywriter.", "prompt": "Write 3 short ad headlines (max 8 words each) for Aqua, a stainless steel bottle that keeps drinks ice cold for 24 hours.", "max_tokens": 200}',
  false, 60
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort;
  -- upstream_id and enabled are deliberately not overwritten on re-run
