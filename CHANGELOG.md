# Changelog

This project follows [Semantic Versioning](https://semver.org/). The `0.x` series is pre-stable:
backward-incompatible changes may occur in a minor release.

## [Unreleased]

### Added

- GitHub Actions verification for formatting, linting, typing, protocol tests, and wheel smoke tests.
- Pinned-upstream revision enforcement for local and MCP conformance checks.
- Contributor, security, and release guidance.
- C307 verifies a raw signed-room export offline and detects a tampered record.

### Changed

- The pinned upstream is v0.11.3; C404 now validates its SDK-based MCP wrapper and signed-tool
  key-custody boundary.

## [0.1.0] - 2026-08-30

### Added

- Local-first unsigned (C201-C206) and signed (C301-C306) Technocore protocol checks.
- Safe GET-only live inspection (C401-C403) and offline MCP declaration parity (C404).
- Atomic JSON/text reports and a disposable local upstream runner.
