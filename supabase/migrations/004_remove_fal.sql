-- We run our own models (RunPod GPUs + local CPU handlers); fal.ai is no longer a provider.
-- Removes the fal-hosted catalog rows and stops new ones being added.

-- Past requests keep their model_id; only delete models nobody has called.
delete from public.models m
where m.provider = 'fal'
  and not exists (select 1 from public.requests r where r.model_id = m.id);
update public.models set enabled = false where provider = 'fal';

alter table public.models drop constraint if exists models_provider_check;
alter table public.models add constraint models_provider_check
  check (provider in ('runpod','local')) not valid;   -- not valid: tolerates any kept, disabled fal rows

-- Example image hosted on our own storage instead of fal's test bucket.
update public.models
set example_input = jsonb_set(example_input, '{image_url}', to_jsonb('https://ltcovmkfkxdwhgusmyqu.supabase.co/storage/v1/object/public/outputs/examples/sample-product.jpg'::text))
where example_input ? 'image_url';
