-- Fourth self-hosted model: Kokoro-82M text-to-speech (Apache 2.0) on our own RunPod GPUs.
-- Same image as the other GPU workers (repo-root Dockerfile) with WORKER=kokoro; weights baked in.
-- Added DISABLED: once the endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/kokoro-tts';
-- New price unit: per 1,000 characters of input text. cost_usd is an estimate; measure it.

alter table public.models drop constraint if exists models_price_unit_check;
alter table public.models add constraint models_price_unit_check
  check (price_unit in ('request','image','megapixel','second','1k_characters'));

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort) values
(
  'zazamu/kokoro-tts', 'Kokoro text-to-speech',
  'Natural English voiceovers in 28 American and British voices. MP3 or WAV, 24 kHz. Fast. Runs on our own GPUs.',
  'audio', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', '1k_characters', 0.015, 0.002,
  '{
    "type": "object", "additionalProperties": false, "required": ["text"],
    "properties": {
      "text": {"type": "string", "minLength": 1, "maxLength": 5000},
      "voice": {"type": "string", "enum": ["af_alloy","af_aoede","af_bella","af_heart","af_jessica","af_kore","af_nicole","af_nova","af_river","af_sarah","af_sky","am_adam","am_echo","am_eric","am_fenrir","am_liam","am_michael","am_onyx","am_puck","am_santa","bf_alice","bf_emma","bf_isabella","bf_lily","bm_daniel","bm_fable","bm_george","bm_lewis"], "default": "af_heart"},
      "speed": {"type": "number", "minimum": 0.5, "maximum": 2.0, "default": 1.0},
      "output_format": {"type": "string", "enum": ["mp3","wav"], "default": "mp3"}
    }
  }',
  '{}',
  '{"text": "Meet Aqua: the bottle that keeps your water ice cold for twenty-four hours. Grab yours today.", "voice": "af_heart"}',
  false, 40
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort;
  -- upstream_id and enabled are deliberately not overwritten on re-run
