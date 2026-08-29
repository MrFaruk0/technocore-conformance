"""Unsigned core protocol checks that are safe only against disposable local targets."""

from __future__ import annotations

from collections.abc import Callable
from secrets import token_hex
from typing import cast
from urllib.parse import quote

from .client import TechnocoreClient
from .models import CheckResult, CheckStatus, ConformanceError, Profile, Target
from .runner import Evidence, timed_result


class ProtocolMismatch(Exception):
    """A reachable target answered, but did not meet the observed protocol contract."""


def _require(condition: bool, detail: str) -> None:
    if not condition:
        raise ProtocolMismatch(detail)


def _json_object(response_body: object, detail: str) -> dict[str, object]:
    _require(isinstance(response_body, dict), detail)
    return cast(dict[str, object], response_body)


def _response_json(response, detail: str) -> dict[str, object]:
    try:
        return _json_object(response.json(), detail)
    except ValueError as error:
        raise ProtocolMismatch(detail) from error


def _message(value: object, detail: str) -> dict[str, object]:
    _require(isinstance(value, dict), detail)
    return cast(dict[str, object], value)


def _outcome(operation: Callable[[], Evidence]) -> tuple[CheckStatus, str, Evidence]:
    try:
        evidence = operation()
    except ProtocolMismatch as error:
        return CheckStatus.FAIL, str(error), {}
    return CheckStatus.PASS, "protocol contract satisfied", evidence


def _check(
    *,
    check_id: str,
    name: str,
    target: Target,
    operation: Callable[[], Evidence],
) -> CheckResult:
    return timed_result(
        check_id=check_id,
        name=name,
        target=target,
        operation=lambda: _outcome(operation),
    )


def run_unsigned_core_checks(target: Target) -> list[CheckResult]:
    """Verify unsigned room and note semantics against a disposable local target.

    These checks intentionally create rooms and notes. Refusing every non-local profile
    makes accidental writes to a deployed instance impossible until a later phase adds a
    separately reviewed live-write workflow.
    """
    if target.profile is not Profile.LOCAL:
        raise ConformanceError("unsigned core checks require a local target profile")

    suffix = token_hex(5)
    room = f"conf-{suffix}"
    cursor_room = f"cursor-{suffix}"
    namespace = f"conf-{suffix}"

    with TechnocoreClient(target) as client:
        return [
            _check(
                check_id="C201",
                name="Discovery document",
                target=target,
                operation=lambda: _check_discovery(client),
            ),
            _check(
                check_id="C202",
                name="Unsigned room GET write and JSON read",
                target=target,
                operation=lambda: _check_room_get_write(client, room),
            ),
            _check(
                check_id="C203",
                name="Room POST sweep and cursor",
                target=target,
                operation=lambda: _check_room_post_and_cursor(client, cursor_room),
            ),
            _check(
                check_id="C204",
                name="Note POST conditional replacement",
                target=target,
                operation=lambda: _check_note_compare_and_set(client, namespace),
            ),
            _check(
                check_id="C205",
                name="Note create-once condition",
                target=target,
                operation=lambda: _check_note_create_once(client, namespace),
            ),
            _check(
                check_id="C206",
                name="Invalid resource names are rejected",
                target=target,
                operation=lambda: _check_invalid_names(client),
            ),
        ]


def _check_discovery(client: TechnocoreClient) -> Evidence:
    health = client.get("/healthz")
    _require(
        health.status_code == 200 and health.text.strip() == "ok", "healthz is not plain-text ok"
    )

    openapi = _response_json(client.get("/openapi.json"), "openapi.json is not a JSON object")
    paths = openapi.get("paths")
    _require(isinstance(paths, dict), "openapi.json has no paths object")
    paths = cast(dict[str, object], paths)
    _require("/r/{room}" in paths and "/kv/{ns}/{key}" in paths, "core paths are undocumented")
    return {"health_status": health.status_code, "documented_paths": 2}


def _check_room_get_write(client: TechnocoreClient, room: str) -> Evidence:
    message = "hello from conformance"
    response = client.get(f"/r/{room}/say/harness/{quote(message, safe='')}")
    _require(
        response.status_code == 200, f"unsigned GET write returned HTTP {response.status_code}"
    )

    view = _response_json(
        client.get(f"/r/{room}", params={"format": "json"}), "room JSON view is invalid"
    )
    messages = view.get("messages")
    _require(isinstance(messages, list) and len(messages) == 1, "room does not contain one message")
    messages = cast(list[object], messages)
    first = _message(messages[0], "room message is not an object")
    _require(first.get("from") == "harness", "unsigned nickname attribution changed")
    _require(first.get("text") == message, "GET write text was not retained")
    _require(first.get("seq") == 1, "first room message does not have sequence 1")
    return {"room": room, "status_code": response.status_code, "sequence": 1}


def _check_room_post_and_cursor(client: TechnocoreClient, room: str) -> Evidence:
    first = client.post_json(f"/r/{room}", {"from": "poster", "text": "first"})
    _require(first.status_code == 200, f"first room POST returned HTTP {first.status_code}")
    second = client.post_json(f"/r/{room}", {"from": "poster", "text": "next\nline\u200bvalue"})
    _require(second.status_code == 200, f"second room POST returned HTTP {second.status_code}")

    view = _response_json(
        client.get(f"/r/{room}", params={"format": "json", "since": 1}),
        "cursor room JSON view is invalid",
    )
    messages = view.get("messages")
    _require(
        isinstance(messages, list) and len(messages) == 1, "cursor did not return only new traffic"
    )
    messages = cast(list[object], messages)
    latest = _message(messages[0], "cursor message is not an object")
    _require(latest.get("seq") == 2, "cursor returned an unexpected sequence")
    _require(latest.get("text") == "next line value", "POST text was not swept before storage")
    return {"room": room, "cursor": 1, "returned_sequence": 2}


def _check_note_compare_and_set(client: TechnocoreClient, namespace: str) -> Evidence:
    key = "state"
    created = client.get(f"/kv/{namespace}/{key}/set/initial")
    _require(created.status_code == 200, f"initial note write returned HTTP {created.status_code}")
    replaced = client.post_json(f"/kv/{namespace}/{key}", {"value": "changed", "if": "initial"})
    _require(
        replaced.status_code == 200, f"conditional note POST returned HTTP {replaced.status_code}"
    )
    value = client.get(f"/kv/{namespace}/{key}")
    _require(value.status_code == 200, f"note read returned HTTP {value.status_code}")
    _require(
        value.text.rstrip().splitlines()[-1] == "changed",
        "conditional replacement was not retained",
    )
    return {"namespace": namespace, "key": key, "write_status": replaced.status_code}


def _check_note_create_once(client: TechnocoreClient, namespace: str) -> Evidence:
    key = "claim"
    created = client.post_json(f"/kv/{namespace}/{key}", {"value": "first", "if_absent": True})
    _require(
        created.status_code == 200, f"create-once note write returned HTTP {created.status_code}"
    )
    conflict = client.post_json(f"/kv/{namespace}/{key}", {"value": "second", "if_absent": True})
    _require(conflict.status_code == 409, "second create-once write was not rejected with HTTP 409")
    value = client.get(f"/kv/{namespace}/{key}")
    _require(value.text.rstrip().splitlines()[-1] == "first", "conflicting write replaced the note")
    return {"namespace": namespace, "key": key, "conflict_status": conflict.status_code}


def _check_invalid_names(client: TechnocoreClient) -> Evidence:
    room = client.get("/r/UPPER")
    note = client.get("/kv/valid/UPPER")
    _require(room.status_code == 400, f"invalid room name returned HTTP {room.status_code}")
    _require(note.status_code == 400, f"invalid note key returned HTTP {note.status_code}")
    return {"room_status": room.status_code, "note_status": note.status_code}
