# sample-user/texloom/pr-7

- repository: sample-user/texloom (default branch: main)
- branch: feat/tiling
- state: open
- period: 2026-09-24 .. 2026-09-30
- sources: github
- head: 0000000000000000000000000000000000000703
- ahead / behind: 3 / 1
- pull request: #7 (Tileable noise)
- created: 2026-09-25T07:00:00+00:00
- review decision: CHANGES_REQUESTED
- comments: 3

## Extract

- commit types: feat 2, fix 1
- top paths: src/tiling, tests
- commits: 3, +204 -23

## Commits

- 2026-09-24 0000000 +120 -8

```text
feat: tileable noise output
```

- 2026-09-27 0000000 +66 -4

```text
feat(tiling): seam blending
```

- 2026-09-30 0000000 +18 -11

```text
fix: boundary interpolation
```

## Pull request body

```text
Adds tileable output.

Closes #12
```

## Comments and reviews

- 2026-10-01T10:00:00+00:00 issue by bob

```text
Should seams blend linearly?
```

- 2026-10-02T10:00:00+00:00 issue by alice

```text
Undecided; see #12.
```

- 2026-10-03T10:00:00+00:00 review by bob

```text
This loop can overflow at the edge.
```

- 2026-10-03T11:00:00+00:00 review_summary COMMENTED by carol

```text
Looks fine so far.
```

## Linked issues

- #12: Seams visible on tiled output

```text
Repro: tile 2x2 and look at the border.
```
