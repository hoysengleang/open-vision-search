# 0012: API keys stored with a slow password hash

**Status:** Accepted · 2026-12-23 · Supersedes [0004](0004-api-key-storage-format.md)

## Context

ADR 0004 stored `sha256(key)` because keys were random, and said to revisit that
if people could choose keys. They can: `ADMIN_API_KEY`, `DEMO_API_KEY`, and now
the key given to `create-tenant`. CodeQL flagged the fast hash, and also flagged
`create-tenant` for printing a new key to the terminal.

## Decision

- Store `PBKDF2-HMAC-SHA256(key)` with 600,000 iterations. It is in every Python
  build, unlike `scrypt`.
- All keys share one salt, because a key is found by looking up its hash.
- Hash before taking the database lock, and cache the result in memory, so only
  a key's first request is slow (about 0.1 s).
- Refuse keys under 16 characters without hashing them.
- `create-tenant` takes the key from `TENANT_API_KEY` or a hidden prompt and
  never prints it. `POST /v1/tenants` still generates one and returns it once.

## Consequences

- Keys stored by an earlier development version stop working. No release could
  create them.
- Every request with a new wrong key costs about 0.1 s of CPU. Rate-limit public
  servers at the reverse proxy.
- Up to 1,024 recently used keys stay in the server's memory.
- With a shared salt, one guess can be tested against every stored key. Random
  keys are not affected; still prefer `openssl rand -hex 32`.
