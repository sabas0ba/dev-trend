# dev-trend

GitHub リポジトリ群の branch / PR 単位の開発トレンドを時系列のスイムレーンとして図示し、各 branch / PR の開発内容と議論内容の要約を添えるツール。

- 対象はリポジトリ、ユーザ、organization 単位で指定する
- 単一 CLI で動作し、GitHub Actions による定期生成と手元での実行の両方に対応する。本リポジトリはツールと composite action の提供に留め、レポートの生成と公開は利用側リポジトリで行う
- 出力は HTML (主)、ASCII、Mermaid
- ツール本体は LLM に接続しない。文章要約は外部エージェントが依頼バンドルから生成し、ツールは検証して取り込む

## 文書

- [概要](docs/index.md)
- [仕様](docs/spec.md)
- [開発](docs/development.md)

## 利用

```bash
nix develop            # 開発シェル (Python 3.14.6 ほか)
make check             # 検査
make run ARGS="--help" # CLI
```

Nix を使わない場合は `.python-version` と同じ版の Python で `make check` を実行する。依存パッケージは要しない。

## License

[Apache License 2.0](LICENSE)
