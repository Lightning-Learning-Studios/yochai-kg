-- Backfill yochai_kg_api_keys.key_hash for rows that existed before
-- migrations/004_api_key_hash.sql. Run it once, after that migration and before
-- the gateway that validates by hash is deployed.
--
-- Safe to run more than once: it only touches rows whose hash is missing or
-- wrong. The hash is computed inside the database, so no key leaves it.
-- The output is counts only. It never selects a key or a hash.
--
--   psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f scripts/backfill_key_hash.sql

BEGIN;

UPDATE public.yochai_kg_api_keys
   SET key_hash = encode(sha256(convert_to(api_key, 'UTF8')), 'hex')
 WHERE api_key IS NOT NULL
   AND key_hash IS DISTINCT FROM encode(sha256(convert_to(api_key, 'UTF8')), 'hex');

-- Every row with a key must now have the matching hash. Stop if not.
DO $$
DECLARE
  v_missing bigint;
BEGIN
  SELECT count(*) INTO v_missing
    FROM public.yochai_kg_api_keys
   WHERE api_key IS NOT NULL
     AND key_hash IS DISTINCT FROM encode(sha256(convert_to(api_key, 'UTF8')), 'hex');
  IF v_missing > 0 THEN
    RAISE EXCEPTION 'key_hash backfill incomplete: % rows still differ', v_missing;
  END IF;
END;
$$;

COMMIT;

-- Counts for the record (no key material).
SELECT status,
       count(*)                                  AS keys,
       count(*) FILTER (WHERE key_hash IS NULL)  AS without_hash
  FROM public.yochai_kg_api_keys
 GROUP BY status
 ORDER BY status;
