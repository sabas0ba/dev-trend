#!/usr/bin/env bash
# collect、prepare、check、render を順に実行し、生成物を docs/ に配置する。
#
# 環境変数:
#   OUT_DIR   作業ディレクトリ (既定 .work/out)
#   DATA_DIR  data ブランチの checkout (既定 .work/data)。snapshots/ と summaries/ を持つ
#   CONFIG    設定ファイル (既定 dev-trend.toml)
#   GITHUB_TOKEN  GitHub API の認証 (任意)
#
# GitHub Actions と手元で同じ手順を使うため script にまとめる。要約結果の検証に不適合が
# あっても、抽出要約だけで描画できるため build は止めない。
set -euo pipefail

out_dir="${OUT_DIR:-.work/out}"
data_dir="${DATA_DIR:-.work/data}"
config="${CONFIG:-dev-trend.toml}"
export PYTHONPATH=src

devtrend() {
  python3 -m devtrend --config "$config" --out "$out_dir" "$@"
}

devtrend collect --snapshots "$data_dir/snapshots"
devtrend prepare --summaries "$data_dir/summaries"
if ! devtrend check --summaries "$data_dir/summaries"; then
  echo "::warning::不適合の要約結果があるため、該当項目は抽出要約のみで描画する"
fi
devtrend render --summaries "$data_dir/summaries"

mkdir -p docs
install -m 0644 "$out_dir/report.html" docs/index.html
install -m 0644 "$out_dir/report.txt" docs/report.txt
install -m 0644 "$out_dir/report.md" docs/report.md
echo "report: docs/index.html, docs/report.txt, docs/report.md を更新した"
