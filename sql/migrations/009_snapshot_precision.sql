-- One atomic statement; safe both in psql and within the import transaction.
DO $upgrade$
BEGIN
    LOCK TABLE public.source_movie_stats IN ACCESS EXCLUSIVE MODE;
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conrelid='public.source_movie_stats'::regclass
                   AND conname='ck_snapshot_precision') THEN
        ALTER TABLE public.source_movie_stats
            ALTER COLUMN captured_at DROP NOT NULL,
            ADD COLUMN capture_precision text NOT NULL DEFAULT 'instant',
            ADD COLUMN capture_date date,
            ADD COLUMN capture_end date,
            ADD COLUMN capture_year integer,
            ADD CONSTRAINT ck_snapshot_precision CHECK (
        (captured_at IS NULL OR isfinite(captured_at))
        AND (capture_date IS NULL OR capture_date BETWEEN DATE '0001-01-01' AND DATE '9999-12-31')
        AND (capture_end IS NULL OR capture_end BETWEEN DATE '0001-01-01' AND DATE '9999-12-31')
        AND CASE capture_precision
            WHEN 'instant' THEN captured_at IS NOT NULL AND num_nonnulls(capture_date,capture_end,capture_year)=0
            WHEN 'date' THEN capture_date IS NOT NULL AND num_nonnulls(captured_at,capture_end,capture_year)=0
            WHEN 'year' THEN capture_year IS NOT NULL AND capture_year BETWEEN 1 AND 9999
                             AND num_nonnulls(captured_at,capture_date,capture_end)=0
            WHEN 'range' THEN captured_at IS NULL AND capture_year IS NULL AND capture_date IS NOT NULL
                              AND capture_end IS NOT NULL AND capture_end > capture_date
            WHEN 'unknown' THEN num_nonnulls(captured_at,capture_date,capture_end,capture_year)=0
            ELSE false
        END
    );
    END IF;
END
$upgrade$;
