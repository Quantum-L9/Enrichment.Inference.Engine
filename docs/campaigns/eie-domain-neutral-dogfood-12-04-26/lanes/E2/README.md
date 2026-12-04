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
     "value": {"regex": "<one group>"} | {"text": true},
     "record_id": "<id>",
     "run_record": {"subject_repo": "<owner>/<name>", "sha256": "<64-hex>"}}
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
| Value | Taken only from the cited bytes: a regex with exactly one group that matches exactly once, or the cited text stripped. It is never computed, normalized or defaulted. |
| Output shape | Exactly `{field, value, source_kind, source_ref}`. The extractor never states `confidence`, `unit` or `observed_at`, and never chooses them. |
| One subject per file | Request v2.1 observations sit under a request's subject, so each manifest subject gets its own file. |
| Sources are never merged | Each source becomes its own observation. Citing the same `(subject, field, source_ref)` twice is refused, so one source cannot count as two (A5). |
| `l9.executed.ci` (C3, A12) | The run record is cited whole from a pinned repository. Its sha256 must equal the manifest's, `run_id` must be present, `conclusion` must be `"success"`, and `head_sha` must equal the frozen revision of `subject_repo`. Otherwise the entry is refused. |
| `l9.observed.topology` | `record_id` must appear in the cited bytes. `record_sha256` is the `sha256` of the cited lines. |
| `l9.demonstrated.runtime` | Refused. No offline witness exists, and EIE, not the extractor, reports the class as having no evidence. |
| Field table | `FIELDS` in `extract.py`: `declared_ref`, `implemented_ref`, `ci_witness_revision`, `runtime_witness`. These are **provisional**, taken from the ROADMAP E1 row, and are frozen once E1 publishes the `l9-org-eie` cartridge. Inferred cartridge fields are not in the table and are refused. |

## Acceptance coverage

`tests/unit/test_l9_dogfood_extract.py` covers A2 (byte-identical runs, SHA256SUMS, order and drift independence), A3 (every ref resolves at its pinned revision, and tampering is detected), A4 (no socket, no transport or `app` import, git without remote protocols), A5, A11 (field table plus a grep test for conclusion tokens in the extractor and fixtures), A12, and C5 (every line is accepted by the request v2.1 observation validator).
