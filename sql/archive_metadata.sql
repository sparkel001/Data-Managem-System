-- Optional historical catalogue. Run within the fresh archive installation.
CREATE SCHEMA enrichment;
CREATE TABLE enrichment.film (
    movie_id bigint PRIMARY KEY REFERENCES public.movies(id) ON DELETE CASCADE,
    region text, runtime text, aliases text[] NOT NULL, release_date_raw text
);
CREATE TABLE enrichment.credit_name (
    person_id bigint PRIMARY KEY REFERENCES public.people(id) ON DELETE CASCADE,
    original_name text NOT NULL CHECK (btrim(original_name)<>'')
);
