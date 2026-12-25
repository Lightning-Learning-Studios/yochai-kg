-- Yochai Open KG: look up API keys by a SHA-256 hash, never by the key itself.
--
-- Why: the gateway used to find a caller's key with a PostgREST GET that put the
-- key in the query string (?api_key=eq.<key>). Upstream request logs record the
-- full address, so keys could appear in those logs. The gateway now hashes the
-- key itself and sends only the hash, in a POST body, to
-- validate_yochai_kg_api_key(). The raw key never leaves the gateway.
--
-- This migration is additive. It keeps the api_key column, because the key
-- issuing service and the "your key" page still read it. A later migration can
-- drop the plain-text key once those callers use key_hash.
--
-- Same SQL as readiverse-haven infrastructure/supabase/migrations/
-- 20261216120000_yochai_kg_api_key_hash.sql.
--
-- Rollout order:
--   1. apply this migration;
--   2. run scripts/backfill_key_hash.sql (fills key_hash for existing rows);
--   3. deploy the gateway that calls validate_yochai_kg_api_key();
--   4. check that new upstream request-log lines hold no key.

-- 1. The hash column: lowercase hex SHA-256 of the UTF-8 key.
ALTER TABLE public.yochai_kg_api_keys
  ADD COLUMN IF NOT EXISTS key_hash text;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
     WHERE conname = 'yochai_kg_api_keys_key_hash_format'
       AND conrelid = 'public.yochai_kg_api_keys'::regclass
  ) THEN
    ALTER TABLE public.yochai_kg_api_keys
      ADD CONSTRAINT yochai_kg_api_keys_key_hash_format
      CHECK (key_hash IS NULL OR key_hash ~ '^[0-9a-f]{64}$');
  END IF;
END;
$$;

CREATE UNIQUE INDEX IF NOT EXISTS yochai_kg_api_keys_key_hash_idx
  ON public.yochai_kg_api_keys (key_hash);

COMMENT ON COLUMN public.yochai_kg_api_keys.key_hash IS
  'Lowercase hex SHA-256 of api_key. The gateway validates keys by this hash only.';

-- 2. Keep key_hash in step with api_key on every insert and key change, so the
--    existing issuing and rotation code needs no change. A row written with only
--    key_hash (no api_key) keeps the hash it was given.
CREATE OR REPLACE FUNCTION public.yochai_kg_api_keys_set_key_hash()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  IF NEW.api_key IS NOT NULL THEN
    NEW.key_hash := encode(sha256(convert_to(NEW.api_key, 'UTF8')), 'hex');
  END IF;
  RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.yochai_kg_api_keys_set_key_hash() FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS yochai_kg_api_keys_set_key_hash ON public.yochai_kg_api_keys;
CREATE TRIGGER yochai_kg_api_keys_set_key_hash
  BEFORE INSERT OR UPDATE OF api_key, key_hash ON public.yochai_kg_api_keys
  FOR EACH ROW EXECUTE FUNCTION public.yochai_kg_api_keys_set_key_hash();

-- 3. The lookup the gateway calls. It takes the hash, not the key, so neither
--    request logs nor database statement logs ever see a key.
CREATE OR REPLACE FUNCTION public.validate_yochai_kg_api_key(p_key_hash text)
RETURNS uuid
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
  SELECT k.id
    FROM public.yochai_kg_api_keys AS k
   WHERE k.key_hash = lower(p_key_hash)
     AND k.status = 'active'
   LIMIT 1;
$$;

REVOKE ALL ON FUNCTION public.validate_yochai_kg_api_key(text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.validate_yochai_kg_api_key(text) TO service_role;
