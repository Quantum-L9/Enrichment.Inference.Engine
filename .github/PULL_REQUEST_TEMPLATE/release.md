## Release

Version: `vX.Y.Z` (previous: `vX.Y.Z`)
Bump rationale: patch / minor / major — because

## Changelog

### Added
### Changed
### Fixed
### Removed or deprecated
### Breaking

## Risk

- [ ] Low — patch, no interface change
- [ ] Medium — minor, additive interface change
- [ ] High — breaking change or migration required

Downstream consumers affected:
Rollback tag: `vX.Y.Z`

## Evidence

```
$ pytest -q
$ ruff check . && pyright
```

CI run:

## Gates

- [ ] Version bumped in every manifest (pyproject / package.json / chart / action.yml)
- [ ] CHANGELOG.md updated and dated
- [ ] Full CI green on the release branch
- [ ] Upgrade or migration notes written for every breaking change
- [ ] Artifacts build reproducibly (wheel, image digest, tag)
- [ ] Docs and README reflect the new behavior
- [ ] Consumers notified or bump PRs opened
- [ ] No EIE release that serves cartridge 0.6.6 goes to production before every production consumer that pins a cartridge version accepts 0.6.6.
- [ ] Before the EIE and CEG pair with cartridge 0.6.6 is released: an explicitly identified authorized human has reviewed both candidates as exact bytes, as `docs/runbooks/native-domain-pair-release.md` requires. The receipt names an AI session and does not meet that; merging does not waive it.
- [ ] Before a release first serves cartridge 0.6.6 in production: the graph writes still queued in `graph_sync_intents`, held ones included, are delivered while cartridge 0.6.5 is served
- [ ] When that release goes live: the production consumer changes its two matching settings at the same moment

## Reviewer focus

## Changes by intent

**Added**
**Modified**
**Deleted**

## Files touched

<!-- FILES-TOUCHED:START -->
_pending — the bot fills this in on push_
<!-- FILES-TOUCHED:END -->
