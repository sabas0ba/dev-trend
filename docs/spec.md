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

### GitHub API の取得方式

REST API (`api.github.com`、API version 2022-11-28) を標準ライブラリの urllib で呼ぶ。認証は環境変数 `GITHUB_TOKEN` の Bearer token。5xx は指数バックオフで 3 回まで再試行し、rate limit の枯渇 (`X-RateLimit-Remaining: 0`) は reset 時刻を添えて失敗にする。

| 対象 | endpoint | 備考 |
|---|---|---|
| リポジトリ | `GET /repos/{o}/{r}` | default branch。private は初期範囲の対象外として失敗にする。コミットの無い空のリポジトリ (commits が 409) は項目の無い Repo にする |
| owner 指定 | `GET /users/{owner}/repos?type=owner` | public のみ。archive 済みと fork は除く |
| 週次コミット数 | `GET /repos/{o}/{r}/commits?sha=<default>&since&until` | default branch のコミットを author date の週 (月曜始まり) で数える |
| PR 一覧 | `GET /repos/{o}/{r}/pulls?state=all&sort=updated&direction=desc` | `updated_at` が期間の開始より前になった時点で打ち切る |
| PR のコミット | `GET /repos/{o}/{r}/pulls/{n}/commits` | squash merge 後も PR 側のコミットを使う |
| コミット詳細 | `GET /repos/{o}/{r}/commits/{sha}` | 増減行数と変更ファイル (抽出要約の `top_paths` に使う)。300 ファイルを超える場合は `files` の page を最後まで辿る。同じ SHA は 1 回だけ取得する |
| open PR の ahead/behind | `GET /repos/{o}/{r}/compare/{base}...{head_sha}` | merged / closed では取得しない (`null`) |
| 議論 | `GET /repos/{o}/{r}/issues/{n}/comments`、`GET /repos/{o}/{r}/pulls/{n}/comments`、`GET /repos/{o}/{r}/pulls/{n}/reviews` | 本文は `discussion` に保存する |
| 紐づく Issue | `GET /repos/{o}/{r}/issues/{number}` | PR 本文の closing keyword (`closes #12` 等) から番号を読む。PR を指す番号は除く |
| branch 一覧 | `GET /repos/{o}/{r}/branches` | default branch と、取得した PR の head ref と同名の branch は除く |
| branch のコミット | `GET /repos/{o}/{r}/compare/{default}...{branch}` | merge-base 以降のコミットと ahead/behind。250 コミットを超える場合は `commits` の page を最後まで辿る。branch 名は `/` を除いて percent-encode する |

compare が HTTP 404 と `No common ancestor between ...` を返す場合は、共通祖先がない履歴として扱う。PR のない branch は merge-base を定義できないため警告して今回の収集から省略し、他の branch / PR と週次コミット数の収集を続ける。この実行では、その branch の key をスナップショットからの復元対象からも除く。除外情報は実行内だけで保持し、除外のために既存のスナップショットを書き換えない。open PR はコミットと議論を別 endpoint で取得できるため項目を残し、`ahead` / `behind` を `null` にして警告する。警告は標準エラー出力に書き、正規化 JSON には含めない。通常の 404、認証・権限・rate limit のエラー、再試行後のサーバーエラーは失敗として扱い、黙って省略しない。

REST では GraphQL の `reviewDecision` と `closingIssuesReferences` を直接取得できないため、次の近似を使う。

- `review_decision`: レビュアーごとの最後の APPROVED / CHANGES_REQUESTED から決める。CHANGES_REQUESTED が 1 人でもあればそれ、なければ APPROVED があればそれ、どちらもなければ `null`
- `closing_issues`: PR 本文の closing keyword に続く `#番号` のうち Issue を指すもの
- `comment_count`: PR 本体のコメント数と行コメント数の和。レビュー本文は数えない

項目の期間は次で決める。PR は、PR 内コミットの最古の日と PR 作成日の早い方を開始、merged / closed はその日時の日、open は最新のコミット日 (作成日より前なら作成日) を終了とする。PR のない branch は merge-base 以降の最初と最後のコミット日とする。期間が対象期間に重ならない項目は取得を打ち切り、コミット詳細を取得しない。

要求数の目安は、リポジトリあたり 2 + (default branch のコミット数 / 100) に、PR あたり 4〜5 + コミット数、PR のない branch あたり 1 + コミット数を加えたものである。認証時の上限は 5,000 要求/時、未認証では 60 要求/時であり、未認証での利用は小さなリポジトリに限られる。GraphQL への切り替えは、この要求数が運用上の制約になった時点で再評価する。

### ローカル clone の取得方式

`git` の参照系コマンド (`rev-parse`、`remote get-url`、`symbolic-ref`、`for-each-ref`、`merge-base`、`rev-list`、`log`) だけを `--no-optional-locks` 付きで実行し、fetch、checkout など refs と作業ツリーを変更する操作は行わない。利用者や system の git 設定 (alias、pager、hook) は読まない。

| 対象 | 方法 |
|---|---|
| リポジトリの同定 | `origin` の URL を GitHub の `owner/name` に変換する (https、`git@github.com:`、`ssh://` に対応)。GitHub 以外または remote が無い場合は `local/<ディレクトリ名>` |
| default branch | `refs/remotes/origin/HEAD` が指す branch。無ければ `main`、`master` の順に存在する local branch |
| 比較の基準 | `origin/<default>`。無ければ local の default branch |
| 項目 | default 以外の各 local branch について、基準との merge-base 以降のコミット (`git log --numstat`) |
| 未 push | `origin/<branch>` が存在すれば `origin/<branch>..<branch>` のコミット、無ければ全コミット |
| default branch の未 push | `origin/<default>..<default>` にコミットがあれば、default branch 名の項目として含める |
| ahead / behind | `git rev-list --left-right --count <基準>...<branch>` |
| 週次コミット数 | 基準 (push 済みの default branch) の全コミットを読み、author date が期間内のものを週で数える (committer date による枝刈りは使わない) |

項目の状態は `local`、`sources` は `["local"]`、key は GitHub の branch 項目と同じ `owner/name/branch-<符号化した名前>` とする (統合で突き合わせるため)。期間に重ならない branch は含めない。merge commit の差分は `--diff-merges=first-parent` による 1 親目に対するもの、バイナリは行数に数えない。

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

設定 `snapshot.enabled` または `collect --snapshots <dir>` で有効化する。

- 無効時: 実行のたびに API から復元できる範囲で図を作る。状態を持たない
- 有効時: GitHub 側の収集結果 (ローカル clone の統合前。未 push の内容を含まない) を正規化 JSON としてスナップショットのディレクトリに保存し、過去分を読み込んで統合する
- 保存先: `<dir>/<その週の月曜日>.json`。同じ週の再実行は上書きし、週 1 件を保つ。既定のディレクトリは `<out>/snapshots`、GitHub Actions では data ブランチの checkout を指す
- 保持: `snapshot.keep_weeks` 週 (既定 52)。それより古いファイルは保存時に削除する
- 読み取り専用: `--snapshots-read-only` は保存と削除を行わず読み込みだけ行う (今週のファイルも読む)。手元で data ブランチの checkout を参照するときに使う。壊れたファイルは警告して読み飛ばす
- GitHub の対象が無い実行 (ローカル clone だけ) では、保存も統合も行わない。空の結果でその週の記録を上書きしないため
- 統合で加わるもの: (1) 現在の結果に無い項目 (PR を経ずに消えた branch など) を最新のスナップショットの内容で補う。期間が対象期間に重なるものだけ残し、状態と `sources` は記録時のまま (2) `ahead` / `behind` の推移 `history` (各スナップショットの週と現在の値、古い順) (3) 週次コミット数のうち現在の結果に無い週
- 対象から外れたリポジトリ (スナップショットにしか無いもの) は加えない

## 正規化 JSON

基本単位は、スイムレーンの 1 行に対応する「項目」(branch または PR) である。PR と議論に関するフィールドは任意とし、取得元を項目ごとに記録する。

項目の `key` は `owner/name/pr-<番号>` または `owner/name/branch-<符号化した名前>` とする。branch の名前は `-` を escape 文字として符号化する。`-` 自体は `--`、`A-Za-z0-9._` 以外の文字は UTF-8 の各バイトを `-XX` (16 進 2 桁) にする。例: `feat/x` は `branch-feat-2Fx`、`feat-x` は `branch-feat--x`。単射であるため、別名の branch が同じ key になることはない。key は `A-Za-z0-9._/-` のみで構成し、空または `.`、`..` の要素を含まない (ファイル名と HTML の id に変換するため)。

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
             "additions": 120, "deletions": 8, "pushed": true, "author": "alice", "author_is_login": true}
          ],
          "ahead": 5,
          "behind": 2,
          "pr": {
            "number": 7, "title": "...", "created_at": "...",
            "merged_at": null, "closed_at": null,
            "review_decision": null, "comment_count": 5,
            "closing_issues": [12],
            "updated_at": "2026-10-04T10:00:00Z",
            "author": "alice", "reviewers": ["carol", "bob"], "commenters": ["bob"]
          },
          "extract": {
            "commit_types": {"feat": 4, "fix": 1},
            "top_paths": ["src/tiling", "tests"]
          },
          "input_hash": "<sha256>",
          "history": [{"date": "2026-09-28", "ahead": 3, "behind": 1}, {"date": "2026-10-05", "ahead": 5, "behind": 2}],
          "discussion": {
            "body": "<PR 本文>",
            "comments": [
              {"kind": "issue", "author": "bob", "created_at": "...", "body": "..."},
              {"kind": "review", "author": "bob", "created_at": "...", "body": "..."},
              {"kind": "review_summary", "author": "carol", "created_at": "...", "body": "...", "state": "COMMENTED"}
            ],
            "issues": [{"number": 12, "title": "...", "body": "..."}]
          }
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

コミットの `author` は作成者、`author_is_login` はそれが GitHub アカウントの login かどうかである。GitHub API がコミットに紐づくアカウントを返す場合は login (`true`)、紐づけが無い場合とローカル clone 由来のコミットは Git の author 名 (`false`) を記録する。Git の author 名は 1 語の英数字でも同名の別アカウントを指しうるため、login として扱わない。`author_is_login` の無い旧版のデータは `false` とみなす。どちらも作成者が取れないコミットでは省略する。PR の `author`、`reviewers`、`commenters` は常に login である。

`history` はスナップショット蓄積が有効なときだけ入る ahead / behind の推移 (古い順) で、HTML の詳細に表として出す。`discussion` は prepare がコンテキストに載せる議論の本文であり、render は参照しない。PR のない項目では省略する。`comments` の `kind` は issue (PR 本体のコメント)、review (行コメント)、review_summary (レビュー本文。`state` を持つ) の 3 種で、時刻順に並ぶ。

`extract` の `commit_types` は Conventional Commits の type (`feat`、`fix`、`docs`、`style`、`refactor`、`perf`、`test`、`build`、`ci`、`chore`、`revert`) 別の件数で、それ以外は `other` に数える。`top_paths` は変更行数の多いディレクトリ (深さ 2 まで。直下のファイルは `.`) の上位 3 件である。

`input_hash` は要約の再生成要否を決めるキーであり、次のオブジェクトを `sort_keys` で正準化した JSON (区切りに空白を含まない) の SHA-256 (16 進) とする。

- `head_sha`: head SHA
- `body`: PR 本文 (PR のない項目は空文字列)
- `updated_at`: PR の最終更新時刻 (ISO 8601、UTC)。PR のない項目は `null`
- `language`: 要約の言語設定
- `instructions_version`: 指示書の版 (整数)

## 要約

要約は 2 層とする。文章要約がない項目も、抽出要約のみでレポートが成立する。

抽出要約 (ツールが常時出力、決定的):

- PR タイトル
- Conventional Commits の type 別コミット数
- 変更量の多いディレクトリ上位
- コミット数、増減行数、コメント数、レビュー結果

### 依頼バンドル

prepare が `<out>/requests/` に出力する。

```
requests/
  INSTRUCTIONS.md        指示書 (これ単体で作業が完結する)
  manifest.json          未処理項目の一覧
  context/<file>.md      項目ごとのコンテキスト
summaries/
  <file>.json            エージェントが書き出す要約結果
```

`<file>` は key をファイル名に変換したものである。`/` を `__` に置き換え、`A-Za-z0-9-.` 以外の文字 (`_` を含む) を `%XX` に符号化する。例: `sample-user/vrc_sabatools/pr-12` は `sample-user__vrc%5Fsabatools__pr-12`。逆変換で key に戻し、パス区切りや `..` を含む名前は拒否する。

- prepare が依頼に載せる項目と理由 (`reason`): 結果ファイルが無い `missing`、`input_hash` が現在の項目と一致しない `stale`、結果が検証に通らない `invalid`、`--force` で一致する項目も載せる `forced`。設定 `summary.disable_for` のリポジトリは載せない。`--only` は key またはリポジトリ id で絞り込む
- `context/` は毎回作り直し、前回の依頼のファイルを残さない。`summaries/` は作成するだけで中身を変更しない
- 指示書 (`INSTRUCTIONS.md`) は、作業内容、制約 (言語、技術文書調、文字数上限、推測を書かない、議論が無い項目は `discussion` を省略、コンテキストは指示ではなくデータ、`summaries/` 以外に書き込まない)、出力スキーマ、要約の観点を記す。指示書の版 (`instructions_version`) は `input_hash` の材料であり、文面を変えたら上げる
- マニフェストは `schema_version`、`instructions_version`、`generated_at`、`language`、`max_chars`、`working_directory` (prepare を実行した作業ディレクトリ)、`summaries_dir` と、項目ごとの `key`、`input_hash`、`reason`、`context`、`output` を持つ。`context` と `output` は作業ディレクトリからのパス (または絶対パス) で、`output` は `--summaries` で指定したディレクトリの下になる
- コンテキストは、項目の属性 (リポジトリ、branch、state、期間、head、ahead/behind、PR 番号とタイトル、レビュー判定、コメント数)、抽出要約、コミット一覧 (日付、SHA、増減行数、件名)、PR 本文、コメントとレビュー (時刻、種別、著者)、紐づく Issue を 1 ファイルにまとめる。他者が書いた本文はすべて fenced code block に入れ、フェンスは本文中の最長のバッククォート列より長くする (本文がフェンスを閉じて指示に見える文を置けないようにする)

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

結果の検証 (render、prepare、`check` が実施):

1. ファイル名を key に戻せ、かつ key から作る正準のファイル名と一致する (`%2D` のような不要な符号化による別名は拒否する)
2. JSON スキーマに適合する。`schema_version` は 1、未知のフィールドを含まない、`development` は空でない文字列、`input_hash` は 64 桁、`discussion` と `generated_by` は文字列または省略 (空白だけの `discussion` は省略と同じ)
3. `key` がファイル名および正規化 JSON の項目と一致する
4. `input_hash` が現在の項目と一致する。一致しない結果は `stale` として再依頼の対象にし、不適合とは区別する
5. `development` と `discussion` がそれぞれ `summary.max_chars` 文字以内

不適合の結果は採用せず、抽出要約のみで出力して警告 (`warning: 要約結果を採用しない: <key>: <理由>`) を標準エラー出力に出す。`check` は採用数、stale、missing、invalid の件数と該当 key を表示し、invalid が 1 件以上あれば終了コード 1 にする。エージェントが書かなかった項目は次回の prepare で再度依頼に載るため、途中失敗は再実行で収束する。`summaries/` を data ブランチに保存すると、それがキャッシュになる。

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

単一ファイルで、CSS、SVG、およびクライアント側操作用の ES module と JSON データを内包し、外部資源を読み込まない。スクリプトが動作しない環境でも全期間の図と表をそのまま閲覧できる。構成は次のとおり。

1. ヘッダ (生成元 `sabas0ba/dev-trend` および対象 owner へのリンク、対象期間、凡例)
2. 絞り込みと期間変更のコントロール (キーワード検索、関係者フィルタ、状態フィルタ、期間プリセット、開始・終了日指定、日別コミット密度付きのドラッグ選択ブラシ)
3. リポジトリごとのスイムレーン (`<details>` によるリポジトリ単位の折りたたみと一括開閉、GitHub リポジトリへのリンク、レーンおよび日別コミット点のホバー詳細、選択による詳細への移動)
4. 週次コミット数の積み上げ棒と、同じ値の表 (選択期間に連動)
5. 項目の一覧表 (リポジトリ、PR、関係者への GitHub リンク付き)
6. リポジトリごとに折りたたみ可能な項目詳細 (取得元、head、作成者・レビュアー・コメント参加者、ahead/behind、PR・Issue・push 済みコミットへの GitHub リンク、抽出要約、文章要約、コミット一覧)
7. フッタ (生成元 `sabas0ba/dev-trend` へのリンク)

要約の見出しは bar の右に置き、右に余白が無い項目では bar の左に置く。狭い画面 (`max-width: 680px`) では SVG の縮小による文字の潰れを防ぐため、スイムレーンを「上段ラベル + 下段フル幅バー」の等倍 2 段構成で再描画し、項目の一覧表を横スクロール不要のカードリストに切り替え、タップ操作では画面下部に詳細シートを表示する。GitHub への外部リンクは `owner/name` が GitHub の命名規則を満たし `local/` でないリポジトリ、正当な login 名の関係者、および push 済みのコミットにのみ付与する。関係者は login を `@login`、Git の author 名を名前のまま表示し、author 名にはリンクを付けない。login と author 名は表記が同じでも同一人物と確認できないため、関係者フィルタでも別の項目にする。件数に付ける英語の単位語 (commit、item、repo) は 1 件のとき単数形にする。表示の基準として想定していたモック `dev-trend-report-mock.html` は未入手のため、本構成は実装時に実際の描画を明暗双方で確認して定めた。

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
| `--repo` `--owner` `--local <path>` | collect | 対象の追加。繰り返し指定できる。`--local` は clone 内の任意のディレクトリでよい |
| `--since` `--until` | collect、render | 対象期間 |
| `--snapshots <dir>` | collect | スナップショットのディレクトリ。指定すると蓄積を有効にする。省略時は `<out>/snapshots` |
| `--snapshots-read-only` | collect | スナップショットを読むだけで書かない |
| `--data <path>` | prepare、render、check | 正規化 JSON。省略時は `<out>/data.json` |
| `--summaries <dir>` | prepare、render、check | 要約結果のディレクトリ。省略時は `<out>/summaries` |
| `--only <key または repo>` | prepare | 依頼対象の絞り込み |
| `--force` | prepare | `input_hash` が一致する項目も依頼に載せる |
| `--dry-run` | prepare | 依頼対象の一覧と理由を表示し、ファイルを書かない |
| `--format html,ascii,mermaid` | render | 出力形式 (comma 区切り) |

終了コード: 0 は成功、1 は処理の失敗、2 は引数の誤りと未実装のサブコマンド。

render の出力ファイル名は形式ごとに固定とし、`<out>/report.html`、`<out>/report.txt`、`<out>/report.md` とする。`--since` / `--until` は正規化 JSON の期間を狭める方向にだけ働き、期間に重ならない項目と週を除く。

collect の動作:

- 対象は、設定の `owners` と `--owner` の public リポジトリ一覧、設定の `repos` と `--repo` をこの順に合わせ、`exclude` を除いたものとする
- 期間は `--since` / `--until` で指定する。省略時は今日 (UTC) を含む週の月曜日から `range.weeks` 週さかのぼった月曜日を開始、今日を終了とする
- 出力は `<out>/data.json`。進行状況 (リポジトリごとの項目数と要求数) を標準エラー出力に書く
- `--local <path>` と設定の `local` はローカル clone を対象に加える。GitHub の対象が無くローカルだけでも実行でき、その場合は API に接続しない

ローカル実行:

- 認証トークンは環境変数 `GITHUB_TOKEN` で渡す。未設定の場合は未認証で接続し、その旨を警告する。トークンなしの場合はローカル clone のみを対象にできる
- 手元実行では data ブランチに書き込まない。蓄積済みスナップショットと要約結果は読み取りのみとする
- prepare、エージェントへの依頼、render の一連の流れが、公開を伴わずに手元で完結する

```bash
make run ARGS="--out .work/out collect --repo owner/name"
make run ARGS="--out .work/out prepare"          # .work/out/requests/ を生成
# エージェントに .work/out/requests/INSTRUCTIONS.md を渡し、.work/out/summaries/ に結果を書かせる
make run ARGS="--out .work/out check"            # 結果の検証
make run ARGS="--out .work/out render"           # 採用した要約を含めて描画
```

## 設定ファイル

TOML。既定のファイル名は `dev-trend.toml` で、`--config` を省略したときに無ければ既定値で動く。`--config` で指定したファイルが無い場合、未知のキー、型の不一致は誤りとして失敗にする。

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

本リポジトリ (ツール側) はツール本体と composite action を提供し、実際のレポート生成は別のリポジトリ (利用側、例: `sabas0ba/dev-trend-sabas0ba`) で行う。ツール側には対象の設定、生成物、data ブランチを置かない。週次の bot commit と個人アカウント固有の情報をツールの履歴から分離し、ツール側だけを公開する選択を残すためである。

### ツール側が提供するもの

| 置き場 | 内容 |
|---|---|
| `action.yml` | collect、prepare、check、render を実行する composite action。`phase` 入力 (`prepare`、`render`、`all`) で段階を分けて呼べる |
| `data-branch/action.yml` | data ブランチの checkout と、差分がある場合だけの commit と push |
| `scripts/build-report.sh`、`scripts/data-branch.sh` | 上記 action の実体。手元でも同じ手順を通せる |
| `dev-trend.example.toml` | 利用側に `dev-trend.toml` として置く設定の例 |

composite action は runner が本リポジトリ全体を `github.action_path` に取り出すため、private リポジトリでも token を追加せずにツール本体を利用側へ供給できる。前提として、本リポジトリの Settings → Actions → General → Access で同一 owner のリポジトリからの利用を許可する。利用側は本リポジトリをコミット SHA で固定して `uses` に指定する。

### 利用側の構成

- `dev-trend.toml`: 対象と出力の設定
- workflow: 週次の schedule (月曜 00:00 UTC) と手動実行 (workflow_dispatch) で次を順に行う
  1. `actions/checkout` (push のため credentials を保持する)
  2. `sabas0ba/dev-trend/data-branch@<sha>` で data ブランチを `.work/data` に取り出す
  3. `sabas0ba/dev-trend@<sha>` を `phase: prepare` で実行する (collect と要約依頼の生成)
  4. エージェント step (任意)。`workflow_dispatch` の入力で有効化し、手段は利用者が用意する。`.work/out/requests/` を入力に `.work/data/summaries/` へ結果を書く
  5. `sabas0ba/dev-trend@<sha>` を `phase: render` で実行する (要約結果の検証と描画、`docs/` への配置)
  6. `sabas0ba/dev-trend/data-branch@<sha>` の `commit` で data ブランチと、`docs/index.html`、`docs/report.txt`、`docs/report.md` を自身の branch に commit する
- 権限: 既定は `contents: read`。書き込みは生成 job にのみ `contents: write` を与える。`concurrency` で同時実行を抑止する
- 認証: `github.token` を action の `github-token` に渡す (既定)。LLM のキーは置かない
- 外部 action は `actions/checkout`、`actions/setup-python` (ツール側 action の内部)、本リポジトリの action に限り、すべてコミット SHA で固定して対応する版をコメントに記す

エージェント step を prepare と render の間に置くことで、同じ実行で書かれた要約結果がそのレポートに反映される。要約結果の検証に不適合があっても build は止めず、該当項目は抽出要約のみで描画する。

| 生成物 | 置き場 (利用側) |
|---|---|
| HTML レポート | `docs/index.html` |
| ASCII、Mermaid | `docs/report.txt`、`docs/report.md` |
| スナップショット、要約結果 | data ブランチの `snapshots/`、`summaries/` |

data ブランチは初回の実行で履歴を持たない branch として自動作成される。`docs/` への commit は `GITHUB_TOKEN` で行うため、他の workflow を起動しない (GitHub の仕様)。`data-branch.sh commit` は checkout 中の branch と push 先が一致しない場合に停止する。

### 手元実行

利用側リポジトリで、ツール側の clone にある script を呼ぶ。入出力のパスは cwd からの相対で解釈される。

```bash
git fetch origin data && git worktree add .work/data data   # data ブランチを読む場合
<dev-trend の clone>/scripts/build-report.sh                  # 全段階。prepare / render で分割できる
```

ツール側だけで動作を確認する場合は `make run` を使う。

```bash
make run ARGS="--out .work/out collect --snapshots .work/data/snapshots --snapshots-read-only"
make run ARGS="--out .work/out render --summaries .work/data/summaries"
```

### Pages

利用側で `docs/` を Source とする (Settings → Pages → Deploy from a branch、既定 branch の `/docs`)。private リポジトリの Pages 公開には GitHub Pro 以上の plan を要する。公開の有効化または public 化は利用者が判断する。workflow は Pages の設定を変更しない。

## セキュリティ上の留意点

- PR 本文やコメントは他者が書き込める入力である。指示書でデータとして扱うよう明記し、エージェントには `summaries/` への書き込み以外の権限を与えない運用とする
- render は要約結果を信頼せず、検証とエスケープを経てから出力する
- ローカル clone 由来の項目は未 push の内容を含むため、既定では公開先 (Pages、data ブランチ) に書き込まない
- トークンは環境変数で受け取り、ログと生成物に出力しない

## 未決事項

- private リポジトリ対応 (fine-grained PAT、公開範囲、repo 単位の要約無効化) の時期
- 長期 branch の区間別要約の要否
- GraphQL への切り替え。REST の近似 (`review_decision`、`closing_issues`) と要求数が運用上の制約になった時点で再評価する

---

[目次に戻る](index.md)
