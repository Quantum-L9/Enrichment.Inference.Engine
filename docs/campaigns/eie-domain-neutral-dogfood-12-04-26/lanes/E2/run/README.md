# E2 frozen run

The unchanged extractor from #553 (`extract.py` at `49d86904`) run once over the frozen revisions, under `CTO ASSIGN E2-FROZEN-RUN`. Every observation states only what its cited bytes state (C1). This run contains no classification, staleness or dependency conclusion; those belong to EIE qualification and inference.

| File | Content |
|---|---|
| [`manifest.json`](manifest.json) | Pinned revisions and the cited sources |
| [`observations/`](observations/) | One `<subject>.observations.jsonl` per subject, plus `SHA256SUMS` |
| [`run_record.json`](run_record.json) | Consumer `head_sha`, every input revision, the S2c extract revision, and the sha256 of the extractor, the manifest and `SHA256SUMS` |

## Subjects

A subject id is `<consumer>.<consumer revision>.<provider>.<provider revision>`, using 8-character prefixes of the revisions in `run_record.json`.

| Subject | `declared_ref` | `implemented_ref` | `ci_witness_revision` | `runtime_witness` |
|---|---|---|---|---|
| `eie.856901f8.gate.1b599afb` | 2 (`l9.declared.contract`) | 2 (`l9.configured.ci`) | 0 | 0 |
| `gate.1b599afb.eie.856901f8` | 1 (`l9.declared.contract`) | 1 (`l9.configured.ci`) | 0 | 0 |

Zero observations for a field or a subject means the extractor cited no source for it. It is never evidence that something is absent (A7).

## Acquisition gaps

These sources were read but could not become observations with the extractor at `49d86904`. They are reported, not patched:

1. **`l9.executed.ci`.** No frozen run record exists in any pinned repository. Obtaining one needs a read of the GitHub API, and this run fetched nothing beyond the pinned git objects. The extractor also requires a record with `repository`, `run_id`, `conclusion` and `head_sha`, which a raw GitHub check-run object does not carry in that shape.
2. **`l9.observed.topology` (S2c extract).** S2c records are identified by `repository_id` or `edge_id`, not `record_id`. Their `record_sha256` is the sha256 of the canonical JSON of the record, not of the line bytes. The extractor's topology class cannot cite them as the brief requires (by `record_id` and `record_sha256`).
3. **Statements without a ref.** The E1 fields are refs and revisions. A source that names a repository but states no ref of it (for example a registry entry or a prose mention) has no field.
4. **Commit metadata.** The extractor reads file blobs at a revision. A commit message is not citable.

## Replay

```bash
python3 ../extract.py verify --out observations \
  --clone Quantum-L9/Enrichment.Inference.Engine=<clone> \
  --clone Quantum-L9/Constellation.Gate=<clone> ...
```

Each clone must contain the pinned commit. Two runs of `extract` over the same inputs produced byte-identical output.
