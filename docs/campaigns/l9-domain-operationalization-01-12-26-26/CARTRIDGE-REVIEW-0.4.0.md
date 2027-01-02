# Review packet: EIE cartridge `l9-ops` 0.4.0

**Not approved and not reviewed yet.** An agent prepared this packet. That is not a review.
It is for the decision in issue #677. State of 2027-01-02, `main` at `fd1a2283`.

**The question:** may EIE serve exactly this file as the L9 domain, in staging and then in
production?

**Words used here.** *EIE* is the service that completes and checks records. A *cartridge* is the
file that tells EIE which facts a domain has and which conclusions it may draw. *Publishing* puts
that file, with the reference of its approval, where the next EIE release takes it from.
*CEG* is the service that keeps the graph of these records; its counterpart to the cartridge is
called a *pack*. A *digest* (sha256) is a fingerprint: it changes with every changed character.

## On one page

**What becomes possible.** A caller can send EIE what is known about one repository of the
organization and get an ordered answer back: each fact with its source, contradictions marked, and
what is unknown named as unknown.

**What it can do.** It takes six statements about a repository: its revision, the packet they come
from, how many capabilities it provides and of which kinds, how many repositories it depends on, and
how many depend on it. From these it draws eight simple yes conclusions, for example "provides a
command" or "depends on others, and others depend on it". Each conclusion names its rule and source.

**What it cannot do.** It finds nothing by itself: what the caller does not send stays unknown. It
never concludes "no". It says nothing about health, risk or readiness. It writes nothing into CEG,
because that is switched off in the deployment contract. It holds no person, no secret and no named
repository.

**What it costs at most.** Publishing costs nothing. Afterwards it depends on two settings
(see "What follows afterwards"):

- With both set, a request that carries its facts calls no paid provider.
- Without them, every request starts a paid search that cannot know the answer. The same holds for a
  request without facts, even with both set.
- One such request is planned for at most 50,000 tokens. By EIE's own rate that is about 1.5 US cents.
  The provider's fee per search comes on top; EIE's estimate does not hold it. No limit was found in
  EIE on how many such requests come in a day.

**What can go wrong.**

- The release goes out without the two settings. Then requests cost money and bring nothing.
- The first setting is on and the second is missing. Then paid research for PlasticOS, the plastics
  domain EIE serves today, stops. That is why both belong together.
- The `l9-ops` file gets damaged. EIE then refuses it, and PlasticOS goes on.

**How to take it back.** Before a release: close or revert the pull request. After a release: go back
to the EIE release before it, or revert and release again. The command `rollback` does not help here,
because a first publication has no earlier version. Switching the settings off does not take it back
either: it makes the requests paid.

**If nobody decides.** Nothing changes and nothing costs. EIE goes on refusing requests for `l9-ops`.
PlasticOS is not affected.

## What exactly is published

| | |
|---|---|
| Cartridge | `l9-ops` 0.4.0 |
| File | `tests/fixtures/cartridges/l9-ops/spec.yaml`, published unchanged |
| Digest | `3988f314…e9cc2bc`; the full value stands in the approval text and in the command |
| Paired with CEG pack | `l9-ops` 0.12.0, vendored by #680 as `0.12.0-proposed`, sha256 `ee6a887c9be63c4edd2fb9963a327d4b6f1af2fd436b6d8ccd29ee90700d67b1` |
| Replaces | nothing: no `l9-ops` cartridge has been published |

CEG prepared the same pack for its release under the name `0.12.0-reviewed`, sha256 `55b6369d…`.
CEG's own packet says that only the version and one comment differ.

### The open answer about CEG

On 2027-01-02 the pack was approved for CEG 2.10.0 (Cognitive.Engine.Graphs #995), so the
column "If yes" holds once that release is live. **This decision does not have to wait for it,** because
EIE sends nothing to CEG. Only these points depend on it:

| | If yes | If no |
|---|---|---|
| The row "Paired with CEG pack" | It names the pack CEG serves | CEG keeps 0.8.0-reviewed, and the row names a pack that is not live |
| The pairing | Checked: compatible | Checked against 0.8.0-reviewed too: compatible |
| What CEG can say beside EIE's answer | Whether each fact still holds | Not that |
| Cartridge, digest, command | The same | The same |

If EIE is ever to write to CEG, the pair has to be checked again with the pack that is live then.

## What you have to give

**No name belongs in this public repository.** You give your approval in the organization's private
record of approvals. Here stand only "the operator", the reference of that record and its digest.

1. **Your approval, in your own words,** after you have read the file. An agent cannot give it. It has to
   name the cartridge, this digest and where it may run, for example:

```text
I have personally reviewed the EIE cartridge l9-ops 0.4.0, sha256
3988f3148c9644bdffc30fb5c22bd2a4eb95811c61d7a68a4dd3c63d3e9cc2bc.
I approve these exact bytes for staging, then production.
```

2. Nothing else. Whoever keeps the records writes your words down there, unchanged, with your name, the
   time and the message they come from. From that record comes the reference for the command:

```text
release-approval:<name of the record>@<commit that holds it> sha256:<digest of the record at that commit>
```

The commit stands there because a record is continued later. The digest then still proves what it said
when it was used.

**What is checked, and by whom:**

| Question | Who can check it |
|---|---|
| Is a reviewer and a reference given, and has the reference this form? | the command; it refuses anything else |
| Are the published bytes the ones with the approved digest? | the command, and EIE each time it reads the file |
| Was the record changed afterwards? | anyone with access to the record: read it at that commit and compare the digest |
| Does the record hold the operator's words, and do they name this digest? | only a person with access to the record |
| Did the operator really say it? | only a person with access, through the message that the record names |

The command cannot know who types it. So before the pull request with the publication is merged, a second
person or session with access compares record, commit and both digests.

What to look at when reading the file: do the eight conclusions follow from the statements, and is
anything in it that should not be public?

## The command

- **Where:** in a clone of this repository, on any computer with Python 3.12, on a new branch from
  `main`, after `make setup`. Not on a server.
- **The real store** is the folder `domains/` in that clone. The release image is built from it.
- **Secrets for the command:** none. To push the branch you need your usual access to GitHub.

```bash
.venv/bin/python -m scripts.domain_spec_operator publish \
  --root domains \
  --tenant l9-ops \
  --spec tests/fixtures/cartridges/l9-ops/spec.yaml \
  --reviewed-input-sha256 3988f3148c9644bdffc30fb5c22bd2a4eb95811c61d7a68a4dd3c63d3e9cc2bc \
  --reviewed-by "the operator" \
  --approval-ref "release-approval:<record>@<commit> sha256:<digest of the record>"
```

It writes the folder `domains/l9-ops/`. That folder goes into a pull request. Before it is merged and
released, nothing is served.

**One thing is still missing.** That pull request would fail four tests today, because they state that
`l9-ops` is not published:

- `tests/contracts/test_l9_ops_cartridge.py`: `test_cartridge_is_a_test_fixture_only` and
  `test_the_reviewed_bytes_publish_beside_plasticos_and_leave_it_unchanged`
- `tests/contracts/test_plasticos_publication.py`: `test_prod_node_with_the_published_spec_is_ready`
- `tests/unit/test_l9_ops_observation_requests.py`: `test_plasticos_is_untouched_by_the_fixture_root`

They need a small change before or together with the publication. You can review and approve now; only
the merge waits for it.

## The rehearsal

Run on 2027-01-02 in throwaway copies of this repository, and again after the command learned to take a
private record. The values were invented and marked: reviewer `the operator`, record
`REHEARSAL-ONLY-NOT-AN-APPROVAL`, a commit of zeros and a digest of zeros. Nothing of it is in this
repository.

| Step | Result |
|---|---|
| The command above, with no secret or setting in the environment | Exit 0, `"status": "published_local_store_only"`, version 0.4.0 |
| Reading it back with `show-effective` | `"status": "effective_published_revision"`, the same digest |
| The files of PlasticOS, before and after | Unchanged, all 21 |
| The command with a wrong digest | Refused, exit 2 |
| The command with a reference that is no private record | Refused, exit 2, nothing written |
| `rollback` with no earlier `l9-ops` version | Refused, exit 2 |
| Unit and contract tests with `domains/l9-ops/` in place | The four tests above fail. Two more failed only because the copy is no Git repository. All others pass |

Also checked by existing tests: EIE's own validator accepts the file, and the 14 invented example
requests call no provider when premises are on for `l9-ops`. None of this is a live result.

## What follows afterwards

**None of these steps is approved.** Each needs its own decision.

1. **Both settings together,** in `.l9/deployment.yaml`: `L9_OBSERVATION_PREMISES_ENABLED` from `false`
   to `true`. `L9_OBSERVATION_PREMISES_TENANTS=l9-ops` already stands there and must stay.
2. **An EIE release** that holds the published file and both settings, first to staging, then to
   production. Never the file without the settings.
3. **A caller.** Two callers are written for exactly this version: `ops/autonomy/eie_intelligence.py`
   in Cursor-Governance and the organization's operations server. Both ask for one pass and send facts.
   A caller needs a key at the gateway (`OPERATOR-DECISIONS-2026-12-31.md`, D2).
