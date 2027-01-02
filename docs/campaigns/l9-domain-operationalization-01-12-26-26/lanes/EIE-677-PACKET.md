# Lane EIE-677-PACKET (campaign L9-DOMAIN-OPERATIONALIZATION-01)

Brief-SHA256: 3951ca1bdf21349fb3350e7a8fc319f7757f0e68497e4788fa52f9cd873e4a79

- Repository: Quantum-L9/Enrichment.Inference.Engine. Base: `main` at
  `fd1a2283d8d1b004286cf418ec7a21903f695958` (2027-01-02).
- Documents only. Nothing is published, released, deployed or paid for.

## Objective

The operator can decide on publishing the `l9-ops` cartridge 0.4.0 (issue #677) in five
minutes, and then finish it with one prepared command.

## Acceptance criteria

1. The review packet names exactly what is published, each value read again from `main`, and
   which sentences depend on the open answer about CEG 2.10.0.
2. One page in plain words: what becomes possible, what the cartridge can and cannot do, the
   highest cost, what can go wrong, how to take it back, and what happens without a decision.
3. What the operator has to give. Everything else is filled in: machine, store, secrets by name.
4. The command is run to the last step before publication against a temporary store, with
   values marked as invented, and the packet holds the result.
5. What follows afterwards, in order, and that none of it is approved.
6. Nothing is recorded as approved or reviewed that is not.

## How each criterion is met

| Criterion | Where | Evidence |
|---|---|---|
| 1 | Packet, "What exactly is published" and "The open answer about CEG" | Both digests computed again at the base. CEG's own file has the same digest at its `main` (`9686f1d0`) and at its tag `v2.10.0`. |
| 2 | Packet, "On one page" | Read in the code: `observation_premises.py`, `convergence_controller.py`, `build_domain_spec_registry`. |
| 3 | Packet, "What you have to give" and "The command" | The command ran with an empty environment (`env -i`), so it needs no variable and no secret. |
| 4 | Packet, "The rehearsal" | Run on 2027-01-02 in a throwaway copy. |
| 5 | Packet, "What follows afterwards" | `.l9/deployment.yaml` keeps the first setting `false`. |
| 6 | Packet, first line | The packet has no reviewer and no approval reference. |

## Findings

- **The real store is the folder `domains/` of this repository.** The production image copies it
  (`Dockerfile.prod`), and the deployment contract mounts no other store. The older documents
  said only `<store>`. So publishing is a pull request with the files the command writes.
- **That pull request would fail four tests today.** They state that `l9-ops` is not published.
  The packet names them. Changing them is code and not part of this lane.
- **`rollback` cannot undo a first publication:** there is no earlier revision to go back to.
  The packet names the ways that work.
- The cartridge is compatible with the CEG pack on either answer: `check_compatibility` gives
  `pass` against 0.12.0 and against 0.8.0-reviewed.

## Limits

The packet rests on the repositories, not on the running systems. Which CEG release is live, and
whether a caller already has a key at the gateway, was not read there.
