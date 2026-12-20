-- Preserve wall-clock strings exactly, including timestamps without a zone.
ALTER TABLE public.external_reviews ADD COLUMN IF NOT EXISTS published_raw text;
