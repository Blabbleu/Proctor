// Generated from Blabbleu/Proctor:addons/proctor-office/art. Edit there, not in the Desktop release repo.
/* Third-party notice: marked 15.0.12
# License information

## Contribution License Agreement

If you contribute code to this project, you are implicitly allowing your code
to be distributed under the MIT license. You are also implicitly verifying that
all code is your original work. `</legalese>`

## Marked

Copyright (c) 2018+, MarkedJS (https://github.com/markedjs/)
Copyright (c) 2011-2018, Christopher Jeffrey (https://github.com/chjj/)

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.

## Markdown

Copyright © 2004, John Gruber
http://daringfireball.net/
All rights reserved.

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
* Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.
* Neither the name “Markdown” nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.

This software is provided by the copyright holders and contributors “as is” and any express or implied warranties, including, but not limited to, the implied warranties of merchantability and fitness for a particular purpose are disclaimed. In no event shall the copyright owner or contributors be liable for any direct, indirect, incidental, special, exemplary, or consequential damages (including, but not limited to, procurement of substitute goods or services; loss of use, data, or profits; or business interruption) however caused and on any theory of liability, whether in contract, strict liability, or tort (including negligence or otherwise) arising in any way out of the use of this software, even if advised of the possibility of such damage.

*/
import { createElement as h, useState, useRef, useLayoutEffect } from "react";
import {
  host,
  ROUTES_AREA,
  SIDEBAR_NAV_AREA,
  PALETTE_AREA,
  useValue,
  useQuery,
} from "@hermes/plugin-sdk";
const ID = "proctor-office",
  ROUTE = "/proctor-office",
  CSS = `.po {
  --ink: var(--foreground);
  --soft: var(--ui-text-secondary);
  --dim: var(--ui-text-tertiary);
  --line: var(--ui-stroke-secondary);
  --acc: var(--ui-accent, var(--accent));
  --ground: var(--background);
  --sheet: color-mix(in srgb, var(--ground) 95%, var(--ink));
  --tint: color-mix(in srgb, var(--ground) 89%, var(--acc));
  color: var(--ink);
  font: inherit;
  container-type: inline-size;
  height: 100%;
  min-height: 0;
  overflow: auto;
}
.po * {
  box-sizing: border-box;
}
.po h1,
.po h2,
.po p,
.po dl {
  margin: 0;
}
.po button {
  font: inherit;
  color: inherit;
}
.po-in {
  max-width: 1400px;
  padding: clamp(12px, 2.7cqw, 32px);
}
.po-head,
.po-brand,
.po-tools,
.po-top,
.po-tabs,
.po-idx,
.po-bottom,
.po-datahead {
  display: flex;
  align-items: center;
}
.po-head,
.po-top,
.po-bottom,
.po-datahead {
  justify-content: space-between;
  gap: 12px;
}
.po-head {
  margin-bottom: 18px;
  flex-wrap: wrap;
}
.po-brand {
  gap: 12px;
}
.po-mark {
  width: 40px;
  height: 40px;
  flex: none;
  background: var(--tint);
  color: var(--acc);
  border: 1px solid var(--line);
  padding: 6px;
}
.po h1 {
  font-size: clamp(21px, 3.4cqw, 32px);
  line-height: 1.1;
  letter-spacing: -0.045em;
  font-weight: 625;
}
.po-meta,
.po-sub,
.po-time,
.po-num {
  font: 10px/1.55 var(--font-mono, ui-monospace, monospace);
  letter-spacing: 0.09em;
  text-transform: uppercase;
}
.po-meta,
.po-time,
.po-num {
  color: var(--dim);
}
.po-meta {
  margin-bottom: 3px;
}
.po-tools {
  gap: 7px;
  flex-wrap: wrap;
}
.po-pair {
  display: inline-flex;
  background: var(--sheet);
  border: 1px solid var(--line);
  padding: 2px;
  border-radius: 5px;
}
.po-btn,
.po-pair button,
.po-tab,
.po-idx button,
.po-row {
  border: 0;
  background: transparent;
  cursor: pointer;
}
.po-pair button,
.po-btn {
  min-height: 30px;
  padding: 4px 10px;
  font-size: 12px;
}
.po-pair button {
  color: var(--soft);
  border-radius: 3px;
}
.po-pair button[aria-pressed="true"] {
  color: var(--acc);
  background: var(--tint);
  box-shadow: inset 0 0 0 1px var(--line);
}
.po button:focus-visible,
.po [role="button"]:focus-visible {
  outline: 2px solid var(--acc);
  outline-offset: -2px;
}
.po-btn:hover,
.po-tab:hover,
.po-idx button:hover,
.po-row:hover {
  background: var(--tint);
}
.po button:disabled {
  opacity: 0.45;
  cursor: default;
}
.po-frame {
  border: 1px solid var(--line);
  border-radius: 5px;
  overflow: hidden;
  background: var(--sheet);
}
.po-top,
.po-bottom {
  padding: 8px 12px;
  min-height: 39px;
  flex-wrap: wrap;
}
.po-top {
  border-bottom: 1px solid var(--line);
}
.po-sub {
  color: var(--soft);
  font-weight: 650;
}
.po-sub span {
  color: var(--acc);
  margin-right: 7px;
}
.po-time {
  font-size: 10px;
  letter-spacing: 0.025em;
}
.po-stage {
  overflow: auto;
  background-color: color-mix(in srgb, var(--ground) 95%, var(--acc));
  background-image: radial-gradient(var(--line) 0.66px, transparent 0.8px);
  background-size: 9px 9px;
  scrollbar-width: thin;
}
.po-canvas {
  position: relative;
  min-width: 100%;
  width: 100%;
  padding: clamp(9px, 2cqw, 22px) clamp(6px, 2.7cqw, 28px);
  transition: width 0.2s;
}
.po-canvas.zoom {
  width: 160%;
  min-width: 660px;
}
.po-canvas svg {
  width: 100%;
  max-height: 58vh;
  min-height: 120px;
  display: block;
}
.po-canvas.zoom svg {
  max-height: none;
}
.po-canvas image {
  image-rendering: pixelated;
}
.po-index {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border-block: 1px solid var(--line);
}
.po-idx {
  min-width: 0;
  border-right: 1px solid var(--line);
}
.po-idx:last-child {
  border: 0;
}
.po-idx button {
  padding: 9px 12px;
  width: 100%;
  display: flex;
  gap: 7px;
  align-items: center;
  justify-content: flex-start;
  text-align: left;
  font-size: 12px;
  min-height: 41px;
}
.po-idx button[aria-pressed="true"] {
  background: var(--tint);
}
.po-idx button strong {
  font-weight: 550;
}
.po-name {
  margin-left: auto;
  color: var(--dim);
  font: 11px var(--font-mono, monospace);
}
.po-bottom {
  font-size: 12px;
  color: var(--soft);
}
.po-bottom .po-btn,
.po-top .po-btn {
  border: 1px solid var(--line);
  border-radius: 3px;
  min-height: 25px;
}
.po-dossier {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(0, 1fr);
  gap: 22px;
  margin-top: 18px;
}
.po-tabs {
  gap: 12px;
  border-bottom: 1px solid var(--line);
}
.po-tab {
  color: var(--soft);
  font-size: 13px !important;
  padding: 6px 0 9px;
  border-bottom: 2px solid transparent;
}
.po-tab[aria-pressed="true"] {
  border-color: var(--acc);
  color: var(--ink);
}
.po-list {
  max-height: 250px;
  overflow: auto;
}
.po-row {
  display: flex;
  align-items: center;
  gap: 10px;
  border-bottom: 1px solid var(--line);
  width: 100%;
  padding: 9px 2px;
  text-align: left;
}
.po-row b {
  display: block;
  font-size: 13px;
  font-weight: 550;
}
.po-row small,
.po-msg,
.po-desc {
  display: block;
  color: var(--soft);
  font-size: 12px;
  line-height: 1.6;
}
.po-msg {
  padding: 10px 0;
}
.po-detail {
  border-top: 1px solid var(--line);
  padding-top: 9px;
  overflow-wrap: anywhere;
}
.po-detail h2 {
  font-size: 17px;
  line-height: 1.25;
  margin: 5px 0 8px;
  letter-spacing: -0.025em;
}
.po-detail dl {
  display: grid;
  grid-template-columns: auto 1fr;
  gap: 2px 12px;
  font-size: 12px;
  line-height: 1.6;
  margin: 9px 0;
}
.po-detail dt,
.po-detail time {
  color: var(--dim);
}
.po-detail dd {
  margin: 0;
}
.po-detail .po-event {
  display: flex;
  gap: 12px;
  font-size: 12px;
}
.po-tag {
  color: var(--acc);
  font: 11px/1.5 var(--font-mono, monospace);
}
.po-maplabel {
  font:
    600 4.2px ui-monospace,
    monospace;
  letter-spacing: 0.22px;
  pointer-events: none;
}
.po-worker {
  cursor: pointer;
}
.po-worker rect.hit {
  fill: transparent;
}
.po-worker .marker {
  opacity: 0.64;
}
.po-worker:hover .marker,
.po-worker:focus .marker,
.po-worker[aria-pressed="true"] .marker {
  opacity: 1;
}
.po-moving {
  animation: po-breathe 0.9s steps(1, end) infinite;
}
.po-hand {
  animation: po-tap 0.46s steps(1, end) infinite;
}
.po-led {
  animation: po-blink 2s steps(1, end) infinite;
}
.po-steam {
  animation: po-drift 2.8s steps(3, end) infinite;
}
.po-walk {
  offset-path: var(--route);
  offset-rotate: 0deg;
  animation: po-walk 2s linear both;
}
@keyframes po-walk {
  from {
    offset-distance: 0%;
  }
  to {
    offset-distance: 100%;
  }
}
@keyframes po-breathe {
  55% {
    transform: translateY(-0.65px);
  }
}
@keyframes po-tap {
  55% {
    transform: translateY(-1px);
  }
}
@keyframes po-blink {
  65% {
    opacity: 0.35;
  }
}
@keyframes po-drift {
  0% {
    opacity: 0;
    transform: translateY(1px);
  }
  35% {
    opacity: 0.6;
  }
  100% {
    opacity: 0;
    transform: translateY(-3px);
  }
}
@media (prefers-reduced-motion: reduce) {
  .po-moving,
  .po-hand,
  .po-led,
  .po-steam,
  .po-walk {
    animation: none;
    offset-path: none;
  }
  .po-canvas {
    transition: none;
  }
}
@container (max-width:650px) {
  .po-dossier {
    grid-template-columns: 1fr;
    gap: 12px;
  }
  .po-detail {
    grid-row: 1;
  }
  .po-head {
    margin-bottom: 12px;
  }
  .po-index {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .po-idx:nth-child(-n + 2) {
    border-bottom: 1px solid var(--line);
  }
  .po-top,
  .po-bottom {
    gap: 5px;
  }
  .po-top .po-time {
    display: none;
  }
  .po-idx button,
  .po-btn,
  .po-pair button {
    min-height: 38px;
  }
  .po-frame .po-idx button {
    padding: 6px 9px;
  }
  .po-in {
    padding: 12px;
  }
}
.po-logdialog {
  color: var(--ink);
  background: var(--ground);
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 0;
  width: min(620px, 94vw);
  max-height: 84vh;
  overflow: auto;
  font: inherit;
  box-shadow: 0 12px 45px color-mix(in srgb, var(--ink) 15%, transparent);
}
.po-logdialog::backdrop {
  background: rgb(13 16 24 / 62%);
}
.po-logtitle,
.po-log-heading,
.po-models li,
.po-linehead {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  align-items: center;
}
.po-logtitle {
  position: sticky;
  top: 0;
  background: var(--sheet);
  padding: 13px 18px;
  border-bottom: 1px solid var(--line);
  z-index: 1;
}
.po-logtitle h2 {
  font-size: 18px;
}
.po-logtitle small,
.po-log-stats dt,
.po-models span,
.po-lines time {
  color: var(--soft);
  font-size: 12px;
}
.po-logdialog .po-btn {
  border: 1px solid var(--line);
  border-radius: 3px;
}
.po-logcontent {
  padding: 16px 18px;
  overflow-wrap: anywhere;
}
.po-log-summary {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.po-log-summary b {
  font-size: 16px;
}
.po-logcontent .po-desc {
  margin: 8px 0;
}
.po-log-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 9px 20px;
  margin: 14px 0 !important;
}
.po-log-stats dd {
  margin: 0;
  font-variant-numeric: tabular-nums;
}
.po-models,
.po-lines {
  list-style: none;
  margin: 6px 0 14px;
  padding: 0;
}
.po-models li {
  font-size: 13px;
  flex-wrap: wrap;
}
.po-models strong {
  margin-right: auto;
}
.po-log-heading h3 {
  margin: 14px 0 4px;
  font-size: 15px;
}
.po-lines li {
  border-top: 1px solid var(--line);
  padding: 7px 0;
}
.po-linehead {
  justify-content: flex-start;
  font-size: 11px;
}
.po-linehead b {
  color: var(--acc);
}
.po-lines pre {
  margin: 3px 0;
  white-space: pre-wrap;
  word-break: break-word;
  color: var(--ink);
  font: 12px/1.5 var(--font-mono, ui-monospace, monospace);
}
.po-instance {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  color: var(--soft);
  font-size: 12px;
  padding: 0 0 12px;
}
.po-instance i {
  border: 1px solid currentColor;
  width: 7px;
  height: 7px;
  border-radius: 50%;
}
.po-instance i[data-running="true"] {
  background: var(--acc);
  border-color: var(--acc);
}
.po-instance code,
.po-instance small {
  color: var(--dim);
  font-size: 11px;
}
.po-instance small {
  margin-left: auto;
}

.pc-main{max-width:1500px;margin:0 auto;padding:clamp(14px,3cqw,38px);min-width:0}.pc-header,.pc-headrow,.pc-actions,.pc-paging,.pc-runline{display:flex;justify-content:space-between;align-items:center;gap:12px}.pc-actions,.pc-paging{justify-content:flex-start;flex-wrap:wrap}.pc h1{font-size:clamp(28px,4cqw,42px);line-height:1.12;letter-spacing:-.045em}.pc h2{font-size:clamp(20px,3cqw,28px);line-height:1.2;letter-spacing:-.025em}.pc h3{margin:14px 0 8px;font-size:16px}.pc-kicker,.pc-status,.pc footer,.pc-sub,.pc small,.pc dt,.pc-field,.pc-paging>span{color:var(--soft)}.pc-kicker{display:block;font-size:10px;letter-spacing:.11em;text-transform:uppercase;font-weight:650;margin-bottom:5px}.pc-status{font-size:12px}.pc-btn{border:1px solid var(--line);background:var(--sheet);border-radius:5px;padding:6px 11px;min-height:32px;cursor:pointer}.pc button:focus-visible,.pc input:focus-visible,.pc select:focus-visible,.pc textarea:focus-visible{outline:2px solid var(--acc);outline-offset:2px}.pc button:hover:not(:disabled){background:var(--tint)}.pc button:disabled{opacity:.5;cursor:not-allowed}.pc .pc-primary{background:var(--acc);color:var(--ground);border-color:var(--acc);font-weight:650}.pc .pc-primary:hover:not(:disabled){background:color-mix(in srgb,var(--acc) 83%,var(--ink))}.pc-nav{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0;border-bottom:1px solid var(--line)}.pc-nav .pc-btn{border:0;border-bottom:2px solid transparent;border-radius:0;background:none;padding:8px 2px;color:var(--soft)}.pc-nav .pc-btn[aria-pressed=true]{border-bottom-color:var(--acc);color:var(--ink)}.pc-strip{display:flex;gap:clamp(16px,5cqw,76px);flex-wrap:wrap;padding:8px 0 20px;margin-bottom:21px;border-bottom:1px solid var(--line)}.pc-strip strong{font-size:20px;font-variant-numeric:tabular-nums}.pc-headrow{margin-bottom:10px}.pc-sub,.pc p{line-height:1.5}.pc .pc-sub{font-size:13px;margin:6px 0 12px}.pc-filter,.pc-form{display:grid;gap:12px;grid-template-columns:1fr 1fr 2fr;margin:14px 0}.pc-field{display:grid;gap:4px;font-size:12px;font-weight:550}.pc input,.pc select,.pc textarea{box-sizing:border-box;width:100%;min-width:0;color:var(--ink);background:var(--ground);border:1px solid var(--line);border-radius:4px;padding:7px 9px;font:inherit;font-size:13px}.pc textarea{min-height:68px;resize:vertical}.pc-run,.pc-project{display:block;width:100%;border:0;border-top:1px solid var(--line);background:transparent;color:inherit;text-align:left;padding:11px 5px;cursor:pointer}.pc-project small,.pc-run small{display:block;font-size:12px;line-height:1.45;margin-top:3px}.pc-runline>span:first-child{min-width:0;overflow-wrap:anywhere}.pc-chip{font:500 11px/1.3 ui-monospace,monospace;display:inline-block;white-space:nowrap;border:1px solid var(--line);border-radius:5px;padding:3px 7px;color:var(--soft)}.pc-chip[data-active=true]{color:var(--acc);background:var(--tint)}.pc-paging{margin:16px 0;font-size:12px}.pc-panel{background:var(--sheet);border:1px solid var(--line);border-radius:7px;padding:clamp(12px,2cqw,22px);margin:12px 0;overflow-wrap:anywhere}.pc-panel>.pc-btn:first-child{margin-bottom:15px}.pc .pc-note,.pc .pc-empty{padding:10px 0;color:var(--soft)}.pc-form{grid-template-columns:repeat(2,minmax(0,1fr))}.pc-form label:nth-child(n+3){grid-column:1/-1}.pc-facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px}.pc-facts dd{margin:3px 0;font-size:13px;overflow-wrap:anywhere}.pc-facts dt{font-size:12px}.pc-panel .pc-actions{margin-top:12px}.pc footer{margin-top:20px;padding-top:12px;border-top:1px solid var(--line);font-size:11px}.pc .po-in{padding:8px 0}.pc .pc-goal{margin-top:12px;white-space:pre-wrap}.pc-panel>div>.pc-kicker{margin:8px 0}.pc-panel .pc-chip{margin-top:5px}@container(max-width:620px){.pc-filter{grid-template-columns:repeat(2,minmax(0,1fr))}.pc-filter label:last-child{grid-column:1/-1}.pc-header{align-items:flex-start}.pc-header .pc-actions{justify-content:flex-end}.pc-strip{gap:12px;display:grid;grid-template-columns:1fr 1fr}.pc-nav{gap:8px}.pc-btn,.pc input,.pc select{min-height:44px}.pc-runline{align-items:flex-start;flex-direction:column;gap:4px}.pc-headrow{align-items:flex-start}.pc .pc-status{font-size:11px}}

/* The review brief reads like a document, not a log. */
.pc .pb-sheet{margin:18px 0;max-width:1050px;border:1px solid var(--line);border-radius:10px;background:var(--sheet);overflow:hidden;min-width:0;overflow-wrap:anywhere;--pad:clamp(16px,3.3cqw,38px)}
.pb-header,.pb-body,.pb-candidates,.pb-source,.pb-footer{padding-inline:var(--pad)}
.pb-header{padding-block:20px;border-bottom:1px solid var(--line);background:color-mix(in srgb,var(--sheet) 94%,var(--acc))}
.pb-byline{display:flex;align-items:center;gap:9px;font-size:12px;font-weight:600;color:var(--soft)}
.pb-id,.pb-candidates code{font:12px/1.5 ui-monospace,monospace}.pb-id{padding:1px 6px;border:1px solid var(--line);border-radius:4px}
.pb-status{margin-inline-start:auto;border-radius:999px;padding:3px 10px;background:var(--tint);color:var(--ink);border:1px solid var(--line)}
.pc .pb-header h3{font-size:clamp(20px,2.4cqw,29px);line-height:1.2;letter-spacing:-.032em;max-width:42ch;margin:14px 0 0;text-wrap:balance}
.pb-field{display:grid;grid-template-columns:minmax(100px,145px) minmax(0,1fr);gap:14px;padding:17px 0}.pb-field+.pb-field{border-top:1px solid var(--line)}.pb-field:has(>.pb-prose:only-child){display:block}
.pb-field h4,.pb-candidates h4{color:var(--soft);font-family:inherit;font-size:11px;font-weight:650;line-height:1.6;text-transform:uppercase;letter-spacing:.095em;margin:3px 0}
.pb-prose{max-width:78ch;font-size:14px;min-width:0}.pc .pb-prose p,.pb-prose li{line-height:1.65}.pb-prose>*+*{margin-block-start:.65em}.pb-prose ul,.pb-prose ol{padding-inline-start:1.5em}.pb-prose code,.pb-source pre{font: .9em/1.6 ui-monospace,monospace}.pb-prose :not(pre)>code{padding:.08em .3em;background:var(--tint);border-radius:3px}.pb-prose pre,.pb-source pre{background:var(--ground);padding:12px;border-radius:5px;white-space:pre-wrap;overflow-wrap:anywhere}.pb-prose blockquote{margin-inline:0;padding-inline-start:12px;border-inline-start:2px solid var(--line)}.pb-table{overflow-x:auto}.pb-table th,.pb-table td{padding:4px 8px;border:1px solid var(--line)}
.pb-candidates{padding-block:12px;border-block-start:1px solid var(--line)}.pb-candidates div{display:flex;gap:8px 16px;flex-wrap:wrap;margin-block-start:6px}.pb-candidates code{user-select:all}.pb-source{padding-block:10px;color:var(--soft);font-size:12px}.pb-source summary{width:fit-content;cursor:pointer}.pb-source summary:focus-visible{outline:2px solid var(--acc)}.pb-footer{padding-block:14px;border-top:1px solid var(--line);background:var(--ground)}.pb-footer button{min-height:40px}.pc .pb-selected{box-shadow:inset 0 0 0 1px var(--acc);background:var(--tint)}
@container(max-width:620px){.pb-field{grid-template-columns:1fr;gap:5px;padding-block:14px}.pb-footer button,.pb-source summary{min-height:44px}.pb-source summary{align-content:center}.pb-candidates div{display:grid}.pb-header{padding-block:16px}}
`,
  PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAYAAAADeCAYAAAA0NNeMAAA8fklEQVR42u19e3wV1bX/CoGAISAQIASSAIEQsLxiAEEBQQSLoiCtBaVXay1Sq3KtFqWVyudaaLFW6wUfBUSrV8TXD1FASiIEYhQwhFeCJORBchISkkAICcSQQPj9cTInM3PmsffMnpk956zv55NP5uzZM3uvNXuvtR9rrwWAQCAQCAQCgUAgEAgEAoEIcISIfyRPuOMasgSBQCACD1n7dobI09ohWxAIBCI40V4pcdLE0cgZBAKBCAB8k3FE9R7OABAIBAJnAP7Iy8mDvFMe5BICgUC4CIkD4yBxeKIkbfANY64V/HAwhFgBCHj8Nw8gRxGaeOPtDwEAYPWLi31pi19Yrdh+hLwI9T6mxk/siwjSvmh6BoBA0GJXZh5RvuQx03XznD1bAgAAPXv2J3qnW/NnHUw1zU8EwgiIFMDB40UBRfSBfftdUc+bJoznsl73xDdIfn9ZFG6o/YwcOkTzud0ZJUT53Jz/WO5Jqj4mzleRfcz1fTF6xEjbygoEfsmxaPZgqr5oSAF07CR9aXEmXwJ0wFh6Qcn7CDTrYKof3/lBg2b70Gs/COM8kudb9tBw19K84r0cVbp/PTHU8Hvfybiqes/N/FJCdW2jqb5GvAQU1qkjNDVe5o6RK97LMVR/nkegwqhQr/5i/Fj2g2U8vi7mBsnvneU9ocelQgAAqOk8yDD/AxXPTL3Y+n3Jn6Hhjzjvph3eJaKVy+fBkuwQCNv8EaxcPg92FJRBxsZvqeu+cvk8KMnNhnUf/+CXvn5PBBTv3eCXvmlDBeSUpWu+8/iGQ/BhWT5VXTb+p5m6/gt+2kGTl2J+meGRmNdKfLELhVXNcOMNvaj6oiEFoMZItcaj1pAQ1mH2zX2Zv/OL78qRsQaEv91Ykt1m3LGjoExVcAlCT00AluRmKz67fk+EYj/ftKFCV+gf33CIu+8k5pFcbgn1Fgt3cbqY12K+GFGq4u8hroOgVOX10VO2tGB6DkDceMTXK5fPg6a58xUZ8+i8G3zXw2MmK+ZRetaNgkH4swNjJk1S/EPYL/ydUgry/iMWenIB+EBMgmb/JFES4vxWCf0ZU3oxf6eYHnG9xcKdhB65PBOu5bJw4oJb/L6BOI9YqYrLVVO2ZtCeRQPTm96JNaZYq6oRLdaM8mfdOKuQC4Bnpl6EV9IiHK1Tz9pIv7Sz3c5pPrNqfh/Rrz7Sm/MfgJsX0Zl3zovWFoy7W//nnCyAv9zaB/6894zvntLv3YTvlb/fqvwCHl57RrG+AADHcu2bGahBTbipCXoSQWql8J8xpRek7Kn2uydPsxtqA2C1mYcpufvcXeo35z8AD68iW380PQOg1fQkUyY1JrFuYDknC3x/Vj3P46jQzVj1ULTmbwCQCFoSCPn/vPeM70/ptxX1R/A5KwgWBP05gFUPRcPS9yoUR3V6I9Cck9Ln5fmNjoStHhUaxdKPzsC7f1I22xs0/TV76vBeheZvVu1B7begGJS+b1kuQMxQuvqbxdwpsd6Lmta1/CmxAKc9bffU0kXXjeC1JJk7OBbOVtb70sXXACkAAHCjX/opAAAYIntW/E7xtRgvf0JuXi4X8sKIn1b4+/glol+t3mKaJelinqrwRZWPKt9AjafS+rSlZx04Bnfef7tqX0wcGGetAhAYSdR4CBgmJk6tAUvz0zciFh1SLhBonn94bZsCeXdRH3AjHv6r15aahVWP3pKOWRh5nxkF8+e9ZwD22vt9N+8p9V8eoNwslFu1CNfyPOLNSD0rGPmmptI7zY7wlZQCQC0Rv+QbrWYsgpSetcM6aPOed6GwqhmGTLrVcF9sb7bhaTUYFjvWZj6OHSNQWoEgKJAyh0f5euv9ds/AtEbcrN5vh4Jx6vuqWeaQCCjxPoHafp14qVfNCkZcB/FyLck+hN0Q80i+IS62zFHa3xTzRf6sIPPkfFH7BmKlqmehZQVM7wHIG4ywwy1vhDSWPGKrBFabJqQd2uo1XyXhxrI8AQe/+Ubxj7tlpVZ+fFwRofhbgNHf8vcJ34PV++Xvo6m/PM0MSDYdxZYpJHtxJHlI6mAGdq/vi/klVnpiK0U1vqhZ6ci/gSALxe/XstASZKqatZYZtLeKeVpKQm0qKVyrbSzbYQXEegQqvKuM03V9J9HS0uK7lh9+O5Z70ndCuqWlRfG+kfzPvnua6fvF7zNTfztgtZWOFaC17Fnw0w6WzxhYDZjNKCQuFQAJ1KaSJIxh3YDFAuj5tHJJh34+rVzSgYX78vzi3yzzG4EbDm1NSxoI05IeQe0nwj2TvfzYdfiUqfd83vE26PXgbVAJAId3pEIMAAwJuwonm0JdyRerhDnCgAJw+zF+of5uEUByoaDHf7m7Brv4SZP/3gciAaAO6k50xZ4HAF2H1QEAUPNDzPu5U2Lh2qhBUA0AE0HkFmXmdACYDgAHofdpj6ZVj8RIQ8Vgw4wVjDR/G7QMOLT8+ehD/dk2AxIVoxMV6yhJfjHvxM+S5BHxQvJ+lTqo16eNh2ZkM5ECuNzYoM5INTMzMTPUiFZpeGqMUbMCUqpfoCAQaBNoWLOxGCbOGAwZh7IAAKDX5d5BrQCqD1VR80PcHqJHjITVx1vgyVHq+V/cdh5emNUPXv/qAnf0R48YaWv7jh4xEj44EVhtyCwPiRRAYsQV6e8JN0BmKR8MmDLhBgC4Qpy/MPuoqz5wYoQ76nmAoP1UNwNkpBR4hV5KAVR3rIKJHXoErwLQ4McBgr64r64dJM2cDgD+DhEnds+BjPPDW+8fhJqWFpjQtQWnXUGAAxR5MSYwwnYIQg8AIOkXAyHpFwORHwz5kXF+OGScHy6bBXTHhodABYDgR+gBAKzZmAWHqy9ARnMNZDTXID9a+RE/JR7ip8RjQ0FYCqIloKP51cgphGH42s+AUM0RcEZKAWQ010CX4qvBwRgCfmTX58OILgnKfTEqCg7vSAWYOR0mds/xjf7FOLwjFfsxAmcACHsx5Z6u8M/190nStAS7eBkkEPGr58fBr54fZxk/5IJfjhe3nYc/PDIUGybCwAyguAQ5haDCmo1ZMHHGYIifEg/1AFC0x2vy98/n7/PdVxJ6AAD1A0J9+QOHH6EwccZgqG8d9dPwQzwLkPTF4hJIuGlc2yh/5nTFkT8AQP6B7wFm3YF9GUGnAP52j/ewUnX9VYiL6uRoZT2VjZAY08XROuSV1cOgWGctVwpLa7isw+PvH1NdyoifEg/PxEXAK62KQY4nFyT7BOEzcREAD44kqkOvLs4ecqquvwq9u4Xp5lt33p8fj3ZvU5Ra/BAvAS1+wt8P/I7MakWhL2D2hL4watYdcPTcdfCHp+bo1rXi7FmI7HY9FR/O1V6A6J49qZ7BcqwrZ+d2skOzuASEsBRKSxlKacLmJwDAK56LyA8RP7LrtWPpzhzbC2aO7aWY/sKs7jAq8kc4eu46bIwI+hmAHF8du2RZZe4c2Zkqf0gYWaO+1vSjZXXu0EHKwubmK7Z/RHkd5LCjTmp1EEayGTLBLh4NK6W94rnonQlQILJXW5Szc9XOeDvt0aOb8o3ztX78WHceiPmhpwQEgR9S1HYmYExUd/hP3iXqESYCFYAmZk9LYF6RL3blUz9jpWAnhRMC3w11GNElAb7YuhPWAKhuZoqFnZYgJJ5OVzvv4rqmplYx/dHubSN7M/w4V6t8orfA4zWhHS/Sma+nGj+tqVaO3tIElsNvOcwUAABAZu4ZGDu0D8QlJ/vSPFlZvnRxHuH6ZwvukuSV50EE9rKHmlB/Ji7Cb3YArTMG2llAIPDj0e7+swMAgPgp8TBypHfwVV3uzfDNIalX0f0XO6sqh5tGDiQWLvJySISY8MxpTxWW43g5HjYKoLq+zVTNU9nou1YT2uJ0tWu1/OL3qyGvrN7xDlxYWoN1oKyDltAThP+ckCbqMsTt0ylU1TZR5A7T5Ycg/Iv2FMHsu+9omyVv3QnVo6Wb45NuHKKoCMQgFfwSvhIKMDFIBRiW40w5hhSA3Oomp1I6xX3tE++a49xBbR7p5LMCrbxikFhTmO2oPFiN8GBNZTWvSZc4FnYVC/BQ27+F7VZlpZc1+fFcbEff9SKK1wqKgMXyAiJ4YHoJSCk9Llk5P3Tor7g0hEtAgYtHuwNEdY+AhBsTJemPbf8e3rqr7WBU/qE8AAA4c/ZCQPPjudiOENahAxE/3v31SNiCh3cRvCgAr9WNdwYgCO3xtcKBnX6+dKWR/tihfaBfljdv3+R+knSnILYaEWD3RmJ45zZf8A2X6hzhg6rligxqG5wkEAS8gKejr/dLE38TJzZ0Sa3KAMwbIJDyA4HgRgHwYHXDEjxYjTgl9FkJ9kD6JoHWvhEIpgpADGHppm9yP8jMPQN9RenjL11tvQ6VLvW0jvxxCSi4UHn+IuSe0t+8T4wLDwp+NDU3w75s/bX5fx+phtl3R2MDQjinANSsbrSsfcqzTuvmUbqms6YwBh6sRkisnayGHbymLYf227yaVsZFJ3p6agxKEkRgKgDBWsRnQVOp30nFa/w00LPQqa6/yoUPHCcsaORClYc6kFjQCHn2nb9MnJcGKb970FE+zHjzfUP1JuGHEvAQFJZjtBxDCkAJRk7tGsEfv1TyXEg26nuDwJkYL1j6uXHPl6vudUfQkPSqUJjc+6rm/fRd5+G5aXSRqzK/c1eITxp+xPf1Xxp16nDS6te3G6ZVzQEdj4etzNC54JcTuT08xkwBTB3sHXkqWdAoEmhyU++bra/BE8+8QZz/9Vceh0l3P+XzTWO1mwRSCxoA7c1Wo3Qq1cGJTV0lC5r4vn3gpV10B1bE+WmVAQ+Q80G8sUzLCwCA7CypgnPycJKZNkpTjl30WNEXeT48xmwGYESwhw8wEue0BCoavIGsh/75d353ty1bI/k9uGOoL/+PIvNKlujfTboERWM3cp1qnYoM03ldbJxfHa6jpP3HUo9pvpBY0KRXsT3o9eTQYXCm0bvH0KeTvUtiQrlPDh1GzQer+EE8aGmnPTvu0Vspdbuvzb2xdKIv9Y7/2QurH3lMknPxhrckbVStPOVytNHHwDN05Rin8ye9bzNNT03LMVvbQns7C8s7Ytw5lVwIWlmWk7CbzsTRsZbRUlR+Btb+1zCq0a/RUX+fmN4waAT9ICN1x0GYPnMM1TOF2afgTAH9BrSYNlJ+jEgeJeEnKxzOP8nsXYs3vGVbWU7CajqTEobYTpOuAhBbcZixoOnf+j8uvhcs/fd+Q++YteJJYqH5ZnqhoTJW/Wo8M+byTqenyHvMdNPhFpg2kH6pTMlCLO9YtmKeOYntDb9THV38BLMRGH3OWJ2BmB+vppVBWAfrQnbEdO8K/3x/nen3iEfGSkLy060fGXrv7x98lBmtvNNZdt57Hih1yxGYPmc0PwrAKr81u9/Qt9647fH3FYUiySiZ5P1K5QlCURgZi0fYtGk802nXd1Z7r6ey0XSZhRV8jAzNWKZpR3ezx8yVto3SjoyNtlFBKAojY/EImzaNZzqdRHunCi4/mUuVP/cvb/quB3cMZf5+kqUVI2m808kauSXlgHAXP4tO0FmhPb4qg6qN0r6fZGnFSBrvdHKvAMIVNhetdmXw4aepMHDkYKr8boTTdIarbBzTfN/X5g9mUj4P7jGcgjiy2rpHbvRdNzdfge9augZ1G0U6HVYAVnTMT77wbmwtf/tZuHDmNJRn7jL8ro6zZ8DlL1JM1Se/oR0khLcEPJ27cs5BQrh9ilwLcQOHylL6ki2fHGnb/zhTZswsLtzEswKi+8UZeq7itL/1lZ7ZMotDQ2pWMTFjR/ullWUecayN1lZkQbfoZObtjTc6c35Ik9BJcsjL8YhgrLD87Wc172/5bAf5y2jyIp1cISvd3IL+HoYWMiQY2qOHqbonTzbm48fKQ0Np6VKFNHVyXEC2Ud7pjOx2va7wty0iGCu/Nf0JbHHlo+IP/nucX56X05p910umdnClsOORTif8EwllxrVabw4ZHkn1/ENrs2B67yhHvmFujTdSWWpVJdwc2wsAABbdmUT07Mkc7xmadel1MG0gRWS1fl0tPTQkF4RivP3ERL+0NemXfNdPTu7smv4XCHTaFhFMsFDQtlbQh9rE9sTW9yEYwDudtBY5nspGS/wyncw55xsdi0fWSmmCAOYFXXqE6dZZruRoeFjZAggEU7R3S0VX7ahTSGs7dbl0ZteA+CDBQqcWlJZUlNKev8W7bprm8cB3pV7zXWE0bhWUypkaF6dYR7PLWnaDdB38tZSzCmltbfSpGT2RzkBXAGJrBTms8L8TDILPzXSqtQerfTEJAlgQwmKkeTy2lBNsCATBh3SaVAB2dGwx+o6n87NRvn83AAAkzLwPAADyd3zqig/iVjrtbg+kAhvBHvG3TKTKX/St155+xKzZAACQve0LpNPtCsAs9hyjcyb3wHiArQRuqO+eliB5f8JMY+UhnYhgwf7jdEtV8bfQtVHh/SNmGSsP6XRQAYgtFIitFRQg96JpBAKjAx1O0GnECshMexDDqB19IICKh/26BnUbRTodUAB6UbqM4u20Qsr8qwyWs8RRBruFTrsjjPkizAHA3L9t8yZ+q/2MsOnLM1Z+m6WdoZXGzZNn+ZJII4pVXmMTcUrughj7Il90khzycjQimFn8bvIgb18obLOv7R3dxdY6VFXUW152sNDJAqm/13akNf2f7jEXtpIW1hGn7rt7PgAAnDy0J6DbqJvojO7ZU1f4OxIRTCkKmNmIX8Sd6qCxMJTTx7hrCucUnUqRzeyMLLbv27yAmVaboUUpspo4yIxdEaewL/JNpyMRwewS9mp4dtlvqfL/fcW/XClAnKDTiTCSCNAU9thGkU6r0d5Nlc3M9QSFEAgWOhHYRpFOzhWAmShgYvTHPsM1xJHf7IK8bQ2MU/YFdMpDPvPU3YRlAJLNaBpaiCOK9YvEhoqwVwEIFgp5ZfXMLUVoN2GKT5x2rOxAp3P27ES/tO92F2gKb3a+gNhGvsp8Z6Ff2rLMBrjrZuna7Pbv8mHF2HCqd4/99XqmdSW1AALwWgEFcxtFOh1QAFaCxu++0ZALVRcAbol21osWj3TGxffyhb9c/dQgxTw33zZYUwnwiqOHshVSB8H27/IJ8wJ8uc0biUuI31C0Py2gR4J0fvfzDbfRIUOTkU4ZYrp39YW/dI0CsNNq5NsKb2DsU8ePGn7eaSXgVjpJlYCWbygBPLqLUINe/IZgxcncLFNt9GRuluNKAOk0qQA63pkMlwDg8ldZtlV0VIK/adXR/HzN+26E3XSOjg+FmEEDVe+XFZ4iUgJuEu604Gn0Lz8kNOZWr8vpg3vV3Q6QRgTDvsgHndxHBFuzMQsmzhgMGa3mxY92t/ZD3BLdAt9WtJMwX+vDyD+OG0b/TtF5pOgqLH7ta5g/0rvAnHaqAaYODIdAw32hdKdAD2/5gEs65Ie6hL64r8y7ZDV39Eg/YcLq0BCAd2njZG6W4TbqhlGx03RyFRFMbKHQZikSBhkpBV4lkFIA684DzAnRtiLpH2teON4SPUiyVKKX341wik6xRQ6p5RcrX0ACaKx9eAcpLcQWQAAA/SIVO7y4L24+csxPCbA6NCQWboKAE5ZK9PK7ETzTaVtEMEVfQHX+DS/2gQkAANC49XtbhGQwwAidA2+9VVsw7d2rmD4otgd8cbgCZidF20JbYWmNpG0dq61l9u5Deecd/W60tJBGY9OKfSbui/1+4g0hevp4sy1CMhgQqHSatgLKSCmQLgvVeTv1wq5XAeHAyHPvXji38AnlqeX615FBAQy/vnjE+3uWzpKCUeR3OumXltA4BD9EoCoAny+gulrdUcj6ulBUAi6CYMVjd6Q3AZ+dZOcL6M1UZ/0KmaElvHOby+eGS8ZNA8V9cVvOCZg1fJilgl9+DxVBgCiATnePAwDv0o7gC2hhV4D1daG6DQ/hHnz2fSnMTop2xJpn8x9nQVZ6BQwZHgknc8ztAzjtMlqvfD0atYS+YPEjXtqZO3okbD5yDPsiwhoFoLa08+SCZN99takozgIQCHaQL+0Im70kfZHlLCChcQjcOkN9oLA3pT1+rEBRAPKRxPq6UJgT0gRbWhujHOLGOCekCapbjRzQF5C1eDNdZOaY/nv9B4T8oudSsqv9sj09NYa4Dq+mlVE9L1gbJQb5t1OLxqbETwDws/hZQ9AXWS4ByYV8v2veKDenQ27BjhiICkCuBHp3CwM4rzzFFDfGLdfCLD8jgBDJ9PWPMH3f5IUbVP0/VdU2Kd5b/eJi3/XiF1bbHmnMbdD2p1Tmx095XxQODen1xW05J2BCTF8AkEYE+8MTSZr1qzlTrXrvnc/KAvrbfLr1I1PPx0WQnac5IPxvPW+45d/qZruT5twIAA5EBBNGExkAsO68smJQSlt3XvugWOLoWMg7UoppDNIyvzvmeKfZlZkHCGv5Ke6LwgEwkr64r6zc74yAFrZ8shsmTx5huO5JCUPgcP5JV6dtfnGGYfqf+nsGLHtoOLO2sOK9HIju2dPeiGDCGr7aNFNoZFozBj/NGN/Ld/1jXaPkN6YZTEsvdFRQKfmGQrDHrOHDTPfFP736ou/e/AUvwbd7jvg9c8uU0cQj5KdmxUp+//7BRwEAoPrsGYjpLg1k77a0/YeLib/Ng/dPk3MeNu3wKvCVy+dBSW42rPv4B6J3rVw+D9bviYDivRsU7zsSEUxJqBftKVLNL9xb6v3Vuk5hXlAJsXYRUhzNP+tY2RhRzF7oWfjMGj4MtuWc8FMMgsXQ9v+dTyXslSC8IzX1W9/vu/77I8c8WzqN9zftUr1XkputK+jF1+v3RNhS5/YsGp6ZaRIt5r6QAomjY1ECyOHwDADBlxIQhP+EmL5+Qcb/sacIsve1CqR92eoFdI6Bozt26NajT4R3xCy8MykhMM4AfNr6/2QZ22BJK5fPg00bKiCnLF0i6O0S+lQKoM0vTKjqNNPcNElbcyrhnS+LsfcrjUAyTjF/p1akMJIoYiR5gvnIkFl/SkrCX2zxY8Zr5PWXjG3yfrz5/YD6RkNijBkyHDqhnL5pQwU3tOkqAMFPyWIAuD48HBJulBrtTdRYAqKdJiGMY9SAAaaevz+pnSX10rIiYhdRzN2gtZSaNXwYJDWU+vXFx7Z/D2/dNc73O/9QHkAYwHHoiUy2AfLB7Uep73FfZ+oloPxDylYerKdJWppYcF1Mi+r6q8rO7WxEdf1Vx00j1Uw4Ee6CvC8+HX29av+U4wePdev00+eMJspXcfasrutjOc7VXvBb0rKqnKPFdCsNSoPbuVO8y9VnK+tFv70z9SGDYwEgBQAAbpyide3Fy58UMf9WzI7sGZ0mOQmfbyOSBlFtjatiOyOr0dTByfoISJ4cDVnpFQGZZvRbIOxFkafR1POb95QGzgzgQkMDHMk1F4mGxR4AK1gl1GnAg/UMTxY8Q4a3KeX6mibJ70BKM/othDX9r6ErdMjRH+03D08EUDg09P531gkmmkNKRvYojByCYhVByyjk1j5LskMgbPNHkg1htfxKtDsaEcwMcA8AoQazjuCCAeJIUGchj+oZwXZ88RN36QpL/YhT/kKZ9nAS7+UAAHyW5TH8rcQngcUWPkuyQ3zX4g3hlcvnwfENh+DDsnxVi6DIbtfbGxFMzU8Jy2kSLUgjVrF+lhVILGMCpQ5a5QgWMNH94iB5cjQEK2i+hZFIUEYODWE5+opSSdGI9yc+eTuF6vnjGw5ZSo8hBSBsFlbVNkFcVCfYkncFJvd2Vog6uYFZVdvExUZyYkwXR+uQV1ZPxAeSPHnHs+GjYyFBKfxJo4EpIb0qVLMvpleFAuwugFlzkwGBMKQAAADWHWho7akXFe+bmSYhEAhybP5kP/Uz2za3uYlGZWAv5vqseERWPTXek9MgswhqBO9KytzBnFsBpVe1jeri+/bRn0pNZnPCzVPZKBn9iy0mnNrIJLUksnLDOSTsOt0815p+tIEPJZr80eKBEdNe+UyIhA+seZFXVi8ZxbOK6GWkLyL4wi9+M0OhR0hBY6I651fsneoTKYBHbwr3LQGtTr9I9GJWQl8LPFiv8GBJZLVwN8MHO/nDAx+sFvpzfzGeejaAo34EsxmAHYIdgUDQKQOtESYCYVgBiC0USCyCrAYPFjQ8WBLlldW7gg9W84oHPvDQLxAISxQAK2uTvLJ6LlwgOO1/prC0hos62GXJpFYOL245eLCmoukXdh2CwnICrxxDCgCBQPAD4QDQtX17iZ8JmXCr5jNKps3tJt4GAAAtGbuJyzHzTOWOVGJFqEeP0WfkA8SLw717JxE5WcTlmH2msLSGiA969By0QgGIrSzMbrjx4H+mQwd98pubrzhWB6vLFkBiyUS6mZt3LNuyOqjVo8e4ccbaoOnhew7zbyHvF3J+ds872pqxG3EfoRGUvm8hlKPwXdTaAo3g13tGUz7kHaWWD7Q8kPC6Q3vivkgj+EmeUeWDAR4YUgBnI1Sib1Gu5kQOBRCvBlfrPdCnL3tB1weAmmWMV60ih8aR18GiFbPIoXHQQvMtAAD6kXyPEsN1Mmst9I+9lbaOxP9wa5Ql79Xq1CsfmyX9Voz6SGQfoGsP/Szom8C5fLBp9TpyaBw5HzR5QBYfXFcBfLDtECAQpMgtKXes7PEjomwpZ3+2V9m8+c2P8LtJ19nGzw+2YftCkA7tyRZ3cA8AwQxPT43xS9OyAmJlIdRDJpyF0bl4VsAqTa5kWFghqVm2yfm5o6AFGxmCrZ5AFiBYwW6rHrXgOkrLQazTxLDNqqsAbfoRNiuAB5M6+DobmlB662DGgRcLeCobg8qUFOHFE1N7ct0veDDrxYh/3hnl9mJGCiC8t9fXT//eAFcc7gD9B/Xjog5Oo38EcMmH6641+655cJHhBKy06rqi4usI+wX4ZBTWAaB/JAAUk0WgawcIBCOcqz7n+3MD7rw5nvk7m5uvQHPzFejTp7vvWvhDIHiD7gygoeqMb2qDS0C4BMTTlJ+F8L/z5nj46rsiS8sKC+sATU3N5jurytkbXAICn4zCJSDBqIBsbN+ehCDxR3YaPNSBB98vPPCBl+hq3U2O/M0qAaVvERvbCxKHeZdPTxWes/x7YXvgq00GzAyApS8gHL17lQeOlPiYUbKAGg3hEW38HTgoEq6/vq2rVVf/KGmTPPgjwjrwUwc2fZMsvgbuASCCDvLRvlVLQK9sPAmvbDzpl96r13X4ERDumAGIoRRxyahPIBI/PAKs2kATR2+Sw45oTgDaPnDs2kxVq4Odm7lK7cHKjdOvviuyfP3/mQVDVO8Ve1rPFoR00O1jiuM7C4Pf8F4HuwL/8FAHUh9ZRvsrlQJgSTQPVhF2CXnWHy0Q6+BEe7BS+OedOKM42s/MKgYAgAFx3hPF8rV7HqKaYR34qYPVfROXgBAIC7Hz6CXJ77HJA6CmfS84VI5uHRDOQ3cGsOj/TjAsrgw5HmRQ8g8kgJXlSuIQ5+hTo+FCaDdVJSDgUHkLQGg3yCurVbz/ahr2F4TBPjEwjo0CAAB4/DcPIEcRmnjj7Q8BAGD1i4t9aYtfWG2pTXRVbZPjVhsAypZy31eYe16AnJ/YFxGkfZGZAjBTgFiJGH0O4R7sysxDJgDAuOirrYogVDcP8hPhFIgUwMHj/ptlL774HHEhL7zwku8dRp9jgQP79nP7IW6aMN41jeae+AbJ7y+Lwl3Z+K2wApJbjtzU3/uf1YaiUn+oL813Dc+7xCZY9m5e+7eVfdtsXyRSAB07+b9042a6EGvCO4w+xwrJY6br5jl71hvZqmfP/kTvNJs/62AqFZ3pabsdaciTp97WetVg6TeyS/hboQSsthxR4nU9ACyaN5Z7nq/9ONPytsJD/xaDtm8r9e+2fqcEc32ReAkorFNHaGq8LEkrPpWr+9yAgUP90ow+p1cfvfwCRg7V3jXcnVFClI9F/mO5Jw3xv99PRtraeU8fbwsxt7O8J/S4VAgAADWdB7lW+Fs5E7AStG3fLJJG/wQa00qh09RYX9rhI8dtqz9tfqf7twChb9PUPz1tN+z//E+StPH3/lVVCZjti6YDwtxy6wzJ72/3png13/r7IXnhJurntv5sBtz9/1IA4RwmLn0YAAAyVr1r+l1W+0XJK6uHxERn+cUiKhjPAhsAJO9CWAMl4Q8AsP/zP2kqATMwrQAEwe03FdMQ/lrPBYLwf2bqRd/1K2kRjgpyGiHOUvALUPNr4qQvIOEUsPi3UZi1crLKkgkFtrv6tpLwX/LyLnh5yTRLlYApBaC3TMP6Obc1EOG33UpALMhJlACp4F81v4/oVx/pzfkPwM2LPnTNd7LDFYQbYMVswWnknCzwXQ8fMpjZ8zz0bdK++PCqDOsVgJN7AG4Q/k40FLnAF5SAkoC3YsRvFGJfQHa5heBR+JP64eFttsCbIln1UDQsfa8C5kX790lhi1XpnlcBSJ8X8j+89gy8u6iPX98uUxFnx3LN07Hk5V0AAL6ZAGsE5R6AWMP/5dY+1A1ELT+IGooAocGI3yV+P4tGorfkI6QJ940K/qUfnYF3/6S8+Txo+mum6o4Rs7zgwf+MHKSCnKdlp6XvtZ3E+/PeM5r9Xe95PRh5Pwm0hL5eX2R6ElgLbt0DEDS83oc1+kFJ3m/Fko8WSJeEtPDwX73WQHZboiDYC+xgglJ/NNq/lQZ4Zvv75Km3wfh7/6q4CQygbAnEoi8G7R6AmY+lpvHLcgFihvq/X9xgxPnF72E96tdSAnZCK0JTIPgCYmHlxJsVUSBCq78bGcELAl9Y/mEx2FNTAlZZAJlWAIGyB6DXAJTuq44oZBsyQgOxakbAw/q9Fqz2BcRDVDEe/BHhbEEZH1dEEP0W+qdefrlCIc1PqwTkaVbBsj0AvbV83s4B6Alo+X1aYW7XchCCHGgFFJiKpKWlzdW2/KDlsdyTvhO9LS0tvvvPvnuaKP9Db5X73df6bQS3z5xp2/KqZXsAekLcyT0AcQN5Pq1c0gCeTyuXfHCl+2Ko5Ze/Xy2/UYhP5iKMCX8rlIDciofHTd1AxLSkgTAt6RHu6nXPZG+ddh0+xSXfiBWAkkZycg+AVkNOGtYXJg17hMuPQNJIxPRaOSW0iv88Cn8rZgJ2CHy3b77T1j/YjA3s5A+RArjc2KCYTrOWL36H0ecCHcFEK4JtG1n7cWZQt/Gv9qHlk2UKIDFCaqN9QHSttpY/5/XlsOWJ/5G8g+Q5+fkBedlGUZh9lPuPkRjh3oZ0QCXdal9AhaU11FZALF1BANhrxaPYH4YNdFFLwfMeTvVFwwpAC2pr+WLhT/Oc3vkBhLugZgXkdDQvVq4gzNKQV1avYcmEISERHMwA1IC+gBBuBloAIVABEOBofrVfWuVpD1VBwjuMPocIbJD4wAkGixqxTyTsDwiuZwAIBCuguaQX6BMJwd8MoLjEL622upxuJN/6DqPPIQIHSz+nW3pZ+1/DkGnYHxBOKIDb5/0M4vr2pHqpp/wsDIrrTfVMoacKy3F5Oe/8c61fmtwK6NU078Zm2pZVROVOnbMUFv3fCQAAeHpqjGIeJyOCsbAAovGJtOreeMc30AW61YL92IXq+qtc1MFKdyckqKpt8uPDv7OvsZsBIBBGodY5jlfUEb9jy19mwJw/p/i9S6nh04DVAbC4qE74oRGBOQNAIKzEE4/9VfXe6295vSIWHGfvR8kqVxBOQG0D3c59lchekYrp56rPOV4HO+vTo0c31Xs1NbXuVACe8rP001pPFfUzWE7glcMjrHQFEd65q+R3w6U6y+nhYQPdTkHPcx14FPKmFcCk5EEAAFBeTbbeWeip8j1TUnGBWLhgOe4u5+sgn828uq0cAMpNvePpWX1xWojgSwGQChYxSAULlhPY5ZDgngHe8HXL334WLpw5Dbf98m+WNnrWriDEWPbQcMPPrngvRzePsKnOQxAZrWA/wVQHq92dGONDO3YKAIGwsnMsf/tZw++qrr8KRkLCsHIFAQDgqWz0XW/akcfsXUpgYXFSVdvEheWK08F8CktrHN/A91Q2WmLRtb34EioAhPNQ62Bf7voeAABm/Px2SfqqLZm+NCGPANYdxQkLoJXL58HxDYfgw7J8WLl8HqzfEwHFezcwFfAIBClQASAcxx//tSXgaFq5fB5s2lABOWXpEqF/fMMhX571e4y7f5Vbm5jZfNSyXGFVhh70XGCIYdVpafkGvhh2bOYDaLtEsWKzHxUAwhGkfBbYW8abNrSZroqFPo/CmAfLFR5cYNgl5LVgt0UXKgCE7fjH/BHIBI6FMSJ4gAoAgWCIuVNiW6+84T2HDI6FRvBu7M6VXQN4Y2Lc2PrMy5/o70mwsjjhwXKFxgWGVdDbdLcD1lh0MbQCwkNQWI7hchh2MLWOYtQXEAsrIDl9m/eUauYX7wcYEcy9u4VxY0HDgyURD3XgwS+TnzFCMZmCpzoIZvfhJCXnYqRYtOQx4nLsokcNZui8fd7PuD08BsDWT478XZ7KRsPvZ+kKQs8f0crl82BJdgiEbf5Ish+gpAycdm6mhsffP2b42VX3xrtmBkfrqVYMN3qtJVIATh5O+mbra/DEM28Qv+P1Vx6HSXc/xS09ajBDJ8+Hx3iEla4gxMJdMPFckh2imIdmc1gLahY0rDdWjbbRHj262bK3wcoyykxf1AtsxFvcC9v2AHpFhuvcH6CYXtHQAgAABZelJ91mrXgSti1bI0kb3DHUl1+tPLVytNA3KsIAvXTlGKVzfJJ5eqrPNVj23cM7d+XCusJumDHxpAWtoO/ar5+BUo752tz/LojSzHnXO+WSNnpd7yjo1zuKOd16VBgrs8gwneExA0zT1FBWHJgKAADgYHYpk/cIQlEsHGeteBJy//Im87KchB10jhkRaykNPAp/K11BuAXZ+cY9rN71TrltZTkJu+kckRAduDMAAX369YB///1fhoShAPmIWBCQgzu2rZ/+Z+Mnhur3q2d/y4xW3uk8c9prhbH/0x0w/r6ZTGjOO5ZNlT99v3dZSfADdGjbNluVAGvh32YFJLLwqfnWmzRFyyJI2QpIzk9hk9iMBU1S6wwgNqobPPnGHurnly271y9txYrPVfP//bMjhuq55vEpzL4L73SWVtYCAMCb3/wI0wbSL935G1tw7gvog00v6+b55f1LVIWhkKa0REL6fqXyBKEojIzFI2zaNJ7ptAt6VkCkfoDU3uWpbIREg/7XWAl/wRHXz8f2gFOnag2/5+dje+g6N7Nik3j3Gw/q5rnt8feJhKDR9yuVJwhFYWQsHmHTpvFMpxxMLLyKydqhYwrgeD6d727xqFeM3L+8qXiP9v1yKC2tGEnjnU7WyC2RTptprHT0Rv9Omz4qwawZop4po5yfVuDA0QombZTV+0mWVoyk8U6nE+D+INiHn6bCwJGDqfK7EYFA52vzB1M/k/b2WkAoQ24+ee1q2+xAKfqV1QFRsC/aQ6eWXyTWll22RQRTs4q5tf9Fv7S9JcYsKDrOngGXv0gxxZDTuYXQb+gg5o2KNzqzdmVK6CQ55KXXDkaGoNA2Cy1fQGIBb4Ww35fidWUt7MccSD9o+F0s2uiOU6Ewc+DVgKdz3f56mDnQOiFvWgFYeWgoLd0j+T11cpzk95bPdpBTQ5PXZvBOZ1zfnrrCX7cduN/wynE46QtIbz8mUPpisNDJTAFYeWhILgjF+OOLS/3Svvpsp+/6zp/f4RpGBwKdrCKCHT5VzwU9bgsIzyr6VQxBHvmo+G+PTvfL89H+thnh/PE9XSkAeaSTjY8kjAiGsBlWO9ZS6xiJQ4wJfxZKgIVTNdJ3CD5n8srqLdkQT/nki6Bop7zTSeveRNElCktfQFaCdB186wdbNNPu/uUcrj9qMNBJahGz8UAxk/dX1TYZ8gXE2hWEmjBumuT1Uhf2TR4bBl9r5uI7b1RweCdOWzAlFgIBwUCna2YAvAt4pJMMbnIMZhZrNmbBxBmDIcPjNQB4Js4a9xCk0bRYbS4GioBHOl2kAKYn0OVPbXWwOGec11xuy/fnkE6LIbZg4TmwiZWuIOTCOCOlwKsEUgrgFc9FS5SA3dG0bpqaTJX/QFoWAADcNncGAADs3pziir4YDHQ6pgAO5fxAKRhvgK278vVH0NMSJO+fM26SofKQTnq4KZqVVa4glISxWAkwXxZigMJ8Oh7cNDWZqo0K77/NYHlIJ84AJIwOdAQLnTwoAbuQkVIAAOaWhcQBcVj4AsI2yiedRowpLPUFxCLilNwF8c5PvqR6H21+s8+xglvoJDnsp9cOOjsQZtCMLyBmI0tVYRymqgzEy0JzQsj4ZlX0q7fTCinzrzJYzhJHv5Nb6GQRYWx78SV2CoB1xKmfLvgFAABU7En3pbX06WdrY2h35rTlZbuJzkFxvXWFv147SAwjb7h5ZfWOh9JjAcE5W6e7xwEAQOPW7333FsJVWF8XqqsEnAxr+OzPR3sHEPvOBHRfDBY6acFVRDAtZGdlGXpuRHKyqwQKz3QGSkQwK+Bb2mkV+Au7eg9tPbkg2XdfSQkAAKw7D/Bod7rylFxG2LUHg33RWjrlUcWsjCLmqj2AZ5fR+er/+4p/uVKYBAudao2et7B5pBCP6tfXhcLCrld9ikEOsWIQC39SSyqnN9yxL1pHp53t31UKIDPXExSjyWCh06lGL8AKKyCxEtBKEysG8QzALZZU2BcDA+gKAhGUYOUKQm1knwEgWf/XUwwky0BVjDbZ++Hn5xpiay/jcIEvINqNkOITpx0rG+lk33DZNHSAxERjwp/FTEBw0DYn5KrfyF5pdqA1Y9AT8ILbC09lI/MNdOyL/NBJG/Wtuv6qgiEB2eFARxUAjd99oxsy7erqIHpcEiCdUvTp18MX/pIV7LZm0YumZRckwrj0suJoX4znYjvCS6WX/RTDlmth8FxsR9Vyfmy2zhcQjd/9bGNNFNrV1cEdozo7+q14pDM2qpsv/KXdcMUSUMX3hwEA4NTxo4afd1oJIJ38wEpXEEojezkE4a8l7Glg5wb6zqOXTLXRnUcvOa4EkE5KBSA/JHTX7d71pe1ft6g+QxoRjBSjEvxP5B3Nz9e870Y4RSeLiGDjNaJZ8ba5aZUrCLkSkGPpoG5MhXXDZO8puPD0nIBvo8HSF7lTAPJDXWs27oSJMwZDUaW3gU8fe4efMKE9PKaF6HFJUPH9YQnztT6M/OO4ZVTsJJ0sIoLVFBx23UyANZ6L7QhhHTpAwo3SjYnHtn8Pb901zvc7/1AeQIcO0GRyWcd3/oDxrEINd4zqDDuPXjLcRt0wKg4mOg1HBBNPcVMzd/opAdaHhqLHJfkEnLBUopffjeCZTtaH+wIZ+Yekzt6ejr7eL40WYn8vbRvoYZK++FLpZV3XEkkx5mi7Y1RnuGPUaMlSiV5+N8IpOo1EfvM3ILDBCkjc8IYO8S4P5J60PmRasKxzu43OKgd8AVXVNkF3h+mWWzONGNjD8LNaULQOqfPvi7EPTAAAqVsKK4VkMMBOOmmtgJRxzXoFIDQ8yVQ0M6t1SWE6DgODDDRhCgtLawxF83IDzQ1XADKPVeg+O3ZkNBXf6mov0PVFmVsKBAIMzRMoZwQAAHsOpyJ3EQiLENkrEiJ7RRL1RTWHdAi+v63eN7ZFAdx1ezvf8o4A+Xq/WsNDIEgR3rmr4p+VkB8I4wEdOrT3/cnR6e5xPq+j56rPwbnqc5qje+yL7oTwbYU/RxXAmo1ZcLj6AqRm7oTUzJ2+9CcXJPuOvatNRXEWgCBFw6U6xT+rhb9VSiC9KlT3/itf+5veNjdf8f2p9cX1daGSUT1JX8RZAEIJRHsAShY/JF4OpyThPgCCP7B0BSGGkkDXw5a8KwB53ueeub03VV9cXxcKc0KaYAtBX5wT0gSCEVcMNgGuYcQKyMDYnlwByBuecGhIz8vhnsOpEB/ltWSRRwRD8AUWEcHWfnzML+3pqerixkjoOyU4GRFMKzSj3ixA712vppX55YmfEi/pd4kxXVTdT4j7op6bCQQ/4NIXkNjLYVHlYUXFoJRWVHlYc89gzIhYOJhdimmM0v6z8ROqxvMf4aK4WJK+aMljfsKf5HDf6hcX+64Xv7DaUksfT2WjIV9ArF1BCB124Zi2jrv+4GWiZxeO0RbKcn7K+6Lcp5BWX3yp9LKmEhiREA3Z+RWY5kAat0tA8VFJENe3J6zZmGrYy6Ecffq1mb2V1VyS/MY082n/WvtHU43it4v+pphOcrhvV2YeuAFWu4LQE+ykkPPzudiO8JKGx9H3/5Til1a0p43GRQAAcMIXIjE2qpvvXm3dj5LfmGZfGrcKgFSoAwBMSZou2fgV8qVm7oQHfnovAABzD5QIf2zefQKZQKgEWEPNbI+1NYdWX/xyxZ3STn6911vplQveTYB7ln0FAOCYB0oEP2jPsuEJwj8+KkkxyPiYEbHIcYvxH2SBo7DabI+kLxYUFUt+D00a4Zc+IiEaPxbC2ElgJeEvtvhR2lCsPtcAa19+y3YCRw0YEJQfNmO/vhvbieNH+a6fSvQKrtfyIgOGB3+4NQr+sbeSaVqGwxNYr+uIMM2+SIJ/bMJZIq/g0hfQlKTpMOnCPg0vh96ekX8oD6AzwH5QNmnb/OIM2xg59wXpeuiS154BAICXn3rFVLobcfeKxbB12Wrby2Vl6aPV8MW+gMaPiGoTjjXS3yzSWHVYo+jVJRQWwlXo0/N6xb4oYOzM2b7r+jNFgCDDUZkxhBODVBbR3rYXXyLKRz0DMOvlcP9hcgY/eP80v7T3N+2iqu/4+2b6pSXfq2yVpJbe66ZkxSUtLRR6qnRdLPsJy/Kzpss5+s+1foIfAGDrstWaSsCqkb+aSVt1/VXmYQ33Z1fa3nlp/B8pfr/SGsNRzZT64sMAUFJSD2MV8peUtDmeuz+pHTiJqtom5t/fyGxKXodFxfYPUn836Tp3LQHZBVphr4Wa2oa2EdHFRugS0cl3rZfevas7zzDIBb6eEnD7cg+iDZ/96wPf9R1zbtbM20MjkI9fP7IosI84qpkWrIx4JtTB7kGqHh+spJkqIthGSICYvHTd/GWJkwEuqR8aOllmvdvgITFhvhGykhAXaCJNJ4mYpcY32hG92XKqPCU+gS+HOE3IR1oPI/QYbfhUjT4vB9785kcIBJAK4zNnL0Cexzuo+feRasm9/91VKvv9sSNCnQZWh7K0qg4sB6lO8IE6IthlwtUerUNDgnC2A8LySP3FRvhi+0FJ/cqr66GmtkGSLizByNNpI5yRRNBSErpmy/la4HHfbkz4RkPP1y4XADzAqDCWm34C+Jt/ChDMQJd+Trc3sOre+KD5DnYOUp2E4YhgemAREYz19MoMTUbosYtv8nKO7LMmNCPPEcGMrKPmldWbXsO3G2obznLTTwBl80/f7K/VaoRUcdyz7CvmAX9oguFYBbU62CmcreGDRRHB0qtCYXLvq5r3oepbiJs32zQJrKdX7SaPBgCAlvQjkvTl08MBAOB/UhuI0nnGoiWPScxt5S4dhJmGfIT/jmjz+Ne/X2S5wOJFAGj58rELNIK1d7cwqKptgrioTrAl74pmX9Sc4bW66KBRHGK3Hp7KRi42cZ0OKsRikGqWBk9lo/87isnaFJECSN34OXWl9nz8he96ikgZFHkaARE8sHKEzUNUMU9lI6MQfmRYd6B1MJJ30e+e2PQzc8cX2PhsAOtBqt0wZAVE6+UQYf8sgBYsR/0I+yD0RbnpZ0lJPQxNarvWAgvFYbf1ihJIAwjpxZkIpkEqkQKYvuBe6tnAFJUloM+yPI4RK1/6EaC2xOOmpR9eIY9spRToxGoBYGVgGTlIQ/gZdRnx6E3hviWg1enSWYDY9JMUZhSHk8Le6e8cVApATRmoTs1VTBm1RpksDkFpQbDvl5fTo1u4Yn5xeqGnyvc8gg6sBP7FiO5+aVHDuoPY6bKqA+aO1q1VR8lWuM4DQEtZsS28XTzZa6r81Ef+pp8A+uafZhRHIMPJQSr3CgCBcAp5novc1zExztpDg8KGsdjFhlbQHdUBV+vzNIpD7taDh0181q5GjPCSBxr838HQCshNh6CwHL7KYWVlEzXMOwOI6slvVKvKs945yEfHQmDaQGuWulhY3uSV1UPvbmGO2vVX1TYZdoHBsg5OmwEXltZYZERwjZ0CcMshKCyHr3IAtH0B0XS+izJBKx5pCzMDp9KUFBOpdZKnslGDD2U47UNYCiIF4KZDUFgOX+VYgaieHaG2odlP+DqV5gRMuc6QQc39hJ0uIkhdYFhZJ7nBghasMmaw2ojAkAJAIKyGWueTdzRhmSXY+OA3wWdodcODLyAe6mClhRop7AwohAoAwRx5x7It63xWb7DyADkfjPITgUAFgAgYRFw8D+vS0c6bleUNa78+bq0DD65ArAkoxMgKaGTVAQBK449uANTPjDTwDJbDXzm5JeXEjZu+87lnvEJj2qfFBzk/EQiWCBH/SJ5wxzUAgEkTR0PykF7IHYQrEH652pFyGzpiH0G4A6+9kwoXLpyDgh8OhhANqbZ/dwq5hnAF7kt2Zm8A+wjC7SBaKLpl3Ei4ZdxI5BYC2wXyHRFAbUNxCQgAIGHoYOQmglsMj+LLI21O5VX8KAhukZ9bQLcEVFKYj1xDcKwAhnJVH+wvCL4RopjaDhmDQCAQqBYkGHzDmGvIHgRPuG3COFfUc/e+7/FjIbiEfAkIZwAIBAIRpMCTwAjXAEfWCAQCgUAgEAgEAoFAGMX/B7iX8KLpE+F7AAAAAElFTkSuQmCC";
const ROOMS = [
  [
    "Engineering",
    "The maker bench",
    "Implementation and repair. A pegboard of tools hangs above the build benches.",
    8,
    7,
    "#f1b978",
    "#956048",
  ],
  [
    "Research",
    "The reading room",
    "Research assignments. Field notes, bookshelves and a globe surround the study desks.",
    235,
    7,
    "#b3a4d5",
    "#786488",
  ],
  [
    "Verification",
    "The test lab",
    "Independent candidate checks. The scopes and instrument racks belong to the validator, not a second coding agent.",
    8,
    114,
    "#8ac7ba",
    "#548c89",
  ],
  [
    "Operations",
    "The dispatch room",
    "Preparation and publication. This is where the supervisor stages work and sends candidates on for review.",
    235,
    114,
    "#d89999",
    "#9a636c",
  ],
];
const label = (s) => String(s || "—").replaceAll("_", " "),
  when = (t) =>
    new Date(t * 1000).toLocaleTimeString([], {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
const button = (text, fn, props = {}) =>
  h(
    "button",
    { type: "button", className: "po-btn", onClick: fn, ...props },
    text,
  );
const rect = (x, y, width, height, fill, props) =>
  h("rect", { x, y, width, height, fill, ...props });
const stamp = (i) => String(i + 1).padStart(2, "0");
function Brand() {
  return h(
    "svg",
    {
      viewBox: "0 0 20 20",
      className: "po-mark",
      "aria-hidden": true,
      shapeRendering: "crispEdges",
    },
    h("path", {
      d: "M1 8h2V6h2V4h2V2h6v2h2v2h2v2h2v2h-2v8H3v-8H1zm4 2v6h4v-4h3v4h3v-6z",
      fill: "currentColor",
    }),
  );
}
const example = (id, title, role, dept, state) => ({
  id: "demo-" + id,
  project: "Signal House / sample",
  title,
  role,
  department: ROOMS[dept][0],
  state,
  step: state,
  model: dept < 2 ? "Sample coding model" : "Not a model phase",
  harness: "demo",
  round: 0,
  events: [{ ts: 0, kind: state }],
});
function samples(phase) {
  const active = [
    example(
      "build",
      "Add keyboard navigation",
      "frontend",
      [0, 2, 3][phase],
      ["implementing", "validating", "publishing"][phase],
    ),
    example(
      "research",
      "Compare indexing strategies",
      "research",
      1,
      "implementing",
    ),
    example(
      "checks",
      "Verify the frozen candidate",
      "backend",
      2,
      "validating",
    ),
    example("dispatch", "Prepare the workspace", "platform", 3, "preparing"),
  ];
  return { active, waiting: [], recent: [], observed_at: 0 };
}
function Sprite({ j, dept, x, y, chosen, moving, index, choose }) {
  const prev = useRef([x, y]),
    [route, setRoute] = useState("");
  useLayoutEffect(() => {
    const [a, b] = prev.current;
    prev.current = [x, y];
    if (a === x && b === y) return;
    const p = (X, Y) => `${X - x} ${Y - y}`;
    const path = `M${p(a, b)} L${p(a, b + 12)} L${p(191, b + 12)} L${p(191, y + 12)} L${p(x, y + 12)} L0 0`;
    setRoute(path);
    const t = setTimeout(() => setRoute(""), 2050);
    return () => clearTimeout(t);
  }, [x, y]);
  let seed = 0;
  for (const c of j.id) seed = (seed * 31 + c.charCodeAt(0)) >>> 0;
  const hair = ["#674443", "#3d3f49", "#a56b48", "#d8b18b"][seed % 4],
    skin = ["#e5b992", "#c9926f", "#ad7c63", "#f0cba1"][(seed >>> 3) % 4];
  const colors = {
    k: "#30303c",
    s: skin,
    h: hair,
    l: "#f3dcbc",
    a: ROOMS[dept][5],
    b: ROOMS[dept][6],
    p: "#555663",
    u: "#38424a",
  };
  const rows = [
    "....kkkk....",
    "...khhhhkk..",
    "..khhhhhhsk.",
    "..khhlhhhsk.",
    "..kshhhhhsk.",
    "...kshhhsk..",
    "....ksssk...",
    "...kabbbak..",
    "..kaaaaabak.",
    ".ksaaaaaask.",
    "..kkbbbbbkk.",
    "...kpppppk..",
    "...kppkppk..",
    "...kuukkuuk.",
  ];
  const pixels = rows.flatMap((row, dy) =>
    [...row].map((c, dx) =>
      colors[c]
        ? rect(dx - 6, dy - 12, 1, 1, colors[c], { key: `${dx}/${dy}` })
        : null,
    ),
  );
  const key = (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      choose();
    }
  };
  return h(
    "g",
    { transform: `translate(${x} ${y})` },
    h(
      "g",
      {
        className: route && moving ? "po-walk" : "",
        style: route ? { "--route": `path('${route}')` } : undefined,
      },
      h(
        "g",
        {
          className: "po-worker",
          role: "button",
          tabIndex: 0,
          "aria-pressed": chosen,
          "aria-label": "Inspect " + j.id + " · " + j.title,
          onClick: choose,
          onKeyDown: key,
        },
        h("title", null, `${j.role || j.department} · ${j.title}`),
        rect(-11, -24, 22, 32, "transparent", { className: "hit" }),
        h("ellipse", {
          cx: 0,
          cy: 3,
          rx: 7,
          ry: 2,
          fill: "#403e4c",
          opacity: 0.55,
        }),
        h(
          "g",
          {
            "data-sprite": j.id,
            className: moving ? "po-moving" : "",
            style: { animationDelay: `-${index * 0.17}s` },
          },
          h(
            "g",
            { transform: "scale(1.22)" },
            pixels,
            h(
              "g",
              { className: moving ? "po-hand" : "" },
              rect(-6, -5, 2, 2, skin),
              rect(5, -5, 2, 2, skin),
            ),
          ),
        ),
        h(
          "g",
          { className: "marker", transform: "translate(8 -1)" },
          h("path", {
            d: "M-5 -22H6v7H1l-2 2v-2h-4z",
            fill: "#303641",
            stroke: ROOMS[dept][5],
            strokeWidth: 0.7,
          }),
          h("path", {
            d: [
              "M-2 -20l2 1.5-2 1.5m3 0h3",
              "M-2 -20h3v3h-3zm3 3 2 1",
              "M-3 -18l2 1.5 4-3",
              "M-3 -18.5h6m-2-2 2 2-2 2",
            ][dept],
            stroke: ROOMS[dept][5],
            strokeWidth: 0.85,
            fill: "none",
            className: moving ? "po-led" : "",
          }),
        ),
        chosen &&
          h("path", {
            d: "M-9 -13v-2h3m12 0h3v2m0 15v2H6M-6 4h-3V2",
            stroke: "var(--ui-accent,var(--accent))",
            fill: "none",
          }),
      ),
    ),
  );
}
function FloorMap({
  data,
  dept,
  chooseRoom,
  selected,
  select,
  zoom,
  deck,
  moving,
}) {
  const placements = [];
  ROOMS.forEach(([room, , , left, top], i) => {
    const group = data.active
      .filter((j) => j.department === room)
      .sort((a, b) => a.id.localeCompare(b.id));
    group
      .slice(deck * 2, deck * 2 + 2)
      .forEach((j, n) =>
        placements.push({ j, dept: i, x: left + (n ? 98 : 40), y: top + 60 }),
      );
  });
  return h(
    "div",
    { className: "po-stage" },
    h(
      "div",
      { className: "po-canvas" + (zoom ? " zoom" : "") },
      h(
        "svg",
        {
          "data-office-map": "",
          viewBox: "0 0 384 222",
          role: "group",
          "aria-label": "Signal House interactive floor plan",
        },
        h("image", { href: PNG, x: 0, y: 0, width: 384, height: 222 }),
        ROOMS.map(([name, , , x, y, col], i) =>
          h(
            "g",
            { key: name },
            rect(x, y, 139, 91, "transparent", {
              onClick: () => chooseRoom(i),
              cursor: "pointer",
              "aria-hidden": true,
            }),
            h(
              "g",
              { pointerEvents: "none" },
              rect(x + 42, y + 80, 54, 8, "#343c47", { rx: 1, opacity: 0.93 }),
              rect(x + 44, y + 82, 2, 4, col),
              h(
                "text",
                {
                  x: x + 48,
                  y: y + 85.5,
                  fill: "#f3e9d7",
                  className: "po-maplabel",
                },
                `${stamp(i)} / ${name.toUpperCase()}`,
              ),
            ),
            dept === i &&
              h("path", {
                d: `M${x + 2} ${y + 35}v-6h6m120 0h7v6m0 50v5h-7m-120 0h-6v-5`,
                stroke: col,
                strokeWidth: 1,
                fill: "none",
                pointerEvents: "none",
              }),
          ),
        ),
        h("path", {
          d: "M164 141v-2h1v-2m-3 4v-2",
          fill: "none",
          stroke: "#e5d6b7",
          strokeWidth: 0.8,
          className: "po-steam",
          "aria-hidden": true,
        }),
        placements.map((v, i) =>
          h(Sprite, {
            ...v,
            key: v.j.id,
            index: i,
            chosen: selected === v.j.id,
            moving,
            choose: () => select(v.j),
          }),
        ),
      ),
    ),
  );
}
function Inspector({ j, dept, demo }) {
  if (!j) {
    const room = ROOMS[dept];
    return h(
      "aside",
      { className: "po-detail" },
      h(
        "div",
        { className: "po-meta" },
        room
          ? `Department ${stamp(dept)} / ${room[0]}`
          : "Building directory / 01",
      ),
      h("h2", null, room ? room[1] : "Signal House"),
      h(
        "p",
        { className: "po-desc" },
        room
          ? room[2]
          : "Four departments share a lounge and coffee bar. Pick a room to explore, or select a worker to inspect its assignment.",
      ),
    );
  }
  const fields = [
    ["Department", j.department],
    ["Assigned role", j.role || "Not recorded"],
    ["Phase", label(j.state)],
    ["Step", label(j.step)],
    ["Project", j.project],
    ["Worker model", j.model || "Not recorded"],
    ["Harness", j.harness],
    ["Repair round", String(j.round)],
  ];
  return h(
    "aside",
    { className: "po-detail" },
    h(
      "div",
      { className: "po-meta" },
      (demo ? "Sample assignment" : "Assignment") + " / " + j.id,
    ),
    h("h2", null, j.title),
    h(
      "dl",
      null,
      fields.flatMap(([k, v]) => [
        h("dt", { key: k }, k),
        h("dd", { key: k + "v" }, v),
      ]),
    ),
    h("div", { className: "po-meta" }, "Recorded events"),
    ...j.events.map((e, i) =>
      h(
        "div",
        { key: i, className: "po-event" },
        h("time", null, demo ? "Sample" : when(e.ts)),
        label(e.kind),
      ),
    ),
    !j.events.length && h("small", null, "No events recorded."),
  );
}
const money = (n) =>
  n == null
    ? "Not recorded"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
        minimumFractionDigits: 4,
        maximumFractionDigits: 6,
      }).format(n);
const number = (n) => (n == null ? "—" : n.toLocaleString());
function LogView({ data, demo, error, older, back, historical, retry }) {
  const u = data?.usage;
  return h(
    "div",
    { className: "po-logcontent" },
    error &&
      h(
        "p",
        { className: "po-msg", role: "status" },
        data
          ? "Updates paused. Showing the last successful read."
          : "Job details unavailable. Check the backend connection.",
        " ",
        button("Retry", retry),
      ),
    !data && !error && h("p", { role: "status" }, "Reading the job ledger…"),
    data &&
      h(
        "div",
        null,
        h(
          "section",
          { className: "po-log-summary" },
          h(
            "div",
            null,
            h("div", { className: "po-meta" }, "Assigned worker model"),
            h("b", null, data.job.model || "Not recorded"),
          ),
          h(
            "div",
            null,
            h("div", { className: "po-meta" }, "Estimated cost · USD"),
            h("b", null, money(u.cost_usd)),
          ),
        ),
        h(
          "p",
          { className: "po-desc" },
          demo
            ? "Illustrative usage and messages. No model was called."
            : u.requests
              ? "Gateway list-price estimate for this job, including recorded reviews. Not an invoice or a subscription charge."
              : "No metered requests recorded for this job. Cost is unknown, not necessarily zero.",
        ),
        h(
          "dl",
          { className: "po-log-stats" },
          ...[
            ["Requests", u.requests],
            ["Input tokens", u.input],
            ["Output tokens", u.output],
            ["Cache read", u.cache_read],
            ["Cache write", u.cache_write],
          ].map(([k, v]) =>
            h("div", { key: k }, h("dt", null, k), h("dd", null, number(v))),
          ),
        ),
        !!data.models.length &&
          h(
            "section",
            null,
            h("div", { className: "po-meta" }, "Models in the usage ledger"),
            h(
              "ul",
              { className: "po-models" },
              ...data.models.map((m, i) =>
                h(
                  "li",
                  { key: i },
                  h("strong", null, m.model || "Unknown model"),
                  h(
                    "span",
                    null,
                    m.lane + " · " + number(m.requests) + " requests",
                  ),
                  h("span", null, money(m.cost_usd)),
                ),
              ),
            ),
          ),
        h(
          "div",
          { className: "po-log-heading" },
          h("h3", null, "Supervisor log"),
          h(
            "span",
            { className: "po-time" },
            historical
              ? "Earlier events"
              : demo
                ? "Sample events"
                : "Newest first · refreshes every 5s",
          ),
        ),
        data.events.length
          ? h(
              "ol",
              { className: "po-lines" },
              ...data.events.map((e) =>
                h(
                  "li",
                  { key: e.id },
                  h(
                    "div",
                    { className: "po-linehead" },
                    h(
                      "time",
                      null,
                      demo ? "Sample" : new Date(e.ts * 1000).toLocaleString(),
                    ),
                    h("b", null, e.kind),
                  ),
                  h("pre", null, e.message),
                ),
              ),
            )
          : h("p", { className: "po-msg" }, "No events recorded yet."),
        h(
          "div",
          { className: "po-tools" },
          historical && button("Back to latest", back),
          data.older_before != null &&
            button("Older events", () => older(data.older_before)),
        ),
      ),
    error && historical && !data && button("Back to latest", back),
  );
}
function LiveLog({ id, reader, scope }) {
  const [before, setBefore] = useState(null);
  const q = useQuery({
    queryKey: [ID, "job-log", ...scope, id, before],
    queryFn: () => reader(id, before),
    refetchInterval: before == null ? 5000 : false,
    refetchIntervalInBackground: false,
    retry: false,
    gcTime: 0,
    networkMode: "always",
  });
  return h(LogView, {
    data: q.data,
    error: q.isError,
    older: setBefore,
    back: () => setBefore(null),
    historical: before != null,
    retry: () => q.refetch(),
  });
}
function JobDialog({ job, demo, reader, scope, close }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const node = ref.current;
    node.showModal();
    return () => node.close();
  }, []);
  const sample = demo
    ? {
        job,
        usage: {
          cost_usd: 0.0124,
          requests: 2,
          input: 1800,
          output: 240,
          cache_read: 320,
          cache_write: 0,
        },
        models: [
          {
            model: "Example model",
            lane: "worker",
            requests: 2,
            cost_usd: 0.0124,
          },
        ],
        events: [
          {
            id: 2,
            ts: 0,
            kind: job.state,
            message: `${job.department} is handling “${job.title}”.`,
          },
          {
            id: 1,
            ts: 0,
            kind: "submit",
            message: "Sample assignment entered the queue.",
          },
        ],
        older_before: null,
      }
    : null;
  return h(
    "dialog",
    {
      ref,
      className: "po-logdialog",
      "aria-label": "Job logs and usage",
      onCancel: (e) => {
        e.preventDefault();
        close();
      },
      onClick: (e) => {
        if (e.target === ref.current) {
          const r = ref.current.getBoundingClientRect();
          if (
            e.clientX < r.left ||
            e.clientX > r.right ||
            e.clientY < r.top ||
            e.clientY > r.bottom
          )
            close();
        }
      },
    },
    h(
      "header",
      { className: "po-logtitle" },
      h(
        "div",
        null,
        h(
          "div",
          { className: "po-meta" },
          (demo ? "Demo logs" : "Job logs") + " / " + job.id,
        ),
        h("h2", null, job.title),
        h(
          "small",
          null,
          [job.project, job.role || job.department, label(job.state)].join(
            " · ",
          ),
        ),
      ),
      button("Close", close, { "aria-label": "Close logs", autoFocus: true }),
    ),
    demo
      ? h(LogView, { data: sample, demo: true })
      : h(LiveLog, { key: job.id, id: job.id, reader, scope }),
  );
}

export function House({
  reader,
  scope,
  live,
  stale,
  refresh,
  busy,
  connected,
  preview = false,
}) {
  const [demo, setDemo] = useState(preview),
    [phase, phaseTo] = useState(0),
    [dept, setDept] = useState(null),
    [selected, setSelected] = useState(null),
    [opened, openLog] = useState(null),
    [zoom, setZoom] = useState(false),
    [tab, setTab] = useState("active"),
    [rawDeck, setDeck] = useState(0);
  const data = demo ? samples(phase) : live,
    empty = { active: [], waiting: [], recent: [] },
    d = data || empty;
  const groups = ROOMS.map(([name]) =>
      d.active
        .filter((j) => j.department === name)
        .sort((a, b) => a.id.localeCompare(b.id)),
    ),
    pages = Math.max(1, ...groups.map((g) => Math.ceil(g.length / 2))),
    deck = Math.min(rawDeck, pages - 1);
  const all = [...d.active, ...d.waiting, ...d.recent],
    job = all.find((j) => j.id === selected),
    room = job ? ROOMS.findIndex(([name]) => name === job.department) : dept;
  function select(j) {
    openLog(j);
    setSelected(j.id);
    const i = ROOMS.findIndex(([name]) => name === j.department);
    setDept(i);
    const n = groups[i]?.findIndex((v) => v.id === j.id);
    if (n >= 0) setDeck(Math.floor(n / 2));
  }
  function chooseRoom(i) {
    setDept(i);
    setSelected(null);
  }
  function mode(v) {
    openLog(null);
    setDemo(v);
    phaseTo(0);
    setDept(null);
    setSelected(null);
    setTab("active");
    setDeck(0);
  }
  const controls = h(
    "div",
    { className: "po-tools" },
    preview
      ? h("span", { className: "po-tag" }, "Interactive preview")
      : h(
          "div",
          { className: "po-pair" },
          button("Live floor", () => mode(false), { "aria-pressed": !demo }),
          button("Demo shift", () => mode(true), { "aria-pressed": demo }),
        ),
    !demo && button("Refresh", refresh, { disabled: !connected || busy }),
  );
  return h(
    "div",
    { className: "po" },
    h("style", null, CSS),
    h(
      "div",
      { className: "po-in" },
      opened &&
        h(JobDialog, {
          key: opened.id,
          job: all.find((j) => j.id === opened.id) || opened,
          demo,
          reader,
          scope,
          close: () => openLog(null),
        }),
      h(
        "header",
        { className: "po-head" },
        h(
          "div",
          { className: "po-brand" },
          h(Brand),
          h(
            "div",
            null,
            h("div", { className: "po-meta" }, "Proctor / worker observatory"),
            h("h1", null, "Signal House"),
          ),
        ),
        controls,
      ),
      !demo &&
        live?.instance &&
        h(
          "div",
          { className: "po-instance", role: "status" },
          h("i", {
            "data-running": !stale && live.instance.status === "running",
          }),
          h(
            "strong",
            null,
            stale
              ? "Last known instance"
              : {
                  running: "Running instance detected",
                  stored: "Stored ledger · supervisor not verified",
                  "unit-active": "Supervisor running · ledger not verified",
                  "not-detected": "Looking for a local supervisor…",
                }[live.instance.status] || "Checking instance",
          ),
          live.instance.unit && h("code", null, live.instance.unit),
          h("small", null, "Auto-detect · 5s"),
        ),
      !demo &&
        stale &&
        h(
          "p",
          { className: "po-msg", role: "status" },
          data
            ? "Updates paused · Showing the last successful snapshot."
            : "Office unavailable. Check the Proctor Office backend and database access.",
        ),
      !demo &&
        !stale &&
        !data &&
        h(
          "p",
          { className: "po-msg" },
          connected ? "Reading the supervisor ledger…" : "Waiting for Hermes…",
        ),
      h(
        "section",
        { className: "po-frame", "aria-label": "Office floor" },
        h(
          "div",
          { className: "po-top" },
          h(
            "div",
            { className: "po-sub" },
            h("span", null, "F1"),
            " Office floor",
          ),
          h(
            "div",
            { className: "po-tools" },
            h(
              "span",
              { className: "po-time" },
              demo
                ? "Sample assignments · not live"
                : data
                  ? `${stale ? "Last seen" : "Updated"} ${when(data.observed_at)}`
                  : "No snapshot",
            ),
            button(zoom ? "Fit floor" : "Zoom in", () => setZoom(!zoom)),
          ),
        ),
        h(FloorMap, {
          data: d,
          dept: room,
          selected,
          select,
          chooseRoom,
          zoom,
          deck,
          moving: demo || (!stale && live?.instance?.status === "running"),
        }),
        h(
          "div",
          { className: "po-index" },
          ROOMS.map(([name], i) =>
            h(
              "div",
              { key: name, className: "po-idx" },
              button(
                h(
                  "span",
                  { style: { display: "contents" } },
                  h("span", { className: "po-num" }, stamp(i)),
                  h("strong", null, name),
                  h(
                    "span",
                    { className: "po-name" },
                    data ? groups[i].length : "—",
                  ),
                ),
                () => chooseRoom(i),
                { "aria-label": "Explore " + name, "aria-pressed": room === i },
              ),
            ),
          ),
        ),
        h(
          "div",
          { className: "po-bottom" },
          h(
            "span",
            null,
            demo
              ? "Demo shift · "
              : data
                ? stale
                  ? "Last snapshot · "
                  : live?.instance?.status === "running"
                    ? "Live floor · "
                    : "Ledger · "
                : "Floor plan · ",
            !data || (!demo && live?.instance?.status === "not-detected")
              ? "Occupancy unavailable"
              : `${d.active.length}${d.active_more ? "+" : ""} occupied · ${d.waiting.length}${d.waiting_more ? "+" : ""} waiting`,
          ),
          h(
            "div",
            { className: "po-tools" },
            pages > 1 &&
              button(`Desk set ${deck + 1}/${pages} →`, () =>
                setDeck((deck + 1) % pages),
              ),
            demo
              ? button("Next handoff →", () => {
                  phaseTo((phase + 1) % 3);
                  setSelected("demo-build");
                  setDeck(0);
                })
              : !d.active.length &&
                  button("Preview a shift →", () => mode(true)),
          ),
        ),
      ),
      h(
        "div",
        { className: "po-dossier" },
        h(
          "section",
          null,
          h(
            "div",
            { className: "po-tabs" },
            ...["active", "waiting", "recent"].map((t) =>
              button(
                {
                  active: "On the floor",
                  waiting: "Waiting",
                  recent: "Recent jobs",
                }[t],
                () => setTab(t),
                { key: t, className: "po-tab", "aria-pressed": tab === t },
              ),
            ),
          ),
          h(
            "div",
            { className: "po-list" },
            d[tab].length
              ? d[tab].map((j) =>
                  button(
                    h(
                      "span",
                      null,
                      h("b", null, j.title),
                      h(
                        "small",
                        null,
                        (j.role || j.department) + " · " + label(j.state),
                      ),
                    ),
                    () => select(j),
                    {
                      className: "po-row",
                      key: j.id,
                      "aria-pressed": selected === j.id,
                    },
                  ),
                )
              : h(
                  "p",
                  { className: "po-msg" },
                  !data
                    ? "No live snapshot."
                    : {
                        active:
                          live?.instance?.status === "not-detected"
                            ? "No instance detected. This floor reconnects automatically."
                            : "No occupied desks. The next active assignment will appear here.",
                        waiting: "No jobs waiting.",
                        recent: "No recent jobs in this view.",
                      }[tab],
                ),
          ),
          d[tab + "_more"] &&
            h("small", null, "Showing ", d[tab].length, " jobs."),
        ),
        h(Inspector, { j: job, dept: room, demo }),
      ),
    ),
  );
}
function Office({ ctx, connection, profile }) {
  const same = () =>
    connection === host.state.connectionId.get() &&
    profile === host.state.profile.get();
  const q = useQuery({
    queryKey: [ID, connection, profile],
    enabled: connection != null,
    queryFn: async () => {
      if (!same()) throw Error("Connection changed");
      const d = await ctx.rest("/floor", { timeoutMs: 8000 });
      if (
        !same() ||
        !Array.isArray(d?.active) ||
        !Array.isArray(d?.recent) ||
        !Array.isArray(d?.waiting)
      )
        throw Error("Floor unavailable");
      return d;
    },
    refetchInterval: 5000,
    retry: false,
    networkMode: "always",
    refetchIntervalInBackground: false,
  });
  const instance = q.data?.instance?.key;
  return h(House, {
    key: instance || "pending",
    reader: async (id, before) => {
      if (!same()) throw Error("Connection changed");
      const r = await ctx.rest(
        "/jobs/" +
          encodeURIComponent(id) +
          "?instance=" +
          encodeURIComponent(instance) +
          (before == null ? "" : "&before=" + encodeURIComponent(before)),
        { timeoutMs: 8000 },
      );
      if (
        !same() ||
        r?.job?.id !== id ||
        !r.usage ||
        !Array.isArray(r.models) ||
        !Array.isArray(r.events)
      )
        throw Error("Job details unavailable");
      return r;
    },
    scope: [connection, profile, instance],
    live: q.data,
    stale: q.isError,
    refresh: () => q.refetch(),
    busy: q.isFetching,
    connected: connection != null,
  });
}
var pcMarkdown=(()=>{var O=Object.defineProperty;var me=Object.getOwnPropertyDescriptor;var we=Object.getOwnPropertyNames;var ye=Object.prototype.hasOwnProperty;var Re=(n,e)=>{for(var t in e)O(n,t,{get:e[t],enumerable:!0})},Se=(n,e,t,s)=>{if(e&&typeof e=="object"||typeof e=="function")for(let r of we(e))!ye.call(n,r)&&r!==t&&O(n,r,{get:()=>e[r],enumerable:!(s=me(e,r))||s.enumerable});return n};var Te=n=>Se(O({},"__esModule",{value:!0}),n);var ft={};Re(ft,{Hooks:()=>_,Lexer:()=>w,Marked:()=>xe,Parser:()=>y,Renderer:()=>L,TextRenderer:()=>Z,Tokenizer:()=>A,defaults:()=>R,getDefaults:()=>B,lexer:()=>gt,marked:()=>u,options:()=>lt,parse:()=>pt,parseInline:()=>ht,parser:()=>ut,setOptions:()=>at,use:()=>ot,walkTokens:()=>ct});function B(){return{async:!1,breaks:!1,extensions:null,gfm:!0,hooks:null,pedantic:!1,renderer:null,silent:!1,tokenizer:null,walkTokens:null}}var R=B();function le(n){R=n}var z={exec:()=>null};function g(n,e=""){let t=typeof n=="string"?n:n.source,s={replace:(r,i)=>{let l=typeof i=="string"?i:i.source;return l=l.replace(x.caret,"$1"),t=t.replace(r,l),s},getRegex:()=>new RegExp(t,e)};return s}var x={codeRemoveIndent:/^(?: {1,4}| {0,3}\t)/gm,outputLinkReplace:/\\([\[\]])/g,indentCodeCompensation:/^(\s+)(?:```)/,beginningSpace:/^\s+/,endingHash:/#$/,startingSpaceChar:/^ /,endingSpaceChar:/ $/,nonSpaceChar:/[^ ]/,newLineCharGlobal:/\n/g,tabCharGlobal:/\t/g,multipleSpaceGlobal:/\s+/g,blankLine:/^[ \t]*$/,doubleBlankLine:/\n[ \t]*\n[ \t]*$/,blockquoteStart:/^ {0,3}>/,blockquoteSetextReplace:/\n {0,3}((?:=+|-+) *)(?=\n|$)/g,blockquoteSetextReplace2:/^ {0,3}>[ \t]?/gm,listReplaceTabs:/^\t+/,listReplaceNesting:/^ {1,4}(?=( {4})*[^ ])/g,listIsTask:/^\[[ xX]\] /,listReplaceTask:/^\[[ xX]\] +/,anyLine:/\n.*\n/,hrefBrackets:/^<(.*)>$/,tableDelimiter:/[:|]/,tableAlignChars:/^\||\| *$/g,tableRowBlankLine:/\n[ \t]*$/,tableAlignRight:/^ *-+: *$/,tableAlignCenter:/^ *:-+: *$/,tableAlignLeft:/^ *:-+ *$/,startATag:/^<a /i,endATag:/^<\/a>/i,startPreScriptTag:/^<(pre|code|kbd|script)(\s|>)/i,endPreScriptTag:/^<\/(pre|code|kbd|script)(\s|>)/i,startAngleBracket:/^</,endAngleBracket:/>$/,pedanticHrefTitle:/^([^'"]*[^\s])\s+(['"])(.*)\2/,unicodeAlphaNumeric:/[\p{L}\p{N}]/u,escapeTest:/[&<>"']/,escapeReplace:/[&<>"']/g,escapeTestNoEncode:/[<>"']|&(?!(#\d{1,7}|#[Xx][a-fA-F0-9]{1,6}|\w+);)/,escapeReplaceNoEncode:/[<>"']|&(?!(#\d{1,7}|#[Xx][a-fA-F0-9]{1,6}|\w+);)/g,unescapeTest:/&(#(?:\d+)|(?:#x[0-9A-Fa-f]+)|(?:\w+));?/ig,caret:/(^|[^\[])\^/g,percentDecode:/%25/g,findPipe:/\|/g,splitPipe:/ \|/,slashPipe:/\\\|/g,carriageReturn:/\r\n|\r/g,spaceLine:/^ +$/gm,notSpaceStart:/^\S*/,endingNewline:/\n$/,listItemRegex:n=>new RegExp(`^( {0,3}${n})((?:[	 ][^\\n]*)?(?:\\n|$))`),nextBulletRegex:n=>new RegExp(`^ {0,${Math.min(3,n-1)}}(?:[*+-]|\\d{1,9}[.)])((?:[ 	][^\\n]*)?(?:\\n|$))`),hrRegex:n=>new RegExp(`^ {0,${Math.min(3,n-1)}}((?:- *){3,}|(?:_ *){3,}|(?:\\* *){3,})(?:\\n+|$)`),fencesBeginRegex:n=>new RegExp(`^ {0,${Math.min(3,n-1)}}(?:\`\`\`|~~~)`),headingBeginRegex:n=>new RegExp(`^ {0,${Math.min(3,n-1)}}#`),htmlBeginRegex:n=>new RegExp(`^ {0,${Math.min(3,n-1)}}<(?:[a-z].*>|!--)`,"i")},$e=/^(?:[ \t]*(?:\n|$))+/,ve=/^((?: {4}| {0,3}\t)[^\n]+(?:\n(?:[ \t]*(?:\n|$))*)?)+/,ze=/^ {0,3}(`{3,}(?=[^`\n]*(?:\n|$))|~{3,})([^\n]*)(?:\n|$)(?:|([\s\S]*?)(?:\n|$))(?: {0,3}\1[~`]* *(?=\n|$)|$)/,I=/^ {0,3}((?:-[\t ]*){3,}|(?:_[ \t]*){3,}|(?:\*[ \t]*){3,})(?:\n+|$)/,_e=/^ {0,3}(#{1,6})(?=\s|$)(.*)(?:\n+|$)/,H=/(?:[*+-]|\d{1,9}[.)])/,ae=/^(?!bull |blockCode|fences|blockquote|heading|html|table)((?:.|\n(?!\s*?\n|bull |blockCode|fences|blockquote|heading|html|table))+?)\n {0,3}(=+|-+) *(?:\n+|$)/,oe=g(ae).replace(/bull/g,H).replace(/blockCode/g,/(?: {4}| {0,3}\t)/).replace(/fences/g,/ {0,3}(?:`{3,}|~{3,})/).replace(/blockquote/g,/ {0,3}>/).replace(/heading/g,/ {0,3}#{1,6}/).replace(/html/g,/ {0,3}<[^\n>]+>\n/).replace(/\|table/g,"").getRegex(),Ae=g(ae).replace(/bull/g,H).replace(/blockCode/g,/(?: {4}| {0,3}\t)/).replace(/fences/g,/ {0,3}(?:`{3,}|~{3,})/).replace(/blockquote/g,/ {0,3}>/).replace(/heading/g,/ {0,3}#{1,6}/).replace(/html/g,/ {0,3}<[^\n>]+>\n/).replace(/table/g,/ {0,3}\|?(?:[:\- ]*\|)+[\:\- ]*\n/).getRegex(),Q=/^([^\n]+(?:\n(?!hr|heading|lheading|blockquote|fences|list|html|table| +\n)[^\n]+)*)/,Le=/^[^\n]+/,F=/(?!\s*\])(?:\\.|[^\[\]\\])+/,Ie=g(/^ {0,3}\[(label)\]: *(?:\n[ \t]*)?([^<\s][^\s]*|<.*?>)(?:(?: +(?:\n[ \t]*)?| *\n[ \t]*)(title))? *(?:\n+|$)/).replace("label",F).replace("title",/(?:"(?:\\"?|[^"\\])*"|'[^'\n]*(?:\n[^'\n]+)*\n?'|\([^()]*\))/).getRegex(),Pe=g(/^( {0,3}bull)([ \t][^\n]+?)?(?:\n|$)/).replace(/bull/g,H).getRegex(),E="address|article|aside|base|basefont|blockquote|body|caption|center|col|colgroup|dd|details|dialog|dir|div|dl|dt|fieldset|figcaption|figure|footer|form|frame|frameset|h[1-6]|head|header|hr|html|iframe|legend|li|link|main|menu|menuitem|meta|nav|noframes|ol|optgroup|option|p|param|search|section|summary|table|tbody|td|tfoot|th|thead|title|tr|track|ul",U=/<!--(?:-?>|[\s\S]*?(?:-->|$))/,Ce=g("^ {0,3}(?:<(script|pre|style|textarea)[\\s>][\\s\\S]*?(?:</\\1>[^\\n]*\\n+|$)|comment[^\\n]*(\\n+|$)|<\\?[\\s\\S]*?(?:\\?>\\n*|$)|<![A-Z][\\s\\S]*?(?:>\\n*|$)|<!\\[CDATA\\[[\\s\\S]*?(?:\\]\\]>\\n*|$)|</?(tag)(?: +|\\n|/?>)[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$)|<(?!script|pre|style|textarea)([a-z][\\w-]*)(?:attribute)*? */?>(?=[ \\t]*(?:\\n|$))[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$)|</(?!script|pre|style|textarea)[a-z][\\w-]*\\s*>(?=[ \\t]*(?:\\n|$))[\\s\\S]*?(?:(?:\\n[ 	]*)+\\n|$))","i").replace("comment",U).replace("tag",E).replace("attribute",/ +[a-zA-Z:_][\w.:-]*(?: *= *"[^"\n]*"| *= *'[^'\n]*'| *= *[^\s"'=<>`]+)?/).getRegex(),ce=g(Q).replace("hr",I).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("|lheading","").replace("|table","").replace("blockquote"," {0,3}>").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*\\n)|~{3,})[^\\n]*\\n").replace("list"," {0,3}(?:[*+-]|1[.)]) ").replace("html","</?(?:tag)(?: +|\\n|/?>)|<(?:script|pre|style|textarea|!--)").replace("tag",E).getRegex(),Be=g(/^( {0,3}> ?(paragraph|[^\n]*)(?:\n|$))+/).replace("paragraph",ce).getRegex(),X={blockquote:Be,code:ve,def:Ie,fences:ze,heading:_e,hr:I,html:Ce,lheading:oe,list:Pe,newline:$e,paragraph:ce,table:z,text:Le},te=g("^ *([^\\n ].*)\\n {0,3}((?:\\| *)?:?-+:? *(?:\\| *:?-+:? *)*(?:\\| *)?)(?:\\n((?:(?! *\\n|hr|heading|blockquote|code|fences|list|html).*(?:\\n|$))*)\\n*|$)").replace("hr",I).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("blockquote"," {0,3}>").replace("code","(?: {4}| {0,3}	)[^\\n]").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*\\n)|~{3,})[^\\n]*\\n").replace("list"," {0,3}(?:[*+-]|1[.)]) ").replace("html","</?(?:tag)(?: +|\\n|/?>)|<(?:script|pre|style|textarea|!--)").replace("tag",E).getRegex(),Ee={...X,lheading:Ae,table:te,paragraph:g(Q).replace("hr",I).replace("heading"," {0,3}#{1,6}(?:\\s|$)").replace("|lheading","").replace("table",te).replace("blockquote"," {0,3}>").replace("fences"," {0,3}(?:`{3,}(?=[^`\\n]*\\n)|~{3,})[^\\n]*\\n").replace("list"," {0,3}(?:[*+-]|1[.)]) ").replace("html","</?(?:tag)(?: +|\\n|/?>)|<(?:script|pre|style|textarea|!--)").replace("tag",E).getRegex()},qe={...X,html:g(`^ *(?:comment *(?:\\n|\\s*$)|<(tag)[\\s\\S]+?</\\1> *(?:\\n{2,}|\\s*$)|<tag(?:"[^"]*"|'[^']*'|\\s[^'"/>\\s]*)*?/?> *(?:\\n{2,}|\\s*$))`).replace("comment",U).replace(/tag/g,"(?!(?:a|em|strong|small|s|cite|q|dfn|abbr|data|time|code|var|samp|kbd|sub|sup|i|b|u|mark|ruby|rt|rp|bdi|bdo|span|br|wbr|ins|del|img)\\b)\\w+(?!:|[^\\w\\s@]*@)\\b").getRegex(),def:/^ *\[([^\]]+)\]: *<?([^\s>]+)>?(?: +(["(][^\n]+[")]))? *(?:\n+|$)/,heading:/^(#{1,6})(.*)(?:\n+|$)/,fences:z,lheading:/^(.+?)\n {0,3}(=+|-+) *(?:\n+|$)/,paragraph:g(Q).replace("hr",I).replace("heading",` *#{1,6} *[^
]`).replace("lheading",oe).replace("|table","").replace("blockquote"," {0,3}>").replace("|fences","").replace("|list","").replace("|html","").replace("|tag","").getRegex()},Ze=/^\\([!"#$%&'()*+,\-./:;<=>?@\[\]\\^_`{|}~])/,De=/^(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/,he=/^( {2,}|\\)\n(?!\s*$)/,Me=/^(`+|[^`])(?:(?= {2,}\n)|[\s\S]*?(?:(?=[\\<!\[`*_]|\b_|$)|[^ ](?= {2,}\n)))/,q=/[\p{P}\p{S}]/u,W=/[\s\p{P}\p{S}]/u,pe=/[^\s\p{P}\p{S}]/u,Oe=g(/^((?![*_])punctSpace)/,"u").replace(/punctSpace/g,W).getRegex(),ue=/(?!~)[\p{P}\p{S}]/u,Ge=/(?!~)[\s\p{P}\p{S}]/u,Ne=/(?:[^\s\p{P}\p{S}]|~)/u,je=/\[[^[\]]*?\]\((?:\\.|[^\\\(\)]|\((?:\\.|[^\\\(\)])*\))*\)|`[^`]*?`|<[^<>]*?>/g,ge=/^(?:\*+(?:((?!\*)punct)|[^\s*]))|^_+(?:((?!_)punct)|([^\s_]))/,He=g(ge,"u").replace(/punct/g,q).getRegex(),Qe=g(ge,"u").replace(/punct/g,ue).getRegex(),fe="^[^_*]*?__[^_*]*?\\*[^_*]*?(?=__)|[^*]+(?=[^*])|(?!\\*)punct(\\*+)(?=[\\s]|$)|notPunctSpace(\\*+)(?!\\*)(?=punctSpace|$)|(?!\\*)punctSpace(\\*+)(?=notPunctSpace)|[\\s](\\*+)(?!\\*)(?=punct)|(?!\\*)punct(\\*+)(?!\\*)(?=punct)|notPunctSpace(\\*+)(?=notPunctSpace)",Fe=g(fe,"gu").replace(/notPunctSpace/g,pe).replace(/punctSpace/g,W).replace(/punct/g,q).getRegex(),Ue=g(fe,"gu").replace(/notPunctSpace/g,Ne).replace(/punctSpace/g,Ge).replace(/punct/g,ue).getRegex(),Xe=g("^[^_*]*?\\*\\*[^_*]*?_[^_*]*?(?=\\*\\*)|[^_]+(?=[^_])|(?!_)punct(_+)(?=[\\s]|$)|notPunctSpace(_+)(?!_)(?=punctSpace|$)|(?!_)punctSpace(_+)(?=notPunctSpace)|[\\s](_+)(?!_)(?=punct)|(?!_)punct(_+)(?!_)(?=punct)","gu").replace(/notPunctSpace/g,pe).replace(/punctSpace/g,W).replace(/punct/g,q).getRegex(),We=g(/\\(punct)/,"gu").replace(/punct/g,q).getRegex(),Je=g(/^<(scheme:[^\s\x00-\x1f<>]*|email)>/).replace("scheme",/[a-zA-Z][a-zA-Z0-9+.-]{1,31}/).replace("email",/[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+(@)[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+(?![-_])/).getRegex(),Ke=g(U).replace("(?:-->|$)","-->").getRegex(),Ve=g("^comment|^</[a-zA-Z][\\w:-]*\\s*>|^<[a-zA-Z][\\w-]*(?:attribute)*?\\s*/?>|^<\\?[\\s\\S]*?\\?>|^<![a-zA-Z]+\\s[\\s\\S]*?>|^<!\\[CDATA\\[[\\s\\S]*?\\]\\]>").replace("comment",Ke).replace("attribute",/\s+[a-zA-Z:_][\w.:-]*(?:\s*=\s*"[^"]*"|\s*=\s*'[^']*'|\s*=\s*[^\s"'=<>`]+)?/).getRegex(),C=/(?:\[(?:\\.|[^\[\]\\])*\]|\\.|`[^`]*`|[^\[\]\\`])*?/,Ye=g(/^!?\[(label)\]\(\s*(href)(?:(?:[ \t]*(?:\n[ \t]*)?)(title))?\s*\)/).replace("label",C).replace("href",/<(?:\\.|[^\n<>\\])+>|[^ \t\n\x00-\x1f]*/).replace("title",/"(?:\\"?|[^"\\])*"|'(?:\\'?|[^'\\])*'|\((?:\\\)?|[^)\\])*\)/).getRegex(),ke=g(/^!?\[(label)\]\[(ref)\]/).replace("label",C).replace("ref",F).getRegex(),de=g(/^!?\[(ref)\](?:\[\])?/).replace("ref",F).getRegex(),et=g("reflink|nolink(?!\\()","g").replace("reflink",ke).replace("nolink",de).getRegex(),J={_backpedal:z,anyPunctuation:We,autolink:Je,blockSkip:je,br:he,code:De,del:z,emStrongLDelim:He,emStrongRDelimAst:Fe,emStrongRDelimUnd:Xe,escape:Ze,link:Ye,nolink:de,punctuation:Oe,reflink:ke,reflinkSearch:et,tag:Ve,text:Me,url:z},tt={...J,link:g(/^!?\[(label)\]\((.*?)\)/).replace("label",C).getRegex(),reflink:g(/^!?\[(label)\]\s*\[([^\]]*)\]/).replace("label",C).getRegex()},G={...J,emStrongRDelimAst:Ue,emStrongLDelim:Qe,url:g(/^((?:ftp|https?):\/\/|www\.)(?:[a-zA-Z0-9\-]+\.?)+[^\s<]*|^email/,"i").replace("email",/[A-Za-z0-9._+-]+(@)[a-zA-Z0-9-_]+(?:\.[a-zA-Z0-9-_]*[a-zA-Z0-9])+(?![-_])/).getRegex(),_backpedal:/(?:[^?!.,:;*_'"~()&]+|\([^)]*\)|&(?![a-zA-Z0-9]+;$)|[?!.,:;*_'"~)]+(?!$))+/,del:/^(~~?)(?=[^\s~])((?:\\.|[^\\])*?(?:\\.|[^\s~\\]))\1(?=[^~]|$)/,text:/^([`~]+|[^`~])(?:(?= {2,}\n)|(?=[a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-]+@)|[\s\S]*?(?:(?=[\\<!\[`*~_]|\b_|https?:\/\/|ftp:\/\/|www\.|$)|[^ ](?= {2,}\n)|[^a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-](?=[a-zA-Z0-9.!#$%&'*+\/=?_`{\|}~-]+@)))/},nt={...G,br:g(he).replace("{2,}","*").getRegex(),text:g(G.text).replace("\\b_","\\b_| {2,}\\n").replace(/\{2,\}/g,"*").getRegex()},P={normal:X,gfm:Ee,pedantic:qe},$={normal:J,gfm:G,breaks:nt,pedantic:tt},rt={"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"},ne=n=>rt[n];function m(n,e){if(e){if(x.escapeTest.test(n))return n.replace(x.escapeReplace,ne)}else if(x.escapeTestNoEncode.test(n))return n.replace(x.escapeReplaceNoEncode,ne);return n}function re(n){try{n=encodeURI(n).replace(x.percentDecode,"%")}catch{return null}return n}function se(n,e){let t=n.replace(x.findPipe,(i,l,a)=>{let c=!1,o=l;for(;--o>=0&&a[o]==="\\";)c=!c;return c?"|":" |"}),s=t.split(x.splitPipe),r=0;if(s[0].trim()||s.shift(),s.length>0&&!s.at(-1)?.trim()&&s.pop(),e)if(s.length>e)s.splice(e);else for(;s.length<e;)s.push("");for(;r<s.length;r++)s[r]=s[r].trim().replace(x.slashPipe,"|");return s}function v(n,e,t){let s=n.length;if(s===0)return"";let r=0;for(;r<s;){let i=n.charAt(s-r-1);if(i===e&&!t)r++;else if(i!==e&&t)r++;else break}return n.slice(0,s-r)}function st(n,e){if(n.indexOf(e[1])===-1)return-1;let t=0;for(let s=0;s<n.length;s++)if(n[s]==="\\")s++;else if(n[s]===e[0])t++;else if(n[s]===e[1]&&(t--,t<0))return s;return t>0?-2:-1}function ie(n,e,t,s,r){let i=e.href,l=e.title||null,a=n[1].replace(r.other.outputLinkReplace,"$1");s.state.inLink=!0;let c={type:n[0].charAt(0)==="!"?"image":"link",raw:t,href:i,title:l,text:a,tokens:s.inlineTokens(a)};return s.state.inLink=!1,c}function it(n,e,t){let s=n.match(t.other.indentCodeCompensation);if(s===null)return e;let r=s[1];return e.split(`
`).map(i=>{let l=i.match(t.other.beginningSpace);if(l===null)return i;let[a]=l;return a.length>=r.length?i.slice(r.length):i}).join(`
`)}var A=class{options;rules;lexer;constructor(n){this.options=n||R}space(n){let e=this.rules.block.newline.exec(n);if(e&&e[0].length>0)return{type:"space",raw:e[0]}}code(n){let e=this.rules.block.code.exec(n);if(e){let t=e[0].replace(this.rules.other.codeRemoveIndent,"");return{type:"code",raw:e[0],codeBlockStyle:"indented",text:this.options.pedantic?t:v(t,`
`)}}}fences(n){let e=this.rules.block.fences.exec(n);if(e){let t=e[0],s=it(t,e[3]||"",this.rules);return{type:"code",raw:t,lang:e[2]?e[2].trim().replace(this.rules.inline.anyPunctuation,"$1"):e[2],text:s}}}heading(n){let e=this.rules.block.heading.exec(n);if(e){let t=e[2].trim();if(this.rules.other.endingHash.test(t)){let s=v(t,"#");(this.options.pedantic||!s||this.rules.other.endingSpaceChar.test(s))&&(t=s.trim())}return{type:"heading",raw:e[0],depth:e[1].length,text:t,tokens:this.lexer.inline(t)}}}hr(n){let e=this.rules.block.hr.exec(n);if(e)return{type:"hr",raw:v(e[0],`
`)}}blockquote(n){let e=this.rules.block.blockquote.exec(n);if(e){let t=v(e[0],`
`).split(`
`),s="",r="",i=[];for(;t.length>0;){let l=!1,a=[],c;for(c=0;c<t.length;c++)if(this.rules.other.blockquoteStart.test(t[c]))a.push(t[c]),l=!0;else if(!l)a.push(t[c]);else break;t=t.slice(c);let o=a.join(`
`),h=o.replace(this.rules.other.blockquoteSetextReplace,`
    $1`).replace(this.rules.other.blockquoteSetextReplace2,"");s=s?`${s}
${o}`:o,r=r?`${r}
${h}`:h;let k=this.lexer.state.top;if(this.lexer.state.top=!0,this.lexer.blockTokens(h,i,!0),this.lexer.state.top=k,t.length===0)break;let p=i.at(-1);if(p?.type==="code")break;if(p?.type==="blockquote"){let d=p,f=d.raw+`
`+t.join(`
`),b=this.blockquote(f);i[i.length-1]=b,s=s.substring(0,s.length-d.raw.length)+b.raw,r=r.substring(0,r.length-d.text.length)+b.text;break}else if(p?.type==="list"){let d=p,f=d.raw+`
`+t.join(`
`),b=this.list(f);i[i.length-1]=b,s=s.substring(0,s.length-p.raw.length)+b.raw,r=r.substring(0,r.length-d.raw.length)+b.raw,t=f.substring(i.at(-1).raw.length).split(`
`);continue}}return{type:"blockquote",raw:s,tokens:i,text:r}}}list(n){let e=this.rules.block.list.exec(n);if(e){let t=e[1].trim(),s=t.length>1,r={type:"list",raw:"",ordered:s,start:s?+t.slice(0,-1):"",loose:!1,items:[]};t=s?`\\d{1,9}\\${t.slice(-1)}`:`\\${t}`,this.options.pedantic&&(t=s?t:"[*+-]");let i=this.rules.other.listItemRegex(t),l=!1;for(;n;){let c=!1,o="",h="";if(!(e=i.exec(n))||this.rules.block.hr.test(n))break;o=e[0],n=n.substring(o.length);let k=e[2].split(`
`,1)[0].replace(this.rules.other.listReplaceTabs,D=>" ".repeat(3*D.length)),p=n.split(`
`,1)[0],d=!k.trim(),f=0;if(this.options.pedantic?(f=2,h=k.trimStart()):d?f=e[1].length+1:(f=e[2].search(this.rules.other.nonSpaceChar),f=f>4?1:f,h=k.slice(f),f+=e[1].length),d&&this.rules.other.blankLine.test(p)&&(o+=p+`
`,n=n.substring(p.length+1),c=!0),!c){let D=this.rules.other.nextBulletRegex(f),V=this.rules.other.hrRegex(f),Y=this.rules.other.fencesBeginRegex(f),ee=this.rules.other.headingBeginRegex(f),be=this.rules.other.htmlBeginRegex(f);for(;n;){let M=n.split(`
`,1)[0],T;if(p=M,this.options.pedantic?(p=p.replace(this.rules.other.listReplaceNesting,"  "),T=p):T=p.replace(this.rules.other.tabCharGlobal,"    "),Y.test(p)||ee.test(p)||be.test(p)||D.test(p)||V.test(p))break;if(T.search(this.rules.other.nonSpaceChar)>=f||!p.trim())h+=`
`+T.slice(f);else{if(d||k.replace(this.rules.other.tabCharGlobal,"    ").search(this.rules.other.nonSpaceChar)>=4||Y.test(k)||ee.test(k)||V.test(k))break;h+=`
`+p}!d&&!p.trim()&&(d=!0),o+=M+`
`,n=n.substring(M.length+1),k=T.slice(f)}}r.loose||(l?r.loose=!0:this.rules.other.doubleBlankLine.test(o)&&(l=!0));let b=null,K;this.options.gfm&&(b=this.rules.other.listIsTask.exec(h),b&&(K=b[0]!=="[ ] ",h=h.replace(this.rules.other.listReplaceTask,""))),r.items.push({type:"list_item",raw:o,task:!!b,checked:K,loose:!1,text:h,tokens:[]}),r.raw+=o}let a=r.items.at(-1);if(a)a.raw=a.raw.trimEnd(),a.text=a.text.trimEnd();else return;r.raw=r.raw.trimEnd();for(let c=0;c<r.items.length;c++)if(this.lexer.state.top=!1,r.items[c].tokens=this.lexer.blockTokens(r.items[c].text,[]),!r.loose){let o=r.items[c].tokens.filter(k=>k.type==="space"),h=o.length>0&&o.some(k=>this.rules.other.anyLine.test(k.raw));r.loose=h}if(r.loose)for(let c=0;c<r.items.length;c++)r.items[c].loose=!0;return r}}html(n){let e=this.rules.block.html.exec(n);if(e)return{type:"html",block:!0,raw:e[0],pre:e[1]==="pre"||e[1]==="script"||e[1]==="style",text:e[0]}}def(n){let e=this.rules.block.def.exec(n);if(e){let t=e[1].toLowerCase().replace(this.rules.other.multipleSpaceGlobal," "),s=e[2]?e[2].replace(this.rules.other.hrefBrackets,"$1").replace(this.rules.inline.anyPunctuation,"$1"):"",r=e[3]?e[3].substring(1,e[3].length-1).replace(this.rules.inline.anyPunctuation,"$1"):e[3];return{type:"def",tag:t,raw:e[0],href:s,title:r}}}table(n){let e=this.rules.block.table.exec(n);if(!e||!this.rules.other.tableDelimiter.test(e[2]))return;let t=se(e[1]),s=e[2].replace(this.rules.other.tableAlignChars,"").split("|"),r=e[3]?.trim()?e[3].replace(this.rules.other.tableRowBlankLine,"").split(`
`):[],i={type:"table",raw:e[0],header:[],align:[],rows:[]};if(t.length===s.length){for(let l of s)this.rules.other.tableAlignRight.test(l)?i.align.push("right"):this.rules.other.tableAlignCenter.test(l)?i.align.push("center"):this.rules.other.tableAlignLeft.test(l)?i.align.push("left"):i.align.push(null);for(let l=0;l<t.length;l++)i.header.push({text:t[l],tokens:this.lexer.inline(t[l]),header:!0,align:i.align[l]});for(let l of r)i.rows.push(se(l,i.header.length).map((a,c)=>({text:a,tokens:this.lexer.inline(a),header:!1,align:i.align[c]})));return i}}lheading(n){let e=this.rules.block.lheading.exec(n);if(e)return{type:"heading",raw:e[0],depth:e[2].charAt(0)==="="?1:2,text:e[1],tokens:this.lexer.inline(e[1])}}paragraph(n){let e=this.rules.block.paragraph.exec(n);if(e){let t=e[1].charAt(e[1].length-1)===`
`?e[1].slice(0,-1):e[1];return{type:"paragraph",raw:e[0],text:t,tokens:this.lexer.inline(t)}}}text(n){let e=this.rules.block.text.exec(n);if(e)return{type:"text",raw:e[0],text:e[0],tokens:this.lexer.inline(e[0])}}escape(n){let e=this.rules.inline.escape.exec(n);if(e)return{type:"escape",raw:e[0],text:e[1]}}tag(n){let e=this.rules.inline.tag.exec(n);if(e)return!this.lexer.state.inLink&&this.rules.other.startATag.test(e[0])?this.lexer.state.inLink=!0:this.lexer.state.inLink&&this.rules.other.endATag.test(e[0])&&(this.lexer.state.inLink=!1),!this.lexer.state.inRawBlock&&this.rules.other.startPreScriptTag.test(e[0])?this.lexer.state.inRawBlock=!0:this.lexer.state.inRawBlock&&this.rules.other.endPreScriptTag.test(e[0])&&(this.lexer.state.inRawBlock=!1),{type:"html",raw:e[0],inLink:this.lexer.state.inLink,inRawBlock:this.lexer.state.inRawBlock,block:!1,text:e[0]}}link(n){let e=this.rules.inline.link.exec(n);if(e){let t=e[2].trim();if(!this.options.pedantic&&this.rules.other.startAngleBracket.test(t)){if(!this.rules.other.endAngleBracket.test(t))return;let i=v(t.slice(0,-1),"\\");if((t.length-i.length)%2===0)return}else{let i=st(e[2],"()");if(i===-2)return;if(i>-1){let a=(e[0].indexOf("!")===0?5:4)+e[1].length+i;e[2]=e[2].substring(0,i),e[0]=e[0].substring(0,a).trim(),e[3]=""}}let s=e[2],r="";if(this.options.pedantic){let i=this.rules.other.pedanticHrefTitle.exec(s);i&&(s=i[1],r=i[3])}else r=e[3]?e[3].slice(1,-1):"";return s=s.trim(),this.rules.other.startAngleBracket.test(s)&&(this.options.pedantic&&!this.rules.other.endAngleBracket.test(t)?s=s.slice(1):s=s.slice(1,-1)),ie(e,{href:s&&s.replace(this.rules.inline.anyPunctuation,"$1"),title:r&&r.replace(this.rules.inline.anyPunctuation,"$1")},e[0],this.lexer,this.rules)}}reflink(n,e){let t;if((t=this.rules.inline.reflink.exec(n))||(t=this.rules.inline.nolink.exec(n))){let s=(t[2]||t[1]).replace(this.rules.other.multipleSpaceGlobal," "),r=e[s.toLowerCase()];if(!r){let i=t[0].charAt(0);return{type:"text",raw:i,text:i}}return ie(t,r,t[0],this.lexer,this.rules)}}emStrong(n,e,t=""){let s=this.rules.inline.emStrongLDelim.exec(n);if(!s||s[3]&&t.match(this.rules.other.unicodeAlphaNumeric))return;if(!(s[1]||s[2]||"")||!t||this.rules.inline.punctuation.exec(t)){let i=[...s[0]].length-1,l,a,c=i,o=0,h=s[0][0]==="*"?this.rules.inline.emStrongRDelimAst:this.rules.inline.emStrongRDelimUnd;for(h.lastIndex=0,e=e.slice(-1*n.length+i);(s=h.exec(e))!=null;){if(l=s[1]||s[2]||s[3]||s[4]||s[5]||s[6],!l)continue;if(a=[...l].length,s[3]||s[4]){c+=a;continue}else if((s[5]||s[6])&&i%3&&!((i+a)%3)){o+=a;continue}if(c-=a,c>0)continue;a=Math.min(a,a+c+o);let k=[...s[0]][0].length,p=n.slice(0,i+s.index+k+a);if(Math.min(i,a)%2){let f=p.slice(1,-1);return{type:"em",raw:p,text:f,tokens:this.lexer.inlineTokens(f)}}let d=p.slice(2,-2);return{type:"strong",raw:p,text:d,tokens:this.lexer.inlineTokens(d)}}}}codespan(n){let e=this.rules.inline.code.exec(n);if(e){let t=e[2].replace(this.rules.other.newLineCharGlobal," "),s=this.rules.other.nonSpaceChar.test(t),r=this.rules.other.startingSpaceChar.test(t)&&this.rules.other.endingSpaceChar.test(t);return s&&r&&(t=t.substring(1,t.length-1)),{type:"codespan",raw:e[0],text:t}}}br(n){let e=this.rules.inline.br.exec(n);if(e)return{type:"br",raw:e[0]}}del(n){let e=this.rules.inline.del.exec(n);if(e)return{type:"del",raw:e[0],text:e[2],tokens:this.lexer.inlineTokens(e[2])}}autolink(n){let e=this.rules.inline.autolink.exec(n);if(e){let t,s;return e[2]==="@"?(t=e[1],s="mailto:"+t):(t=e[1],s=t),{type:"link",raw:e[0],text:t,href:s,tokens:[{type:"text",raw:t,text:t}]}}}url(n){let e;if(e=this.rules.inline.url.exec(n)){let t,s;if(e[2]==="@")t=e[0],s="mailto:"+t;else{let r;do r=e[0],e[0]=this.rules.inline._backpedal.exec(e[0])?.[0]??"";while(r!==e[0]);t=e[0],e[1]==="www."?s="http://"+e[0]:s=e[0]}return{type:"link",raw:e[0],text:t,href:s,tokens:[{type:"text",raw:t,text:t}]}}}inlineText(n){let e=this.rules.inline.text.exec(n);if(e){let t=this.lexer.state.inRawBlock;return{type:"text",raw:e[0],text:e[0],escaped:t}}}},w=class N{tokens;options;state;tokenizer;inlineQueue;constructor(e){this.tokens=[],this.tokens.links=Object.create(null),this.options=e||R,this.options.tokenizer=this.options.tokenizer||new A,this.tokenizer=this.options.tokenizer,this.tokenizer.options=this.options,this.tokenizer.lexer=this,this.inlineQueue=[],this.state={inLink:!1,inRawBlock:!1,top:!0};let t={other:x,block:P.normal,inline:$.normal};this.options.pedantic?(t.block=P.pedantic,t.inline=$.pedantic):this.options.gfm&&(t.block=P.gfm,this.options.breaks?t.inline=$.breaks:t.inline=$.gfm),this.tokenizer.rules=t}static get rules(){return{block:P,inline:$}}static lex(e,t){return new N(t).lex(e)}static lexInline(e,t){return new N(t).inlineTokens(e)}lex(e){e=e.replace(x.carriageReturn,`
`),this.blockTokens(e,this.tokens);for(let t=0;t<this.inlineQueue.length;t++){let s=this.inlineQueue[t];this.inlineTokens(s.src,s.tokens)}return this.inlineQueue=[],this.tokens}blockTokens(e,t=[],s=!1){for(this.options.pedantic&&(e=e.replace(x.tabCharGlobal,"    ").replace(x.spaceLine,""));e;){let r;if(this.options.extensions?.block?.some(l=>(r=l.call({lexer:this},e,t))?(e=e.substring(r.raw.length),t.push(r),!0):!1))continue;if(r=this.tokenizer.space(e)){e=e.substring(r.raw.length);let l=t.at(-1);r.raw.length===1&&l!==void 0?l.raw+=`
`:t.push(r);continue}if(r=this.tokenizer.code(e)){e=e.substring(r.raw.length);let l=t.at(-1);l?.type==="paragraph"||l?.type==="text"?(l.raw+=`
`+r.raw,l.text+=`
`+r.text,this.inlineQueue.at(-1).src=l.text):t.push(r);continue}if(r=this.tokenizer.fences(e)){e=e.substring(r.raw.length),t.push(r);continue}if(r=this.tokenizer.heading(e)){e=e.substring(r.raw.length),t.push(r);continue}if(r=this.tokenizer.hr(e)){e=e.substring(r.raw.length),t.push(r);continue}if(r=this.tokenizer.blockquote(e)){e=e.substring(r.raw.length),t.push(r);continue}if(r=this.tokenizer.list(e)){e=e.substring(r.raw.length),t.push(r);continue}if(r=this.tokenizer.html(e)){e=e.substring(r.raw.length),t.push(r);continue}if(r=this.tokenizer.def(e)){e=e.substring(r.raw.length);let l=t.at(-1);l?.type==="paragraph"||l?.type==="text"?(l.raw+=`
`+r.raw,l.text+=`
`+r.raw,this.inlineQueue.at(-1).src=l.text):this.tokens.links[r.tag]||(this.tokens.links[r.tag]={href:r.href,title:r.title});continue}if(r=this.tokenizer.table(e)){e=e.substring(r.raw.length),t.push(r);continue}if(r=this.tokenizer.lheading(e)){e=e.substring(r.raw.length),t.push(r);continue}let i=e;if(this.options.extensions?.startBlock){let l=1/0,a=e.slice(1),c;this.options.extensions.startBlock.forEach(o=>{c=o.call({lexer:this},a),typeof c=="number"&&c>=0&&(l=Math.min(l,c))}),l<1/0&&l>=0&&(i=e.substring(0,l+1))}if(this.state.top&&(r=this.tokenizer.paragraph(i))){let l=t.at(-1);s&&l?.type==="paragraph"?(l.raw+=`
`+r.raw,l.text+=`
`+r.text,this.inlineQueue.pop(),this.inlineQueue.at(-1).src=l.text):t.push(r),s=i.length!==e.length,e=e.substring(r.raw.length);continue}if(r=this.tokenizer.text(e)){e=e.substring(r.raw.length);let l=t.at(-1);l?.type==="text"?(l.raw+=`
`+r.raw,l.text+=`
`+r.text,this.inlineQueue.pop(),this.inlineQueue.at(-1).src=l.text):t.push(r);continue}if(e){let l="Infinite loop on byte: "+e.charCodeAt(0);if(this.options.silent){console.error(l);break}else throw new Error(l)}}return this.state.top=!0,t}inline(e,t=[]){return this.inlineQueue.push({src:e,tokens:t}),t}inlineTokens(e,t=[]){let s=e,r=null;if(this.tokens.links){let a=Object.keys(this.tokens.links);if(a.length>0)for(;(r=this.tokenizer.rules.inline.reflinkSearch.exec(s))!=null;)a.includes(r[0].slice(r[0].lastIndexOf("[")+1,-1))&&(s=s.slice(0,r.index)+"["+"a".repeat(r[0].length-2)+"]"+s.slice(this.tokenizer.rules.inline.reflinkSearch.lastIndex))}for(;(r=this.tokenizer.rules.inline.anyPunctuation.exec(s))!=null;)s=s.slice(0,r.index)+"++"+s.slice(this.tokenizer.rules.inline.anyPunctuation.lastIndex);for(;(r=this.tokenizer.rules.inline.blockSkip.exec(s))!=null;)s=s.slice(0,r.index)+"["+"a".repeat(r[0].length-2)+"]"+s.slice(this.tokenizer.rules.inline.blockSkip.lastIndex);let i=!1,l="";for(;e;){i||(l=""),i=!1;let a;if(this.options.extensions?.inline?.some(o=>(a=o.call({lexer:this},e,t))?(e=e.substring(a.raw.length),t.push(a),!0):!1))continue;if(a=this.tokenizer.escape(e)){e=e.substring(a.raw.length),t.push(a);continue}if(a=this.tokenizer.tag(e)){e=e.substring(a.raw.length),t.push(a);continue}if(a=this.tokenizer.link(e)){e=e.substring(a.raw.length),t.push(a);continue}if(a=this.tokenizer.reflink(e,this.tokens.links)){e=e.substring(a.raw.length);let o=t.at(-1);a.type==="text"&&o?.type==="text"?(o.raw+=a.raw,o.text+=a.text):t.push(a);continue}if(a=this.tokenizer.emStrong(e,s,l)){e=e.substring(a.raw.length),t.push(a);continue}if(a=this.tokenizer.codespan(e)){e=e.substring(a.raw.length),t.push(a);continue}if(a=this.tokenizer.br(e)){e=e.substring(a.raw.length),t.push(a);continue}if(a=this.tokenizer.del(e)){e=e.substring(a.raw.length),t.push(a);continue}if(a=this.tokenizer.autolink(e)){e=e.substring(a.raw.length),t.push(a);continue}if(!this.state.inLink&&(a=this.tokenizer.url(e))){e=e.substring(a.raw.length),t.push(a);continue}let c=e;if(this.options.extensions?.startInline){let o=1/0,h=e.slice(1),k;this.options.extensions.startInline.forEach(p=>{k=p.call({lexer:this},h),typeof k=="number"&&k>=0&&(o=Math.min(o,k))}),o<1/0&&o>=0&&(c=e.substring(0,o+1))}if(a=this.tokenizer.inlineText(c)){e=e.substring(a.raw.length),a.raw.slice(-1)!=="_"&&(l=a.raw.slice(-1)),i=!0;let o=t.at(-1);o?.type==="text"?(o.raw+=a.raw,o.text+=a.text):t.push(a);continue}if(e){let o="Infinite loop on byte: "+e.charCodeAt(0);if(this.options.silent){console.error(o);break}else throw new Error(o)}}return t}},L=class{options;parser;constructor(n){this.options=n||R}space(n){return""}code({text:n,lang:e,escaped:t}){let s=(e||"").match(x.notSpaceStart)?.[0],r=n.replace(x.endingNewline,"")+`
`;return s?'<pre><code class="language-'+m(s)+'">'+(t?r:m(r,!0))+`</code></pre>
`:"<pre><code>"+(t?r:m(r,!0))+`</code></pre>
`}blockquote({tokens:n}){return`<blockquote>
${this.parser.parse(n)}</blockquote>
`}html({text:n}){return n}heading({tokens:n,depth:e}){return`<h${e}>${this.parser.parseInline(n)}</h${e}>
`}hr(n){return`<hr>
`}list(n){let e=n.ordered,t=n.start,s="";for(let l=0;l<n.items.length;l++){let a=n.items[l];s+=this.listitem(a)}let r=e?"ol":"ul",i=e&&t!==1?' start="'+t+'"':"";return"<"+r+i+`>
`+s+"</"+r+`>
`}listitem(n){let e="";if(n.task){let t=this.checkbox({checked:!!n.checked});n.loose?n.tokens[0]?.type==="paragraph"?(n.tokens[0].text=t+" "+n.tokens[0].text,n.tokens[0].tokens&&n.tokens[0].tokens.length>0&&n.tokens[0].tokens[0].type==="text"&&(n.tokens[0].tokens[0].text=t+" "+m(n.tokens[0].tokens[0].text),n.tokens[0].tokens[0].escaped=!0)):n.tokens.unshift({type:"text",raw:t+" ",text:t+" ",escaped:!0}):e+=t+" "}return e+=this.parser.parse(n.tokens,!!n.loose),`<li>${e}</li>
`}checkbox({checked:n}){return"<input "+(n?'checked="" ':"")+'disabled="" type="checkbox">'}paragraph({tokens:n}){return`<p>${this.parser.parseInline(n)}</p>
`}table(n){let e="",t="";for(let r=0;r<n.header.length;r++)t+=this.tablecell(n.header[r]);e+=this.tablerow({text:t});let s="";for(let r=0;r<n.rows.length;r++){let i=n.rows[r];t="";for(let l=0;l<i.length;l++)t+=this.tablecell(i[l]);s+=this.tablerow({text:t})}return s&&(s=`<tbody>${s}</tbody>`),`<table>
<thead>
`+e+`</thead>
`+s+`</table>
`}tablerow({text:n}){return`<tr>
${n}</tr>
`}tablecell(n){let e=this.parser.parseInline(n.tokens),t=n.header?"th":"td";return(n.align?`<${t} align="${n.align}">`:`<${t}>`)+e+`</${t}>
`}strong({tokens:n}){return`<strong>${this.parser.parseInline(n)}</strong>`}em({tokens:n}){return`<em>${this.parser.parseInline(n)}</em>`}codespan({text:n}){return`<code>${m(n,!0)}</code>`}br(n){return"<br>"}del({tokens:n}){return`<del>${this.parser.parseInline(n)}</del>`}link({href:n,title:e,tokens:t}){let s=this.parser.parseInline(t),r=re(n);if(r===null)return s;n=r;let i='<a href="'+n+'"';return e&&(i+=' title="'+m(e)+'"'),i+=">"+s+"</a>",i}image({href:n,title:e,text:t,tokens:s}){s&&(t=this.parser.parseInline(s,this.parser.textRenderer));let r=re(n);if(r===null)return m(t);n=r;let i=`<img src="${n}" alt="${t}"`;return e&&(i+=` title="${m(e)}"`),i+=">",i}text(n){return"tokens"in n&&n.tokens?this.parser.parseInline(n.tokens):"escaped"in n&&n.escaped?n.text:m(n.text)}},Z=class{strong({text:n}){return n}em({text:n}){return n}codespan({text:n}){return n}del({text:n}){return n}html({text:n}){return n}text({text:n}){return n}link({text:n}){return""+n}image({text:n}){return""+n}br(){return""}},y=class j{options;renderer;textRenderer;constructor(e){this.options=e||R,this.options.renderer=this.options.renderer||new L,this.renderer=this.options.renderer,this.renderer.options=this.options,this.renderer.parser=this,this.textRenderer=new Z}static parse(e,t){return new j(t).parse(e)}static parseInline(e,t){return new j(t).parseInline(e)}parse(e,t=!0){let s="";for(let r=0;r<e.length;r++){let i=e[r];if(this.options.extensions?.renderers?.[i.type]){let a=i,c=this.options.extensions.renderers[a.type].call({parser:this},a);if(c!==!1||!["space","hr","heading","code","table","blockquote","list","html","paragraph","text"].includes(a.type)){s+=c||"";continue}}let l=i;switch(l.type){case"space":{s+=this.renderer.space(l);continue}case"hr":{s+=this.renderer.hr(l);continue}case"heading":{s+=this.renderer.heading(l);continue}case"code":{s+=this.renderer.code(l);continue}case"table":{s+=this.renderer.table(l);continue}case"blockquote":{s+=this.renderer.blockquote(l);continue}case"list":{s+=this.renderer.list(l);continue}case"html":{s+=this.renderer.html(l);continue}case"paragraph":{s+=this.renderer.paragraph(l);continue}case"text":{let a=l,c=this.renderer.text(a);for(;r+1<e.length&&e[r+1].type==="text";)a=e[++r],c+=`
`+this.renderer.text(a);t?s+=this.renderer.paragraph({type:"paragraph",raw:c,text:c,tokens:[{type:"text",raw:c,text:c,escaped:!0}]}):s+=c;continue}default:{let a='Token with "'+l.type+'" type was not found.';if(this.options.silent)return console.error(a),"";throw new Error(a)}}}return s}parseInline(e,t=this.renderer){let s="";for(let r=0;r<e.length;r++){let i=e[r];if(this.options.extensions?.renderers?.[i.type]){let a=this.options.extensions.renderers[i.type].call({parser:this},i);if(a!==!1||!["escape","html","link","image","strong","em","codespan","br","del","text"].includes(i.type)){s+=a||"";continue}}let l=i;switch(l.type){case"escape":{s+=t.text(l);break}case"html":{s+=t.html(l);break}case"link":{s+=t.link(l);break}case"image":{s+=t.image(l);break}case"strong":{s+=t.strong(l);break}case"em":{s+=t.em(l);break}case"codespan":{s+=t.codespan(l);break}case"br":{s+=t.br(l);break}case"del":{s+=t.del(l);break}case"text":{s+=t.text(l);break}default:{let a='Token with "'+l.type+'" type was not found.';if(this.options.silent)return console.error(a),"";throw new Error(a)}}}return s}},_=class{options;block;constructor(n){this.options=n||R}static passThroughHooks=new Set(["preprocess","postprocess","processAllTokens"]);preprocess(n){return n}postprocess(n){return n}processAllTokens(n){return n}provideLexer(){return this.block?w.lex:w.lexInline}provideParser(){return this.block?y.parse:y.parseInline}},xe=class{defaults=B();options=this.setOptions;parse=this.parseMarkdown(!0);parseInline=this.parseMarkdown(!1);Parser=y;Renderer=L;TextRenderer=Z;Lexer=w;Tokenizer=A;Hooks=_;constructor(...n){this.use(...n)}walkTokens(n,e){let t=[];for(let s of n)switch(t=t.concat(e.call(this,s)),s.type){case"table":{let r=s;for(let i of r.header)t=t.concat(this.walkTokens(i.tokens,e));for(let i of r.rows)for(let l of i)t=t.concat(this.walkTokens(l.tokens,e));break}case"list":{let r=s;t=t.concat(this.walkTokens(r.items,e));break}default:{let r=s;this.defaults.extensions?.childTokens?.[r.type]?this.defaults.extensions.childTokens[r.type].forEach(i=>{let l=r[i].flat(1/0);t=t.concat(this.walkTokens(l,e))}):r.tokens&&(t=t.concat(this.walkTokens(r.tokens,e)))}}return t}use(...n){let e=this.defaults.extensions||{renderers:{},childTokens:{}};return n.forEach(t=>{let s={...t};if(s.async=this.defaults.async||s.async||!1,t.extensions&&(t.extensions.forEach(r=>{if(!r.name)throw new Error("extension name required");if("renderer"in r){let i=e.renderers[r.name];i?e.renderers[r.name]=function(...l){let a=r.renderer.apply(this,l);return a===!1&&(a=i.apply(this,l)),a}:e.renderers[r.name]=r.renderer}if("tokenizer"in r){if(!r.level||r.level!=="block"&&r.level!=="inline")throw new Error("extension level must be 'block' or 'inline'");let i=e[r.level];i?i.unshift(r.tokenizer):e[r.level]=[r.tokenizer],r.start&&(r.level==="block"?e.startBlock?e.startBlock.push(r.start):e.startBlock=[r.start]:r.level==="inline"&&(e.startInline?e.startInline.push(r.start):e.startInline=[r.start]))}"childTokens"in r&&r.childTokens&&(e.childTokens[r.name]=r.childTokens)}),s.extensions=e),t.renderer){let r=this.defaults.renderer||new L(this.defaults);for(let i in t.renderer){if(!(i in r))throw new Error(`renderer '${i}' does not exist`);if(["options","parser"].includes(i))continue;let l=i,a=t.renderer[l],c=r[l];r[l]=(...o)=>{let h=a.apply(r,o);return h===!1&&(h=c.apply(r,o)),h||""}}s.renderer=r}if(t.tokenizer){let r=this.defaults.tokenizer||new A(this.defaults);for(let i in t.tokenizer){if(!(i in r))throw new Error(`tokenizer '${i}' does not exist`);if(["options","rules","lexer"].includes(i))continue;let l=i,a=t.tokenizer[l],c=r[l];r[l]=(...o)=>{let h=a.apply(r,o);return h===!1&&(h=c.apply(r,o)),h}}s.tokenizer=r}if(t.hooks){let r=this.defaults.hooks||new _;for(let i in t.hooks){if(!(i in r))throw new Error(`hook '${i}' does not exist`);if(["options","block"].includes(i))continue;let l=i,a=t.hooks[l],c=r[l];_.passThroughHooks.has(i)?r[l]=o=>{if(this.defaults.async)return Promise.resolve(a.call(r,o)).then(k=>c.call(r,k));let h=a.call(r,o);return c.call(r,h)}:r[l]=(...o)=>{let h=a.apply(r,o);return h===!1&&(h=c.apply(r,o)),h}}s.hooks=r}if(t.walkTokens){let r=this.defaults.walkTokens,i=t.walkTokens;s.walkTokens=function(l){let a=[];return a.push(i.call(this,l)),r&&(a=a.concat(r.call(this,l))),a}}this.defaults={...this.defaults,...s}}),this}setOptions(n){return this.defaults={...this.defaults,...n},this}lexer(n,e){return w.lex(n,e??this.defaults)}parser(n,e){return y.parse(n,e??this.defaults)}parseMarkdown(n){return(t,s)=>{let r={...s},i={...this.defaults,...r},l=this.onError(!!i.silent,!!i.async);if(this.defaults.async===!0&&r.async===!1)return l(new Error("marked(): The async option was set to true by an extension. Remove async: false from the parse options object to return a Promise."));if(typeof t>"u"||t===null)return l(new Error("marked(): input parameter is undefined or null"));if(typeof t!="string")return l(new Error("marked(): input parameter is of type "+Object.prototype.toString.call(t)+", string expected"));i.hooks&&(i.hooks.options=i,i.hooks.block=n);let a=i.hooks?i.hooks.provideLexer():n?w.lex:w.lexInline,c=i.hooks?i.hooks.provideParser():n?y.parse:y.parseInline;if(i.async)return Promise.resolve(i.hooks?i.hooks.preprocess(t):t).then(o=>a(o,i)).then(o=>i.hooks?i.hooks.processAllTokens(o):o).then(o=>i.walkTokens?Promise.all(this.walkTokens(o,i.walkTokens)).then(()=>o):o).then(o=>c(o,i)).then(o=>i.hooks?i.hooks.postprocess(o):o).catch(l);try{i.hooks&&(t=i.hooks.preprocess(t));let o=a(t,i);i.hooks&&(o=i.hooks.processAllTokens(o)),i.walkTokens&&this.walkTokens(o,i.walkTokens);let h=c(o,i);return i.hooks&&(h=i.hooks.postprocess(h)),h}catch(o){return l(o)}}}onError(n,e){return t=>{if(t.message+=`
Please report this to https://github.com/markedjs/marked.`,n){let s="<p>An error occurred:</p><pre>"+m(t.message+"",!0)+"</pre>";return e?Promise.resolve(s):s}if(e)return Promise.reject(t);throw t}}},S=new xe;function u(n,e){return S.parse(n,e)}u.options=u.setOptions=function(n){return S.setOptions(n),u.defaults=S.defaults,le(u.defaults),u};u.getDefaults=B;u.defaults=R;u.use=function(...n){return S.use(...n),u.defaults=S.defaults,le(u.defaults),u};u.walkTokens=function(n,e){return S.walkTokens(n,e)};u.parseInline=S.parseInline;u.Parser=y;u.parser=y.parse;u.Renderer=L;u.TextRenderer=Z;u.Lexer=w;u.lexer=w.lex;u.Tokenizer=A;u.Hooks=_;u.parse=u;var lt=u.options,at=u.setOptions,ot=u.use,ct=u.walkTokens,ht=u.parseInline,pt=u,ut=y.parse,gt=w.lex;return Te(ft);})();

// Render approval evidence as inert React nodes. No HTML renderer, image loads,
// deep links or executable markup; expose link destinations instead of hiding them.
function briefNode(t,i){
 const kids=(ts=t.tokens)=>ts?.map(briefNode)??t.text??'', p={key:i};
 switch(t.type){
 case 'space':return null;
 case 'text':case 'escape':return t.tokens?h('span',p,kids()):t.text;
 case 'paragraph':return h('p',p,kids());
 case 'heading':return h('h'+Math.min(6,t.depth+3),p,kids());
 case 'strong':case 'em':case 'del':case 'blockquote':return h(t.type,p,kids());
 case 'br':case 'hr':return h(t.type,p);
 case 'codespan':return h('code',p,t.text);
 case 'code':return h('pre',p,h('code',null,t.text));
 case 'list':return h(t.ordered?'ol':'ul',{...p,start:t.ordered?t.start:undefined},t.items.map(briefNode));
 case 'list_item':return h('li',p,t.task?(t.checked?'☑ ':'☐ '):null,kids());
 case 'table':{const row=(cells,tag,n)=>h('tr',{key:n},cells.map((cell,k)=>h(tag,{key:k},kids(cell.tokens))));return h('div',{...p,className:'pb-table'},h('table',null,h('thead',null,row(t.header,'th',0)),h('tbody',null,t.rows.map((r,k)=>row(r,'td',k)))));}
 case 'link':case 'image':return h('span',p,t.type==='link'?kids():t.text,' (',t.href,')');
 default:return t.raw??t.text??'';
 }
}
function briefMarkdown(text){try{return pcMarkdown.lexer(text,{gfm:true}).map(briefNode);}catch{return h('p',{style:{whiteSpace:'pre-wrap'}},text);}}
function briefFields(card){
 const lines=String(card.body??'').replace(/\r\n?/g,'\n').split('\n');
 if(lines[0]===`## ${card.aid} — ${card.title}`)lines.shift();
 const fields=[{name:'',lines:[]}];let fence=null;
 for(const line of lines){const delim=/^\s{0,3}(`{3,}|~{3,})/.exec(line)?.[1];
  if(delim){if(!fence)fence=delim;else if(delim[0]===fence[0]&&delim.length>=fence.length&&line.trim()===delim)fence=null;}
  const m=!fence&&/^- \*\*(What|Why|Risk|Asked):\*\*[ \t]*(.*)$/.exec(line);
  if(m)fields.push({name:m[1],lines:[m[2]]});else fields.at(-1).lines.push(line);
 }
 return fields.filter(f=>f.name||f.lines.join('\n').trim());
}
function ApprovalBrief({card,children}){
 const names={What:'Requested decision',Why:'Evidence',Risk:'Risk',Asked:'Requested at'};
 const status=card.state==='open'?'Needs approval':card.state==='consumed'?(card.action==='approve'?'Approved':'Denied'):label(card.state);
 const candidates=candidateRows(card.cands);
 return h('article',{className:'pb-sheet'},
  h('header',{className:'pb-header'},h('div',{className:'pb-byline'},h('span',null,card.project),h('span',{className:'pb-id'},card.aid),h('span',{className:'pb-status'},status)),h('h3',null,card.title)),
  h('div',{className:'pb-body'},briefFields(card).map((f,i)=>h('section',{key:i,className:'pb-field','data-field':f.name},f.name&&h('h4',null,names[f.name]),h('div',{className:'pb-prose'},briefMarkdown(f.lines.join('\n')))))),
  candidates.length>0&&h('section',{className:'pb-candidates'},h('h4',null,'Candidate scope'),candidates.map(([j,sha])=>h('div',{key:j},h('code',null,j),h('code',null,sha||'No candidate recorded')))),
  h('details',{className:'pb-source'},h('summary',null,'View original Markdown'),h('pre',null,card.body)),
  children&&h('div',{className:'pb-footer'},children));
}

// Operator console. Bundled with Signal House; reads and actions stay on the selected gateway.
const activeStates=['preparing','implementing','validating','repairing','publishing'], waitingStates=['queued','waiting_quota'];
const toDate=t=>t ? new Date(t*1000).toLocaleString([], {month:'short', day:'numeric',year:'numeric',hour:'2-digit',minute:'2-digit'}) : '—';
const btn=(text,fn,props={})=>button(text,fn,{className:'pc-btn',...props});
const meta=t=>h('span',{className:'pc-kicker'},t);
const chip=s=>h('span',{className:'pc-chip', 'data-active':activeStates.includes(s)},label(s));
const field=(name,node)=>h('label',{className:'pc-field'},name,node);
const opt=(value,text)=>h('option',{value,key:value},text);
function safeRest(ctx,connection,profile){return async(path,opts={})=>{
 const current=()=>connection!=null && host.state.connectionId.get()===connection && host.state.profile.get()===profile;
 if(!current())throw Error('Connection changed');const out=await ctx.rest(path,{timeoutMs:24000,...opts});if(!current())throw Error('Connection changed');return out;
};}
function readDiagnostic(err,profile){
 const text=String(err?.message??err??'');
 const code=Number(err?.status??err?.statusCode??err?.response?.status??text.match(/\b([45]\d\d)\b/)?.[1]);
 const detail=Number.isInteger(code)&&code>=400&&code<600?'HTTP '+code+' · '+({401:'Plugin request not authenticated',403:'Plugin access denied',404:'Console route not found for this profile',503:'Console service unavailable'}[code]||'Gateway returned an error'):
 /not enabled|disabled in this profile/i.test(text)?'Plugin disabled in this profile':/forbidden|permission|denied/i.test(text)?'Plugin access denied':/not found/i.test(text)?'Console route not found':/unauthorized|unauthenticated/i.test(text)?'Plugin request not authenticated':/timeout|timed out|abort/i.test(text)?'Request timed out':/bridge unavailable|ctx.rest is not a function/i.test(text)?'Plugin REST bridge unavailable':/connection changed/i.test(text)?'Desktop connection changed during request':/non-json|unexpected token|json parse|invalid json/i.test(text)?'Gateway returned non-JSON':/Console unavailable/i.test(text)?'Unexpected console response format':/fetch|network|refused/i.test(text)?'Plugin HTTP transport failed':'Plugin request failed; Desktop supplied no recognized status';
 return 'Proctor diagnostic: '+detail+' · profile '+(typeof profile==='string'&&/^[a-zA-Z0-9_.-]{1,64}$/.test(profile)?profile:'unspecified')+' · GET /console';
}
function ConsolePage({ctx,connection,profile}){
 const rest=safeRest(ctx,connection,profile);
 const q=useQuery({queryKey:[ID,'console',connection,profile],enabled:connection!=null,queryFn:async()=>{const v=await rest('/console');if(!v?.instance || !Array.isArray(v.projects))throw Object.assign(Error(typeof v?.detail==='string'?v.detail:'Console unavailable'),{status:v?.status||v?.statusCode});return v;},refetchInterval:10000,retry:false,networkMode:'always'});
 return h(Workspace,{key:q.data?.instance?.key || 'pending',ctx,connection,profile,rest,q});
}
function Workspace({ctx,connection,profile,rest,q}){
 const [tab,tabTo]=useState('Runs'),[project,setP]=useState(''),[state,setState]=useState(''),[term,setTerm]=useState(''),[pages,pageTo]=useState([]),[id,inspect]=useState(null),[form,setForm]=useState(false),[notice,say]=useState('');
 const data=q.data, inst=data?.instance, projects=data?.projects || [], sel=projects.find(x=>x.id===project), pset=tab==='Runs'&&sel?[sel]:projects;
 const before=pages.at(-1), scope=[connection,profile,inst?.key];
 const choose=p=>{setP(p);pageTo([]);setState('');setTerm('');inspect(null);setForm(false);tabTo('Runs');};
 const nav=t=>{tabTo(t);setForm(false);inspect(null);say('');};
 const rows=useQuery({queryKey:[ID,'runs',...scope,project,state,term,before??null],enabled:tab==='Runs' && !!inst && inst.key!=='none',queryFn:()=>rest('/runs?'+new URLSearchParams({instance:inst.key,project,state,q:term,...(before?{before}:{})})),refetchInterval:before?false:10000,retry:false,networkMode:'always'});
 const writable=!!data?.controls&&!q.isError&&inst?.status==='running';const body={instance:inst?.key,ticket:data?.ticket};
 const refresh=()=>{q.refetch();if(tab==='Runs'&&inst?.key&&inst.key!=='none')rows.refetch();};
 const tally=(ss)=>pset.reduce((n,p)=>n+ss.reduce((s,k)=>s+(p.states[k]||0),0),0);
 const total=pset.reduce((s,p)=>s+p.total,0);
 const stats=[['All runs',total],['In progress',tally(activeStates)],['Waiting',tally(waitingStates)],['Ready for review',tally(['ready_for_review'])]];
 const done=(s)=>{setForm(false);say(s);refresh();};
 return h('div',{className:'po pc'},h('style',null,CSS),h('div',{className:'pc-main'},
 h('header',{className:'pc-header'},h('div',null,meta('WORKSPACE  /  OPERATIONS'),h('h1',null,'Proctor')),h('div',{className:'pc-actions'},h('span',{className:'pc-status'},inst?.status==='running'&&!q.isError?'●  Supervisor running':q.isError?'Updates paused':label(inst?.status||'Connecting')),btn('Refresh console',refresh))),
 h('nav',{className:'pc-nav','aria-label':'Proctor sections'},...['Runs','Approvals','Projects','Usage','Signal House'].map(t=>btn(t,()=>nav(t),{key:t,'aria-pressed':t===tab}))),
 tab==='Signal House'?h(Office,{ctx,connection,profile}):!data?h('p',{role:'status'},q.isError?readDiagnostic(q.error,profile):connection==null?'Connect to a gateway to view Proctor.':'Reading the supervisor ledger…'):
 h('div',null,q.isError&&h('p',{role:'alert'},readDiagnostic(q.error,profile)+' · Showing last successful read; controls locked.'),
 inst.key==='none' && h('p',{role:'status'},'No local supervisor ledger found. Signal House has a separate demo shift.'),
 h('div',{className:'pc-strip'},...stats.map(([k,v])=>h('div',{key:k},meta(k),h('strong',null,v)))),
 notice&&h('p',{className:'pc-note',role:'status'},notice),
 tab==='Approvals'?h(ApprovalDesk,{key:scope.join('/'),rest,scope,inst,online:!q.isError}):tab==='Projects'?h('section',null,h('h2',null,'Project directory'),h('p',{className:'pc-sub'},'Registered projects and projects retained in run history.'),...projects.map(p=>btn(h('span',null,h('strong',null,p.name),h('small',null,p.id+' · '+ (p.registered?(p.enabled?'Registered':'Disabled'):'History only')+' · '+p.total+' runs')),()=>choose(p.id),{className:'pc-project',key:p.id})),!projects.length&&h('p',null,'No projects found.')):
 tab==='Usage'?h('section',null,h('h2',null,'Gateway usage'),h('p',{className:'pc-sub'},'All recorded requests by project. Dollar amounts are list-price estimates, not subscription charges.'),...projects.map(p=>btn(h('span',null,h('strong',null,p.name),h('small',null,`${number(p.requests)} requests · ${p.cost_usd==null?'No cost recorded':money(p.cost_usd)}`)),()=>choose(p.id),{key:p.id,className:'pc-project'}))):
 h('section',null,h('div',{className:'pc-headrow'},h('div',null,meta(sel?'PROJECT / '+sel.id:'ALL PROJECTS'),h('h2',null,sel?.name||'Run ledger')),btn('New run',()=>{say('');setForm(!form);inspect(null);},{className:'pc-btn pc-primary',disabled:!projects.some(v=>v.enabled&&v.registered)})),
 sel && h('p',{className:'pc-sub'},[sel.branch,sel.harness,sel.task_model||sel.model,...(sel.roles||[])].filter(Boolean).join(' · '),sel.checks?.length?'   |   Checks: '+sel.checks.join(', '):''),
 form?h(Intake,{projects,project,body,writable,rest,close:()=>setForm(false),done,unit:inst.unit}):null,
 h('div',{className:'pc-filter'},field('Project',h('select',{value:project,onChange:e=>choose(e.target.value)},opt('','All projects'),...projects.map(v=>opt(v.id,v.id)))),field('State',h('select',{value:state,onChange:e=>{setState(e.target.value);pageTo([]);inspect(null);}},opt('','Every state'),...Object.keys(data.states).sort().map(s=>opt(s,label(s))))),field('Find a run',h('input',{type:'search',maxLength:120,placeholder:'Title or run ID',value:term,onChange:e=>{setTerm(e.target.value);pageTo([]);inspect(null);}}))),
 id?h(Dossier,{key:id,id,rest,body,writable:writable&&!rows.isError,scope,back:()=>inspect(null),done}):h('div',null,
 rows.isError?h('p',{role:'alert'},'Run list unavailable. Refresh to reconnect.'):rows.isFetching&&!rows.data?h('p',null,'Reading runs…'):!(rows.data?.rows||[]).length?h('p',{className:'pc-empty'},'No runs match this view.'):rows.data.rows.map(r=>btn(h('span',{className:'pc-runline'},h('span',null,h('strong',null,r.title||r.id),h('small',null,r.project+'  /  '+r.id+'  ·  '+toDate(r.created_at))),chip(r.state)),()=>{inspect(r.id);setForm(false);say('');},{className:'pc-run',key:r.id})),
 h('div',{className:'pc-paging'},btn('Newer runs',()=>pageTo(pages.slice(0,-1)),{disabled:!pages.length}),h('span',null,'Page '+(pages.length+1)),btn('Older runs',()=>pageTo([...pages,rows.data.next]),{disabled:!rows.data?.next})))),
 h('footer',null,inst.unit||'Stored ledger','  /  ', writable?'Run controls enabled':'Inspection mode','  /  refreshed ',toDate(data.observed_at)) )));
}
function Intake({project,projects,writable,rest,body,done,close,unit}){
 const enabled=projects.filter(p=>p.registered&&p.enabled);const [pid,set]=useState(enabled.some(p=>p.id===project)?project:enabled[0]?.id||''),[title,t]=useState(''),[goal,g]=useState(''),[criteria,c]=useState(''),[role,rr]=useState(''),[review,rev]=useState(false),[busy,b]=useState(false),[error,err]=useState('');
 const lock=useRef(false),key=useRef(null), p=enabled.find(v=>v.id===pid),accept=criteria.split('\n').map(s=>s.trim()).filter(Boolean);
 const ok=title.trim()&&goal.trim().length>=15&&accept.length>0&&accept.length<=12&&accept.every(x=>x.length<=1000)&&accept.join('').length>=10;
 async function send(){if(!ok||!writable||lock.current)return;lock.current=true;b(true);err('');try{key.current??=Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('').replace(/^(........)(....)(....)(....)(............)$/,'$1-$2-$3-$4-$5');const r=await rest('/actions/submit',{method:'POST',body:{...body,project:pid,role,title,goal,accept,key:key.current}});if(!r?.id)throw Error();done('Submitted '+r.id+' · '+label(r.state));}catch(e){err('Submission not confirmed. Check the run ledger and project policy before retrying.');}finally{lock.current=false;b(false);}}
 return h('section',{className:'pc-panel'},meta('INTAKE'),h('h3',null,review?'Confirm new run':'New development run'),!writable&&h('p',{className:'pc-note'},'Inspection mode: you can draft here. A host administrator must enable desktop actions before submission.'),
 review?h('div',null,h('strong',null,title),h('p',null,goal),h('ul',null,...accept.map((x,i)=>h('li',{key:i},x))),h('p',{className:'pc-sub'},`${pid} · ${role||'project defaults'} · ${unit||'stored ledger'}. This can start a worker and use model quota.`)):
 h('div',{className:'pc-form'},field('Target project',h('select',{value:pid,onChange:e=>{set(e.target.value);rr('');}},...enabled.map(x=>opt(x.id,x.id)))),field('Role',h('select',{value:role,onChange:e=>rr(e.target.value)},opt('','Project default'),...(p?.roles||[]).map(r=>opt(r,r)))),field('Title',h('input',{value:title,maxLength:120,onChange:e=>t(e.target.value)})),field('Goal',h('textarea',{value:goal,maxLength:4000,onChange:e=>g(e.target.value)})),field('Acceptance criteria',h('textarea',{value:criteria,placeholder:'One testable outcome per line',onChange:e=>c(e.target.value)}))),
 error&&h('p',{role:'alert'},error),h('div',{className:'pc-actions'},btn('Close draft',close,{disabled:busy}),review&&btn('Edit draft',()=>{rev(false);key.current=null;},{disabled:busy}),btn(review?'Confirm submission':'Review submission',review?send:()=>rev(true),{className:'pc-btn pc-primary',disabled:!ok||busy||(review&&!writable)})));
}
function Dossier({id,rest,body,writable,scope,back,done}){
 const [section,view]=useState('Overview'),[before,older]=useState(null),[confirm,ask]=useState(false),[busy,b]=useState(false),[msg,say]=useState('');const lock=useRef(false);
 const q=useQuery({queryKey:[ID,'dossier',...scope,id,before],queryFn:()=>rest('/jobs/'+encodeURIComponent(id)+'?'+new URLSearchParams({instance:body.instance,...(before?{before}:{})})),retry:false,refetchInterval:before?false:5000,networkMode:'always'});
 const d=q.data,j=d?.job, cancelable=writable&&!q.isError&&j&&!j.cancel_requested&&[...activeStates,...waitingStates].includes(j.state);
 async function stop(){if(!cancelable||lock.current)return;lock.current=true;b(true);try{const r=await rest('/actions/cancel',{method:'POST',body:{...body,job:id,project:j.project}});if(r?.id!==id||(!r.cancel_requested&&r.state!=='cancelled'))throw Error();ask(false);say('Cancellation requested.');done('Cancellation requested for '+id);q.refetch();}catch{say('Cancellation not confirmed. Refresh to check this run.');}finally{lock.current=false;b(false);}}
 return h('article',{className:'pc-panel'},btn('← Run list',back),!j?h('p',{role:'status'},q.isError?'Run unavailable.':'Reading run…'):h('div',null,meta(j.id+' / '+j.project),h('h2',null,j.title),chip(j.state),h('div',{className:'pc-nav'},...['Overview','Checks & attempts','Logs & usage'].map(s=>btn(s,()=>view(s),{key:s,'aria-pressed':section===s}))),
 section==='Logs & usage'?h(LogView,{data:d,error:q.isError,older,back:()=>older(null),historical:before!=null,retry:()=>q.refetch()}):section==='Checks & attempts'?h('div',null,h('h3',null,'Independent checks'),...((d.checks||[]).map((c,i)=>h('p',{key:i},h('strong',null,c.name),' · ',c.stage,' · ',c.status,' · exit ',c.exit_code??'—',c.required?' · required':''))),!d.checks?.length&&h('p',null,'No checks recorded.'),d.checks_more&&h('small',null,'Latest 100 checks shown.'),h('h3',null,'Worker attempts'),...(d.attempts||[]).map(a=>h('p',{key:a.seq},'#'+a.seq+' · '+a.kind+' · '+a.status+' · '+toDate(a.started_at))),!d.attempts?.length&&h('p',null,'No attempts recorded.'),d.attempts_more&&h('small',null,'Latest 50 attempts shown.')):
 h('div',null,h('p',{className:'pc-goal'},j.goal),h('ul',null,...(j.acceptance||[]).map((a,i)=>h('li',{key:i},a))),j.reason&&h('p',{className:'pc-note'},j.reason),h('dl',{className:'pc-facts'},...[['Role',j.role],['Harness',j.harness],['Assigned model',j.model],['Step',j.step],['Base',j.base_commit||j.base_branch],['Candidate',j.candidate_commit],['Started',toDate(j.started_at)],['Finished',toDate(j.finished_at)]].map(([k,v])=>h('div',{key:k},h('dt',null,k),h('dd',null,v||'—'))))),
 j.cancel_requested? h('p',null,'Cancellation requested.'):cancelable&&h('div',{className:'pc-actions'},confirm?h('span',null,'Request cancellation of '+id+'?'):null,btn(confirm?'Confirm cancellation':'Cancel run',confirm?stop:()=>ask(true),{disabled:busy}),confirm&&btn('Keep running',()=>ask(false),{disabled:busy})),msg&&h('p',{role:'status'},msg),q.isError&&h('p',null,'Showing the last read; refresh before acting.')));
}

function ApprovalDesk({rest,scope,inst,online}){
 const [group,setGroup]=useState('pending'),[pages,setPages]=useState([]),[selection,select]=useState(null),[choice,choose]=useState(null),[msg,say]=useState(''),[busy,setBusy]=useState(false),lock=useRef(false);
 const before=pages.at(-1); const q=useQuery({queryKey:[ID,'approvals',...scope,group,before||null],queryFn:()=>rest('/approvals?'+new URLSearchParams({instance:inst.key,group,...(before?{before}:{})})),refetchInterval:8000,retry:false,networkMode:'always'});
 const data=q.data,card=data?.rows?.find(r=>r.card_id===selection?.card_id&&r.digest===selection.digest),counts=data?.counts||{};
 const clear=()=>{select(null);choose(null);};const move=g=>{setGroup(g);setPages([]);clear();say('');};
 const canAct=online&&!q.isError&&inst.status==='running'&&data?.can_decide&&card?.state==='open'&&group==='pending';
 async function record(){if(!canAct||!choice||lock.current)return;lock.current=true;setBusy(true);try{const r=await rest('/approvals/decide',{method:'POST',body:{instance:inst.key,ticket:data.ticket,project:card.project,aid:card.aid,card:card.card_id,digest:card.digest,decision:choice}});if(!r?.recorded||r.card!==card.card_id||r.decision!==choice)throw Error();say((choice==='approve'?'Recorded approval':'Recorded denial')+' for '+card.project+' '+card.aid+'.');clear();await q.refetch();}catch{choose(null);say('Decision not confirmed. Refresh and check history before retrying.');q.refetch();}finally{lock.current=false;setBusy(false);}}
 const groups=[['pending','Needs approval'],['approved','Approved work'],['other','Other history']];
 return h('section',null,h('div',{className:'pc-headrow'},h('h2',null,'Owner approvals'),btn('Refresh approvals',()=>q.refetch(),{disabled:busy})),h('p',{className:'pc-sub'},'Decide owner requests here. Approval records your decision for the planner; it does not merge a job.'),h('div',{className:'pc-nav'},...groups.map(([k,t])=>btn(t+(data?' · '+(counts[k]||0):''),()=>move(k),{key:k,'aria-pressed':group===k,disabled:busy}))),msg&&h('p',{role:'status'},msg),q.isError?h('p',{role:'alert'},'Approval store unavailable. This view requires the matching owner-card service on the gateway.'):!data?h('p',null,'Reading approvals…'):h('div',null,
 group==='approved'&&h('p',{className:'pc-sub'},'Confirmed owner approvals only. A QA pass, closed card or published branch is not an owner approval.'),group==='other'&&h('p',{className:'pc-sub'},'Denied, inactive and processing cards. A closed card without a decision receipt has no verified outcome here.'),
 group==='pending'&&!data.can_decide&&h('p',{className:'pc-note'},'Read-only for this sign-in. The host must bind a verified dashboard account before it can approve or deny.'),
 !data.rows.length&&h('p',null,group==='pending'?'Nothing is waiting for your approval.':'No receipts in this view.'),...data.rows.map(r=>btn(h('span',null,h('strong',null,r.title),h('small',null,r.project+' / '+r.aid+' · '+(r.state==='consumed'?label(r.action):label(r.state))+' · '+toDate(r.updated_at))),()=>{select(r);choose(null);say('');},{key:r.card_id,className:'pc-project'+(card?.card_id===r.card_id?' pb-selected':''),'aria-pressed':card?.card_id===r.card_id,disabled:busy})),
 card&&h(ApprovalBrief,{card},canAct&&(choice?h('div',null,h('p',null,(choice==='approve'?'Approve ':'Deny ')+card.project+' '+card.aid+' for the scope shown above?'),btn(choice==='approve'?'Confirm approval':'Confirm denial',record,{disabled:busy}),btn('Go back',()=>choose(null),{disabled:busy})):h('div',{className:'pc-actions'},btn('Approve request',()=>choose('approve'),{className:'pc-btn pc-primary'}),btn('Deny request',()=>choose('deny'))))),
 h('div',{className:'pc-paging'},btn('Newer approvals',()=>{setPages(pages.slice(0,-1));clear();},{disabled:busy||!pages.length}),btn('Older approvals',()=>{setPages([...pages,data.next]);clear();},{disabled:busy||!data.next}))));
}
function candidateRows(s){try{const a=JSON.parse(s);return Array.isArray(a)?a.filter(x=>Array.isArray(x)&&typeof x[0]==='string'):[];}catch{return [];}}

function Page({ ctx }) {
  const connection = useValue(host.state.connectionId),
    profile = useValue(host.state.profile);
  return h(ConsolePage, {
    key: JSON.stringify([connection, profile]),
    ctx,
    connection,
    profile,
  });
}
export default {
  id: ID,
  name: "Proctor",
  version: "1.0.1",
  register(ctx) {
    ctx.register({
      id: "page",
      area: ROUTES_AREA,
      data: { path: ROUTE },
      render: () => h(Page, { ctx }),
    });
    ctx.register({
      id: "nav",
      area: SIDEBAR_NAV_AREA,
      data: { path: ROUTE, label: "Proctor", codicon: "organization" },
    });
    ctx.register({
      id: "open",
      area: PALETTE_AREA,
      data: {
        id: ID + ".open",
        label: "Open Proctor",
        keywords: ["pixel", "agents", "workers", "signal house"],
        run: () => host.navigate(ROUTE),
      },
    });
  },
};
