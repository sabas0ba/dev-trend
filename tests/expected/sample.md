# dev-trend sample-user/\* 2026-08-10 .. 2026-10-05

```mermaid
gantt
    title dev-trend sample-user/* 2026-08-10 .. 2026-10-05
    dateFormat YYYY-MM-DD
    axisFormat %m-%d
    section vrc_sabatools
    feat/mesh-utils PR12 merged :done, 2026-08-10, 13d
    exp/gpu-skin branch :2026-08-18, 13d
    fix/bone-rename PR13 merged :done, 2026-08-24, 3d
    feat/world-bake PR15 open :active, 2026-09-14, 20d
    section texloom
    feat/noise-fbm PR4 merged :done, 2026-08-31, 11d
    feat/export-png PR5 closed :crit, 2026-09-08, 5d
    feat/tiling PR7 open :active, 2026-09-24, 11d
    exp/scratch local :2026-09-28, 5d
```

## weekly commits

### vrc\_sabatools (61)

```mermaid
xychart-beta
    title "vrc_sabatools"
    x-axis [W33, W34, W35, W36, W37, W38, W39, W40, W41]
    y-axis "commits" 0 --> 14
    bar [9, 14, 6, 2, 1, 7, 11, 8, 3]
```

### texloom (43)

```mermaid
xychart-beta
    title "texloom"
    x-axis [W33, W34, W35, W36, W37, W38, W39, W40, W41]
    y-axis "commits" 0 --> 12
    bar [0, 0, 1, 12, 9, 2, 5, 10, 4]
```

## items

- **feat/mesh-utils** PR12 merged 08-10 .. 08-22, 3 commits  +364 -16
  - title: Mesh utility window
  - types: feat 2, test 1 \| paths: Editor/Mesh, Tests \| comments 3 \| review APPROVED \| ahead 0 / behind 0
- **exp/gpu-skin** branch 08-18 .. 08-30, 3 commits  +490 -35
  - types: other 3 \| paths: Runtime/Skinning \| ahead 3 / behind 25
- **fix/bone-rename** PR13 merged 08-24 .. 08-26, 1 commit  +14 -9
  - title: Keep bone names on duplicate
  - types: fix 1 \| paths: Editor/Armature \| comments 1 \| review APPROVED \| ahead 0 / behind 0
- **feat/world-bake** PR15 open 09-14 .. 10-03, 7 commits  +412 -88
  - title: World bake profile
  - types: feat 4, docs 1, fix 1, refactor 1 \| paths: Editor/Bake, Docs \| comments 5 \| review REVIEW\_REQUIRED \| ahead 7 / behind 2
  - 開発: ワールド用ライトベイク設定の一括適用を追加。Editor/Bake 配下が中心。
  - 議論: 既存設定を上書きするかの扱いが未決。dry-run 追加の提案あり (コメント 5 件)。
- **feat/noise-fbm** PR4 merged 08-31 .. 09-10, 3 commits  +253 -13
  - title: FBM noise node
  - types: feat 2, fix 1 \| paths: src/noise, tests \| comments 2 \| review APPROVED \| ahead 0 / behind 0
- **feat/export-png** PR5 closed 09-08 .. 09-12, 2 commits  +175 -5
  - title: PNG exporter
  - types: feat 2 \| paths: src/export \| comments 4 \| review CHANGES\_REQUESTED \| ahead 2 / behind 14
- **feat/tiling** PR7 open 09-24 .. 10-04, 5 commits  +300 -25  (2 unpushed)
  - title: Tileable noise
  - types: feat 3, fix 1, test 1 \| paths: src/tiling, tests \| comments 5 \| ahead 5 / behind 2
  - 開発: タイリング可能なノイズ出力を追加。src/tiling 配下が中心。
  - 議論: 境界の補間方式が未決。
- **exp/scratch** local 09-28 .. 10-02, 2 commits  +30 -20  (2 unpushed)
  - types: other 2 \| paths: src/scratch \| ahead 2 / behind 0
