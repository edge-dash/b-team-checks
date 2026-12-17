# Releasing b-team-checks

## Versioning

- Ship **immutable** semantic version tags: `v1.2.0`, `v1.2.1`, etc. Never move or delete them.
- The floating tag **`v1`** stays at the **1.0** snapshot (do not move it). Callers that want hardening pin **`v1.2.0`** (or a full commit SHA).
- Update `CHANGELOG.md` before tagging.

## Cut a release

1. Merge changes to `main` and wait for CI green (unit tests + workflow lint on this repo).
2. From a clean `main` checkout: `git pull origin main`
3. Create the tag locally: `git tag -a v1.2.0 -m "v1.2.0"`
4. Push the tag once: `git push origin v1.2.0` (never force-push tags).
5. Publish notes: `gh release create v1.2.0 --notes-file RELEASE_NOTES.md` (or edit in the UI).

## What not to do

- Do not `git push --force` to `main`.
- Do not retag or delete published version tags (branch protection rulesets enforce this in production).
- Do not embed secrets in this public repo.

## Consumer pinning

```yaml
uses: edge-dash/b-team-checks/.github/workflows/test-integrity.yml@v1.2.1
```

Each reusable workflow needs explicit job `permissions` — see the **Caller permissions** table in `README.md` (first-red-guard requires `pull-requests: write`).

During report-only rollout, pass `report_only: true` so jobs succeed while findings are collected.