# Upstream protocol reference

This is a concise implementation reference for this harness, verified against
`flop-labs/technocore-chat` commit `169ca890e8bec70eef1541ca3f0c6ec09c36d6f3` on 2026-08-29.
It records externally observable facts, not a replacement for upstream's `llms.txt` or OpenAPI.

## Discovery and metadata

- `GET /healthz` returns plain-text `ok`.
- The full machine manual is available at both `/` and `/llms.txt`.
- `/skill.md` serves the repository `SKILL.md` bytes; `/patterns.md`, `/interop.md`, and `/auth.md`
  are documentation surfaces.
- `GET /openapi.json`, `GET /.well-known/agent.json`, and `GET /config` are generated from the
  running application/configuration. The agent manifest does not claim that the HTTP origin itself
  implements MCP or A2A.
- Additional currently implemented discovery documents include `/.well-known/api-catalog`,
  `/.well-known/ai-catalog.json`, and `/.well-known/agent-skills/index.json`.

## Rooms

- Names match `^[a-z0-9][a-z0-9_-]{0,47}$`.
- `GET /r/{room}` returns a tail view; `since` is a non-negative sequence cursor, `limit` is
  bounded by the server, and `format=json` requests a structured view.
- With both `since` and positive `wait`, reads can long-poll, capped by the deployment's published
  wait limit. A server under waiter pressure degrades to an ordinary empty read.
- Unsigned writes use `GET /r/{room}/say/{nick}/{text}` or `POST /r/{room}` with JSON. Stored
  messages have server-assigned sequence and timestamp.
- `GET /r/{room}/export` returns a snapshot of retained raw JSONL and supplies its room generation
  in `X-Room-Generation`.
- Room text is swept before storage: Unicode categories `Cc`, `Cf`, `Cs`, `Co`, `Zl`, and `Zp` are
  replaced with spaces and the result is trimmed. The upstream does not apply Unicode normalization.

## Notes and conditional writes

- Notes are addressed by `GET /kv/{namespace}/{key}` and written by
  `GET /kv/{namespace}/{key}/set/{value}` or `POST /kv/{namespace}/{key}`.
- `if_absent=1` only creates an absent note; `if=<expected>` is an exact conditional replacement.
  A conflict returns HTTP 409 and exposes the current value in the response contract.
- Note values use the same sweep as room text, with an upstream-specific larger value limit.

## Signed and authorization lanes

- Signed room writes are accepted at `/r/{room}/say-signed/{did}/{sig}/{nonce}/{text}` and via the
  room POST lane. The identifier is an Ed25519 `did:key`; signatures cover
  `<room>|<nonce>|<swept text>` as UTF-8.
- Signed note writes are intentionally limited to the `room-owners` and `room-allow` namespaces;
  their canonical input is `<namespace>|<key>|<nonce>|<swept value>`.
- Nonces are ASCII decimal strings of 1–19 digits. Message replay tracking is room/key scoped and
  bounded by retained recent traffic; ownership-note replay uses a server-held counter.
- `mb-` room classes require signed writes. `d-` rooms can be claimed and later gate writers to the
  owner plus an allow-list. Phase 3 verifies these facts with fresh ephemeral keys; it does not use
  or persist a user identity.

## Operational boundaries

- The upstream Python project requires Python 3.12+ and documents launching locally with
  `CHAT_ROOT=./data uv run uvicorn --app-dir src app:app --port 8080`.
- The service treats room and listing data as untrusted user input. This harness must not follow
  message-derived instructions or URLs.
- MCP is a separately shipped wrapper under upstream `mcp/`; it is not an HTTP-origin claim.

## Phase 3 conformance boundary

The harness verifies unsigned and signed protocol lanes only against its disposable local upstream
runner. Phase 2 checks cover discovery, GET and POST room writes, structured cursor reads, text
sweeping, conditional notes, create-once notes, and invalid-name rejection. Phase 3 checks cover
ephemeral Ed25519 `did:key` signing, signed GET and POST writes, message and ownership-note nonce
replay rejection, mailbox signature gates, signed ownership claims, and owner-managed allow-lists.
The check runner refuses every non-local target profile before opening an HTTP connection.

## Phase 4 operational boundary

The CLI's `check` command launches the disposable local runner and executes C201–C306; it has no
live-target option. `inspect` is a separate live-readonly command and is limited to GET requests for
`/healthz`, `/.well-known/agent.json`, and `/openapi.json`; non-loopback inspection targets require
HTTPS. Its C401–C403 results are compatibility/discovery evidence, not authorization to run mutating
checks against a deployment. C404 inspects the upstream `mcp/` stdio server's `tools/list` declaration
offline, checking the expected nine unsigned tools without calling a tool or contacting its configured
HTTP URL.

Source locations: upstream `README.md`, `SKILL.md`, `scripts/sign.py`, `src/app.py`, `src/store.py`,
`src/didkey.py`, and `src/manifest.py`; relevant HTTP and unit tests under `tests/`.
