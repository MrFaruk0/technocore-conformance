"""Command-line entry points implemented during the project foundation phase."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .client import TechnocoreClient
from .models import ConformanceError, Profile, Target
from .upstream import LocalUpstreamServer, python_is_compatible, upstream_sha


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
        sha = upstream_sha(upstream)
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


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="technocore-conformance")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    doctor = commands.add_parser(
        "doctor", help="verify local prerequisites and a disposable upstream server"
    )
    doctor.add_argument("--upstream", type=Path, default=Path.cwd().parent / "technocore-upstream")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.command != "doctor":  # pragma: no cover - parser has one Phase 1 command
        return 2
    checks = run_doctor(args.upstream)
    print("Technocore Conformance doctor")
    for check in checks:
        status = "PASS" if check.passed else "FAIL"
        print(f"{check.name:<24} {status}  {check.detail}")
    return 0 if all(check.passed for check in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
