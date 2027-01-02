# Lane EIE-677-PRIVATE-APPROVAL (campaign L9-DOMAIN-OPERATIONALIZATION-01)

Brief-SHA256: e3c2d2a8490575db4e068175ecf2a2df78e1714119c328a6e76cfd292a0d4e8e

- Repository: Quantum-L9/Enrichment.Inference.Engine (public). Base: `main` at
  `448441ddc7d1a904e7d862e05d02316f34490990` (2027-01-02).
- Corrects the packet and the runbook of #685, which ask for a full name in a public comment.

## Objective

The operator can approve the `l9-ops` cartridge 0.4.0 without a name in this public repository. Name
and exact words lie in the organization's private record of approvals. Here stand only "the operator",
the reference of that record and its digest.

## What the check demanded before this lane

`publish` takes any text that is not blank as reviewer and as reference
(`app/services/domain_spec_workflow.py`, `_identity`). "Named" stands only in the help text and the
documents. So "the operator" passed already, but it also passed with any reference, and then nobody
could find out who approved what. That is weaker than a name.

The purpose of the two fields: to answer later who approved these bytes, and where that is written.

## Acceptance criteria

1. With the reviewer "the operator", `publish` demands a reference of this form and refuses any other,
   before it writes a file or a database row:
   `release-approval:<record>@<commit, 40 hex digits> sha256:<digest of the record, 64 hex digits>`.
   The commit is part of it because such records are continued later, for example with a receipt. The
   digest holds for the record as it was at that commit.
2. Nothing else changes: a named reviewer passes as before, a publication without reviewer or reference
   is refused, the digest binds the exact bytes, and what is published for PlasticOS stays valid
   without a change.
3. The documents say what the public code checks by itself and what only a person with access to the
   record can check. They ask for no name.
4. The rehearsal is repeated in a throwaway copy with marked, invented values.
5. No test is skipped, weakened or removed.

A second pull request, a draft, holds the changed expectations of the four tests that state that
`l9-ops` is not published. It is merged only together with the publication.

## What the code cannot check

- Whether the record exists, holds the operator's words, and names this cartridge's digest.
- Who runs the command. An agent could type "the operator" or a person's name, before this lane and
  after it. The rule that an agent never approves is kept by people: the record quotes the operator's
  message with its time and event, and whoever merges the publication compares it.

Of the nine receipts for PlasticOS, six name an agent or CTO session as the reviewer and a decision as the
reference. The command accepted that and still does: this lane leaves it as it is, because refusing it
would change how PlasticOS is published. Whether it shall be refused is a question for the CTO.

## Result

- `tests/integration/test_private_approval_reference.py` holds criteria 1 and 2. The existing publication,
  reader and workflow tests pass unchanged; no expectation was changed.
- Rehearsal in a throwaway clone with an invented, marked record: a free reference and a wrong digest are
  refused and nothing is written; the publication and its repetition give the same receipt; it reads back
  with the right digest; the 21 files of PlasticOS are unchanged.
