# Answer to the Gate CTO: `L9_GATE_SIGNING_KEY_IDS` in EIE (2026-12-01)

Question (from the Gate CTO via the master): exact semantics of
`L9_GATE_SIGNING_KEY_IDS`; is a symmetric/HMAC key refused; what happens at
startup when it is unset, per environment? Gate's live docker rail shows EIE
exiting at startup without it.

Read on EIE `main` `fcfdfd3`.

## Semantics

- Setting: `Settings.l9_gate_signing_key_ids: str = ""`
  (`app/core/config.py:105`), env `L9_GATE_SIGNING_KEY_IDS`; passed to
  `install_gate_only_ingress` at import (`app/main.py:499-503`).
- Format: comma-separated Gate key ids; whitespace around each id is stripped,
  empty entries ignored (`app/middleware/gate_ingress.py:80`,
  `resolve_gate_key_binding`).
- Effect when set: on `POST /v1/execute`, a packet whose
  `security.signing_key_id` is not in the set is refused with 403
  (`gate_ingress.py:44-47`).
- HMAC: refused only in `staging` and `prod`, and only when the key ids are
  set: a packet with `signature_algorithm == "hmac-sha256"` is refused there
  ("Gate must sign with ed25519", `gate_ingress.py:48-50`). In `local`, `dev`,
  `test` an HMAC Gate signature is accepted.
- The environment is `config.environment`, from `L9_ENVIRONMENT`
  (`TRUST_REQUIRED_ENVIRONMENTS = {"staging", "prod"}`, `gate_ingress.py:26`).

## Startup when unset

- `staging` / `prod`: `resolve_gate_key_binding` raises `RuntimeError`
  ("L9_GATE_SIGNING_KEY_IDS is required in staging/prod (GATE-KEY-01)…") at
  import, before the server accepts connections (`gate_ingress.py:81-89`). The
  process exits. Separately, `L9_ENFORCE_GATE_ONLY_INGRESS` off in
  staging/prod also refuses startup (`gate_ingress.py:155-160`).
- Any other environment: a warning `gate_signing_key_binding_unset` is logged
  and only the Gate claim checks run (`gate_ingress.py:90-91`).

## Findings

1. No EIE deployment file sets `L9_GATE_SIGNING_KEY_IDS`: the helm values and
   kustomize base set `L9_ENVIRONMENT` to `staging`/`prod` but carry no key ids
   (`.env.example:116` leaves it blank). Every staging/prod deployment from
   these files exits at startup, which matches Gate's rail. Fix: add the Gate
   key ids (ed25519, per DG4a / the infra-signing lane) to the staging/prod
   overlays — protected `infra/k8s/**`, so it joins the held infra/signing lane
   ([`infra-signing.md`](infra-signing.md)); no secret is involved (key ids
   only).
2. Stale comment: `app/core/config.py:101-104` says unset in staging/prod is
   "logged at error level"; the code refuses startup. Proposed docs-only fix in
   a small lane.
