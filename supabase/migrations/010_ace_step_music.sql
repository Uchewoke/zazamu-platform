-- Seventh self-hosted model: ACE-Step 1.5 XL Turbo text-to-music (MIT; text encoder Qwen3-Embedding-0.6B, Apache 2.0).
-- Same image as the other GPU workers (repo-root Dockerfile) with WORKER=ace-step; weights come from RunPod's
-- model cache (endpoint "Model" field = ACE-Music/acestep-v15-xl-turbo-diffusers, ungated).
-- Added DISABLED: once the endpoint exists, set its id and enable it:
--   update public.models set upstream_id = '<runpod endpoint id>', enabled = true where id = 'zazamu/ace-step';
-- Billed per second of music. "duration" is required because the platform bills from it (unitsFor 'second').
-- cost_usd is an estimate; measure it.

insert into public.models (id, name, description, category, provider, upstream_id, price_unit, price_usd, cost_usd, input_schema, fixed_input, example_input, enabled, sort) values
(
  'zazamu/ace-step', 'ACE-Step music',
  'Original background music or songs from a text description, 10 seconds to 2 minutes. Instrumental by default; add lyrics for vocals. Set tempo and key. 48 kHz stereo MP3 or WAV. Runs on our own GPUs.',
  'audio', 'runpod', 'REPLACE_WITH_RUNPOD_ENDPOINT_ID', 'second', 0.001, 0.0002,
  '{
    "type": "object", "additionalProperties": false, "required": ["prompt", "duration"],
    "properties": {
      "prompt": {"type": "string", "minLength": 1, "maxLength": 512, "description": "Style, genre, instruments and mood."},
      "duration": {"type": "integer", "minimum": 10, "maximum": 120, "description": "Length in seconds."},
      "lyrics": {"type": "string", "maxLength": 3000, "description": "Optional. Use [verse] / [chorus] tags. Leave out for an instrumental."},
      "vocal_language": {"type": "string", "enum": ["en","zh","ja","ko","es","fr","de","pt","it","ru"], "default": "en"},
      "bpm": {"type": "integer", "minimum": 40, "maximum": 200},
      "key": {"type": "string", "pattern": "^[A-G](#|b)? (major|minor)$", "description": "For example \"C major\" or \"F# minor\"."},
      "seed": {"type": "integer", "minimum": 0, "maximum": 2147483647},
      "output_format": {"type": "string", "enum": ["mp3","wav"], "default": "mp3"}
    }
  }',
  '{}',
  '{"prompt": "Upbeat modern pop instrumental for a product ad, bright synths, punchy drums, claps, feel-good summer vibe", "duration": 30, "bpm": 118}',
  false, 50
)
on conflict (id) do update set
  name = excluded.name, description = excluded.description, category = excluded.category,
  provider = excluded.provider, price_unit = excluded.price_unit, price_usd = excluded.price_usd,
  cost_usd = excluded.cost_usd, input_schema = excluded.input_schema, fixed_input = excluded.fixed_input,
  example_input = excluded.example_input, sort = excluded.sort;
  -- upstream_id and enabled are deliberately not overwritten on re-run
