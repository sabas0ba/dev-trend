# 開発

本ページが本リポジトリの開発規約の原本であり、人間と coding agent の双方に適用する。agent 向けの入口は `AGENTS.md`、Claude Code の互換入口は `CLAUDE.md` とする。

## 構成

```
.python-version          Python の版 (開発シェルと CI の単一情報源)
dev-trend.example.toml   利用側リポジトリに置く設定の例
action.yml               利用側から呼ぶ composite action (collect、prepare、check、render)
data-branch/action.yml   data ブランチを操作する composite action
flake.nix                開発シェルと nix flake check の定義。入力は rev 固定
flake.lock               入力の解決結果
.envrc                   direnv の設定
Makefile                 操作の入口
scripts/                 action の実体となる shell script (生成手順、data ブランチの操作)
src/devtrend/            CLI、collector、prepare、renderer
tests/                   単体テストと fixture
docs/                    本ドキュメント
.github/workflows/       CI
AGENTS.md                coding agent 向けのリポジトリ固有指示
CLAUDE.md                AGENTS.md を参照する Claude Code 互換入口
.work/                   一時ファイルと手元実行の出力 (git ignore 対象)
```

## 開発環境

利用者の環境では Nix を基本とするが、第三者には強制しない。

| 方法 | 手順 |
|---|---|
| Nix | `nix develop` または `direnv allow`。[sabas0ba/dotfiles](https://github.com/sabas0ba/dotfiles) と同じ nixpkgs revision に固定しており、store を共有する |
| Python のみ | `.python-version` と同じ版の Python を用意し、`make check` を実行する。依存パッケージは要しない |
| Claude Code のクラウド環境 | dotfiles の SessionStart hook が構成した環境は Python を含まない。`nix develop` を使うか、環境変数 `DOTFILES_EXTRA_PACKAGES="python314"` を指定する |

Python の版はパッチまで固定する。`flake.nix` は nixpkgs の `python314` が `.python-version` と一致しない場合に評価を失敗させ、CI の `actions/setup-python` は同じファイルを読む。版を更新する場合は `.python-version` を変更し、nixpkgs の revision が同じ版を提供することを `nix develop` で確認する。

ツールは開発シェルの外へ導入しない。

## 操作

```bash
make help              # target の一覧
make check             # 全検査 (lint と test)。CI と同一
make run ARGS="--help" # CLI の実行
make fmt               # Nix ファイルの整形 (開発シェル内)
nix flake check        # make check をサンドボックス内で再実行する
```

## CI

`ci.yml` は push (main) と pull request で `make check` を実行する。ランナーに Nix は導入せず、`actions/setup-python` が `.python-version` の版を用意する。手元と CI で同じ target を使い、検査内容を分けない。

定期生成はツール側では行わず、利用側リポジトリの workflow が本リポジトリの composite action (`action.yml`、`data-branch/action.yml`) を SHA 固定で呼ぶ ([仕様](spec.md#github-actions-と-pages))。判断を伴う処理は `scripts/` の shell script (shellcheck の対象) に置き、action と workflow は呼び出しに留める。action 内の `actions/setup-python` も SHA で固定し、`.python-version` を `github.action_path` 経由で参照する。

## コーディング規約

- Python: 標準ライブラリのみを使用する。パッケージの追加は方針の変更に当たり、事前の承認を要する
- 型ヒントを付け、`dataclass` でデータ構造を表す。ネットワークとファイルシステムへのアクセスは境界の関数に閉じ込め、変換と描画は純粋関数として単体テストの対象にする
- コメントと docstring: 実装内容ではなく、その選択の理由を記述する。日本語で記述し、比喩、誇張、絵文字を用いない
- Nix: `nixfmt` (RFC 166 スタイル) で整形する
- シェル: bash。先頭に `set -euo pipefail` を記述し、`shellcheck` (`make lint` に含む) を通し、`shfmt --indent 2 --case-indent` (`make fmt`) で整形する
- Markdown: 固定幅で hard wrap せず、段落と項目の境界だけで改行する

## テスト方針

`unittest` による単体テストを `tests/` に置き、`make check` で実行する。ネットワークに接続するテストを書かない。

- 正規化: 記録済みの API 応答を fixture とし、collector の変換を検証する。記録は `tests/fixtures/github/*.json` に、要求 URL をキー、`status` / `headers` / `body` を値とする形で置く。未記録の URL への要求はテストを失敗させる
- ローカルソース: テスト内で一時的な git リポジトリを構築し (`tests/gitfixture.py`)、branch の期間と未 push 判定を検証する。テストは `git` コマンドを必要とし、`nix flake check` の derivation にも含めている
- 統合: 両ソースの突き合わせ (一致、ローカル先行、ローカルのみ) をケース別に検証する
- 入力ハッシュ: 同一入力で値が変わらないこと、対象フィールドの変更で値が変わることを検証する
- 要約結果の検証: スキーマ不適合、ハッシュ不一致、上限超過がそれぞれ不採用になることを検証する
- renderer: 固定の正規化 JSON に対する出力を期待値ファイルと比較する。HTML はエスケープの検証を含める
- リポジトリ構成: 固定の整合 (`.python-version`、`flake.nix` と `flake.lock`、action の SHA 固定) を `tests/test_repo.py` で検証する

### 期待値ファイル

renderer の出力は `tests/expected/` の期待値ファイルと比較する。出力の変更を意図した場合は次で更新し、差分を確認したうえでコミットに含める。

```bash
DEVTREND_UPDATE_EXPECTED=1 make test
```

HTML の見た目の変更は、生成した `report.html` を browser で明暗双方の配色で開いて確認する。

## 依存と固定

- flake input、GitHub Actions、コンテナ image は revision、SHA、digest のいずれかで固定する。action は末尾コメントに対応する版を記す
- 固定の更新は意図的な操作とし、独立したコミットで行う。`flake.nix` と `flake.lock` は同一のコミットに含める
- 依存の追加は事前に承認を得る ([AGENTS.md](../AGENTS.md#承認が必要な操作))

## コミット

- Conventional Commits (`feat:` / `fix:` / `chore:` / `docs:` / `refactor:` / `ci:` / `test:`)
- 1 コミット 1 目的とする
- コミット前に `make check` を実行する
- PR には変更内容と、利用者から見て可能になったことを記載する

## 禁止事項

- 秘密情報 (トークン、鍵) のコミット。マシン固有の設定は `.envrc.local` (git 管理外) に置く
- `flake.lock` の削除、`.gitignore` への追加、および検査を通過させるための検査自体の削除
- 開発シェルの外部でのツール導入
- 一時ファイルをリポジトリ外部 (`/tmp` 等) に作成すること。`.work/` を使用する
- 手元実行からの data ブランチへの書き込み

## 実装の進め方

段階ごとに branch を分け、各段階で `make check` を通す。

| 段階 | 内容 | 状態 |
|---|---|---|
| 1 | 雛形: 開発シェル、`Makefile`、`AGENTS.md`、`CLAUDE.md`、CI、仕様の `docs/` への配置、CLI の引数体系 | 完了 |
| 2 | データモデルと renderer: 固定の正規化 JSON から 3 形式を出力する (期待値テストを含む) | 完了 |
| 3 | collector (GitHub API): fixture による変換テストを含む | 完了 |
| 4 | prepare と要約結果の検証、取り込み | 完了 |
| 5 | collector (ローカル clone) と両ソースの統合 | 完了 |
| 6 | スナップショット蓄積 | 完了 |
| 7 | 定期生成: composite action の提供と利用側 workflow (生成物と data ブランチは利用側に置く) | 完了 |

2 を 3 より先に置くのは、出力の形を先に固定して利用者の確認を得るためである。

---

[目次に戻る](index.md)
