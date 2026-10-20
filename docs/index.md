# dev-trend

GitHub リポジトリ群の branch / PR 単位の開発トレンドを時系列のスイムレーンとして図示し、各 branch / PR の開発内容と議論内容の要約を添えるツール。

## 構成

```
collect ──> data.json ──> prepare ──> 依頼バンドル ──> [外部エージェント] ──> 要約結果 ──> render
                │                                                                 ^
                └────────── 正規化データと抽出要約 (エージェントなしでも成立) ────┘
```

| 段階 | 担当 | 入力 | 出力 |
|---|---|---|---|
| collect | ツール | GitHub API、ローカル clone、蓄積済みスナップショット | 正規化 JSON |
| prepare | ツール | 正規化 JSON、既存の要約結果 | 依頼バンドル (未生成または入力が変わった項目のみ) |
| 要約 | 外部エージェント | 依頼バンドル | 項目ごとの要約結果 JSON |
| render | ツール | 正規化 JSON、要約結果 | HTML、ASCII、Mermaid |

ツール本体は LLM の API キーも LLM 向けの通信も持たない。通信先は GitHub API のみとする。

## 文書

- [仕様](spec.md): データソース、正規化 JSON、要約、出力形式、CLI、設定、GitHub Actions と Pages、セキュリティ上の留意点
- [開発](development.md): 開発環境、検証、規約、実装の進め方

## 状態

実装段階 7 まですべて完了。collect (GitHub API とローカル clone、スナップショットの統合)、prepare、外部エージェントによる要約、check、render の一連の流れが手元で完結し、利用側リポジトリの workflow が本リポジトリの composite action を呼んで週次でレポート (`index.html`、`report.txt`、`report.md`) を生成する。本リポジトリはツールと action の提供に留め、対象の設定、生成物、data ブランチは利用側に置く。段階の定義は [開発](development.md#実装の進め方) を参照する。
