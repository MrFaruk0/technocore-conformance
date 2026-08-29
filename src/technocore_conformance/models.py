"""Stable value types shared by checks, runners, and renderers."""

from dataclasses import dataclass, field
from enum import StrEnum
from ipaddress import ip_address
from typing import Self
from urllib.parse import urlsplit

type JSONValue = None | bool | int | float | str | list[JSONValue] | dict[str, JSONValue]


class CheckStatus(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"
    ERROR = "ERROR"


class Profile(StrEnum):
    LOCAL = "local"
    LIVE_READONLY = "live-readonly"
    LIVE_WRITE = "live-write"

    @classmethod
    def parse(cls, value: str) -> Self:
        try:
            return cls(value)
        except ValueError as error:
            choices = ", ".join(profile.value for profile in cls)
            raise ValueError(f"unknown profile {value!r}; choose one of: {choices}") from error


@dataclass(frozen=True, slots=True)
class Target:
    profile: Profile
    base_url: str

    def __post_init__(self) -> None:
        parsed = urlsplit(self.base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("target base URL must start with http:// or https://")
        if parsed.username or parsed.password:
            raise ValueError("target base URL must not include credentials")
        if self.profile is Profile.LOCAL and not _is_loopback_host(parsed.hostname):
            raise ValueError("local target profile requires a loopback host")
        if (
            self.profile is Profile.LIVE_READONLY
            and parsed.scheme != "https"
            and not _is_loopback_host(parsed.hostname)
        ):
            raise ValueError("live-readonly targets require HTTPS outside loopback")


def _is_loopback_host(host: str) -> bool:
    if host.lower() == "localhost":
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class CheckResult:
    check_id: str
    name: str
    status: CheckStatus
    target: Target
    duration_ms: int
    summary: str
    evidence: dict[str, JSONValue] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.check_id or not self.check_id.startswith("C"):
            raise ValueError("check ID must start with C")
        if self.duration_ms < 0:
            raise ValueError("duration_ms cannot be negative")


class ConformanceError(RuntimeError):
    """An expected failure while contacting or inspecting a conformance target."""
