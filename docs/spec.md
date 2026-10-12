# 仕様

本ページは dev-trend の確定仕様である。フィールド名、コマンド名、引数名のうち「案」と記したものは実装時に調整してよい。変更した場合は本ページに反映する。

## 範囲

- 対象指定: リポジトリ、ユーザ、organization 単位
- 実行形態: 単一 CLI。GitHub Actions による定期生成と GitHub Pages での公開、および手元での実行の両方に対応する
- 出力形式: HTML (主)、ASCII、Mermaid

非目標:

- LLM への接続をツール本体に持たせない
- 初期範囲では private リポジトリを GitHub API の対象に含めない
- 長期 branch の区間別要約は初期範囲に含めない

## データソース

| データソース | 取得できる情報 | スイムレーン | 要約 |
|---|---|---|---|
| GitHub API | branch、コミット、PR、レビュー、コメント、Issue | branch / PR 単位 | 開発内容と議論内容 |
| ローカル clone | branch、コミット、diffstat (未 push 分を含む) | branch 単位 | 開発内容のみ |

collector はデータソースごとの実装を持ち、共通の正規化 JSON を出力する。prepare と render はデータソースを区別しない。

GitHub API は REST を基本とする。PR ごとのレビューとコメントの取得量が増える段階で GraphQL への切り替え可否を再評価し、対象リポジトリ数に対するレート制限の見積もりを本ページに記す。

### branch の期間

- git は branch の作成時刻を保持しない。開始点は default branch との merge-base 以降の最初のコミットで近似する
- マージ後に削除された branch は、PR の headRefName と PR 内コミットから復元する。squash merge の場合も PR 側のコミットを使う
- PR を経ずに削除された branch と ahead/behind の過去推移は API から復元できない。スナップショット蓄積でのみ追跡する

### 併用時の統合

- remote の URL でリポジトリを同定し、branch 名と先頭コミットの SHA で項目を突き合わせる
- 一致した項目は GitHub 側の PR 情報とローカル側のコミット情報を統合する。ローカルが進んでいる分は未 push のコミットとして区別する
- ローカルにしかない branch は「ローカルのみ」として扱う
- ローカル clone の読み取りは git の参照系コマンドに限る。fetch、checkout など refs と作業ツリーを変更する操作は行わない

### スナップショット蓄積

設定で有効化する。

- 無効時: 実行のたびに API から復元できる範囲で図を作る。状態を持たない
- 有効時: 実行ごとの正規化 JSON を data ブランチに保存し、collect が過去分を読み込んで統合する。ahead/behind の推移と PR なし branch の履歴が加わる
- 保持: 週次 1 件、52 週。超過分は collect 時に削除する

## 正規化 JSON

基本単位は、スイムレーンの 1 行に対応する「項目」(branch または PR) である。PR と議論に関するフィールドは任意とし、取得元を項目ごとに記録する。

```json
{
  "schema_version": 1,
  "generated_at": "2026-10-05T00:00:00Z",
  "range": {"start": "2026-08-10", "end": "2026-10-05"},
  "repos": [
    {
      "id": "sample-user/texloom",
      "default_branch": "main",
      "weekly_commits": [{"week": "2026-08-31", "count": 12}],
      "items": [
        {
          "key": "sample-user/texloom/pr-7",
          "branch": "feat/tiling",
          "sources": ["github", "local"],
          "state": "open",
          "start": "2026-09-24",
          "end": "2026-10-04",
          "head_sha": "<40 桁>",
          "commits": [
            {"sha": "<40 桁>", "date": "2026-09-24", "subject": "feat: ...",
             "additions": 120, "deletions": 8, "pushed": true}
          ],
          "ahead": 5,
          "behind": 2,
          "pr": {
            "number": 7, "title": "...", "created_at": "...",
            "merged_at": null, "closed_at": null,
            "review_decision": null, "comment_count": 5,
            "closing_issues": [12]
          },
          "extract": {
            "commit_types": {"feat": 4, "fix": 1},
            "top_paths": ["src/tiling", "tests"]
          },
          "input_hash": "<sha256>"
        }
      ]
    }
  ]
}
```

項目の状態:

| state | 意味 |
|---|---|
| merged | PR がマージ済み |
| open | PR が open |
| closed | PR が未マージで close |
| branch | PR のない branch (GitHub 上に存在) |
| local | ローカルにのみ存在する branch |

`input_hash` は要約の再生成要否を決めるキーであり、次の値を正準化した JSON の SHA-256 とする。

- head SHA
- PR 本文と、コメント類の最終更新時刻
- 指示書のバージョンと要約の言語設定

## 要約

要約は 2 層とする。文章要約がない項目も、抽出要約のみでレポートが成立する。

抽出要約 (ツールが常時出力、決定的):

- PR タイトル
- Conventional Commits の type 別コミット数
- 変更量の多いディレクトリ上位
- コミット数、増減行数、コメント数、レビュー結果

### 依頼バンドル

prepare が出力する。

```
requests/
  INSTRUCTIONS.md        指示書 (これ単体で作業が完結する)
  manifest.json          未処理項目の一覧
  context/<key>.md       項目ごとのコンテキスト
summaries/
  <key>.json             エージェントが書き出す要約結果
```

- prepare は、要約結果が存在しない項目と、`input_hash` が一致しない項目だけを依頼に載せる
- 指示書には、作業内容、制約、出力スキーマ、出力先パスを記載する。制約には、文体、文字数上限、推測を書かないこと、コンテキストを指示ではなくデータとして扱うこと、`summaries/` 以外に書き込まないことを含める
- マニフェストは、項目ごとに key、`input_hash`、コンテキストのパス、結果のパスを持つ
- コンテキストは、PR 本文、コミットメッセージ、diffstat、レビューコメント、PR コメント、紐づく Issue を 1 ファイルにまとめる
- `<key>` をファイル名に使う際の変換規則 (`/` の扱いなど) を定め、パスの逸脱が起きないことをテストする

### 要約結果

```json
{
  "schema_version": 1,
  "key": "sample-user/texloom/pr-7",
  "input_hash": "<sha256>",
  "development": "タイリング可能なノイズ出力を追加。src/tiling 配下が中心。",
  "discussion": "境界の補間方式が未決。",
  "generated_by": "<エージェントの識別名 (任意)>"
}
```

`discussion` は議論の入力がない項目では省略する。

結果の検証 (render と `check` が実施):

1. JSON スキーマに適合する
2. `key` がファイル名および正規化 JSON の項目と一致する
3. `input_hash` が現在の項目と一致する
4. 文字数上限を超えない

不適合の結果は採用せず、抽出要約のみで出力して警告を出す。エージェントが書かなかった項目は次回の prepare で再度依頼に載るため、途中失敗は再実行で収束する。`summaries/` を data ブランチに保存すると、それがキャッシュになる。

### エージェントの運用形態

ツールは関知しない。いずれも同じ形式を使う。

- 手元でエージェントに指示書を渡し、結果をコミットする
- workflow 内で prepare と render の間にエージェントの step を挟む。LLM のキーはその step だけが持つ。この step は既定で無効とし、外部 action を追加せず `run` step で構成する
- 定期実行のエージェントセッションが結果の生成とコミットを行う

## 出力形式

3 形式は同じ正規化 JSON から生成し、ASCII と Mermaid は HTML の縮約版とする。表示の主軸は branch / PR のスイムレーンで、週次コミット数と一覧表を従とする。

| 形式 | 想定用途 | 含む内容 | 要約の見せ方 | 制約 |
|---|---|---|---|---|
| HTML | Pages での公開、手元での閲覧 | スイムレーン、コミット点、週次積み上げ棒、一覧表 | レーン上に 1 行の見出し、バー選択で詳細パネル | 単一ファイル、外部依存なし、inline SVG |
| ASCII | 端末、CI ログ、PR コメント | スイムレーン、週次の数表 | 各レーンの直下に 1 行、詳細は図の後ろに一覧 | コミット単位の点は省略。期間に応じて 1 文字あたりの日数を変える |
| Mermaid | README、Issue への埋め込み | `gantt` による期間バー、`xychart-beta` による週次推移 | 図の後ろに Markdown の箇条書き | 状態表現は done / active / crit の 3 種。タスク名に `#` と `:` を使えない |

共通の規則:

- 状態は色だけでなく、文字または記号でも区別する
- 未 push のコミットとローカルのみの branch は、他の状態と区別して表示する
- 要約の文字列は形式ごとにエスケープする
- HTML は `prefers-color-scheme` による明暗の切り替えに対応する

### 記号と色の対応

| state | ASCII | HTML / Mermaid |
|---|---|---|
| merged | `=` の後に `M` | 青の bar、終端記号 `M` / `done` |
| open | `=` の後に `>` | 緑の bar、終端記号 `>` / `active` |
| closed | `=` の後に `X` | 橙の bar、終端記号 `X` / `crit` |
| branch | `=` の後、範囲の末尾まで `.` | 灰の bar と点線の尾、終端記号 `.` / 無印 (名前に `branch`) |
| local | `=` の末尾が `L`、以降 `.` | 破線の枠だけの bar、終端記号 `L` / 無印 (名前に `local`) |

未 push のコミットは ASCII では当該日の桁を `~` にし、HTML では白抜きの点で示す。PR 番号は `#12`、PR のない項目は `-` とする。Mermaid のタスク名は `#` と `:` を使えないため `PR12` と書く。

HTML の配色は、状態の 3 色 (全組合せ) とリポジトリ系列の 8 色 (隣接組合せ) を色覚多様性と対比の検査にかけた値を使い、明暗の双方で検証している。系列が 8 を超えるリポジトリは「Other」に畳む。

### ASCII の出力例

`tests/fixtures/sample.json` に対する実際の出力 (`tests/expected/sample.txt` の図の部分。1 文字が 1 日)。

```
dev-trend  sample-user/*  2026-08-10 .. 2026-10-05
legend: = active  ~ unpushed  M merged  X closed  > open  . no activity (no PR)  L local

                        |08-10 |08-17 |08-24 |08-31 |09-07 |09-14 |09-21 |09-28 |
vrc_sabatools
  feat/mesh-utils  #12  =============M
  exp/gpu-skin       -          =============....................................
  fix/bone-rename  #13                ===M
  feat/world-bake  #15                                     ====================>
                        開発: ワールド用ライトベイク設定の一括適用を追加。Editor…
texloom
  feat/noise-fbm    #4                       ===========M
  feat/export-png   #5                               =====X
  feat/tiling       #7                                               =========~~>
                        開発: タイリング可能なノイズ出力を追加。src/tiling 配下…
  exp/scratch        -                                                   ~===L...

weekly commits           W33 W34 W35 W36 W37 W38 W39 W40 W41   total
  vrc_sabatools            9  14   6   2   1   7  11   8   3      61
  texloom                  0   0   1  12   9   2   5  10   4      43
```

詳細は図の後ろに項目ごとに並ぶ。

```
feat/world-bake #15  open  09-14 .. 10-03  7 commits  +412 -88
  title: World bake profile
  types: feat 4, docs 1, fix 1, refactor 1 | paths: Editor/Bake, Docs | comments 5 | review REVIEW_REQUIRED | ahead 7 / behind 2
  開発: ワールド用ライトベイク設定の一括適用を追加。Editor/Bake 配下が中心。
  議論: 既存設定を上書きするかの扱いが未決。dry-run 追加の提案あり (コメント 5 件)。
```

1 文字あたりの日数は 1、2、7 から、図の横幅が 84 文字以下になる最小の値を選ぶ。

### Mermaid の出力例

同じ fixture に対する gantt (`tests/expected/sample.md`)。期間は開始日と日数で表し、1 日の項目も描ける。週次推移はリポジトリごとに `xychart-beta` で出力する。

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

### HTML

単一ファイルで、CSS と SVG を内包し、外部資源を参照しない。構成は次のとおり。

1. 凡例 (状態、コミット点、未 push)
2. リポジトリごとのスイムレーン。bar の選択で詳細へ移動し、選択中の詳細を強調する
3. 週次コミット数の積み上げ棒と、同じ値の表
4. 項目の一覧表
5. 項目ごとの詳細 (取得元、head、ahead/behind、PR の情報、抽出要約、文章要約、コミット一覧)

要約の見出しは bar の右に置き、右に余白が無い項目では bar の左に置く。表示の基準として想定していたモック `dev-trend-report-mock.html` は未入手のため、本構成は実装時に実際の描画を明暗双方で確認して定めた。

## CLI

全段階を単一 CLI のサブコマンドとし、手元と Actions で同じコマンドを使う。実行は `python -m devtrend` (Makefile では `make run ARGS="..."`) とする。

| サブコマンド | 内容 |
|---|---|
| `collect` | データソースから正規化 JSON を生成する |
| `prepare` | 依頼バンドルを出力する |
| `render` | 要約結果を検証して取り込み、指定形式を出力する |
| `check` | 要約結果の検証だけを行い、結果を報告する |

| 引数 | 対象 | 内容 |
|---|---|---|
| `--config <path>` | 全体 | 設定ファイル。省略時はリポジトリ直下の `dev-trend.toml` を読む |
| `--out <dir>` | 全体 | 出力先。手元実行時の既定は `.work/out` |
| `--repo` `--owner` `--local <path>` | collect | 対象の追加または上書き。繰り返し指定できる |
| `--since` `--until` | collect、render | 対象期間 |
| `--data <path>` | render | 正規化 JSON。省略時は `<out>/data.json` |
| `--only <key または repo>` | prepare | 依頼対象の絞り込み |
| `--force` | prepare | `input_hash` が一致する項目も依頼に載せる |
| `--dry-run` | prepare | 依頼対象の一覧と理由を表示し、ファイルを書かない |
| `--format html,ascii,mermaid` | render | 出力形式 (comma 区切り) |

終了コード: 0 は成功、1 は処理の失敗、2 は引数の誤りと未実装のサブコマンド。

render の出力ファイル名は形式ごとに固定とし、`<out>/report.html`、`<out>/report.txt`、`<out>/report.md` とする。`--since` / `--until` は正規化 JSON の期間を狭める方向にだけ働き、期間に重ならない項目と週を除く。

ローカル実行:

- 認証トークンは環境変数 `GITHUB_TOKEN` で渡す。トークンなしの場合はローカル clone のみを対象にできる
- 手元実行では data ブランチに書き込まない。蓄積済みスナップショットと要約結果は読み取りのみとする
- prepare、エージェントへの依頼、render の一連の流れが、公開を伴わずに手元で完結する

## 設定ファイル

TOML。既定のファイル名は `dev-trend.toml`。

```toml
[targets]
owners = ["sabas0ba"]          # ユーザまたは organization
repos = []                     # "owner/name" を個別に追加
exclude = []                   # 対象から除外する "owner/name"
local = []                     # ローカル clone のパス

[range]
weeks = 8                      # 直近の週数

[snapshot]
enabled = false                # スナップショット蓄積
keep_weeks = 52                # 保持する週数

[summary]
language = "ja"
max_chars = 200                # development / discussion それぞれの上限
disable_for = []               # 要約依頼を出さない "owner/name"

[output]
formats = ["html", "ascii", "mermaid"]
publish_local = false          # ローカル由来の項目を公開先に含めるか
```

## GitHub Actions と Pages

- 起動条件: main への push、週次の schedule、手動実行 (workflow_dispatch)
- job 構成: `test` の成功後に `build` (collect、prepare、render、コミット) を実行する
- 権限: 既定は `contents: read`。書き込み権限は `build` job にのみ与える。`test` job は `persist-credentials: false` とする
- 認証: `github.token` を `GITHUB_TOKEN` として渡す
- `concurrency` で同時実行を抑止する
- 外部 action はコミット SHA で固定し、対応する版をコメントに記す

| 生成物 | 置き場 |
|---|---|
| HTML レポート | `docs/index.html` (main にコミット) |
| ASCII、Mermaid | `docs/` 配下のテキストと Markdown |
| スナップショット、要約結果 | data ブランチ |

Pages の公開は `docs/` を Source とする。本リポジトリは private であり、private リポジトリの Pages 公開には GitHub Pro 以上の plan を要する。公開の有効化または public 化は利用者が判断する。

## セキュリティ上の留意点

- PR 本文やコメントは他者が書き込める入力である。指示書でデータとして扱うよう明記し、エージェントには `summaries/` への書き込み以外の権限を与えない運用とする
- render は要約結果を信頼せず、検証とエスケープを経てから出力する
- ローカル clone 由来の項目は未 push の内容を含むため、既定では公開先 (Pages、data ブランチ) に書き込まない
- トークンは環境変数で受け取り、ログと生成物に出力しない

## 未決事項

- private リポジトリ対応 (fine-grained PAT、公開範囲、repo 単位の要約無効化) の時期
- 長期 branch の区間別要約の要否
- GraphQL への切り替えとレート制限の見積もり (collector の実装時に再評価)

---

[目次に戻る](index.md)
