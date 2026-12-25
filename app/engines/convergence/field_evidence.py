"""
--- L9_META ---
l9_schema: 1
origin: engine-specific
engine: enrichment
layer: [engines]
tags: [convergence, contract, converge-response-v2, evidence]
owner: engine-team
status: active
--- /L9_META ---

Converge response v2 (docs/contracts/converge/response.v2.md, frozen 2026-11-13):
one evidence entry per field, saying what kind of evidence stands behind it.

Everything here reads what the loop already recorded. It decides nothing: a
field is `admitted` exactly when the loop put it in `fields`, a confidence is
the score the tracker holds, and a field with nothing behind it is an explicit
`unknown`. Unknown and conflicting fields carry no value. Nothing is defaulted.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ...utils.safe_convert import normalize_confidence, safe_float

RESPONSE_CONTRACT_V2 = "eie.converge.response/v2"

# Sources the loop records for a field's latest value (convergence_controller).
CONSENSUS_SOURCE = "consensus"
INFERENCE_SOURCE = "inference"
GRAPH_SOURCE = "graph_inference"

_VALUE_STATES = frozenset({"observed", "inferred", "external_claim"})
_REVIEW_REASONS = (
    ("contains_external_claim", lambda e: e["state"] == "external_claim"),
    ("contains_inferred", lambda e: e["state"] == "inferred"),
    ("contains_conflict", lambda e: e["state"] == "conflicting"),
    ("contains_unknown", lambda e: e["state"] == "unknown"),
    (
        "contains_unadmitted",
        lambda e: e["state"] in ("inferred", "external_claim") and not e["admitted"],
    ),
)


class EvidenceContractError(ValueError):
    """The loop's record cannot be stated as a valid v2 body. Never repaired."""


def _present(value: Any) -> bool:
    return value is not None and value not in ("", [], {})


def _value_key(value: Any) -> tuple[str, Any]:
    """Same identity the consensus engine uses: 3 and 3.0 agree, text is exact."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return ("number", safe_float(value))
    return ("text", str(value))


def withheld_fields(
    replies: Iterable[Mapping[str, Any]], admitted: Iterable[str], requested: Iterable[str]
) -> dict[str, dict[str, Any]]:
    """What valid provider replies said about fields the pass did not admit.

    One distinct value is a claim that did not clear its bar; several are a
    conflict. Each candidate carries the strongest confidence a reply stated
    for exactly that value. A requested field no reply mentioned is absent.
    """
    admitted_names, wanted = set(admitted), set(requested)
    seen: dict[str, dict[tuple[str, Any], tuple[Any, float]]] = {}
    for reply in replies:
        confidence = normalize_confidence(reply.get("confidence"))
        for name, value in reply.items():
            if name == "confidence" or name in admitted_names or not _present(value):
                continue
            if wanted and name not in wanted:
                continue
            best = seen.setdefault(name, {}).get(_value_key(value))
            if best is None or confidence > best[1]:
                seen[name][_value_key(value)] = (value, confidence)
    return {
        name: {"candidates": [{"value": v, "confidence": c} for v, c in values.values()]}
        for name, values in seen.items()
    }


def _source(source_type: str, ref: str, method: str) -> dict[str, Any]:
    # Independence between sources is unknown today, and stated as such.
    return {"source_type": source_type, "source_ref": ref, "method": method, "independent": None}


def _valued(state: str, value: Any, confidence: float | None, admitted: bool) -> dict[str, Any]:
    # No unit is recorded for any value yet: unknown, never guessed.
    return {
        "state": state,
        "admitted": admitted,
        "value": value,
        "unit_status": "unknown",
        "confidence": confidence,
    }


def _produced(
    name: str, record: Mapping[str, Any], provenance: Mapping[str, Any] | None, admitted: bool
) -> dict[str, Any]:
    source, pass_ref = record["source"], f"pass:{record['pass_number']}"
    confidence = normalize_confidence(record["confidence"])
    if source == INFERENCE_SOURCE:
        if not provenance or not provenance.get("rule_id") or not provenance.get("rule_version"):
            raise EvidenceContractError(f"{name}: inferred without a rule id and version")
        entry = _valued("inferred", record["value"], confidence, admitted)
        entry["sources"] = []
        entry["derivation"] = {
            "method": str(provenance["rule_id"]),
            "rule_or_model_version": str(provenance["rule_version"]),
            "inputs": sorted(provenance.get("inputs") or {}),
            "kb_fragment_ids": [],
        }
        # A8 lineage (L9_OBSERVATION_PREMISES_ENABLED on): where each input came
        # from. Recorded by the loop only when the flag is on; absent otherwise.
        if "input_sources" in provenance:
            entry["derivation"]["input_sources"] = {
                name: list(refs) for name, refs in sorted(provenance["input_sources"].items())
            }
        # A5 (flag on, premises only): an unstated premise confidence is null,
        # so the derived confidence is null, never the rule's own.
        if "confidence_basis" in provenance:
            entry["derivation"]["confidence_basis"] = provenance["confidence_basis"]
            if provenance["confidence_basis"] == "unstated_premise":
                entry["confidence"] = None
        return entry
    if source == CONSENSUS_SOURCE:
        origin = _source("provider", f"{pass_ref}/consensus", "provider_consensus")
    elif source == GRAPH_SOURCE:
        origin = _source("graph", f"{pass_ref}/graph_inference", "graph_inference_target")
    else:
        raise EvidenceContractError(f"{name}: unrecognized value source {source!r}")
    entry = _valued("external_claim", record["value"], confidence, admitted)
    entry["sources"] = [origin]
    return entry


def _withheld(name: str, withheld: Mapping[str, Any]) -> dict[str, Any]:
    candidates = list(withheld.get("candidates") or [])
    ref = f"pass:{withheld.get('pass_number', 0)}/replies"
    sources = [_source("provider", ref, "provider_reply")]
    if not candidates:
        raise EvidenceContractError(f"{name}: withheld with no candidate")
    if len(candidates) == 1:
        only = candidates[0]
        entry = _valued(
            "external_claim", only["value"], normalize_confidence(only["confidence"]), False
        )
        entry["sources"] = sources
        return entry
    return {
        "state": "conflicting",
        "admitted": False,
        "confidence": None,
        "sources": [],
        "conflict": {
            "candidates": [
                {
                    "value": c["value"],
                    "unit_status": "unknown",
                    "confidence": normalize_confidence(c["confidence"]),
                    "sources": sources,
                }
                for c in candidates
            ],
            "resolution": None,
        },
    }


def _observed(name: str, value: Any) -> dict[str, Any]:
    # The consumer's own value: evidence only, never a result, never scored.
    entry = _valued("observed", value, None, False)
    entry["sources"] = [_source("request_entity", f"entity.{name}", "consumer_supplied")]
    return entry


def _completed(
    entry: dict[str, Any], identity: Mapping[str, Any], unknown_reason: str | None = None
) -> dict[str, Any]:
    """The members every entry carries, whatever its state."""
    entry.setdefault("derivation", None)
    entry.setdefault("conflict", None)
    entry["unknown_reason"] = unknown_reason if entry["state"] == "unknown" else None
    entry["identity"] = dict(identity)
    return entry


def build_field_evidence(
    *,
    requested: Iterable[str],
    fields: Mapping[str, Any],
    produced: Mapping[str, Mapping[str, Any]],
    provenance: Mapping[str, Mapping[str, Any]],
    withheld: Mapping[str, Mapping[str, Any]],
    entity: Mapping[str, Any],
    identity: Mapping[str, Any],
    unknown_reason: str,
) -> dict[str, dict[str, Any]]:
    """One entry per requested field and per field in `fields`.

    `produced` is the tracker's latest record per field (value, confidence,
    source, pass_number). Precedence: a value the loop holds, then what the
    replies said and the pass withheld, then the request's own value, then
    `unknown`.
    """
    evidence: dict[str, dict[str, Any]] = {}
    for name in dict.fromkeys([*requested, *fields]):
        if name in produced:
            entry = _produced(name, produced[name], provenance.get(name), name in fields)
        elif name in fields:
            raise EvidenceContractError(f"{name}: in fields with no recorded source")
        elif name in withheld:
            entry = _withheld(name, withheld[name])
        elif _present(entity.get(name)):
            entry = _observed(name, entity[name])
        else:
            entry = {"state": "unknown", "admitted": False, "confidence": None, "sources": []}
        evidence[name] = _completed(entry, identity, unknown_reason)
    return evidence


def _named_inputs(entry: Mapping[str, Any]) -> list[str]:
    return list((entry.get("derivation") or {}).get("inputs") or [])


def add_input_evidence(
    evidence: dict[str, dict[str, Any]],
    *,
    reported: Iterable[str],
    produced: Mapping[str, Mapping[str, Any]],
    provenance: Mapping[str, Mapping[str, Any]],
    entity: Mapping[str, Any],
    identity: Mapping[str, Any],
) -> frozenset[str]:
    """Give every input a derivation names its own entry (response.v2 section 13); return those added.

    An input the request did not ask for is stated as the rule read it: what the
    run produced, else the request's own value. It is never admitted. An input
    that was itself derived names its own inputs, so they are followed too.

    `reported` names the fields the run already stated, which are left as they
    are. Any other entry is a request observation: it stands alone when the rule
    read it as a premise, and is otherwise merged with the value the rule read,
    so a disagreement is a conflict here as it is for a field asked for.
    """
    added: set[str] = set()
    settled = set(reported)
    pending = [name for entry in evidence.values() for name in _named_inputs(entry)]
    while pending:
        name = pending.pop()
        if name in settled:
            continue
        settled.add(name)
        observation = evidence.get(name)
        if name in produced:
            entry = _produced(name, produced[name], provenance.get(name), False)
        elif entity.get(name) is not None:
            entry = _observed(name, entity[name])
        elif observation is not None:
            continue
        else:
            raise EvidenceContractError(f"{name}: a derivation input with no recorded value")
        entry = _completed(entry, identity)
        if observation is not None:
            entry = merge_observation_evidence({name: entry}, {name: observation})[name]
        evidence[name] = entry
        added.add(name)
        pending.extend(_named_inputs(entry))
    return frozenset(added)


def attach_disputed_properties(
    evidence: Mapping[str, dict[str, Any]],
    disputed_by_pass: Mapping[int, Mapping[str, list[dict[str, Any]]]],
    produced: Mapping[str, Mapping[str, Any]],
) -> None:
    """Name, on a value the replies agreed on, the numbers they did not (section 14)."""
    for name, entry in evidence.items():
        record = produced.get(name)
        if record is None or record["source"] != CONSENSUS_SOURCE:
            continue
        disputed = disputed_by_pass.get(record["pass_number"], {}).get(name)
        if disputed:
            entry["disputed_properties"] = [dict(item) for item in disputed]


def proposed_evidence(
    evidence: Mapping[str, dict[str, Any]],
    *,
    inputs: frozenset[str],
    before_inputs: Mapping[str, dict[str, Any]],
    observed: Iterable[str],
) -> dict[str, dict[str, Any]]:
    """The entries a proposal is about (response.v2 sections 5 and 13).

    A field listed only because a rule read it is left off. One the request
    observed stays, and is reviewed by what the request said of it unless the
    rule read another value: then by the conflict.
    """
    seen = set(observed)
    return {
        name: entry
        if name not in inputs or entry["state"] == "conflicting"
        else before_inputs.get(name, entry)
        for name, entry in evidence.items()
        if name not in inputs or name in seen
    }


def merge_observation_evidence(
    evidence: Mapping[str, Mapping[str, Any]],
    observed: Mapping[str, Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Fold request v2.1 observation entries into run evidence, one state per field.

    response.v2 section 3 rule 5: a field the run produced keeps its produced
    state and lists the observation among its sources when they agree; when they
    disagree the field is `conflicting` and nothing is admitted. A field the run
    left `unknown`, or never reported, takes the observation entry, which is
    `observed` (never admitted) or already `conflicting`.
    """
    merged = {name: dict(entry) for name, entry in evidence.items()}
    for name, obs in observed.items():
        run = merged.get(name)
        if run is None or run["state"] == "unknown":
            merged[name] = dict(obs)
            continue
        if obs["state"] == "conflicting" or run["state"] == "conflicting":
            candidates = [
                *(run.get("conflict") or {}).get("candidates", []),
                *(obs.get("conflict") or {}).get("candidates", []),
            ]
            for entry in (run, obs):
                if entry["state"] != "conflicting":
                    _add_candidate(candidates, _candidate(entry))
            merged[name] = _conflicting(run, candidates)
            continue
        # Value identity as the consensus engine states it: 3 and 3.0 agree,
        # but 1 and True do not, as a raw `==` would have them.
        if _value_key(run.get("value")) == _value_key(obs.get("value")):
            merged[name] = {**run, "sources": [*run["sources"], *obs["sources"]]}
            if "superseded" in obs:  # only present with L9_OBSERVATION_PREMISES_ENABLED on
                merged[name]["superseded"] = obs["superseded"]
        else:
            merged[name] = _conflicting(run, [_candidate(run), _candidate(obs)])
    return merged


def _candidate(entry: Mapping[str, Any]) -> dict[str, Any]:
    candidate = {key: entry[key] for key in ("value", "unit_status") if key in entry}
    if "unit" in entry:
        candidate["unit"] = entry["unit"]
    candidate.update(confidence=entry.get("confidence"), sources=list(entry.get("sources", [])))
    return candidate


def _add_candidate(candidates: list[dict[str, Any]], candidate: dict[str, Any]) -> None:
    """Add a value; one already listed gains its sources, for candidates differ in value."""
    key = _value_key(candidate["value"])
    for index, held in enumerate(candidates):
        if _value_key(held["value"]) == key:
            candidates[index] = {**held, "sources": [*held["sources"], *candidate["sources"]]}
            return
    candidates.append(candidate)


def _conflicting(run: Mapping[str, Any], candidates: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "state": "conflicting",
        "admitted": False,
        "confidence": None,
        "sources": [],
        "derivation": None,
        "conflict": {"candidates": candidates, "resolution": None},
        "unknown_reason": None,
        "identity": dict(run["identity"]),
    }


def build_proposals(
    evidence: Mapping[str, Mapping[str, Any]], identity: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """One reviewable proposal for the request's subject; none without a subject type."""
    if not evidence or not identity.get("subject_type"):
        return []
    entries = list(evidence.values())
    return [
        {
            "proposal_id": "p1",
            "proposal_type": identity["subject_type"],
            "identity": dict(identity),
            "fields": list(evidence),
            "admitted_fields": [name for name, e in evidence.items() if e["admitted"]],
            "review": {
                "required": True,
                "reasons": [reason for reason, test in _REVIEW_REASONS if any(map(test, entries))],
            },
        }
    ]


def _check_named_inputs(evidence: Mapping[str, Mapping[str, Any]]) -> None:
    """Raise EvidenceContractError when a derivation names an input without an entry."""
    for name, entry in evidence.items():
        unstated = sorted(set(_named_inputs(entry)) - set(evidence))
        if unstated:
            raise EvidenceContractError(f"{name}: derivation inputs without an entry: {unstated}")


def check_response_v2(body: Mapping[str, Any], requested: Iterable[str]) -> None:
    """Raise EvidenceContractError unless `body` obeys response.v2 section 6 (producer)."""
    evidence, fields = body["field_evidence"], body["fields"]
    missing = sorted(set(requested) - set(evidence))
    if missing:
        raise EvidenceContractError(f"requested fields without an entry: {missing}")
    admitted = {name: e["value"] for name, e in evidence.items() if e["admitted"]}
    if admitted != dict(fields):
        raise EvidenceContractError("fields is not exactly the admitted entries")
    for name, entry in evidence.items():
        valued = entry["state"] in _VALUE_STATES
        if valued != ("value" in entry) or (not valued and entry["admitted"]):
            raise EvidenceContractError(f"{name}: value presence does not match {entry['state']}")
        if entry["state"] == "observed" and entry["admitted"]:
            raise EvidenceContractError(f"{name}: an observed value is never admitted")
    _check_named_inputs(evidence)
    if body["state"] == "failed" and fields:
        raise EvidenceContractError("a failed response admits nothing")
    if body["state"] != "completed" and body["proposals"]:
        raise EvidenceContractError("only a completed response proposes")
