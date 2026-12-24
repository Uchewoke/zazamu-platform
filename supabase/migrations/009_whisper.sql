-- Sixth self-hosted model: Whisper large-v3-turbo speech-to-text with word timings and SRT/VTT captions (MIT, OpenAI).
-- Same image as the other GPU workers (repo-root Dockerfile) with WORKER=whisper; weights baked in.
-- Added DISABLED: once the endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/whisper';
-- Priced per request (audio length is only known after download); the worker caps audio at 10 minutes.
-- cost_usd is an estimate; measure it.

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort) values
(
  'zazamu/whisper', 'Whisper captions',
  'Transcribe speech from an audio or video file (up to 10 minutes) in 100 languages, with word timings and ready-to-use SRT and VTT captions. Runs on our own GPUs.',
  'audio', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', 'request', 0.006, 0.002,
  '{
    "type": "object", "additionalProperties": false, "required": ["audio_url"],
    "properties": {
      "audio_url": {"type": "string", "format": "uri", "maxLength": 2048},
      "language": {"type": "string", "pattern": "^[a-z]{2,3}$", "description": "Spoken language code (e.g. en, es, fr). Detected when omitted."},
      "max_chars_per_caption": {"type": "integer", "minimum": 16, "maximum": 84, "default": 42}
    }
  }',
  '{}',
  '{"audio_url": "https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-voiceover.mp3"}',
  false, 45
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort;
  -- upstream_id and enabled are deliberately not overwritten on re-run
