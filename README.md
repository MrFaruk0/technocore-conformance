# technocore-conformance

Local-first conformance and interoperability infrastructure for the public protocol implemented by
[`flop-labs/technocore-chat`](https://github.com/flop-labs/technocore-chat).

Phase 1 establishes the project foundation, records the inspected upstream revision, and provides
`technocore-conformance doctor` for validating a disposable local upstream server. Phase 2 adds
programmatic unsigned-core checks for that disposable local target: discovery, room writes/reads,
cursor and text-sweep behavior, conditional notes, and invalid-name rejection. Phase 3 adds signed
identity and authorization checks: ephemeral Ed25519 `did:key` identities, signed GET/POST writes,
mailbox gating, room ownership, allow-lists, and nonce replay rejection. Phase 4 adds CLI reports,
a separately constrained live-readonly inspection path, and an optional offline check of the upstream
MCP wrapper's tool declarations. Mutating checks still refuse every non-local target profile.

This is an unofficial community project. It is not affiliated with or endorsed by FLOP Labs.

## Development

```powershell
uv sync
uv run technocore-conformance doctor --upstream ..\technocore-upstream
uv run technocore-conformance check --upstream ..\technocore-upstream --with-mcp
uv run pytest
```

The doctor command starts the supplied upstream checkout with a fresh disposable `CHAT_ROOT`; it
does not use any persistent identity or contact the public service. Phase 3 keys are generated
in-memory for each run and discarded when it ends.

## Run checks and consume reports

`check` is the complete conformance run. It starts a disposable local upstream instance, runs C201–C306,
and optionally C404 with `--with-mcp`. It never accepts a live target.

```powershell
uv run technocore-conformance check --upstream ..\technocore-upstream --with-mcp `
  --format json --report .\artifacts\local-report.json
```

Terminal output may be text (default) or JSON. `--report` always writes the same stable JSON document
atomically, with per-check status, duration, evidence, and PASS/FAIL/SKIP/ERROR totals; a non-passing
run exits non-zero.

`inspect` is deliberately narrower: it sends GET requests only to `/healthz`,
`/.well-known/agent.json`, and `/openapi.json`. It exposes no live-write command or profile and requires
HTTPS for a non-loopback target.

```powershell
uv run technocore-conformance inspect --target https://your-technocore.example --report .\artifacts\live.json
```

The MCP parity probe does not contact an HTTP target. It starts the supplied local MCP source only long
enough to request `initialize` and `tools/list`, then verifies the nine expected unsigned tools and that
no signed-write tool is advertised.

```powershell
uv run technocore-conformance mcp --source ..\technocore-upstream\mcp
```
