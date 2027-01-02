<!-- L9_META
l9_schema: 1
origin: engine-specific
engine: enrichment
layer: [docs]
tags: [campaign, l9-domain-operationalization-01, lane, audit]
owner: engine-team
status: active
/L9_META -->

# Lane AUD-REC-SC1: record this campaign's two present auditors

Campaign: L9-DOMAIN-OPERATIONALIZATION-01. Assigned by the CTO, session_013kCcgPmHec9pBgZM9SFWv1, on 2027-01-02.

Brief-SHA256: cd1b7cea847f59192bbfcbed7bf9874a2251f09cc30cfc82c6022bbdc403c733

The CTO supplied this digest with the brief. The same lane adds the same two entries in Cognitive.Engine.Graphs,
Cursor-Governance and Enrichment.Inference.Engine, with one pull request in each.

## Objective

A builder may apply an auditor's commit only when `cto-grants.json` on main of the repository the commit is for names
that auditor, under the builder's own CTO. This repository has no record for this campaign,
so a builder could take in no auditor's test here.

## The record

The file is new and names these two auditors only. The `grants` list is empty, so the file grants no path. The new entries, in this order:

| Field | First | Second |
|---|---|---|
| `session` | `session_013kCcgLicpN93n12J2pjpyv` | `session_013kCcgMGSkP2qbLCXgANg4i` |
| `cto_session` | `session_013kCcgPmHec9pBgZM9SFWv1` | the same |
| `author` | `Claude <noreply@anthropic.com>` | the same |
| `brief_sha256` | `079a043ca78eb462be0658a992be68034e18c371265f67f9517b0664ec122df5` | `4dcb52c54cd75da77861b3974e583765ad0146b8721f81746441e3630514f050` |

The CTO supplied all values. The auditors do not write this file. The builder does not have the auditors' briefs, so it
did not recompute `brief_sha256`. The file follows Cursor-Governance `governance/cto-mode/schemas/cto-grants.schema.json`
(`l9.cto-grants/v1`).

## Acceptance criteria

- AC-1: the file passes the schema and Cursor-Governance `ops/scripts/validate_cto_grants.py --root <checkout>`.
- AC-2: the pull request changes only the two files under Write paths.
- AC-3: the merge starts no release and no deployment.

## What the merge starts

These workflows run on a push to main: `ci.yml`, `codeql.yml`, `compliance.yml`, `docker-build.yml`, `docs-sync.yml`
(because `docs/` changes), `gitguardian.yml`, `gitleaks.yml`, `l9-constitution-gate.yml`, `l9-contract-control.yml`,
`pr-pipeline.yml` and `supply-chain.yml`. None of them releases or deploys. As on every merge, `docker-build.yml`
publishes an image; of `docs/` it copies only `docs/contracts/`, which this change does not touch.

A release needs a new version in `pyproject.toml`, from which Core's release runner cuts a tag. The version stays
3.3.0, whose tag exists. A deployment needs `l9-release.yml`, which does not listen to main.

## Write paths

- `docs/campaigns/L9-DOMAIN-OPERATIONALIZATION-01/cto-grants.json`
- `docs/campaigns/L9-DOMAIN-OPERATIONALIZATION-01/lanes/AUD-REC-SC1.md`

## Not in this lane

Any path grant, any change to an existing entry, the schema or the validator, any other campaign's file, and the
branches of the audited pull requests.
