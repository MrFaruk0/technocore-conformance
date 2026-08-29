# Contributing

## Local setup

Use Python 3.12 and `uv`. Clone the pinned upstream checkout as a sibling named
`technocore-upstream`; its required revision is recorded in `upstream.lock.json`. On Windows, ensure
WSL has `uv`, because the upstream server requires POSIX functionality.

Run the complete local gate before opening a change:

```powershell
uv run ruff format --check .
uv run ruff check .
uv run ty check
uv run pytest
uv build
```

## Protocol and safety rules

- Treat `upstream.lock.json` and `docs/UPSTREAM_PROTOCOL.md` as the compatibility contract. Update
  them together with tests when intentionally rebasing to another upstream revision.
- Keep all mutating conformance checks inside `LocalUpstreamServer` and its disposable `CHAT_ROOT`.
  Never add a live-write CLI option.
- Keep `inspect` GET-only and require HTTPS for non-loopback targets.
- Do not log private keys, authorization headers, user-supplied room content, or report paths that
  could expose secrets.

## Tests and review

Add regression coverage for changed protocol behavior and keep test fixtures independent of persistent
upstream state. Keep public CLI output and JSON report fields backward-compatible unless a schema
version change is deliberately documented. Changes should pass the same Linux gate used by CI.

## Preparing a release

The version is declared in `pyproject.toml`. Before tagging a release, update the version and
`CHANGELOG.md`, run the complete local gate above on Linux, verify that the wheel installs and its
`--version` output matches, and confirm CI passes against the locked upstream revision. Create a
signed `vX.Y.Z` tag only after those checks succeed.
