"""Stable value types shared by checks, runners, and renderers."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Self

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
        if not self.base_url.startswith(("http://", "https://")):
            raise ValueError("target base URL must start with http:// or https://")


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
