#!/usr/bin/env bash
# collect、prepare、check、render を順に実行し、生成物を docs/ に配置する。
#
# 使用方法:
#   scripts/build-report.sh [prepare | render]
#
# 引数なしで全段階を実行する。prepare は collect と prepare (要約依頼の生成) まで、
# render は check と render 以降を行う。要約のエージェント step を両者の間に置くため、
# workflow は 2 回に分けて呼ぶ。
#
# 環境変数:
#   OUT_DIR   作業ディレクトリ (既定 .work/out)
#   DATA_DIR  data ブランチの checkout (既定 .work/data)。snapshots/ と summaries/ を持つ
#   CONFIG    設定ファイル (既定 dev-trend.toml)
#   GITHUB_TOKEN  GitHub API の認証 (任意)
#
# GitHub Actions と手元で同じ手順を使うため script にまとめる。要約結果の検証に不適合が
# あっても、抽出要約だけで描画できるため build は止めない。
#
# 入出力のパスは利用側リポジトリ (cwd) からの相対で解釈し、ツール本体は本 script の位置から
# 探す。composite action として別リポジトリから呼ばれても同じ手順で動く。
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
out_dir="${OUT_DIR:-.work/out}"
data_dir="${DATA_DIR:-.work/data}"
config="${CONFIG:-dev-trend.toml}"
export PYTHONPATH="$script_dir/../src"

devtrend() {
  python3 -m devtrend --config "$config" --out "$out_dir" "$@"
}

prepare() {
  devtrend collect --snapshots "$data_dir/snapshots"
  devtrend prepare --summaries "$data_dir/summaries"
}

render() {
  if ! devtrend check --summaries "$data_dir/summaries"; then
    echo "::warning::不適合の要約結果があるため、該当項目は抽出要約のみで描画する"
  fi
  devtrend render --summaries "$data_dir/summaries"

  mkdir -p docs
  install -m 0644 "$out_dir/report.html" docs/index.html
  install -m 0644 "$out_dir/report.txt" docs/report.txt
  install -m 0644 "$out_dir/report.md" docs/report.md
  echo "report: docs/index.html, docs/report.txt, docs/report.md を更新した"
}

case "${1:-all}" in
  prepare) prepare ;;
  render) render ;;
  all)
    prepare
    render
    ;;
  *)
    echo "使用方法: $0 [prepare | render]" >&2
    exit 2
    ;;
esac
