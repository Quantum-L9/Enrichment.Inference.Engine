# Lane E2: deterministic specialist-evidence extractor

[`extract.py`](extract.py) reads pinned local git clones and a declarative source manifest. It emits request v2.1 `observations` (`app/engines/converge_request_v2.py:48,290-334`) as canonical, sorted JSONL with a `SHA256SUMS`.

**Phase status:** independent portion only. The extractor is built and tested on synthetic fixtures ([`tests/fixtures/l9_dogfood_extract/`](../../../../../tests/fixtures/l9_dogfood_extract/)). It has **not** been run against the frozen clones, and no real output is committed here. That run waits for `CTO ASSIGN E2-FROZEN-RUN`, which follows the verifier's commitment ([`../VERIFY/PREREG.md`](../VERIFY/PREREG.md) Phase V1).

## Usage

```bash
python extract.py extract --manifest manifest.json \
  --clone Quantum-L9/Constellation.Gate=/path/to/gate ... --out out/
python extract.py verify --out out/ --clone Quantum-L9/Constellation.Gate=/path/to/gate ...
```

`extract` writes `<subject>.observations.jsonl` for each manifest subject, plus `SHA256SUMS` (`<sha256>  <file>`, sorted by name). `--out` must be new or empty, so no file from an earlier run survives. If any manifest entry is refused, it exits 1 and writes nothing. `verify` checks `SHA256SUMS`, checks that every line is canonical, and re-resolves every `source_ref`.

## Manifest (`eie.l9-dogfood.source-manifest/v1`)

```json
{
  "schema": "eie.l9-dogfood.source-manifest/v1",
  "repositories": {"<owner>/<name>": "<40-hex frozen revision>"},
  "sources": [
    {"subject": "<id>", "field": "<field table>", "source_kind": "<class>",
     "repo": "<owner>/<name>", "path": "<path>", "lines": [start, end],
     "value": {"regex": "<one group>"},
     "record_id": "<id>",
     "run_record": {"workflow_repo": "<owner>/<name>", "sha256": "<64-hex>"}}
  ]
}
```

`record_id` is required for `l9.observed.topology` and allowed only there. `run_record` is required for `l9.executed.ci` and allowed only there.

## Decisions (lane-local)

| Decision | Choice |
|---|---|
| Byte source | `git cat-file blob <revision>:<path>` from the local object store. The working tree is never read, so a clone that drifts past its pin does not change the output. Git runs with `protocol.allow=never`, `GIT_TERMINAL_PROMPT=0` and `GIT_NO_LAZY_FETCH=1`. |
| `source_ref` grammar (frozen) | `<repo>@<40-hex>:<path>#L<a>-L<b>;sha256=<64-hex>[;record_id=…][;run_id=…;conclusion=success;head_sha=<40-hex>]` |
| Hashed bytes | Lines a..b inclusive, split on `\n` only, each line with its terminating `\n`. The last line of a file without a trailing newline has none. |
| Value | Taken only from the cited bytes: a regex with exactly one group that matches exactly once. The captured value must be a single token, the ref or revision as stated. A whole source line is never a value (C1, A11). It is never computed, normalized or defaulted. |
| Output shape | Exactly `{field, value, source_kind, source_ref}`. The extractor never states `confidence`, `unit` or `observed_at`, and never chooses them. |
| One subject per file | Request v2.1 observations sit under a request's subject, so each manifest subject gets its own file. |
| Sources are never merged | Each source becomes its own observation. For one subject and field, two citations of the same blob (repository, revision, path) with overlapping line spans are refused, so one source cannot count as two (A5). Disjoint spans of one blob are separate statements. |
| `l9.executed.ci` (C3, A12) | The run record is cited whole from a pinned repository. Its sha256 must equal the manifest's, and `run_id` must be present. `conclusion` must be `"success"`. `repository` must equal `run_record.workflow_repo`, the repository whose workflow ran: the consumer whose CI was executed. `head_sha` must equal that repository's frozen revision. Otherwise the entry is refused. The value is the provider revision the record states the run executed against. |
| `l9.observed.topology` | `record_id` must name exactly one whole cited record. When every cited line is a JSON object, one record's `record_id` must equal it. Otherwise it must occur exactly once with no identifier character on either side, so a prefix or suffix of another id is refused (A3). `record_sha256` is the `sha256` of the cited lines. |
| `l9.demonstrated.runtime` | Refused. No offline witness exists, and EIE, not the extractor, reports the class as having no evidence. |
| Field table | `FIELD_KINDS` in `extract.py` names, for each field, the authority classes that may state it. The names follow E1's `l9-org-eie` spec (EIE #551) and stay provisional until it merges. Inferred cartridge fields are not in the table and are refused. |

## Field table

| Field | Classes that may state it |
|---|---|
| `declared_ref` | `l9.declared.contract`, `l9.observed.topology` |
| `implemented_ref` | `l9.implemented.code`, `l9.configured.ci` (a workflow's peer-checkout pin is a configuration pin), `l9.observed.topology` |
| `ci_witness_revision` | `l9.executed.ci` only. CI configuration is never its evidence (C3). |
| `runtime_witness` | none. Runtime has no offline witness, so no other class may stand in for one (A7). |

## Acceptance coverage

`tests/unit/test_l9_dogfood_extract.py` covers A2 (byte-identical runs, SHA256SUMS, order and drift independence), A3 (every ref resolves at its pinned revision, and tampering is detected), A4 (no socket, no transport or `app` import, git without remote protocols), A5 (overlapping spans), A7 (`runtime_witness` never stated), A11 (field table, single-token values plus a grep test for conclusion tokens in the extractor and fixtures), A12, and C5 (every line is accepted by the request v2.1 observation validator).
