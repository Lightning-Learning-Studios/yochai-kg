# API keys — how they work

Free, read-only access is gated by lightweight API keys so the shared graph stays healthy
(rate-limiting, abuse control, attribution).

## Two pieces, two homes

- **Issuance** (request form → Slack approval → email) lives in **readiverse-haven** as a Cloud Run
  function: `infrastructure/gcp-functions/shared/yochai-kg-access`. The public request page is the
  Yochai app's **`/open-kg`** route (`yochai.lightningstudios.ai/open-kg`), which POSTs to that
  function. This keeps key issuance alongside the rest of our functions (`send-email`, `api-keys`,
  …) and uses the same Mailchimp Transactional method (`MAILCHIMP_API_KEY`).
- **Validation** lives in **this gateway**. The `/mcp` endpoint accepts any key that is `active` in
  the shared Supabase table `yochai_kg_api_keys` (or present in the static `GATEWAY_API_KEYS`
  allowlist). The gateway never issues or emails keys.

```
  Requester → /open-kg (Yochai app)
                 │ POST /request
                 ▼
        yochai-kg-access (Cloud Run) ──► Slack #yochai (Approve/Deny)
                 │  on approve: status=active + email via Mailchimp
                 ▼
        yochai_kg_api_keys (Supabase)
                 ▲
                 │ validate active key
        this gateway  ── /mcp (x-api-key)
```

## Gateway config (validation)
Set `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` (reads `yochai_kg_api_keys`) and
`GATEWAY_REQUIRE_API_KEY=true`. That's all the gateway needs for keys.

## How a key is checked
The key never goes into a web address. The gateway computes the SHA-256 hash of the key
and sends only the hash, in a POST body, to the `validate_yochai_kg_api_key` function
(`migrations/004_api_key_hash.sql`). The function returns the key's row id when the key is
active. A trigger keeps the `key_hash` column in step with `api_key`, so the issuing code
needs no change. For existing rows, run `scripts/backfill_key_hash.sql` once after the
migration and before you deploy the gateway.

The gateway caches each answer in memory for 60 seconds (10 seconds for an unknown key).
A revoked key can therefore work for up to 60 seconds more. When the key store cannot
answer, the gateway replies 503, not 401. Gateway log lines name only an HTTP status or an
error type; they never hold a key, a hash or a request address.

## Issuance setup
See the function's `deploy.sh` and the readiverse-haven Slack setup:
- **DB:** `migrations/001_api_keys.sql` here created `yochai_kg_api_keys` (RLS service-role only).
- **Function env:** `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `MAILCHIMP_API_KEY` (from `.env.local`),
  `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET` (from the Slack app).
- **Slack app:** `chat:write` scope, bot invited to `#yochai`, Interactivity Request URL →
  `<function-url>/slack/interactions`.
- **Yochai app:** set `VITE_GCP_YOCHAI_KG_ACCESS_URL` to the function URL.

## Usage tracking
Each authenticated `/mcp` request calls the `record_yochai_kg_api_usage` RPC
(`migrations/002_api_usage.sql`) fire-and-forget, after the response finishes. The RPC
atomically increments `yochai_kg_api_keys.request_count`, sets `last_used_at`, and appends one
row to `yochai_kg_api_usage`: key id, time, HTTP method, JSON-RPC method (`initialize`,
`tools/list`, `tools/call`, …), tool name, MCP client name, session id, status code and latency.
It never stores tool arguments, queries or results. Recording failures are logged and ignored;
they never affect the request. Until 002 is applied, the gateway falls back to updating only
`last_used_at`. Static `GATEWAY_API_KEYS` have no row and are not tracked.

Revoke a key by setting its `status` to `revoked` in `yochai_kg_api_keys` (the gateway only accepts
`active`; allow up to 60 seconds for the cache).
