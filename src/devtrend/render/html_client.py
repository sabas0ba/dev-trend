"""HTML レポート用のスタイルシートとクライアント側スクリプト。

外部資源を読み込まず単一 HTML ファイルで完結させるため、CSS と ES module を
インライン埋め込み用の定数として保持する。スクリプトが動作しない環境でも、サーバー側で
描画した全期間の図と表をそのまま閲覧できる構成 (Progressive Enhancement) とする。
"""

from __future__ import annotations

from typing import Final

CSS: Final = r"""
:root {
  color-scheme: light dark;
  --surface: #fcfcfb; --surface-2: #f3f2ee; --page: #f9f9f7; --ink: #0b0b0b; --ink-2: #52514e; --muted: #898781;
  --grid: #e1e0d9; --axis: #c3c2b7; --border: rgba(11,11,11,0.12); --shadow: rgba(11,11,11,0.16);
  --shade: rgba(11,11,11,0.07); --accent-bg: rgba(42,120,214,0.12);
  --merged: #2a78d6; --open: #1baf7a; --closed: #eb6834; --branch: #898781; --local: #898781;
  --s1: #2a78d6; --s2: #eb6834; --s3: #1baf7a; --s4: #eda100; --s5: #e87ba4; --s6: #008300; --s7: #4a3aa7; --s8: #e34948;
  --other: #c3c2b7; --target: #fff3c4;
}
@media (prefers-color-scheme: dark) {
  :root {
    --surface: #1a1a19; --surface-2: #242422; --page: #0d0d0d; --ink: #ffffff; --ink-2: #c3c2b7; --muted: #898781;
    --grid: #2c2c2a; --axis: #4a4a46; --border: rgba(255,255,255,0.12); --shadow: rgba(0,0,0,0.50);
    --shade: rgba(0,0,0,0.42); --accent-bg: rgba(57,135,229,0.20);
    --merged: #3987e5; --open: #199e70; --closed: #d95926; --branch: #898781; --local: #898781;
    --s1: #3987e5; --s2: #d95926; --s3: #199e70; --s4: #c98500; --s5: #d55181; --s6: #008300; --s7: #9085e9; --s8: #e66767;
    --other: #383835; --target: #3a3200;
  }
}
html { background: var(--page); color: var(--ink); font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; -webkit-text-size-adjust: 100%; }
body { margin: 0 auto; max-width: 1040px; padding: 16px 20px 48px; }
[hidden] { display: none !important; }
h1 { font-size: 20px; margin: 0; }
h2 { font-size: 16px; margin: 0; }
h3 { font-size: 14px; margin: 0 0 6px; }
.muted { color: var(--muted); }
a { color: inherit; }
.ext-link { text-decoration: underline; text-decoration-color: var(--axis); text-underline-offset: 2px; }
.ext-link:hover { text-decoration-color: var(--ink); }
.brand-link { text-decoration: none; }
.brand-link:hover { text-decoration: underline; text-underline-offset: 3px; }
.header-top { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 8px; margin-bottom: 4px; }
.meta-line { margin: 2px 0 6px; font-variant-numeric: tabular-nums; }
.gh-pill {
  display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px;
  font-size: 12px; font-weight: 500; color: var(--ink-2); background: var(--surface-2);
  border: 1px solid var(--border); border-radius: 999px; text-decoration: none; white-space: nowrap;
}
.gh-pill:hover { color: var(--ink); border-color: var(--axis); background: var(--grid); }
.legend { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 6px 0; padding: 0 12px; color: var(--ink-2); font-size: 12px; }
header .legend { padding: 0; }
.key i { display: inline-block; width: 14px; height: 8px; margin-right: 6px; border-radius: 0 3px 3px 0; vertical-align: middle; background: var(--muted); }
.key.merged i { background: var(--merged); } .key.open i { background: var(--open); } .key.closed i { background: var(--closed); }
.key.branch i { background: var(--branch); } .key.local i { background: transparent; border: 1.5px dashed var(--local); box-sizing: border-box; }
.key i.dot { width: 8px; height: 8px; border-radius: 50%; background: var(--ink-2); }
.key i.dot.unpushed { background: var(--surface); border: 2px solid var(--ink-2); box-sizing: border-box; }
.sw { display: inline-block; width: 10px; height: 10px; border-radius: 2px; vertical-align: middle; }
.key i.sw { width: 14px; height: 8px; border-radius: 2px; }
i.sw.s1{background:var(--s1)} i.sw.s2{background:var(--s2)} i.sw.s3{background:var(--s3)} i.sw.s4{background:var(--s4)}
i.sw.s5{background:var(--s5)} i.sw.s6{background:var(--s6)} i.sw.s7{background:var(--s7)} i.sw.s8{background:var(--s8)} i.sw.other{background:var(--other)}

/* コントロールパネル (検索・状態・期間) */
.controls {
  margin: 14px 0 20px; padding: 10px 12px; background: var(--surface);
  border: 1px solid var(--border); border-radius: 6px; display: flex; flex-direction: column; gap: 8px;
}
.controls-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.search-box { flex: 1 1 240px; min-width: 180px; }
.search-box input {
  width: 100%; box-sizing: border-box; padding: 5px 10px; font: inherit; font-size: 13px;
  color: var(--ink); background: var(--page); border: 1px solid var(--border); border-radius: 4px;
}
.user-select {
  padding: 5px 8px; font: inherit; font-size: 12.5px; color: var(--ink);
  background: var(--page); border: 1px solid var(--border); border-radius: 4px; max-width: 200px;
}
.search-box input:focus, .user-select:focus, .range-inputs input:focus { outline: 2px solid var(--merged); outline-offset: -1px; }
.state-filters, .range-presets { display: flex; flex-wrap: wrap; gap: 4px; }
button.chip, button.btn-small, button.btn-step {
  font: inherit; font-size: 12px; line-height: 1.3; padding: 4px 8px; cursor: pointer;
  color: var(--ink-2); background: var(--surface-2); border: 1px solid var(--border); border-radius: 4px;
}
button.chip:hover, button.btn-small:hover, button.btn-step:hover:not(:disabled) {
  color: var(--ink); border-color: var(--axis); background: var(--grid);
}
button.chip.is-active {
  color: var(--ink); font-weight: 600; background: var(--accent-bg); border-color: var(--merged);
}
button.btn-step:disabled { opacity: 0.4; cursor: default; }
.sw-state { display: inline-block; width: 8px; height: 8px; margin-right: 4px; border-radius: 2px; vertical-align: middle; background: var(--branch); }
.sw-state.merged { background: var(--merged); } .sw-state.open { background: var(--open); } .sw-state.closed { background: var(--closed); }
.sw-state.local { background: transparent; border: 1.5px dashed var(--local); box-sizing: border-box; }
.controls-status { margin-left: auto; display: flex; align-items: center; gap: 8px; font-size: 12px; font-variant-numeric: tabular-nums; }
.range-inputs { display: flex; align-items: center; gap: 4px; margin-left: auto; font-variant-numeric: tabular-nums; }
.range-inputs input[type="date"] {
  font: inherit; font-size: 12px; padding: 3px 6px; color: var(--ink);
  background: var(--page); border: 1px solid var(--border); border-radius: 4px;
}

/* 期間ドラッグ選択ブラシ */
.brush {
  position: relative; height: 32px; background: var(--page); border: 1px solid var(--border);
  border-radius: 4px; overflow: hidden; user-select: none; touch-action: none; cursor: crosshair;
}
.brush svg { width: 100%; height: 100%; display: block; pointer-events: none; }
.brush .spark-bar { fill: var(--merged); opacity: 0.35; }
.brush .spark-week { stroke: var(--grid); stroke-width: 1; }
.brush-shade { position: absolute; top: 0; bottom: 0; background: var(--shade); pointer-events: none; }
.brush-shade-left { left: 0; }
.brush-shade-right { right: 0; }
.brush-window {
  position: absolute; top: 0; bottom: 0; box-sizing: border-box;
  border-top: 2px solid var(--merged); border-bottom: 2px solid var(--merged);
  background: rgba(42,120,214,0.06); cursor: grab;
}
.brush-window:active { cursor: grabbing; }
.brush-handle {
  position: absolute; top: 0; bottom: 0; width: 10px; padding: 0; border: 0;
  background: transparent; cursor: ew-resize; display: flex; align-items: center; justify-content: center;
}
.brush-handle::after {
  content: ""; display: block; width: 4px; height: 16px; border-radius: 2px; background: var(--merged);
}
.brush-handle-w { left: -5px; }
.brush-handle-e { right: -5px; }
.brush-handle:focus-visible::after { outline: 2px solid var(--ink); }

/* セクション見出しとリポジトリ別 Collapse カード */
.section-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin: 26px 0 8px; }
.section-actions { display: flex; gap: 4px; }
figure { margin: 12px 0; padding: 8px 0 4px; background: var(--surface); border: 1px solid var(--border); border-radius: 6px; }
figcaption { padding: 0 12px 4px; font-weight: 600; }
details.repo-card { margin: 10px 0; background: var(--surface); border: 1px solid var(--border); border-radius: 6px; }
summary.repo-summary {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 7px 12px; font-weight: 600; font-size: 14px; color: var(--ink); cursor: pointer; list-style: none;
}
summary.repo-summary::-webkit-details-marker { display: none; }
.repo-title { display: inline-flex; align-items: center; gap: 7px; min-width: 0; }
.chevron {
  display: inline-block; width: 0; height: 0;
  border-top: 4px solid transparent; border-bottom: 4px solid transparent; border-left: 6px solid var(--muted);
  transition: transform 0.12s ease;
}
details.repo-card[open] > summary.repo-summary .chevron { transform: rotate(90deg); }
details.repo-card[open] > summary.repo-summary { border-bottom: 1px solid var(--grid); }
.repo-meta { font-weight: 400; font-size: 12px; font-variant-numeric: tabular-nums; }
.repo-body { padding: 4px 0; }
.repo-details-body { padding: 4px 12px 8px; }
.repo-details-body .item { margin: 10px 0; }
.empty-msg { margin: 12px 0; padding: 12px; text-align: center; background: var(--surface); border: 1px dashed var(--border); border-radius: 6px; }

/* スイムレーンと週次 SVG */
svg { display: block; width: 100%; height: auto; font: 12px system-ui, -apple-system, "Segoe UI", sans-serif; }
.grid { stroke: var(--grid); stroke-width: 1; }
.axis { fill: var(--muted); font-size: 11px; font-variant-numeric: tabular-nums; }
.lane .lane-bg { fill: transparent; }
.lane:hover .lane-bg, .lane:focus .lane-bg { fill: var(--grid); }
.lane { outline: none; }
.lane-sep { stroke: var(--grid); stroke-width: 0.75; }
.branch { fill: var(--ink); } .ref { fill: var(--ink-2); font-variant-numeric: tabular-nums; }
.marker { fill: var(--ink-2); font-weight: 700; } .headline { fill: var(--ink-2); }
.lane .bar { fill: var(--branch); }
.lane.merged .bar { fill: var(--merged); } .lane.open .bar { fill: var(--open); } .lane.closed .bar { fill: var(--closed); }
.lane.local .bar { fill: none; stroke: var(--local); stroke-width: 1.5; stroke-dasharray: 4 3; }
.idle { stroke: var(--axis); stroke-width: 1; stroke-dasharray: 2 4; }
.commit-hit { fill: transparent; pointer-events: all; }
.commit { fill: var(--ink-2); stroke: var(--surface); stroke-width: 1.5; transition: r 0.1s ease; }
.commit.unpushed { fill: var(--surface); stroke: var(--ink-2); stroke-width: 2; }
.commit-node:hover .commit { stroke: var(--ink); stroke-width: 2; }
.weekly .seg.s1{fill:var(--s1)} .weekly .seg.s2{fill:var(--s2)} .weekly .seg.s3{fill:var(--s3)} .weekly .seg.s4{fill:var(--s4)}
.weekly .seg.s5{fill:var(--s5)} .weekly .seg.s6{fill:var(--s6)} .weekly .seg.s7{fill:var(--s7)} .weekly .seg.s8{fill:var(--s8)} .weekly .seg.other{fill:var(--other)}
.weekly .seg:hover { opacity: 0.8; }
.value { fill: var(--ink-2); font-size: 11px; font-variant-numeric: tabular-nums; }

/* 表と詳細 */
.table-wrap { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-size: 13px; }
th, td { text-align: left; padding: 4px 8px; border-bottom: 1px solid var(--grid); vertical-align: top; }
th { color: var(--ink-2); font-weight: 600; }
td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.state { white-space: nowrap; } .state::before { content: ""; display: inline-block; width: 8px; height: 8px; margin-right: 6px; border-radius: 2px; background: var(--branch); }
.state.merged::before { background: var(--merged); } .state.open::before { background: var(--open); } .state.closed::before { background: var(--closed); }
.state.local::before { background: transparent; border: 1.5px dashed var(--local); box-sizing: border-box; }
.item { margin: 12px 0; padding: 10px 12px; background: var(--surface); border: 1px solid var(--border); border-radius: 6px; }
.repo-details-body .item { background: var(--page); }
.item:target { background: var(--target); }
.item h3 { word-break: break-word; }
.item dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 2px 12px; margin: 6px 0; font-size: 13px; }
.item dt { color: var(--muted); } .item dd { margin: 0; word-break: break-word; }
.summary { margin: 6px 0; } .summary b { color: var(--ink-2); margin-right: 6px; }
details summary { cursor: pointer; color: var(--ink-2); font-size: 13px; }
code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }
ul { margin: 6px 0; padding-left: 20px; }

/* ホバーツールチップ / モバイル詳細シート */
.dt-tooltip {
  position: fixed; z-index: 1000; max-width: 440px; padding: 8px 10px;
  background: var(--surface); color: var(--ink); border: 1px solid var(--axis);
  border-radius: 6px; box-shadow: 0 6px 20px var(--shadow);
  font-size: 12px; line-height: 1.45; pointer-events: none;
}
.dt-tooltip.is-pinned { pointer-events: auto; }
.tip-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 8px; }
.tip-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px; font-weight: 600; margin-bottom: 3px; }
.tip-close {
  font: inherit; font-size: 14px; line-height: 1; padding: 2px 6px; cursor: pointer;
  color: var(--ink-2); background: var(--surface-2); border: 1px solid var(--border); border-radius: 4px;
}
.tip-sub { color: var(--ink-2); font-size: 11.5px; margin-bottom: 4px; font-variant-numeric: tabular-nums; }
.tip-title { font-weight: 600; margin: 3px 0; }
.tip-summary { color: var(--ink-2); margin: 4px 0; }
.tip-commits { list-style: none; margin: 4px 0 0; padding: 4px 0 0; border-top: 1px solid var(--grid); display: flex; flex-direction: column; gap: 3px; }
.tip-commit { display: grid; grid-template-columns: auto 1fr auto; gap: 6px; align-items: baseline; }
.tip-sha { color: var(--muted); font-size: 11px; }
.tip-subj { word-break: break-word; }
.tip-stat { color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; font-size: 11px; }
.tip-hint { margin-top: 4px; color: var(--muted); font-size: 11px; }
.tip-actions {
  display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; padding-top: 6px; border-top: 1px solid var(--grid);
}
.tip-btn {
  display: inline-flex; align-items: center; padding: 4px 10px; font: inherit; font-size: 12px; font-weight: 600;
  color: var(--ink); background: var(--surface-2); border: 1px solid var(--axis); border-radius: 4px;
  text-decoration: none; cursor: pointer;
}
.tip-btn:hover { background: var(--grid); }

/* フッター */
.report-footer {
  margin-top: 36px; padding-top: 12px; border-top: 1px solid var(--grid);
  display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px;
  font-size: 12px; color: var(--muted);
}

/* モバイル最適化 */
@media (max-width: 680px) {
  body { padding: 12px 12px 64px; }
  h1 { font-size: 18px; }
  .controls { padding: 10px; gap: 8px; margin: 10px 0 16px; }
  .search-box { flex: 1 1 100%; }
  .search-box input, .user-select { font-size: 16px; padding: 7px 10px; }
  /* select の最小幅は既定で最長の option 文字列幅になり、長い関係者名でページが横にはみ出すため 0 に下げる。 */
  .user-select { flex: 1 1 100%; width: 100%; min-width: 0; max-width: none; }
  .state-filters, .range-presets { flex: 1 1 100%; flex-wrap: wrap; }
  button.chip, button.btn-small, button.btn-step { padding: 5px 9px; font-size: 12px; white-space: nowrap; }
  .controls-status { width: 100%; justify-content: space-between; margin-left: 0; }
  .range-inputs { width: 100%; margin-left: 0; justify-content: space-between; }
  .range-inputs input[type="date"] { flex: 1 1 0; min-width: 0; font-size: 14px; padding: 5px 6px; }
  .brush { height: 38px; }
  .brush-handle { width: 22px; }
  .brush-handle-w { left: -11px; }
  .brush-handle-e { right: -11px; }
  .brush-handle::after { width: 5px; height: 20px; }

  /* スクリプト無効時のみ横スクロールで文字の縮小を防ぐ (有効時は等倍 2 段 SVG で描画する) */
  body:not(.is-mobile-view) .repo-body { overflow-x: auto; -webkit-overflow-scrolling: touch; }
  body:not(.is-mobile-view) .repo-body svg.lanes { min-width: 680px; }

  summary.repo-summary { padding: 8px 10px; font-size: 13.5px; }
  .repo-details-body { padding: 4px 8px 8px; }

  /* items 一覧表を横スクロール不要のカードリストに変形する */
  .table-wrap { overflow-x: visible; }
  table.weekly-table { display: block; overflow-x: auto; -webkit-overflow-scrolling: touch; }
  table.items, table.items tbody { display: block; }
  table.items thead { display: none; }
  table.items tbody tr {
    display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 10px;
    margin: 8px 0; padding: 10px 12px; background: var(--surface);
    border: 1px solid var(--border); border-radius: 6px;
  }
  table.items tbody td { padding: 0; border: 0; font-size: 12.5px; }
  table.items td:empty { display: none; }
  table.items td[data-col="state"] { order: 1; }
  table.items td[data-col="branch"] { order: 2; font-weight: 600; font-size: 13.5px; word-break: break-word; }
  table.items td[data-col="ref"] { order: 3; color: var(--ink-2); font-variant-numeric: tabular-nums; }
  table.items td[data-col="repo"] { order: 4; margin-left: auto; color: var(--muted); font-size: 12px; }
  table.items td[data-col="people"] { order: 5; flex: 1 0 100%; color: var(--ink-2); }
  table.items td[data-col="period"] { order: 6; color: var(--ink-2); font-variant-numeric: tabular-nums; }
  table.items td[data-col="commits"] { order: 7; color: var(--ink-2); text-align: left; }
  table.items td[data-col="commits"]::after { content: " commits"; }
  table.items td[data-col="diff"] { order: 8; color: var(--ink-2); text-align: left; }
  table.items td[data-col="comments"] { order: 9; color: var(--muted); text-align: left; }
  table.items td[data-col="comments"]::before { content: "comments "; }
  table.items td[data-col="review"] { order: 10; color: var(--ink-2); font-size: 11.5px; }
  table.items td[data-col="summary"] {
    order: 11; flex: 1 0 100%; margin-top: 3px; padding-top: 4px;
    border-top: 1px solid var(--grid); color: var(--ink); font-size: 13px;
  }

  .dt-tooltip.is-pinned {
    left: 10px !important; right: 10px !important; bottom: 12px !important; top: auto !important;
    max-width: none; max-height: 62vh; overflow-y: auto; padding: 10px 12px; font-size: 13px;
  }
  .dt-tooltip.is-pinned .tip-commit { grid-template-columns: auto 1fr; }
  .dt-tooltip.is-pinned .tip-stat { grid-column: 2; justify-self: start; }
}
"""

CLIENT_JS: Final = r"""
const dataEl = document.getElementById("devtrend-data");
if (dataEl) {
  const DATA = JSON.parse(dataEl.textContent);

  const WIDTH = 960, LABEL_WIDTH = 250, RIGHT_PAD = 16;
  const LANE_HEIGHT = 28, HEADER_HEIGHT = 24, BAR_HEIGHT = 12, DOT_RADIUS = 4;
  const M_WIDTH = 380, M_PAD_L = 10, M_PAD_R = 12, M_HEADER_H = 22, M_LANE_H = 48;
  const WEEKLY_HEIGHT = 180, WEEKLY_LEFT = 48, WEEKLY_BOTTOM = 28, MAX_BAR_WIDTH = 24, STACK_GAP = 2;
  const MAX_SERIES = 8;
  const MS_PER_DAY = 86400000;
  const mobileMql = window.matchMedia("(max-width: 680px)");
  const isMobile = () => mobileMql.matches;

  const parseDay = (iso) => {
    const [y, m, d] = iso.split("-").map(Number);
    return Math.floor(Date.UTC(y, m - 1, d) / MS_PER_DAY);
  };
  const formatDay = (dayNum) => new Date(dayNum * MS_PER_DAY).toISOString().slice(0, 10);
  const shortDate = (dayNum) => formatDay(dayNum).slice(5);
  const weekStart = (dayNum) => dayNum - (((dayNum + 3) % 7 + 7) % 7);
  const weekLabel = (mondayNum) => {
    const thuYear = new Date((mondayNum + 3) * MS_PER_DAY).getUTCFullYear();
    const jan4 = parseDay(`${thuYear}-01-04`);
    const week1Mon = weekStart(jan4);
    const weekNo = Math.floor((mondayNum - week1Mon) / 7) + 1;
    return `W${String(weekNo).padStart(2, "0")}`;
  };
  const weeksIn = (startNum, endNum) => {
    const out = [];
    for (let m = weekStart(startNum); m <= endNum; m += 7) out.push(m);
    return out;
  };
  const fmt = (v) => {
    const s = v.toFixed(1);
    return s.endsWith(".0") ? s.slice(0, -2) : s;
  };
  const esc = (s) => String(s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
  const formatPerson = (name) => (name.includes(" ") || name.startsWith("@") ? name : `@${name}`);
  const fitText = (text, widthPx, fontPx = 12) => {
    let budget = widthPx;
    let out = "";
    for (const ch of text) {
      const w = ch.codePointAt(0) > 0x2e7f ? fontPx : fontPx * 0.58;
      if (budget - w < fontPx) return out ? `${out}…` : "";
      budget -= w;
      out += ch;
    }
    return out;
  };
  const barPath = (x0, x1, y, h, rounded) => {
    if (!rounded || x1 - x0 < 8) {
      return `M${fmt(x0)},${fmt(y)}H${fmt(x1)}V${fmt(y + h)}H${fmt(x0)}Z`;
    }
    const r = 4;
    return `M${fmt(x0)},${fmt(y)}H${fmt(x1 - r)}Q${fmt(x1)},${fmt(y)} ${fmt(x1)},${fmt(y + r)}` +
      `V${fmt(y + h - r)}Q${fmt(x1)},${fmt(y + h)} ${fmt(x1 - r)},${fmt(y + h)}H${fmt(x0)}Z`;
  };
  const niceCeiling = (v) => {
    if (v <= 0) return 1;
    const mag = 10 ** (String(v).length - 1);
    for (const step of [1, 2, 5, 10]) {
      if (v <= step * mag) return step * mag;
    }
    return v;
  };

  // アイテムと日付別コミットの索引を構築する。
  const minDay = parseDay(DATA.range.start);
  const maxDay = parseDay(DATA.range.end);
  const totalDays = maxDay - minDay + 1;
  const itemByKey = new Map();
  let totalItemCount = 0;

  for (const repo of DATA.repos) {
    for (const item of repo.items) {
      item.repo = repo;
      item.startDay = parseDay(item.start);
      item.endDay = parseDay(item.end);
      item.commitsByDate = new Map();
      for (const c of item.commits) {
        c.day = parseDay(c.date);
        const list = item.commitsByDate.get(c.date);
        if (list) list.push(c);
        else item.commitsByDate.set(c.date, [c]);
      }
      itemByKey.set(item.key, item);
      totalItemCount += 1;
    }
  }

  // ネイティブ SVG <title> を除去し、カスタムツールチップとの二重表示を防ぐ。
  const stripNativeTitles = (root) => {
    for (const t of root.querySelectorAll("svg title")) t.remove();
  };
  stripNativeTitles(document);

  // <summary> 内の外部リンクをクリックした際に <details> が開閉しないようにする。
  document.addEventListener("click", (e) => {
    const link = e.target.closest("summary a");
    if (link) e.stopPropagation();
  });

  // スイムレーンのアンカー遷移時、折りたたまれていた詳細グループとコミット一覧を自動で開く。
  const revealTargetItem = (hash, openCommits = false) => {
    if (!hash || !hash.startsWith("#")) return;
    const target = document.getElementById(hash.slice(1));
    if (!target) return;
    const group = target.closest("details.repo-details-group");
    if (group && !group.open) group.open = true;
    if (openCommits) {
      const commitsDetails = target.querySelector("details.item-commits");
      if (commitsDetails) commitsDetails.open = true;
    }
  };
  let lastPointerType = "mouse";
  document.addEventListener("pointerdown", (e) => {
    if (e.pointerType) lastPointerType = e.pointerType;
  }, { passive: true });

  document.addEventListener("click", (e) => {
    const tableAnchor = e.target.closest("table.items a[href^='#']");
    if (tableAnchor) {
      revealTargetItem(tableAnchor.getAttribute("href"), false);
      return;
    }
    const lane = e.target.closest("a.lane");
    if (lane && lastPointerType !== "touch" && !isMobile()) {
      const commitNode = e.target.closest(".commit-node");
      revealTargetItem(lane.getAttribute("href"), Boolean(commitNode));
    }
  });
  window.addEventListener("hashchange", () => revealTargetItem(location.hash, false));
  if (location.hash) revealTargetItem(location.hash, false);

  // 一括 Expand / Collapse ボタン。
  for (const btn of document.querySelectorAll("[data-collapse-target]")) {
    btn.addEventListener("click", () => {
      const scope = btn.dataset.collapseTarget === "lanes" ? "#dt-lanes-list" : "#dt-details-list";
      const open = btn.dataset.collapseAction === "expand";
      for (const d of document.querySelectorAll(`${scope} details.repo-card`)) {
        if (!d.hidden) d.open = open;
      }
    });
  }

  // --- 状態管理と再描画 ---------------------------------------------------------
  const state = {
    query: "",
    userFilter: "",
    stateFilter: "all",
    selStart: minDay,
    selEnd: maxDay,
  };

  const searchInput = document.getElementById("dt-search");
  const userSelect = document.getElementById("dt-user");
  const statesBox = document.getElementById("dt-states");
  const presetsBox = document.getElementById("dt-presets");
  const sinceInput = document.getElementById("dt-since");
  const untilInput = document.getElementById("dt-until");
  const prevBtn = document.getElementById("dt-prev");
  const nextBtn = document.getElementById("dt-next");
  const resetBtn = document.getElementById("dt-reset");
  const countEl = document.getElementById("dt-count");
  const rangeLabelEl = document.getElementById("dt-range-label");
  const brushEl = document.getElementById("dt-brush");
  const brushWin = document.getElementById("dt-brush-win");
  const shadeL = document.getElementById("dt-shade-l");
  const shadeR = document.getElementById("dt-shade-r");
  const handleW = document.getElementById("dt-handle-w");
  const handleE = document.getElementById("dt-handle-e");
  const weeklyFig = document.getElementById("dt-weekly-svg-wrap");
  const weeklyTbl = document.getElementById("dt-weekly-tbody");
  const weeklyHead = document.getElementById("dt-weekly-thead");

  const itemRowMap = new Map();
  for (const tr of document.querySelectorAll("table.items tbody tr[data-item-key]")) {
    itemRowMap.set(tr.dataset.itemKey, tr);
  }
  const itemSecMap = new Map();
  for (const sec of document.querySelectorAll("section.item[data-item-key]")) {
    itemSecMap.set(sec.dataset.itemKey, sec);
  }
  const laneCardMap = new Map();
  for (const card of document.querySelectorAll("#dt-lanes-list details.repo-card[data-repo]")) {
    laneCardMap.set(card.dataset.repo, card);
  }
  const detailCardMap = new Map();
  for (const card of document.querySelectorAll("#dt-details-list details.repo-card[data-repo]")) {
    detailCardMap.set(card.dataset.repo, card);
  }

  const matchesItem = (item, tokens) => {
    if (item.endDay < state.selStart || item.startDay > state.selEnd) return false;
    if (state.userFilter && !(item.people || []).includes(state.userFilter)) return false;
    if (state.stateFilter !== "all" && item.state !== state.stateFilter) return false;
    for (const tok of tokens) {
      if (!item.searchText.includes(tok)) return false;
    }
    return true;
  };

  const renderSwimlaneSvg = (repo, items, weeks) => {
    const mob = isMobile();
    const days = state.selEnd - state.selStart + 1;
    const W = mob ? M_WIDTH : WIDTH;
    const leftX = mob ? M_PAD_L : LABEL_WIDTH;
    const rightPad = mob ? M_PAD_R : RIGHT_PAD;
    const headerH = mob ? M_HEADER_H : HEADER_HEIGHT;
    const laneH = mob ? M_LANE_H : LANE_HEIGHT;
    const plotW = W - leftX - rightPad;
    const dayW = plotW / days;
    const xOf = (d) => leftX + (d - state.selStart) * dayW;
    const centerOf = (d) => xOf(d) + dayW / 2;
    const height = headerH + laneH * items.length + (mob ? 6 : 8);

    const out = [
      `<svg class="lanes" viewBox="0 0 ${W} ${height}" role="img" aria-label="${esc(repo.label)} のスイムレーン">`
    ];
    let lastLabelX = -999;
    const minGap = mob ? 52 : 40;
    const rightMargin = mob ? 32 : 40;
    for (const monday of weeks) {
      if (monday < state.selStart) continue;
      const x = xOf(monday);
      out.push(`<line class="grid" x1="${fmt(x)}" y1="${headerH}" x2="${fmt(x)}" y2="${height}"/>`);
      if (x - lastLabelX >= minGap && x + rightMargin <= W - rightPad) {
        out.push(`<text class="axis" x="${fmt(x + (mob ? 2 : 3))}" y="${headerH - (mob ? 7 : 8)}">${shortDate(monday)}</text>`);
        lastLabelX = x;
      }
    }
    items.forEach((item, idx) => {
      const top = headerH + laneH * idx;
      const barMid = mob ? top + 34 : top + laneH / 2;
      const pStart = Math.max(item.startDay, state.selStart);
      const pEnd = Math.min(item.endDay, state.selEnd);
      const x0 = xOf(pStart);
      const x1 = xOf(pEnd) + dayW;
      const endsInside = item.endDay <= state.selEnd;
      const y = barMid - BAR_HEIGHT / 2;

      out.push(`<a href="#${esc(item.htmlId)}" class="lane ${esc(item.state)}" data-item-key="${esc(item.key)}">`);
      if (mob && idx > 0) {
        out.push(`<line class="lane-sep" x1="0" y1="${top}" x2="${W}" y2="${top}"/>`);
      }
      out.push(`<rect class="lane-bg" x="0" y="${top}" width="${W}" height="${laneH}"/>`);
      if (mob) {
        const labelY = top + 15;
        const refPart = item.ref !== "-" ? item.ref : item.state;
        const primaryAuthor = item.authors && item.authors.length ? fitText(formatPerson(item.authors[0]), 92) : "";
        const rightMeta = [primaryAuthor, refPart].filter(Boolean).join(" ");
        out.push(`<text class="branch" x="${M_PAD_L}" y="${labelY}">${esc(fitText(item.branch, 220))}</text>`);
        out.push(`<text class="ref" x="${W - rightPad}" y="${labelY}" text-anchor="end">${esc(rightMeta)}</text>`);
      } else {
        out.push(`<text class="branch" x="8" y="${fmt(barMid + 4)}">${esc(fitText(item.branch, 180))}</text>`);
        out.push(`<text class="ref" x="${LABEL_WIDTH - 8}" y="${fmt(barMid + 4)}" text-anchor="end">${esc(item.ref)}</text>`);
      }
      out.push(`<path class="bar" d="${barPath(x0, x1, y, BAR_HEIGHT, endsInside && item.hasPr)}"/>`);
      if ((item.state === "branch" || item.state === "local") && endsInside) {
        out.push(`<line class="idle" x1="${fmt(x1)}" y1="${fmt(barMid)}" x2="${fmt(leftX + plotW)}" y2="${fmt(barMid)}"/>`);
      }
      const hitR = mob ? 13 : 8;
      const baseR = mob ? 4.4 : DOT_RADIUS;
      for (const [dateStr, dayCommits] of item.commitsByDate.entries()) {
        const cDay = dayCommits[0].day;
        if (cDay < pStart || cDay > pEnd) continue;
        const hasUnpushed = dayCommits.some((c) => !c.pushed);
        const cls = hasUnpushed ? "commit unpushed" : "commit";
        const r = dayCommits.length > 1 ? baseR + 1.2 : baseR;
        const cx = fmt(centerOf(cDay));
        const cy = fmt(barMid);
        out.push(
          `<g class="commit-node" data-item-key="${esc(item.key)}" data-date="${esc(dateStr)}">` +
          `<circle class="commit-hit" cx="${cx}" cy="${cy}" r="${hitR}"/>` +
          `<circle class="${cls}" cx="${cx}" cy="${cy}" r="${fmt(r)}"/></g>`
        );
      }
      const markerX = Math.min(x1 + (mob ? 5 : 6), W - rightPad - 8);
      out.push(`<text class="marker" x="${fmt(markerX)}" y="${fmt(barMid + 4)}">${esc(item.symbol)}</text>`);
      if (item.development) {
        const minHeadlineRoom = mob ? 84 : 60;
        const rightX = markerX + 14;
        const rightRoom = W - rightPad - rightX;
        const leftRoom = x0 - leftX - 8;
        if (rightRoom >= minHeadlineRoom) {
          out.push(`<text class="headline" x="${fmt(rightX)}" y="${fmt(barMid + 4)}">${esc(fitText(item.development, rightRoom))}</text>`);
        } else if (leftRoom >= minHeadlineRoom) {
          out.push(`<text class="headline" x="${fmt(x0 - 6)}" y="${fmt(barMid + 4)}" text-anchor="end">${esc(fitText(item.development, leftRoom))}</text>`);
        }
      }
      out.push("</a>");
    });
    out.push("</svg>");
    return out.join("");
  };

  const renderWeekly = (weeks) => {
    const mob = isMobile();
    const W = mob ? M_WIDTH : WIDTH;
    const left = mob ? 32 : WEEKLY_LEFT;
    const rightPad = mob ? 10 : RIGHT_PAD;
    const height = mob ? 172 : WEEKLY_HEIGHT;
    const maxBar = mob ? 18 : MAX_BAR_WIDTH;
    const series = DATA.repos.slice(0, MAX_SERIES);
    const other = DATA.repos.slice(MAX_SERIES);
    const weekIsos = weeks.map(formatDay);
    const labels = weeks.map(weekLabel);
    const totals = weekIsos.map((iso) => DATA.repos.reduce((acc, r) => acc + (r.weekly[iso] || 0), 0));
    const top = niceCeiling(Math.max(0, ...totals));
    const plotW = W - left - rightPad;
    const plotH = height - WEEKLY_BOTTOM - 8;
    const colW = plotW / Math.max(1, weeks.length);
    const barW = Math.min(maxBar, colW * 0.6);
    const baseline = 8 + plotH;
    const yOf = (v) => baseline - (v / top) * plotH;

    const out = [`<svg class="weekly" viewBox="0 0 ${W} ${height}" role="img" aria-label="週次コミット数">`];
    for (const tick of [0, top / 2, top]) {
      const y = yOf(tick);
      out.push(`<line class="grid" x1="${left}" y1="${fmt(y)}" x2="${W - rightPad}" y2="${fmt(y)}"/>`);
      out.push(`<text class="axis" x="${left - 6}" y="${fmt(y + 4)}" text-anchor="end">${fmt(tick)}</text>`);
    }
    let lastAxisCx = -999;
    weeks.forEach((monday, wi) => {
      const iso = weekIsos[wi];
      const label = labels[wi];
      const weekEndIso = formatDay(monday + 6);
      const cx = left + colW * wi + colW / 2;
      if (cx - lastAxisCx >= 28) {
        out.push(`<text class="axis" x="${fmt(cx)}" y="${height - 10}" text-anchor="middle">${esc(label)}</text>`);
        lastAxisCx = cx;
      }
      let stackBottom = baseline;
      const segs = series.map((r, i) => [`s${i + 1}`, r.label, r.weekly[iso] || 0]);
      if (other.length) {
        segs.push(["other", "Other", other.reduce((acc, r) => acc + (r.weekly[iso] || 0), 0)]);
      }
      for (const [cls, name, val] of segs) {
        if (val <= 0) continue;
        const segH = (val / top) * plotH;
        const yTop = stackBottom - segH;
        const drawH = Math.max(0, segH - (stackBottom !== baseline ? STACK_GAP : 0));
        out.push(
          `<rect class="seg ${cls}" x="${fmt(cx - barW / 2)}" y="${fmt(yTop)}" width="${fmt(barW)}" height="${fmt(drawH)}" ` +
          `data-week="${esc(label)}" data-week-range="${esc(iso)} .. ${esc(weekEndIso)}" ` +
          `data-series="${esc(name)}" data-count="${val}" data-total="${totals[wi]}"/>`
        );
        stackBottom = yTop;
      }
      if (totals[wi]) {
        out.push(`<text class="value" x="${fmt(cx)}" y="${fmt(yOf(totals[wi]) - 4)}" text-anchor="middle">${totals[wi]}</text>`);
      }
    });
    out.push("</svg>");
    if (weeklyFig) weeklyFig.innerHTML = out.join("");

    if (weeklyHead && weeklyTbl) {
      weeklyHead.innerHTML = `<tr><th>repo</th>${labels.map((l) => `<th>${esc(l)}</th>`).join("")}<th>total</th></tr>`;
      weeklyTbl.innerHTML = DATA.repos.map((r) => {
        let sum = 0;
        const cells = weekIsos.map((iso) => {
          const c = r.weekly[iso] || 0;
          sum += c;
          return `<td class="num">${c}</td>`;
        }).join("");
        const nameHtml = r.url
          ? `<a class="ext-link" href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.label)}</a>`
          : esc(r.label);
        return `<tr><th scope="row">${nameHtml}</th>${cells}<td class="num">${sum}</td></tr>`;
      }).join("");
    }
  };

  const syncBrushUi = () => {
    const leftPct = ((state.selStart - minDay) / totalDays) * 100;
    const rightPct = ((maxDay - state.selEnd) / totalDays) * 100;
    const widthPct = ((state.selEnd - state.selStart + 1) / totalDays) * 100;
    if (shadeL) shadeL.style.width = `${leftPct}%`;
    if (shadeR) shadeR.style.width = `${rightPct}%`;
    if (brushWin) {
      brushWin.style.left = `${leftPct}%`;
      brushWin.style.width = `${widthPct}%`;
    }
    const startIso = formatDay(state.selStart);
    const endIso = formatDay(state.selEnd);
    if (sinceInput && sinceInput.value !== startIso) sinceInput.value = startIso;
    if (untilInput && untilInput.value !== endIso) untilInput.value = endIso;
    if (rangeLabelEl) rangeLabelEl.textContent = `${startIso} .. ${endIso}`;
    if (prevBtn) prevBtn.disabled = state.selStart <= minDay;
    if (nextBtn) nextBtn.disabled = state.selEnd >= maxDay;

    const span = state.selEnd - state.selStart + 1;
    const isFull = state.selStart === minDay && state.selEnd === maxDay;
    if (presetsBox) {
      for (const btn of presetsBox.querySelectorAll("button[data-days]")) {
        const active = btn.dataset.days === "all"
          ? isFull
          : (!isFull && span === Number(btn.dataset.days));
        btn.classList.toggle("is-active", active);
      }
    }
  };

  const applyAll = () => {
    syncBrushUi();
    const tokens = state.query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const weeks = weeksIn(state.selStart, state.selEnd);
    let visibleCount = 0;
    let visibleRepos = 0;

    for (const repo of DATA.repos) {
      const matched = repo.items.filter((it) => matchesItem(it, tokens));
      visibleCount += matched.length;
      if (matched.length > 0) visibleRepos += 1;

      for (const it of repo.items) {
        const show = matched.includes(it);
        const tr = itemRowMap.get(it.key);
        if (tr) tr.hidden = !show;
        const sec = itemSecMap.get(it.key);
        if (sec) sec.hidden = !show;
      }

      const laneCard = laneCardMap.get(repo.id);
      if (laneCard) {
        laneCard.hidden = matched.length === 0;
        if (matched.length > 0) {
          const body = laneCard.querySelector(".repo-body");
          if (body) body.innerHTML = renderSwimlaneSvg(repo, matched, weeks);
          const badge = laneCard.querySelector("[data-role='count']");
          if (badge) badge.textContent = `${matched.length} ${matched.length === 1 ? "item" : "items"}`;
        }
      }

      const detailCard = detailCardMap.get(repo.id);
      if (detailCard) {
        detailCard.hidden = matched.length === 0;
        const badge = detailCard.querySelector("[data-role='count']");
        if (badge) badge.textContent = `${matched.length} ${matched.length === 1 ? "item" : "items"}`;
      }
    }

    const lanesEmpty = document.getElementById("dt-lanes-empty");
    if (lanesEmpty) lanesEmpty.hidden = visibleCount > 0;
    const itemsEmpty = document.getElementById("dt-items-empty");
    if (itemsEmpty) itemsEmpty.hidden = visibleCount > 0;
    const detailsEmpty = document.getElementById("dt-details-empty");
    if (detailsEmpty) detailsEmpty.hidden = visibleCount > 0;

    renderWeekly(weeks);

    if (countEl) {
      countEl.textContent = `${visibleCount} / ${totalItemCount} items (${visibleRepos} repos)`;
    }
    const isDefault = state.query === "" && state.userFilter === "" && state.stateFilter === "all" &&
      state.selStart === minDay && state.selEnd === maxDay;
    if (resetBtn) resetBtn.hidden = isDefault;
  };

  const setRange = (s, e) => {
    let start = Math.max(minDay, Math.min(maxDay, Math.round(s)));
    let end = Math.max(minDay, Math.min(maxDay, Math.round(e)));
    if (end < start) [start, end] = [end, start];
    if (start === state.selStart && end === state.selEnd) return;
    state.selStart = start;
    state.selEnd = end;
    applyAll();
  };

  // --- 検索と状態フィルタのイベント ---------------------------------------------
  if (searchInput) {
    searchInput.addEventListener("input", () => {
      state.query = searchInput.value;
      applyAll();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "/" && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName || "")) {
        e.preventDefault();
        searchInput.focus();
      } else if (e.key === "Escape" && document.activeElement === searchInput) {
        if (searchInput.value) {
          searchInput.value = "";
          state.query = "";
          applyAll();
        } else {
          searchInput.blur();
        }
      }
    });
  }

  if (userSelect) {
    userSelect.addEventListener("change", () => {
      state.userFilter = userSelect.value;
      applyAll();
    });
  }

  if (statesBox) {
    statesBox.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-state]");
      if (!btn) return;
      const next = btn.dataset.state;
      state.stateFilter = (state.stateFilter === next && next !== "all") ? "all" : next;
      for (const b of statesBox.querySelectorAll("button[data-state]")) {
        const active = b.dataset.state === state.stateFilter;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-pressed", String(active));
      }
      applyAll();
    });
  }

  // --- 期間プリセット・日付入力・前後シフト・ブラシ操作 --------------------------
  if (presetsBox) {
    presetsBox.addEventListener("click", (e) => {
      const btn = e.target.closest("button[data-days]");
      if (!btn) return;
      if (btn.dataset.days === "all") {
        setRange(minDay, maxDay);
        return;
      }
      const span = Math.min(totalDays, Number(btn.dataset.days));
      let end = state.selEnd;
      let start = end - span + 1;
      if (start < minDay) {
        start = minDay;
        end = Math.min(maxDay, start + span - 1);
      }
      setRange(start, end);
    });
  }

  if (sinceInput) {
    sinceInput.addEventListener("change", () => {
      if (!sinceInput.value) return;
      const d = parseDay(sinceInput.value);
      if (!Number.isNaN(d)) setRange(d, Math.max(d, state.selEnd));
    });
  }
  if (untilInput) {
    untilInput.addEventListener("change", () => {
      if (!untilInput.value) return;
      const d = parseDay(untilInput.value);
      if (!Number.isNaN(d)) setRange(Math.min(state.selStart, d), d);
    });
  }

  const shiftRange = (dir, fullJump) => {
    const span = state.selEnd - state.selStart + 1;
    const step = fullJump ? span : Math.min(7, span);
    let delta = dir * step;
    if (state.selStart + delta < minDay) delta = minDay - state.selStart;
    if (state.selEnd + delta > maxDay) delta = maxDay - state.selEnd;
    setRange(state.selStart + delta, state.selEnd + delta);
  };
  if (prevBtn) prevBtn.addEventListener("click", (e) => shiftRange(-1, e.shiftKey));
  if (nextBtn) nextBtn.addEventListener("click", (e) => shiftRange(1, e.shiftKey));

  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      state.query = "";
      state.userFilter = "";
      state.stateFilter = "all";
      state.selStart = minDay;
      state.selEnd = maxDay;
      if (searchInput) searchInput.value = "";
      if (userSelect) userSelect.value = "";
      if (statesBox) {
        for (const b of statesBox.querySelectorAll("button[data-state]")) {
          const active = b.dataset.state === "all";
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-pressed", String(active));
        }
      }
      applyAll();
    });
  }

  if (brushEl && brushWin) {
    const xToDay = (clientX) => {
      const rect = brushEl.getBoundingClientRect();
      const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
      return minDay + Math.min(totalDays - 1, Math.floor(ratio * totalDays));
    };

    let drag = null;
    brushEl.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      brushEl.setPointerCapture(e.pointerId);
      const rect = brushEl.getBoundingClientRect();
      const pxPerDay = Math.max(1, rect.width) / totalDays;
      if (e.target.closest("#dt-handle-w")) {
        drag = { mode: "w", anchorEnd: state.selEnd };
      } else if (e.target.closest("#dt-handle-e")) {
        drag = { mode: "e", anchorStart: state.selStart };
      } else if (e.target.closest("#dt-brush-win")) {
        drag = { mode: "pan", startX: e.clientX, origStart: state.selStart, origEnd: state.selEnd, pxPerDay };
      } else {
        const d = xToDay(e.clientX);
        drag = { mode: "new", anchor: d };
        setRange(d, d);
      }
    });
    brushEl.addEventListener("pointermove", (e) => {
      if (!drag) return;
      if (drag.mode === "w") {
        setRange(Math.min(xToDay(e.clientX), drag.anchorEnd), drag.anchorEnd);
      } else if (drag.mode === "e") {
        setRange(drag.anchorStart, Math.max(xToDay(e.clientX), drag.anchorStart));
      } else if (drag.mode === "pan") {
        const span = drag.origEnd - drag.origStart;
        let delta = Math.round((e.clientX - drag.startX) / drag.pxPerDay);
        if (drag.origStart + delta < minDay) delta = minDay - drag.origStart;
        if (drag.origEnd + delta > maxDay) delta = maxDay - drag.origEnd;
        setRange(drag.origStart + delta, drag.origEnd + delta);
      } else if (drag.mode === "new") {
        setRange(drag.anchor, xToDay(e.clientX));
      }
    });
    const endDrag = () => { drag = null; };
    brushEl.addEventListener("pointerup", endDrag);
    brushEl.addEventListener("pointercancel", endDrag);
    brushEl.addEventListener("dblclick", () => setRange(minDay, maxDay));

    const bindHandleKeys = (el, isStart) => {
      if (!el) return;
      el.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        const step = (e.shiftKey ? 7 : 1) * (e.key === "ArrowLeft" ? -1 : 1);
        if (isStart) setRange(Math.min(state.selEnd, state.selStart + step), state.selEnd);
        else setRange(state.selStart, Math.max(state.selStart, state.selEnd + step));
      });
    };
    bindHandleKeys(handleW, true);
    bindHandleKeys(handleE, false);
  }

  const syncViewportMode = (forceRender = false) => {
    const mob = isMobile();
    document.body.classList.toggle("is-mobile-view", mob);
    if (forceRender || mob) applyAll();
    else syncBrushUi();
  };
  syncViewportMode(false);
  mobileMql.addEventListener("change", () => syncViewportMode(true));

  // --- カスタムツールチップ / モバイル詳細シート (Commit / Lane / Weekly) --------
  const tip = document.getElementById("dt-tooltip");
  if (tip) {
    let activeTarget = null;
    let pinned = false;

    const el = (tag, cls, text) => {
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text !== undefined && text !== null) node.textContent = text;
      return node;
    };

    const hideTip = () => {
      activeTarget = null;
      pinned = false;
      tip.classList.remove("is-pinned");
      tip.hidden = true;
    };

    const wrapTop = (headNode, withClose) => {
      if (!withClose) return headNode;
      const top = el("div", "tip-top");
      top.appendChild(headNode);
      const closeBtn = el("button", "tip-close", "×");
      closeBtn.type = "button";
      closeBtn.setAttribute("aria-label", "閉じる");
      closeBtn.addEventListener("click", hideTip);
      top.appendChild(closeBtn);
      return top;
    };

    const appendCommitList = (parent, commits, maxItems, interactive) => {
      if (!commits.length) return;
      const ul = el("ul", "tip-commits");
      for (const c of commits.slice(0, maxItems)) {
        const li = el("li", "tip-commit");
        if (interactive && c.url) {
          const a = el("a", "ext-link tip-sha", c.sha);
          a.href = c.url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          li.appendChild(a);
        } else {
          li.appendChild(el("code", "tip-sha", c.sha));
        }
        li.appendChild(el("span", "tip-subj", c.subject || "(no subject)"));
        const who = c.author ? `${formatPerson(c.author)} · ` : "";
        const stat = `${who}+${c.additions} -${c.deletions}${c.pushed ? "" : " (unpushed)"}`;
        li.appendChild(el("span", "tip-stat", stat));
        ul.appendChild(li);
      }
      if (commits.length > maxItems) {
        ul.appendChild(el("li", "tip-hint", `+ 他 ${commits.length - maxItems} commits`));
      }
      parent.appendChild(ul);
    };

    const appendPeopleLine = (parent, item) => {
      const parts = [];
      if (item.authors && item.authors.length) {
        parts.push(`by ${item.authors.map(formatPerson).join(", ")}`);
      }
      if (item.participants && item.participants.length) {
        parts.push(`review/comment: ${item.participants.map(formatPerson).join(", ")}`);
      }
      if (parts.length) parent.appendChild(el("div", "tip-sub", parts.join(" · ")));
    };

    const appendPinnedActions = (parent, item, openCommits) => {
      const bar = el("div", "tip-actions");
      const jumpBtn = el("button", "tip-btn", "詳細へ移動 ↓");
      jumpBtn.type = "button";
      jumpBtn.addEventListener("click", () => {
        const hash = `#${item.htmlId}`;
        hideTip();
        revealTargetItem(hash, openCommits);
        location.hash = hash;
      });
      bar.appendChild(jumpBtn);
      if (item.prUrl) {
        const prLink = el("a", "tip-btn", `PR ${item.ref} を開く ↗`);
        prLink.href = item.prUrl;
        prLink.target = "_blank";
        prLink.rel = "noopener noreferrer";
        bar.appendChild(prLink);
      }
      parent.appendChild(bar);
    };

    const buildCommitTip = (item, dateStr, isPinned) => {
      const commits = item.commitsByDate.get(dateStr) || [];
      const frag = document.createDocumentFragment();
      const head = el("div", "tip-head");
      head.appendChild(el("span", "", `${item.repo.label} · ${item.branch}`));
      if (item.ref !== "-") head.appendChild(el("span", "muted", item.ref));
      frag.appendChild(wrapTop(head, isPinned));

      const add = commits.reduce((a, c) => a + c.additions, 0);
      const del = commits.reduce((a, c) => a + c.deletions, 0);
      const unit = commits.length === 1 ? "commit" : "commits";
      frag.appendChild(el("div", "tip-sub", `${dateStr} · ${commits.length} ${unit} · +${add} -${del}`));
      appendCommitList(frag, commits, isPinned ? 12 : 8, isPinned);
      if (isPinned) appendPinnedActions(frag, item, true);
      return frag;
    };

    const buildLaneTip = (item, isPinned) => {
      const frag = document.createDocumentFragment();
      const head = el("div", "tip-head");
      head.appendChild(el("span", `state ${item.state}`, `${item.symbol} ${item.state}`));
      head.appendChild(el("span", "", item.branch));
      if (item.ref !== "-") head.appendChild(el("span", "muted", item.ref));
      frag.appendChild(wrapTop(head, isPinned));

      if (item.prTitle) frag.appendChild(el("div", "tip-title", item.prTitle));
      appendPeopleLine(frag, item);

      const unit = item.commits.length === 1 ? "commit" : "commits";
      let meta = `${item.start} .. ${item.end} · ${item.commits.length} ${unit} · +${item.additions} -${item.deletions}`;
      if (item.unpushedCount) meta += ` (${item.unpushedCount} unpushed)`;
      if (item.ahead !== null && item.behind !== null) meta += ` · ahead ${item.ahead} / behind ${item.behind}`;
      frag.appendChild(el("div", "tip-sub", meta));

      if (item.development) frag.appendChild(el("div", "tip-summary", item.development));
      else if (item.extractText) frag.appendChild(el("div", "tip-summary", item.extractText));

      // 選択期間内の最新コミットをプレビューする。
      const inRange = item.commits.filter((c) => c.day >= state.selStart && c.day <= state.selEnd);
      const preview = (inRange.length ? inRange : item.commits).slice(-(isPinned ? 5 : 3)).reverse();
      appendCommitList(frag, preview, isPinned ? 5 : 3, isPinned);
      if (isPinned) appendPinnedActions(frag, item, false);
      return frag;
    };

    const buildSegTip = (seg, isPinned) => {
      const frag = document.createDocumentFragment();
      const head = el("div", "tip-head", `${seg.dataset.week} (${seg.dataset.weekRange})`);
      frag.appendChild(wrapTop(head, isPinned));
      frag.appendChild(
        el("div", "tip-sub", `${seg.dataset.series}: ${seg.dataset.count} commits (週合計 ${seg.dataset.total})`)
      );
      return frag;
    };

    const positionTip = (clientX, clientY) => {
      if (pinned && isMobile()) {
        tip.style.left = "";
        tip.style.top = "";
        return;
      }
      const pad = 14;
      const vw = document.documentElement.clientWidth;
      const vh = document.documentElement.clientHeight;
      const rect = tip.getBoundingClientRect();
      let x = clientX + pad;
      let y = clientY + pad;
      if (x + rect.width + 8 > vw) x = Math.max(8, clientX - rect.width - pad);
      if (y + rect.height + 8 > vh) y = Math.max(8, clientY - rect.height - pad);
      tip.style.left = `${x}px`;
      tip.style.top = `${y}px`;
    };

    const populateTip = (target, isPinned) => {
      tip.textContent = "";
      if (target.classList.contains("commit-node")) {
        const item = itemByKey.get(target.dataset.itemKey);
        if (!item) return false;
        tip.appendChild(buildCommitTip(item, target.dataset.date, isPinned));
        return true;
      }
      if (target.classList.contains("lane")) {
        const item = itemByKey.get(target.dataset.itemKey);
        if (!item) return false;
        tip.appendChild(buildLaneTip(item, isPinned));
        return true;
      }
      if (target.classList.contains("seg")) {
        tip.appendChild(buildSegTip(target, isPinned));
        return true;
      }
      return false;
    };

    const showForTarget = (target, clientX, clientY, pinNow = false) => {
      if (target !== activeTarget || pinNow !== pinned) {
        if (!populateTip(target, pinNow)) return;
        activeTarget = target;
        pinned = pinNow;
        tip.classList.toggle("is-pinned", pinned);
        tip.hidden = false;
      }
      positionTip(clientX, clientY);
    };

    document.addEventListener("pointermove", (e) => {
      if (pinned || e.pointerType === "touch") return;
      const target = e.target.closest?.(".commit-node, .lane, .seg");
      if (!target) {
        if (activeTarget) hideTip();
        return;
      }
      showForTarget(target, e.clientX, e.clientY, false);
    });

    document.addEventListener("click", (e) => {
      if (e.target.closest?.("#dt-tooltip")) return;
      const target = e.target.closest?.(".commit-node, .lane, .seg");
      if (target && (lastPointerType === "touch" || isMobile())) {
        e.preventDefault();
        e.stopPropagation();
        showForTarget(target, e.clientX || 16, e.clientY || 16, true);
        return;
      }
      if (pinned) hideTip();
    }, true);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && pinned) hideTip();
    });
    document.addEventListener("scroll", () => { if (activeTarget && !pinned) hideTip(); }, { passive: true });
    document.addEventListener("focusin", (e) => {
      if (pinned) return;
      const lane = e.target.closest?.(".lane");
      if (lane) {
        const r = lane.getBoundingClientRect();
        showForTarget(lane, r.left + 120, r.bottom, false);
      }
    });
    document.addEventListener("focusout", () => { if (!pinned) hideTip(); });
  }
}
"""
