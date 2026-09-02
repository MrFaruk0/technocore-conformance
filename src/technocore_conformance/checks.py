"""Local-only protocol conformance checks for a disposable upstream target."""

from __future__ import annotations

import json
from collections.abc import Callable
from secrets import token_hex
from typing import cast
from urllib.parse import quote

from .client import TechnocoreClient
from .identity import EphemeralIdentity, new_ephemeral_identity, sweep_text, verify_did_signature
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


def run_signed_identity_checks(target: Target) -> list[CheckResult]:
    """Verify signed identity and authorization semantics with ephemeral local keys.

    The private keys exist only in this process and these checks reject every non-local
    profile before opening a connection. They never use, request, or persist user keys.
    """
    if target.profile is not Profile.LOCAL:
        raise ConformanceError("signed identity checks require a local target profile")

    suffix = token_hex(5)
    signed_room = f"signed-{suffix}"
    mailbox = f"mb-conf-{suffix}"
    claim_room = f"d-claim-{suffix}"
    access_room = f"d-access-{suffix}"
    replay_room = f"d-replay-{suffix}"
    signer = new_ephemeral_identity()

    with TechnocoreClient(target) as client:
        return [
            _check(
                check_id="C301",
                name="Signed room GET write preserves proved identity",
                target=target,
                operation=lambda: _check_signed_room_get(client, signed_room, signer),
            ),
            _check(
                check_id="C302",
                name="Signed room POST rejects replayed nonce",
                target=target,
                operation=lambda: _check_signed_room_post_replay(client, signed_room, signer),
            ),
            _check(
                check_id="C303",
                name="Mailbox rooms require signed writes",
                target=target,
                operation=lambda: _check_mailbox_signature_gate(client, mailbox),
            ),
            _check(
                check_id="C304",
                name="Owned rooms require a signed self-claim",
                target=target,
                operation=lambda: _check_signed_room_claim(client, claim_room),
            ),
            _check(
                check_id="C305",
                name="Owned rooms enforce owner and allow-list authorization",
                target=target,
                operation=lambda: _check_owned_room_authorization(client, access_room),
            ),
            _check(
                check_id="C306",
                name="Signed ownership notes sweep values and reject replay",
                target=target,
                operation=lambda: _check_signed_note_sweep_and_replay(client, replay_room),
            ),
            _check(
                check_id="C307",
                name="Signed room export remains offline-verifiable",
                target=target,
                operation=lambda: _check_signed_room_export(client, signed_room, signer),
            ),
        ]


def _signed_room_get(
    client: TechnocoreClient,
    room: str,
    identity: EphemeralIdentity,
    nonce: int,
    value: str,
):
    swept = sweep_text(value)
    signature = identity.sign(f"{room}|{nonce}|{swept}")
    response = client.get(
        f"/r/{room}/say-signed/{quote(identity.did, safe=':')}/"
        f"{quote(signature, safe='')}/{nonce}/{quote(value, safe='')}"
    )
    return response, swept, signature


def _signed_room_payload(
    room: str, identity: EphemeralIdentity, nonce: int, value: str
) -> dict[str, str]:
    swept = sweep_text(value)
    return {
        "did": identity.did,
        "sig": identity.sign(f"{room}|{nonce}|{swept}"),
        "nonce": str(nonce),
        "text": value,
    }


def _signed_note_payload(
    namespace: str,
    key: str,
    identity: EphemeralIdentity,
    nonce: int,
    value: str,
    *,
    if_absent: bool = False,
) -> dict[str, str | bool]:
    swept = sweep_text(value)
    payload: dict[str, str | bool] = {
        "did": identity.did,
        "sig": identity.sign(f"{namespace}|{key}|{nonce}|{swept}"),
        "nonce": str(nonce),
        "value": value,
    }
    if if_absent:
        payload["if_absent"] = True
    return payload


def _signed_note_get(
    client: TechnocoreClient,
    namespace: str,
    key: str,
    identity: EphemeralIdentity,
    nonce: int,
    value: str,
):
    swept = sweep_text(value)
    signature = identity.sign(f"{namespace}|{key}|{nonce}|{swept}")
    response = client.get(
        f"/kv/{namespace}/{key}/set-signed/{quote(identity.did, safe=':')}/"
        f"{quote(signature, safe='')}/{nonce}/{quote(value, safe='')}"
    )
    return response, swept


def _check_signed_room_get(
    client: TechnocoreClient, room: str, identity: EphemeralIdentity
) -> Evidence:
    raw = "signed\u200bidentity lane"
    response, swept, signature = _signed_room_get(client, room, identity, 1, raw)
    _require(response.status_code == 200, f"signed GET write returned HTTP {response.status_code}")

    view = _response_json(
        client.get(f"/r/{room}", params={"format": "json"}), "signed room JSON view is invalid"
    )
    messages = view.get("messages")
    _require(isinstance(messages, list) and len(messages) == 1, "signed GET write was not retained")
    messages = cast(list[object], messages)
    message = _message(messages[0], "signed room message is not an object")
    _require(message.get("from") == identity.did, "signed GET did attribution changed")
    _require(message.get("text") == swept, "signed GET text was not swept before signing")
    _require(message.get("nonce") == 1, "signed GET nonce was not retained")
    _require(message.get("sig") == signature, "signed GET signature was not retained")
    return {"room": room, "nonce": 1, "message_count": 1}


def _check_signed_room_post_replay(
    client: TechnocoreClient, room: str, identity: EphemeralIdentity
) -> Evidence:
    payload = _signed_room_payload(room, identity, 2, "signed POST")
    accepted = client.post_json(f"/r/{room}", payload)
    _require(accepted.status_code == 200, f"signed room POST returned HTTP {accepted.status_code}")
    replay = client.post_json(f"/r/{room}", payload)
    _require(
        replay.status_code == 400, f"replayed message nonce returned HTTP {replay.status_code}"
    )
    _require("not greater" in replay.text, "replayed message nonce did not explain ordering")
    return {
        "room": room,
        "accepted_status": accepted.status_code,
        "replay_status": replay.status_code,
    }


def _check_signed_room_export(
    client: TechnocoreClient, room: str, identity: EphemeralIdentity
) -> Evidence:
    response = client.get(f"/r/{room}/export")
    _require(response.status_code == 200, f"room export returned HTTP {response.status_code}")
    _require(
        response.headers.get("content-type", "").startswith("application/x-ndjson"),
        "room export did not return JSONL",
    )
    records = [json.loads(line) for line in response.content.splitlines()]
    _require(len(records) == 2, "room export did not retain both signed records")
    record = records[0]
    _require(isinstance(record, dict), "exported record is not an object")
    did, nonce, text, signature = (
        record.get("from"),
        record.get("nonce"),
        record.get("text"),
        record.get("sig"),
    )
    _require(did == identity.did, "export did attribution changed")
    _require(isinstance(nonce, int), "exported signed record omitted nonce")
    _require(isinstance(text, str), "exported signed record omitted text")
    _require(isinstance(signature, str), "exported signed record omitted signature")
    canonical = f"{room}|{nonce}|{text}"
    _require(
        verify_did_signature(did, canonical, signature),
        "exported signed record failed offline verification",
    )
    _require(
        not verify_did_signature(did, f"{room}|{nonce}|{text} tampered", signature),
        "offline verifier accepted a tampered exported record",
    )
    return {
        "room": room,
        "record_count": len(records),
        "generation": response.headers.get("x-room-generation"),
        "offline_verified": True,
    }


def _check_mailbox_signature_gate(client: TechnocoreClient, room: str) -> Evidence:
    unsigned = client.get(f"/r/{room}/say/unsigned/blocked")
    _require(
        unsigned.status_code == 403, f"unsigned mailbox write returned HTTP {unsigned.status_code}"
    )
    _require("signed writes only" in unsigned.text, "mailbox refusal did not require signing")

    identity = new_ephemeral_identity()
    signed, swept, _ = _signed_room_get(client, room, identity, 1, "attributable letter")
    _require(signed.status_code == 200, f"signed mailbox write returned HTTP {signed.status_code}")
    view = _response_json(
        client.get(f"/r/{room}", params={"format": "json"}), "mailbox JSON view is invalid"
    )
    messages = view.get("messages")
    _require(
        isinstance(messages, list) and len(messages) == 1, "mailbox did not retain signed write"
    )
    messages = cast(list[object], messages)
    message = _message(messages[0], "mailbox message is not an object")
    _require(message.get("from") == identity.did, "mailbox did attribution changed")
    _require(message.get("text") == swept, "mailbox signed text changed")
    return {
        "room": room,
        "unsigned_status": unsigned.status_code,
        "signed_status": signed.status_code,
    }


def _check_signed_room_claim(client: TechnocoreClient, room: str) -> Evidence:
    identity = new_ephemeral_identity()
    unsigned = client.get(f"/kv/room-owners/{room}/set/{quote(identity.did, safe=':')}")
    _require(
        unsigned.status_code == 403, f"unsigned owner claim returned HTTP {unsigned.status_code}"
    )
    _require("only its holder can sign" in unsigned.text, "unsigned claim refusal changed")

    payload = _signed_note_payload("room-owners", room, identity, 1, identity.did, if_absent=True)
    claim = client.post_json(f"/kv/room-owners/{room}", payload)
    _require(claim.status_code == 200, f"signed owner claim returned HTTP {claim.status_code}")
    stored = client.get(f"/kv/room-owners/{room}")
    _require(
        stored.status_code == 200 and stored.text.rstrip().endswith(identity.did),
        "claim was not stored",
    )
    return {
        "room": room,
        "unsigned_status": unsigned.status_code,
        "claim_status": claim.status_code,
    }


def _check_owned_room_authorization(client: TechnocoreClient, room: str) -> Evidence:
    owner = new_ephemeral_identity()
    friend = new_ephemeral_identity()
    stranger = new_ephemeral_identity()
    claim = client.post_json(
        f"/kv/room-owners/{room}",
        _signed_note_payload("room-owners", room, owner, 1, owner.did, if_absent=True),
    )
    _require(claim.status_code == 200, f"owned room claim returned HTTP {claim.status_code}")

    owner_write, _, _ = _signed_room_get(client, room, owner, 1, "owner message")
    _require(
        owner_write.status_code == 200,
        f"owner signed writer returned HTTP {owner_write.status_code}",
    )
    rejected, _, _ = _signed_room_get(client, room, stranger, 1, "not allowed")
    _require(
        rejected.status_code == 403, f"unlisted signed writer returned HTTP {rejected.status_code}"
    )
    allow = client.post_json(
        f"/kv/room-allow/{room}",
        _signed_note_payload("room-allow", room, owner, 2, friend.did),
    )
    _require(allow.status_code == 200, f"owner allow-list write returned HTTP {allow.status_code}")
    accepted = client.post_json(f"/r/{room}", _signed_room_payload(room, friend, 1, "allowed"))
    _require(
        accepted.status_code == 200, f"allow-listed writer returned HTTP {accepted.status_code}"
    )
    return {
        "room": room,
        "claim_status": claim.status_code,
        "owner_status": owner_write.status_code,
        "unlisted_status": rejected.status_code,
        "allow_status": allow.status_code,
        "allowed_status": accepted.status_code,
    }


def _check_signed_note_sweep_and_replay(client: TechnocoreClient, room: str) -> Evidence:
    owner = new_ephemeral_identity()
    friend = new_ephemeral_identity()
    claim = client.post_json(
        f"/kv/room-owners/{room}",
        _signed_note_payload("room-owners", room, owner, 1, owner.did, if_absent=True),
    )
    _require(claim.status_code == 200, f"signed note setup claim returned HTTP {claim.status_code}")

    raw = f"{friend.did}\u200b{owner.did}"
    accepted, swept = _signed_note_get(client, "room-allow", room, owner, 2, raw)
    _require(
        accepted.status_code == 200,
        f"signed allow-list GET write returned HTTP {accepted.status_code}",
    )
    replay, _ = _signed_note_get(client, "room-allow", room, owner, 2, raw)
    _require(replay.status_code == 403, f"replayed signed note returned HTTP {replay.status_code}")
    _require("single-use" in replay.text, "replayed signed note did not explain nonce reuse")
    stored = client.get(f"/kv/room-allow/{room}")
    _require(
        stored.status_code == 200 and stored.text.rstrip().endswith(swept),
        "signed note sweep changed",
    )
    return {
        "room": room,
        "claim_status": claim.status_code,
        "accepted_status": accepted.status_code,
        "replay_status": replay.status_code,
    }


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
