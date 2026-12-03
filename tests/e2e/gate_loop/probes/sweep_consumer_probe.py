"""S03 sweep consumer probe (TEST_ONLY). Runs INSIDE the Gate image on the control network.

Lane L1 (docs/campaigns/eie-capability-realization-12-02-26/lanes/L1_SWEEP_ACTIVATION.md).
This probe IS the consumer: it signs as `odoo-gl` (the rail's consumer key, allowed
`enrichment-sweep` and `enrichment-sweep-results` in compose.gate_loop.yml) and talks only
to Gate, with the driver's real GateClient. Nothing is mocked: Gate routes the sweep to EIE,
EIE asks CEG `health-assess` through Gate, runs the canonical converge with the tenant's
pinned cartridge on the deterministic provider, stores each reply, and the same consumer
pages the results back.

Launch: `bash tests/e2e/gate_loop/driver/sweep_probe.sh ['<json args>']`.
One JSON document goes to stdout: the evidence and the verdict (`judge`). Key material is
never printed.

`judge` is pure and importable without the SDK, so the unit suite can hold it to the
acceptance text (tests/unit/test_sweep_consumer_probe.py).
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from collections.abc import Mapping
from typing import Any

TENANT = "synthneutral"
OTHER_TENANT = "plasticos"
NODE = "Station"
# The version of the TEST_ONLY cartridge the rail's EIE serves
# (tests/e2e/gate_loop/cartridges/synthneutral/spec.yaml); the sweep pins it.
CARTRIDGE_VERSION = "0.1.0"
CONSUMER_KEY = "odoo-gl"
RESPONSE_CONTRACT = "eie.converge.response/v2"
# A skip with any of these reasons means CEG's readiness never reached the sweep for that
# candidate (docs/contracts/enrichment-sweep.md section 5).
READINESS_SKIPS = frozenset(
    {
        "readiness_failed",
        "readiness_refused",
        "readiness_disabled",
        "readiness_malformed",
        "readiness_absent",
    }
)
PASS, FAIL, BLOCKED = "PASS", "FAIL", "BLOCKED"


def default_candidates() -> list[dict[str, Any]]:
    """Two synthneutral Stations with only their identity: every enrichable field is a gap."""
    return [
        {
            "entity_id": f"gl-sweep-st-{i}",
            "node_label": NODE,
            "entity": {"station_id": f"gl-sweep-st-{i}", "title": f"Sweep probe station {i}"},
        }
        for i in (1, 2)
    ]


# ───────────────────────────── verdict (pure) ─────────────────────────────


def _failure_packet(call: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The payload of a `failure` packet Gate returned as a response, else None.

    A worker refusal reaches the consumer either as a raised client error or as a
    returned failure packet (`packet_type: failure`, payload `status: failed`, `error`,
    `message`). Both are refusals, never answers.
    """
    payload = call.get("payload")
    response = call.get("response")
    failed = isinstance(response, Mapping) and response.get("packet_type") == "failure"
    if isinstance(payload, Mapping) and (failed or payload.get("status") == "failed"):
        return payload
    return {} if failed else None


def _payload(call: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """The answer of a call that succeeded; None for a refusal in either form."""
    if not isinstance(call, Mapping) or not call.get("ok") or _failure_packet(call) is not None:
        return None
    payload = call.get("payload")
    return payload if isinstance(payload, Mapping) else None


def _error(call: Mapping[str, Any] | None) -> str:
    """The refusal text of a call: a raised error, or a returned failure packet's code and message."""
    if not isinstance(call, Mapping):
        return "no call recorded"
    if call.get("ok"):
        failure = _failure_packet(call)
        if failure is None:
            return ""
        return f"{failure.get('error', '')}: {failure.get('message', '')}"
    return str(call.get("error") or "")


def _refused_as(call: Mapping[str, Any], code: str) -> bool:
    """True when `call` was refused with exactly `code`.

    A returned failure packet is judged by its structured `error` code alone (the
    contract code, section 7), never by a token in its message. A raised client
    error carries only text, which must begin with the code or name it as a word.
    """
    if call.get("ok"):
        failure = _failure_packet(call)
        return failure is not None and failure.get("error") == code
    text = str(call.get("error") or "")
    return any(part.strip("'\"(),.;") == code for part in text.replace(":", " ").split())


def _is_digest_or_null(value: object) -> bool:
    return value is None or (
        isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)
    )


def judge(evidence: Mapping[str, Any]) -> dict[str, Any]:
    """The S03 verdict over one probe run's evidence. Never raises."""
    reasons: list[str] = []
    submitted = evidence.get("submit")
    answer = _payload(submitted)
    if answer is None:
        error = _error(submitted)
        if "disabled" in error:
            return {
                "verdict": BLOCKED,
                "reasons": [
                    "EIE answered `disabled`: the rail's EIE service runs with "
                    "L9_ENRICHMENT_SWEEP_ENABLED false"
                ],
            }
        return {"verdict": FAIL, "reasons": [f"enrichment-sweep through Gate failed: {error}"]}

    wanted = [c["entity_id"] for c in evidence.get("candidates", [])]
    if list(answer.get("accepted") or []) != wanted:
        reasons.append(f"accepted {answer.get('accepted')!r}, submitted {wanted!r}")
    if answer.get("rejected"):
        reasons.append(f"rejected {answer.get('rejected')!r}")
    sweep_id = answer.get("sweep_id")

    pages = [_payload(p) for p in evidence.get("pages", [])]
    if not pages or any(p is None for p in pages):
        errors = [_error(p) for p in evidence.get("pages", []) if _payload(p) is None]
        reasons.append(f"enrichment-sweep-results through Gate failed: {errors or 'no page'}")
        return {"verdict": FAIL, "reasons": reasons, "sweep_id": sweep_id}

    final = pages[-1]
    assert final is not None
    if final.get("state") != "completed":
        reasons.append(f"sweep never completed (last state {final.get('state')!r})")
    if final.get("next_cursor") is not None:
        reasons.append("the last page still names a next_cursor")
    for page in pages:
        assert page is not None
        if page.get("sweep_id") != sweep_id:
            reasons.append(f"a page names sweep {page.get('sweep_id')!r}")
    stats = final.get("stats") or {}
    skipped = final.get("skipped") or []
    unread = sorted({s.get("reason") for s in skipped if s.get("reason") in READINESS_SKIPS})
    if unread:
        reasons.append(f"CEG health-assess did not answer for every candidate: {unread}")

    rows = [r for page in pages if page for r in page.get("results") or []]
    results = [r for r in rows if isinstance(r, Mapping) and isinstance(r.get("entity_id"), str)]
    if len(results) != len(rows):
        reasons.append(f"{len(rows) - len(results)} result row(s) carry no entity_id string")
    seen = [r["entity_id"] for r in results]
    if not results:
        reasons.append(f"no converge result was stored (stats {dict(stats)!r})")
    # S03 needs every accepted candidate converged and stored: a dropped or skipped
    # candidate is an incomplete sweep, never a PASS.
    if len(seen) != len(set(seen)) or sorted(seen) != sorted(wanted):
        reasons.append(f"paged results name {seen!r}, accepted {wanted!r}")
    if skipped:
        reasons.append(f"accepted candidates were skipped: {list(skipped)!r}")
    for row in results:
        reasons.extend(_result_defects(row))
    # Stored replies prove routing and storage; S03 is the working enrichment path, so at
    # least one canonical reply must be `completed` (failed/degraded are kept, not enriched).
    completed = [
        r
        for r in results
        if isinstance(r.get("response"), Mapping) and r["response"].get("state") == "completed"
    ]
    if results and not completed:
        reasons.append("no stored converge reply is `completed`: nothing was enriched")
    if stats.get("enriched", 0) + sum(
        v for k, v in stats.items() if str(k).startswith("converge_state_")
    ) != len(results):
        reasons.append(f"stats {dict(stats)!r} do not account for {len(results)} stored results")

    replay = _payload(evidence.get("replay"))
    if replay is None or dict(replay) != dict(answer):
        reasons.append("replaying the same idempotency_key did not return the original answer")

    # The other tenant must be refused with the contract code (section 7). An answer
    # is a read; any other failure is a refusal the probe cannot attribute.
    foreign = evidence.get("other_tenant")
    if foreign is not None:
        if _payload(foreign) is not None:
            reasons.append("another tenant could read the sweep")
        elif not _refused_as(foreign, "sweep_not_found"):
            reasons.append(
                f"the other tenant's read was refused without sweep_not_found: {_error(foreign)!r}"
            )

    return {
        "verdict": FAIL if reasons else PASS,
        "reasons": reasons,
        "sweep_id": sweep_id,
        "results": len(results),
        "pages": len(pages),
        "stats": dict(stats),
    }


def _result_defects(row: Mapping[str, Any]) -> list[str]:
    """A stored reply must be the canonical converge v2 reply under the pinned cartridge."""
    entity_id = row.get("entity_id")
    response = row.get("response")
    if not isinstance(response, Mapping):
        return [f"{entity_id}: stored response is not an object"]
    defects = []
    if response.get("contract_version") != RESPONSE_CONTRACT:
        defects.append(f"{entity_id}: contract_version {response.get('contract_version')!r}")
    resolution = response.get("resolution")
    if not isinstance(resolution, Mapping):
        return [*defects, f"{entity_id}: no resolution (the cartridge was not resolved)"]
    if resolution.get("cartridge_id") != TENANT:
        defects.append(f"{entity_id}: cartridge {resolution.get('cartridge_id')!r}")
    if resolution.get("cartridge_version") != CARTRIDGE_VERSION:
        defects.append(
            f"{entity_id}: cartridge_version {resolution.get('cartridge_version')!r}, "
            f"the rail serves {CARTRIDGE_VERSION!r}"
        )
    # Response v2 section 10.1: the key is always present. Its value is the digest of
    # the published spec bytes, or null for an unpublished revision
    # (app/engines/converge_request_v2.py resolution_echo). The rail's EIE runs
    # L9_ENVIRONMENT=test, where DomainYamlReader serves the checked-in cartridge
    # unpublished (app/main.py require_published), so null is the contract's answer
    # there; a value, when present, must be a sha256 digest.
    if "cartridge_sha256" not in resolution:
        defects.append(f"{entity_id}: resolution.cartridge_sha256 absent")
    elif not _is_digest_or_null(resolution["cartridge_sha256"]):
        defects.append(
            f"{entity_id}: resolution.cartridge_sha256 {resolution['cartridge_sha256']!r} "
            "is neither null nor a sha256 digest"
        )
    if resolution.get("node") != NODE:
        defects.append(f"{entity_id}: node {resolution.get('node')!r}")
    return defects


# ───────────────────────────── the consumer ─────────────────────────────


async def run(args: Mapping[str, Any]) -> dict[str, Any]:
    """Submit, wait, page, replay, cross-tenant read. Requires the Gate image's SDK."""
    from gate_loop_driver import execute

    candidates = list(args.get("candidates") or default_candidates())
    key = str(args.get("idempotency_key") or f"gl-sweep-{os.urandom(4).hex()}")
    request = {
        "candidates": candidates,
        "daily_budget_usd": float(args.get("daily_budget_usd", 5.0)),
        "idempotency_key": key,
    }
    timeout_s = float(args.get("timeout_s", 240))
    evidence: dict[str, Any] = {"tenant": TENANT, "candidates": candidates, "key": key}
    evidence["submit"] = await execute("enrichment-sweep", request, TENANT, CONSUMER_KEY)
    answer = _payload(evidence["submit"])
    if answer is None:
        return {**evidence, **judge(evidence)}
    sweep_id = answer["sweep_id"]

    async def results(cursor: str | None = None) -> dict[str, Any]:
        body = (
            {"sweep_id": sweep_id} if cursor is None else {"sweep_id": sweep_id, "cursor": cursor}
        )
        return await execute("enrichment-sweep-results", body, TENANT, CONSUMER_KEY)

    deadline = time.monotonic() + timeout_s
    first = await results()
    while (
        (page := _payload(first)) is not None
        and page.get("state") != "completed"
        and time.monotonic() < deadline
    ):
        await asyncio.sleep(2)
        first = await results()
    # Paging is bounded by the same deadline, and a cursor that does not advance
    # (a sweep still running with nothing new) ends it: the verdict then reports
    # the sweep as not completed.
    pages = [first]
    cursor: str | None = None
    while (page := _payload(pages[-1])) is not None and page.get("next_cursor") is not None:
        following = str(page["next_cursor"])
        if following == cursor or time.monotonic() >= deadline:
            break
        cursor = following
        pages.append(await results(cursor))
    evidence["pages"] = pages
    evidence["replay"] = await execute("enrichment-sweep", request, TENANT, CONSUMER_KEY)
    evidence["other_tenant"] = await execute(
        "enrichment-sweep-results", {"sweep_id": sweep_id}, OTHER_TENANT, CONSUMER_KEY
    )
    return {**evidence, **judge(evidence)}


if __name__ == "__main__":
    sys.path.insert(0, os.environ.get("GL_DRIVER_DIR", "/gl/driver"))
    arguments = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    sys.stdout.write(json.dumps(asyncio.run(run(arguments)), default=str) + "\n")
