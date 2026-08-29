"""Command-line entry points for local conformance and safe live inspection."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from . import __version__
from .checks import run_signed_identity_checks, run_unsigned_core_checks
from .client import TechnocoreClient
from .live import run_live_readonly_checks
from .mcp import run_mcp_parity_checks
from .models import ConformanceError, Profile, Target
from .reporting import RunReport
from .upstream import LocalUpstreamServer, python_is_compatible, verify_upstream_checkout

OutputFormat = Literal["text", "json"]


@dataclass(frozen=True, slots=True)
class DoctorCheck:
    name: str
    passed: bool
    detail: str


def run_doctor(upstream: Path) -> list[DoctorCheck]:
    checks = [DoctorCheck("Python 3.12", python_is_compatible(), sys.version.split()[0])]
    if not upstream.is_dir():
        return checks + [DoctorCheck("Upstream checkout", False, str(upstream))]
    try:
        sha = verify_upstream_checkout(upstream)
    except ConformanceError as error:
        return checks + [DoctorCheck("Upstream checkout", False, str(error))]
    checks.append(DoctorCheck("Upstream checkout", True, sha))
    try:
        with LocalUpstreamServer(upstream) as server:
            target = Target(Profile.LOCAL, server.base_url)
            with TechnocoreClient(target) as client:
                health = client.get("/healthz")
            checks.extend(
                [
                    DoctorCheck("Local server launch", True, server.base_url),
                    DoctorCheck(
                        "Local health endpoint",
                        health.status_code == 200 and health.text.strip() == "ok",
                        f"HTTP {health.status_code}",
                    ),
                ]
            )
    except ConformanceError as error:
        checks.append(DoctorCheck("Local server launch", False, str(error)))
    return checks


def run_local_checks(upstream: Path, *, include_mcp: bool = False) -> RunReport:
    """Launch a disposable target and execute every state-changing check there."""
    verify_upstream_checkout(upstream)
    with LocalUpstreamServer(upstream) as server:
        target = Target(Profile.LOCAL, server.base_url)
        results = run_unsigned_core_checks(target) + run_signed_identity_checks(target)
    if include_mcp:
        results += run_mcp_parity_checks(upstream / "mcp")
    return RunReport("local", target, tuple(results))


def run_live_inspection(base_url: str) -> RunReport:
    """Expose only the explicitly read-only live profile to the command line."""
    target = Target(Profile.LIVE_READONLY, base_url)
    return RunReport("live-readonly", target, tuple(run_live_readonly_checks(target)))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="technocore-conformance")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    doctor = commands.add_parser("doctor", help="verify a disposable local upstream server")
    doctor.add_argument("--upstream", type=Path, default=_default_upstream())

    check = commands.add_parser(
        "check", help="run all mutating protocol checks only against a disposable local target"
    )
    check.add_argument("--upstream", type=Path, default=_default_upstream())
    check.add_argument(
        "--with-mcp", action="store_true", help="also inspect the upstream MCP tool declarations"
    )
    _add_report_options(check)

    inspect = commands.add_parser(
        "inspect", help="run GET-only discovery checks against an explicit live target"
    )
    inspect.add_argument(
        "--target", required=True, help="HTTPS live base URL (no writes are issued)"
    )
    _add_report_options(inspect)

    mcp = commands.add_parser("mcp", help="inspect the upstream MCP wrapper without an HTTP call")
    mcp.add_argument("--source", type=Path, default=_default_upstream() / "mcp")
    _add_report_options(mcp)
    return parser


def _default_upstream() -> Path:
    return Path.cwd().parent / "technocore-upstream"


def _add_report_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--report", type=Path, help="write the complete JSON report to this path")


def _emit_report(report: RunReport, output_format: OutputFormat, report_path: Path | None) -> int:
    if report_path is not None:
        report.write_json(report_path)
    print(report.to_json() if output_format == "json" else report.to_text(), end="")
    return 0 if report.passed else 1


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command == "doctor":
        checks = run_doctor(args.upstream)
        print("Technocore Conformance doctor")
        for check in checks:
            status = "PASS" if check.passed else "FAIL"
            print(f"{check.name:<24} {status}  {check.detail}")
        return 0 if all(check.passed for check in checks) else 1
    try:
        if args.command == "check":
            return _emit_report(
                run_local_checks(args.upstream, include_mcp=args.with_mcp), args.format, args.report
            )
        if args.command == "inspect":
            return _emit_report(run_live_inspection(args.target), args.format, args.report)
        if args.command == "mcp":
            results = run_mcp_parity_checks(args.source)
            return _emit_report(RunReport("mcp", None, tuple(results)), args.format, args.report)
    except (ConformanceError, ValueError) as error:
        _build_parser().error(str(error))
    return 2  # pragma: no cover - argparse makes every command exhaustive


if __name__ == "__main__":
    raise SystemExit(main())
