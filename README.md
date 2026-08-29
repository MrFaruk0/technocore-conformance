# technocore-conformance

Local-first conformance and interoperability infrastructure for the public protocol implemented by
[`flop-labs/technocore-chat`](https://github.com/flop-labs/technocore-chat).

Phase 1 establishes the project foundation, records the inspected upstream revision, and provides
`technocore-conformance doctor` for validating a disposable local upstream server. Phase 2 adds
programmatic unsigned-core checks for that disposable local target: discovery, room writes/reads,
cursor and text-sweep behavior, conditional notes, and invalid-name rejection. The checks refuse
all non-local profiles, so they cannot write to a deployed instance.

This is an unofficial community project. It is not affiliated with or endorsed by FLOP Labs.

## Development

```powershell
uv sync
uv run technocore-conformance doctor --upstream ..\technocore-upstream
uv run pytest
```

The doctor command starts the supplied upstream checkout with a fresh disposable `CHAT_ROOT`; it
does not use any persistent identity or contact the public service.
