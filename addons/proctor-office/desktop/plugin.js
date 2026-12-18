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
import { createElement as h, useState, useRef, useLayoutEffect, memo } from "react";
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
  CSS = `.po-floor-caption {color:var(--soft);font-size:12px;line-height:1.4;margin:8px 0}
.po, .po-onboarding {
  --ink: var(--foreground, #e8e8e4);
  --soft: var(--ui-text-secondary, #b0b3ad);
  --dim: var(--ui-text-tertiary, #91958e);
  --line: var(--ui-stroke-secondary, #50534f);
  --acc: var(--ui-accent, var(--accent, #d9af6e));
  --ground: var(--background, #191b1e);
  --sheet: color-mix(in srgb, var(--ground) 95%, var(--ink));
  --tint: color-mix(in srgb, var(--ground) 89%, var(--acc));
  --space-1: 4px; --space-2: 8px; --space-3: 12px; --space-4: 16px;
  --radius-sm: 3px; --radius-md: 6px;
  --type-small: 12px; --type-body: 16px;
  --state-preparing: #d89999; --state-implementing: #f1b978; --state-validating: #8ac7ba; --state-repairing: #f1b978; --state-publishing: #d89999;
  --room-engineering: #f1b978; --room-research: #b3a4d5; --room-verification: #8ac7ba; --room-operations: #d89999;
}

.po {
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
  gap: var(--space-3);
}
.po-head {
  margin-bottom: 18px;
  flex-wrap: wrap;
}
.po-brand {
  gap: var(--space-3);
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
  font-size: var(--type-small);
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
  max-height: none;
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
  font-size: var(--type-small);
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
  font-size: var(--type-small);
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
  gap: var(--space-3);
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
  font-size: var(--type-small);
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
  font-size: var(--type-small);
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
  gap: var(--space-3);
  font-size: var(--type-small);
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
@media (prefers-reduced-motion: reduce) {
  .po-moving,
  .po-hand {
    animation: none;
  }
  .po-canvas {
    transition: none;
  }
}
@container (max-width:650px) {
  .po-dossier {
    grid-template-columns: 1fr;
    gap: var(--space-3);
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
    display: inline;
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
  border-radius: var(--radius-md);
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
  font-size: var(--type-small);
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
  gap: var(--space-3);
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
  font-size: var(--type-small);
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
/* House directory, responsive inspector and ambient details. */
.po-in {max-width: 1800px}
.po-floor-layout {display:flex; align-items:stretch; position:relative}
.po-floor-layout .po-stage {flex:1; min-width:0}
.po-floor-layout .po-detail {flex:0 0 440px; padding:18px; border:0; border-left:1px solid var(--line); background:var(--sheet); max-height:62vh; overflow:auto}
.po-close-inspector,.po-open-logs {border:1px solid var(--line);border-radius:4px;margin:4px 0 12px}
.po-index {grid-template-columns:repeat(auto-fit,minmax(120px,1fr))}
.po-idx button {min-height:67px;flex-wrap:wrap}
.po-name {font-size:24px;color:var(--ink);font-weight:700}
.po-dossier {display:block; padding:16px; background:var(--sheet); border:1px solid var(--line);border-radius:6px}
@media (max-width:1099px) {.po-floor-layout .po-detail {position:fixed; z-index:15;right:0;top:0;height:100vh;max-height:none;width:min(360px,90vw);box-shadow:0 0 40px #0006}}
@media (max-width:600px) {.po-floor-layout .po-detail {top:auto;bottom:0;width:100%;height:auto;max-height:65vh;border-radius:12px 12px 0 0}.po-index {grid-template-columns:repeat(2,minmax(0,1fr))}}
.po-lounge-life {animation:po-sip 4s steps(2,end) infinite}
@keyframes po-sip {0%,65%,100%{transform:translateY(0)}75%,85%{transform:translateY(-3px)}}
.po[data-ambient='paused'] :is(.po-moving,.po-hand,.po-lounge-life) {animation-play-state:paused}
@media (prefers-reduced-motion:reduce){.po .po-lounge-life{animation:none}}
.po-map-wrap {position:relative}
.po .po-bubble {position:absolute;z-index:2;transform:translate(-50%,calc(-100% - 24px));background:#f9edcf;color:#30333b;border:1px solid #47434a;border-radius:4px;padding:2px 5px;font:600 11px/1.2 ui-monospace,monospace;white-space:nowrap;max-width:135px;overflow:hidden;text-overflow:ellipsis;cursor:pointer}
.po .po-bubble-dot {display:none}
.po .po-bubble.crowded {padding:0;width:13px;height:13px;border-radius:50%;line-height:10px;text-align:center}
.po .po-bubble.crowded .po-bubble-dot {display:inline}
.po .po-bubble.crowded .po-bubble-text {display:none}
.po .po-bubble.crowded:hover,.po .po-bubble.crowded:focus {width:auto;height:auto;padding:2px 5px;border-radius:4px;overflow:visible;z-index:4}
.po .po-bubble.crowded:hover .po-bubble-dot,.po .po-bubble.crowded:focus .po-bubble-dot {display:none}
.po .po-bubble.crowded:hover .po-bubble-text,.po .po-bubble.crowded:focus .po-bubble-text {display:inline}
.po .po-bubble:hover,.po .po-bubble:focus {max-width:none;overflow:visible;z-index:4}
.po-canvas {padding:5px}
.po-index {grid-template-columns:repeat(7,minmax(0,1fr))}
.po-idx button {min-height:49px;padding:5px 8px;gap:4px}
.po-num {display:none}
.po-name {font-size:23px;line-height:1}
.po-dossier {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;background:none;border:0;padding:0;margin-top:10px}
.po-roster-card {min-width:0;border:1px solid var(--line);background:var(--sheet);border-radius:6px;padding:10px}
.po-roster-card h2 {display:flex;justify-content:space-between;align-items:center;font-size:15px}
.po-roster-card h2 span {font-size:22px;color:var(--acc)}
.po-inspector-head {display:flex;gap:12px;align-items:flex-start}
.po-portrait {width:52px;height:52px;flex:none;image-rendering:pixelated;background:var(--tint);border:1px solid var(--line);border-radius:5px}
.po-state-chip {display:inline-block;border:1px solid #9c865b;border-radius:12px;padding:2px 7px;color:#ac8b4b;font-size:11px}
.po-state-chip[data-state='validating'] {color:#64a99a;border-color:#64a99a}
.po-state-chip[data-state='publishing'] {color:#ba827c;border-color:#ba827c}
.po .po-state-chip[data-state] {color:var(--ink)}
.po-detail dl {grid-template-columns:1fr;gap:1px;margin:12px 0 !important}
.po-detail dd {padding-bottom:6px}
.po-detail .po-event {border-left:2px solid var(--acc);padding:2px 0 7px 9px;margin-left:3px}
@media (max-width:900px) {.po-index {grid-template-columns:repeat(4,minmax(0,1fr))}.po-dossier {grid-template-columns:1fr}}
@media (max-width:600px) {.po-index {grid-template-columns:repeat(2,minmax(0,1fr))}}
/* Signal House v3: canvas building + SVG overlay for workers, rooms and labels. */
.po-stage {background:#0b0c10; cursor:grab; overscroll-behavior:contain}
.po-stage:active {cursor:grabbing}
.po-canvas {padding:0; min-width:0; width:min(100%, calc(var(--floor-fit-height, 60vh) * 960 / 556)); margin-inline:auto; transition:none}
.po-canvas.zoom {width:200%; min-width:1280px; margin:0}
.po-stage:has(.po-canvas.zoom) {max-height:var(--floor-fit-height, 60vh)}
.po-map-wrap {position:relative; aspect-ratio:960 / 556}
.po-world {position:absolute; inset:0; width:100%; height:100%; display:block; image-rendering:pixelated; image-rendering:crisp-edges}
.po-canvas svg.po-overlay {position:absolute; inset:0; width:100%; height:100%; min-height:0; overflow:visible}
.po-maplabel {font:700 7.5px ui-monospace, monospace; letter-spacing:.6px}
.po-worker:focus {outline:none}
.po-worker:focus-visible [data-sprite] {filter:drop-shadow(0 0 1.5px var(--ui-accent, var(--accent, #d9af6e)))}
.po-light-night .po-worker, .po-light-dusk .po-worker, .po-light-dawn .po-worker {filter:brightness(.86) saturate(.92)}
.po .po-bubble {background:#262a3a; color:#eef0f6; border:2px solid #10121a; border-bottom-color:var(--room,#10121a); border-radius:4px; padding:2px 6px; box-shadow:0 2px 0 #0006; font:700 11px/1.25 ui-sans-serif, system-ui, sans-serif}
.po .po-bubble.crowded {background:var(--room,#262a3a); border-color:#10121a; color:#fff}

.pc-main{max-width:1500px;margin:0 auto;padding:clamp(14px,3cqw,38px);min-width:0}.pc-header,.pc-headrow,.pc-actions,.pc-paging,.pc-runline{display:flex;justify-content:space-between;align-items:center;gap:12px}.pc-actions,.pc-paging{justify-content:flex-start;flex-wrap:wrap}.pc h1{font-size:clamp(28px,4cqw,42px);line-height:1.12;letter-spacing:-.045em}.pc h2{font-size:clamp(20px,3cqw,28px);line-height:1.2;letter-spacing:-.025em}.pc h3{margin:14px 0 8px;font-size:16px}.pc-kicker,.pc-status,.pc footer,.pc-sub,.pc small,.pc dt,.pc-field,.pc-paging>span{color:var(--soft)}.pc-kicker{display:block;font-size:10px;letter-spacing:.11em;text-transform:uppercase;font-weight:650;margin-bottom:5px}.pc-status{font-size:12px}.pc-btn{border:1px solid var(--line);background:var(--sheet);border-radius:5px;padding:6px 11px;min-height:32px;cursor:pointer}.pc button:focus-visible,.pc input:focus-visible,.pc select:focus-visible,.pc textarea:focus-visible{outline:2px solid var(--acc);outline-offset:2px}.pc button:hover:not(:disabled){background:var(--tint)}.pc button:disabled{opacity:.5;cursor:not-allowed}.pc .pc-primary{background:var(--acc);color:var(--ground);border-color:var(--acc);font-weight:650}.pc .pc-primary:hover:not(:disabled){background:color-mix(in srgb,var(--acc) 83%,var(--ink))}.pc-nav{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0;border-bottom:1px solid var(--line)}.pc-nav .pc-btn{border:0;border-bottom:2px solid transparent;border-radius:0;background:none;padding:8px 2px;color:var(--soft)}.pc-nav .pc-btn[aria-pressed=true]{border-bottom-color:var(--acc);color:var(--ink)}.pc-strip{display:flex;gap:clamp(16px,5cqw,76px);flex-wrap:wrap;padding:8px 0 20px;margin-bottom:21px;border-bottom:1px solid var(--line)}.pc-strip strong{font-size:20px;font-variant-numeric:tabular-nums}.pc-headrow{margin-bottom:10px}.pc-sub,.pc p{line-height:1.5}.pc .pc-sub{font-size:13px;margin:6px 0 12px}.pc-filter,.pc-form{display:grid;gap:12px;grid-template-columns:1fr 1fr 2fr;margin:14px 0}.pc-field{display:grid;gap:4px;font-size:12px;font-weight:550}.pc input,.pc select,.pc textarea{box-sizing:border-box;width:100%;min-width:0;color:var(--ink);background:var(--ground);border:1px solid var(--line);border-radius:4px;padding:7px 9px;font:inherit;font-size:13px}.pc textarea{min-height:68px;resize:vertical}.pc-run,.pc-project{display:block;width:100%;border:0;border-top:1px solid var(--line);background:transparent;color:inherit;text-align:left;padding:11px 5px;cursor:pointer}.pc-project small,.pc-run small{display:block;font-size:12px;line-height:1.45;margin-top:3px}.pc-runline>span:first-child{min-width:0;overflow-wrap:anywhere}.pc-chip{font:500 11px/1.3 ui-monospace,monospace;display:inline-block;white-space:nowrap;border:1px solid var(--line);border-radius:5px;padding:3px 7px;color:var(--soft)}.pc-chip[data-active=true]{color:var(--acc);background:var(--tint)}.pc-paging{margin:16px 0;font-size:12px}.pc-panel{background:var(--sheet);border:1px solid var(--line);border-radius:7px;padding:clamp(12px,2cqw,22px);margin:12px 0;overflow-wrap:anywhere}.pc-panel>.pc-btn:first-child{margin-bottom:15px}.pc .pc-note,.pc .pc-empty{padding:10px 0;color:var(--soft)}.pc-form{grid-template-columns:repeat(2,minmax(0,1fr))}.pc-form label:nth-child(n+3){grid-column:1/-1}.pc-facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px}.pc-facts dd{margin:3px 0;font-size:13px;overflow-wrap:anywhere}.pc-facts dt{font-size:12px}.pc-panel .pc-actions{margin-top:12px}.pc footer{margin-top:20px;padding-top:12px;border-top:1px solid var(--line);font-size:11px}.pc .po-in{padding:8px 0}.pc .pc-goal{margin-top:12px;white-space:pre-wrap}.pc-panel>div>.pc-kicker{margin:8px 0}.pc-panel .pc-chip{margin-top:5px}@container(max-width:620px){.pc-filter{grid-template-columns:repeat(2,minmax(0,1fr))}.pc-filter label:last-child{grid-column:1/-1}.pc-header{align-items:flex-start}.pc-header .pc-actions{justify-content:flex-end}.pc-strip{gap:12px;display:grid;grid-template-columns:1fr 1fr}.pc-nav{gap:8px}.pc-btn,.pc input,.pc select{min-height:44px}.pc-runline{align-items:flex-start;flex-direction:column;gap:4px}.pc-headrow{align-items:flex-start}.pc .pc-status{font-size:11px}}

/* Operator console: dense hierarchy and responsive project/usage views. */
/* State hues are decorative; text uses the host theme foreground. */
.pc .pc-chip,.pc .pc-chip[data-active=true],.pc .pc-chip[data-state] {color:var(--ink)}
.pc .pc-chip[data-state=failed]{border-color:#d57570}
.pc .pc-chip[data-state=validating],.pc .pc-chip[data-state=ready_for_review]{border-color:var(--state-validating)}
.pc .pc-chip[data-state=implementing],.pc .pc-chip[data-state=repairing]{border-color:var(--state-implementing)}
.pc-main {max-width: 1800px}
.pc-header {align-items:flex-end; padding: 20px 0 24px; gap:24px; flex-wrap:wrap}
.pc h1 {font-size:clamp(38px,5vw,64px)}
.pc-instance {display:inline-flex; align-items:center; gap:7px; border:1px solid var(--line); border-radius:99px; padding:6px 10px; font-size:12px; overflow-wrap:anywhere}
.pc-instance i {width:8px;height:8px;border-radius:50%;background:var(--soft);flex:none}
.pc-instance[data-running=true] i {background:#4ba676;box-shadow:0 0 0 4px color-mix(in srgb,#4ba676 18%,transparent)}
.pc-tabs {display:flex;gap:3px;flex-wrap:wrap;border:1px solid var(--line);background:var(--sheet);padding:4px;border-radius:9px;margin:0 0 24px}
.pc-tabs .pc-btn {border:0;border-radius:6px;padding:9px 16px;min-height:40px}
.pc-tabs .pc-btn[aria-selected=true] {background:var(--tint);color:var(--ink);box-shadow:0 1px 3px #0002}
.pc-strip {display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:1px;border:1px solid var(--line);border-radius:10px;overflow:hidden;padding:0;background:var(--line)}
.pc-strip>div {background:var(--sheet);padding:18px 20px;min-width:0}
.pc-strip strong {font-size:clamp(28px,3vw,42px);line-height:1.15}
.pc-project-grid {display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,280px),1fr));gap:14px;margin:20px 0}
.pc .pc-project-card {height:100%;margin:0;padding:20px;border:1px solid var(--line);border-radius:10px;background:var(--sheet);transition:transform .15s ease,box-shadow .15s ease;text-align:left}
.pc .pc-project-card:hover {transform:translateY(-2px);box-shadow:0 8px 18px #0002}
.pc-project-card>span {display:flex; flex-direction:column;gap:8px;min-width:0}
.pc-project-top {display:flex;justify-content:space-between;gap:10px;align-items:start}
.pc-project-top strong {font-size:17px;overflow-wrap:anywhere}
.pc-project-badge {border:1px solid var(--line);border-radius:99px;padding:3px 8px;font-size:11px;white-space:nowrap}
.pc-project-count {margin-top:14px;color:var(--soft);font-size:12px}.pc-project-count b {color:var(--ink);font-size:26px;font-variant-numeric:tabular-nums}
.pc-state-bar {display:flex;height:6px;background:var(--line);border-radius:4px;overflow:hidden}.pc-state-bar i {background:var(--acc)}.pc-state-bar i[data-state=failed] {background:#cf675e}.pc-state-bar i[data-state=ready_for_review] {background:#d1a451}
.pc-usage-chart {border:1px solid var(--line);border-radius:10px;background:var(--sheet);padding:12px 18px}
.pc-usage-row {display:grid;grid-template-columns:minmax(100px,1fr) minmax(60px,3fr) auto;gap:8px 16px;align-items:center;padding:13px 0;border-bottom:1px solid var(--line)}
.pc-usage-row:last-child {border:0}.pc-usage-row svg {width:100%;height:18px}.pc-chart-track {fill:var(--line)}.pc-chart-bar {fill:var(--acc)}
.pc-chart-label {background:none;border:0;color:inherit;text-align:left;padding:0;cursor:pointer;overflow-wrap:anywhere}.pc-usage-row small {grid-column:1/-1}.pc-usage-row>span {font-variant-numeric:tabular-nums}
.pc-table-wrap {overflow:auto}.pc-usage-table {width:100%;border-collapse:collapse}.pc-usage-table th,.pc-usage-table td {text-align:left;padding:12px;border-bottom:1px solid var(--line)}
.pc-run-meta {color:var(--soft);font-size:12px;overflow-wrap:anywhere}.pc-runline>span:first-child {min-width:0;flex:1}.pc-runline {gap:16px}
.pc :is(p,small,strong,dd) {overflow-wrap:anywhere}
@container (max-width:700px){.pc-strip {grid-template-columns:repeat(2,minmax(0,1fr))}.pc-header {align-items:start}.pc-runline {flex-wrap:wrap}.pc-run-meta {width:100%;order:3}.pc-usage-row {grid-template-columns:minmax(0,1fr) auto}.pc-usage-row svg {grid-column:1/-1;grid-row:2}.pc-usage-row small {grid-column:1/-1}}
@media(prefers-reduced-motion:reduce){.pc *, .pc *::before,.pc *::after {animation-duration:.001ms!important;animation-iteration-count:1!important;transition-duration:.001ms!important;scroll-behavior:auto!important}}

/* Run ledger */
.pc-header{align-items:end}.pc-header>.pc-actions{align-items:center;justify-content:flex-end}.pc-note{background:var(--tint);border:1px solid var(--line);border-radius:8px;padding:12px 14px}.pc-strip>.pc-kpi{display:block;text-align:left;background:var(--card,var(--sheet));border:0;border-top:3px solid var(--line);padding:17px 20px;cursor:pointer;min-width:0}.pc-kpi[data-kind="1"]{border-top-color:var(--state-implementing)}.pc-kpi[data-kind="2"]{border-top-color:var(--state-preparing)}.pc-kpi[data-kind="3"]{border-top-color:var(--state-validating)}.pc-kpi[data-kind="4"]{border-top-color:#d36e69}.pc-kpi[aria-pressed=true]{background:var(--tint)}.pc-strip .pc-kpi strong{font-size:clamp(44px,3.5vw,56px);line-height:1}
.pc-toolbar{background:var(--card,var(--sheet));border:1px solid var(--line);border-radius:10px;padding:16px;box-shadow:0 4px 14px #0001;margin:16px 0}.pc-toolbar .pc-filter{grid-template-columns:minmax(150px,1fr) minmax(160px,2fr);margin:0 0 12px}.pc-search{display:flex;align-items:center;gap:8px;min-width:0}.pc-search input{min-width:0;flex:1}.pc-search-clear{background:transparent;border:0;cursor:pointer;color:var(--soft)}.pc-state-filters{display:flex;flex-wrap:wrap;gap:6px}.pc-state-filter{border:1px solid var(--line);border-radius:99px;background:transparent;padding:6px 10px;cursor:pointer;text-transform:capitalize;font-size:12px}.pc-state-filter[aria-pressed=true]{background:var(--tint);border-color:var(--acc);color:var(--ink)}
.pc-ledger{border:1px solid var(--line);border-radius:10px;overflow:hidden;background:var(--card,var(--sheet));box-shadow:0 4px 14px #0001}.pc-ledger-head,.pc .pc-runline{display:grid;grid-template-columns:minmax(160px,2.2fr) minmax(65px,.8fr) minmax(60px,.7fr) minmax(90px,1fr) minmax(100px,1.2fr) 50px 70px;align-items:center;gap:12px}.pc-ledger-head{padding:12px 16px;font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:var(--soft);border-bottom:1px solid var(--line)}.pc .pc-ledger .pc-run{position:relative;width:100%;border:0;border-bottom:1px solid var(--line);border-radius:0;margin:0;padding:15px 16px;background:transparent;text-align:left}.pc .pc-ledger .pc-run:last-child{border-bottom:0}.pc .pc-ledger .pc-run:hover{background:var(--tint)}.pc-run[data-active=true]:before{content:"";position:absolute;left:0;top:0;bottom:0;width:3px;background:var(--state-implementing);animation:pc-active 2s ease-in-out infinite alternate}@keyframes pc-active{from{opacity:.45}to{opacity:1}}.pc-run-title,.pc-cell{min-width:0;overflow-wrap:anywhere}.pc-run-title strong,.pc-run-title small,.pc-cell small{display:block}.pc-run-title strong{font-size:14px}.pc-cell{font-size:12px}.pc-chip[data-state=failed]{color:#d57570}.pc-chip[data-state=validating],.pc-chip[data-state=ready_for_review]{color:var(--state-validating)}.pc-chip[data-state=implementing],.pc-chip[data-state=repairing]{color:var(--state-implementing)}
@container (max-width:1100px){.pc-ledger-head{display:none}.pc .pc-runline{grid-template-columns:minmax(0,2fr) minmax(0,1fr) auto}.pc-runline .pc-cell[data-label="Role"],.pc-runline .pc-cell[data-label="Round"]{display:none}}
@container (max-width:700px){.pc-toolbar .pc-filter{grid-template-columns:1fr}.pc .pc-ledger{background:transparent;border:0;box-shadow:none;overflow:visible;display:grid;gap:10px}.pc .pc-ledger .pc-run{border:1px solid var(--line);border-radius:9px;background:var(--card,var(--sheet));box-shadow:0 4px 12px #0001}.pc .pc-runline{grid-template-columns:minmax(0,1fr) auto}.pc-run-title{grid-column:1}.pc-runline .pc-chip{grid-column:2;grid-row:1}.pc-runline .pc-cell{font-size:12px}.pc-runline .pc-cell:before{content:attr(data-label) ": ";color:var(--soft)}.pc-runline .pc-cell[data-label="Role"],.pc-runline .pc-cell[data-label="Round"]{display:block}}
@media(prefers-reduced-motion:reduce){.pc-run[data-active=true]:before{animation:none}}

.pc-layout{display:grid;grid-template-columns:minmax(0,1fr) 260px;gap:22px;align-items:start}.pc-content{min-width:0}.pc-rail{background:var(--card,var(--sheet));border:1px solid var(--line);border-radius:10px;box-shadow:0 4px 14px #0001;padding:18px;min-width:0}.pc-rail h3{margin:0;font-size:20px}.pc-rail-section{border-top:1px solid var(--line);padding:14px 0 0;margin-top:14px;min-width:0}.pc-rail-section>strong{font-size:12px}.pc-rail-section p{margin:5px 0;color:var(--soft);font-size:12px}.pc-rail-run{padding:8px 0;border-bottom:1px solid var(--line)}.pc-rail-run strong,.pc-rail-run small{display:block;font-size:12px;overflow-wrap:anywhere}.pc-rail-run small{margin-top:4px;color:var(--soft)}
@container (max-width:1279px){.pc-layout{display:flex;flex-direction:column-reverse}.pc-content{width:100%}.pc-rail{width:100%;box-sizing:border-box;display:flex;flex-wrap:wrap;gap:12px 24px}.pc-rail-section{border:0;border-left:1px solid var(--line);padding:0 0 0 16px;margin:0;flex:1;min-width:120px}.pc-rail-run{display:none}.pc-rail-intro{min-width:120px}}
@container (max-width:700px){.pc-rail{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}.pc-rail-intro{grid-column:1/-1}.pc-rail-section{border-left:0;border-top:1px solid var(--line);padding:10px 0 0;min-width:0}}

.pc-drawer-backdrop{position:fixed;inset:0;z-index:1000;display:flex;justify-content:flex-end;background:#0009}.pc .pc-drawer{box-sizing:border-box;width:min(620px,100%);height:100%;max-height:100dvh;margin:0;overflow:auto;border-radius:0;background:var(--card,var(--sheet));box-shadow:-12px 0 40px #0004;padding:clamp(20px,4vw,36px)}.pc-drawer .pc-form{grid-template-columns:1fr 1fr}.pc-drawer h3{font-size:26px}.pc-dossier-hero{padding:20px;margin:16px 0;background:var(--card,var(--sheet));border:1px solid var(--line);border-radius:9px}.pc-identifiers{display:grid;gap:10px;margin-top:16px}.pc-identifiers>div{display:flex;gap:8px;align-items:center;flex-wrap:wrap;min-width:0}.pc-identifiers small{min-width:70px}.pc-identifiers code{overflow-wrap:anywhere;min-width:0}.pc-identifiers .pc-btn{font-size:11px}.pc-criteria{list-style:none;padding:0}.pc-criteria li{position:relative;padding:5px 0 5px 26px}.pc-criteria li:before{content:"";position:absolute;left:0;top:9px;width:13px;height:13px;border:1px solid var(--soft);border-radius:3px}.pc-check-stage{padding:12px 16px;border:1px solid var(--line);border-left:3px solid var(--soft);border-radius:6px;background:var(--card,var(--sheet))}.pc-check-stage[data-result=passed],.pc-check-stage[data-result=pass]{border-left-color:var(--state-validating)}.pc-check-stage[data-result=failed],.pc-check-stage[data-result=error]{border-left-color:#d36e69}
.pc-drawer-backdrop {background:transparent}
.pc .pc-drawer {position:fixed;inset-block:0;right:0;left:auto;margin-left:auto;margin-right:0;color:var(--ink)}
.pc .pc-drawer::backdrop {background:#0009}
@container (max-width:700px){.pc-drawer .pc-form{grid-template-columns:1fr}}

.pc .pc-approval-card{background:var(--card,var(--sheet));border:1px solid var(--line);border-radius:9px;margin:10px 0;padding:16px;box-shadow:0 4px 14px #0001}.pc-approval-card>span{display:grid;gap:7px;min-width:0}.pc-approval-card-top{display:flex;justify-content:space-between;gap:12px;align-items:center}.pc-approval-card strong{font-size:16px}.pc-approval-tabs .pc-btn[aria-selected=true]{border-bottom-color:var(--acc);color:var(--ink)}

.pc-project-config{padding:22px;margin:18px 0 24px;background:var(--card,var(--sheet));border:1px solid var(--line);border-radius:10px;box-shadow:0 4px 14px #0001}.pc-project-config h2{margin:4px 0}.pc-project-config dd{overflow-wrap:anywhere}

.pc-workflows{min-width:0;overflow-wrap:anywhere}.pc-workflows .pc-actions{justify-content:space-between;flex-wrap:wrap}.pc-workflow,.pc-demo{margin:14px 0;padding:18px}.pc-workflow-node{border-top:1px solid var(--line);padding:14px 0}.pc-workflow-node p{margin:6px 0}.pc-workflows dialog{box-sizing:border-box;max-width:min(520px,calc(100vw - 32px));color:var(--ink);background:var(--card,var(--sheet));overflow-wrap:anywhere}.pc-workflows dialog::backdrop{background:#0009}

.pc-loading{min-height:200px;padding:20px;border:1px solid var(--line);border-radius:10px;color:var(--soft);background:var(--card,var(--sheet))}.pc-loading i{display:block;height:20px;margin:14px 0;background:var(--line);border-radius:4px;opacity:.45}.pc-loading i:nth-child(2){width:75%}.pc-loading i:nth-child(3){width:45%}.pc-stale{display:inline-block;color:var(--ink);border:1px solid var(--line);border-radius:99px;padding:3px 8px}.pc-tab-content{display:inline-flex;align-items:center;gap:7px}.pc-tab-count{border-radius:99px;background:var(--tint);padding:1px 6px;font-size:11px;font-variant-numeric:tabular-nums}

/* The local entrance is separate from the connected workspace tabs. */
.po-onboarding { height:100%; min-height:0; display:flex; flex-direction:column; }
.po-onboarding > .po { flex:1; min-height:0; height:auto; }
.po-entrance,.po-local { color:var(--ink, var(--foreground, #e8e8e4)); background:var(--ground, var(--background, #191b1e)); padding:12px 18px; }
.po-entrance { border-bottom:1px solid var(--line, var(--ui-stroke-secondary, #50534f)); flex:none; }
.po-entrance summary { cursor:pointer; font-weight:600; }
.po-entrance-actions { display:flex; flex-wrap:wrap; gap:8px; }
.po-entrance-actions button { font:inherit; color:inherit; background:var(--sheet, var(--card, #25282b)); border:1px solid var(--line, #50534f); border-radius:4px; padding:7px 10px; cursor:pointer; }
.po-entrance-actions button[aria-pressed="true"] { outline:2px solid var(--acc, var(--ui-accent, #d9af6e)); outline-offset:1px; }
.po-local { min-height:0; flex:1; overflow:auto; overflow-wrap:anywhere; }
.po-local-counts { display:flex; flex-wrap:wrap; gap:24px; text-transform:capitalize; }
.po-local-counts > div { min-width:0; max-width:100%; }
.po-local-counts dd { margin:0; font-size:1.4em; font-weight:600; overflow-wrap:anywhere; text-transform:none; }
.po-file-label { display:inline-block; position:relative; cursor:pointer; border:1px solid var(--line, var(--ui-stroke-secondary, #50534f)); border-radius:4px; padding:8px; }
.po-file { position:absolute; width:1px; height:1px; opacity:0; overflow:hidden; }
.po-file-label:focus-within { outline:2px solid var(--acc, var(--ui-accent, #d9af6e)); }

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
.pc .pb-sheet{overflow:clip;box-shadow:0 8px 24px #0002}.pc .pb-footer{position:sticky;bottom:0;z-index:2;max-width:100%;box-sizing:border-box;overflow-wrap:anywhere}.pb-footer .pc-actions{flex-wrap:wrap}
`;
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

// Signal House floor plan in world pixels (960 × 556), matching office-art.js.
// `name` stays the ledger department name; `label` is the sign on the floor plan.
// Desk slots are presentation positions, not a claim that a worker is really seated.
const WORLD_W = 960, WORLD_H = 556, HALL_Y = 282;
const seat = (x, y, s, dir) => ({x, y, seat: s, dir});
const ROOMS = [
  {id:'engineering',name:'Engineering',label:'Engineering',title:'The engineering floor',blurb:'Implementation and repair at the open-plan desk pods.',rect:{x:196,y:34,w:320,h:212},door:{x:323,y:HALL_Y},colour:'#d9783a',shade:'#a5582a',icon:'build',
    desks:[seat(238,73,'behind','down'),seat(288,73,'behind','down'),seat(358,73,'behind','down'),seat(408,73,'behind','down'),seat(238,158,'chair','up'),seat(288,158,'chair','up'),seat(358,158,'chair','up'),seat(408,158,'chair','up'),seat(292,205,'behind','down')]},
  {id:'research',name:'Research',label:'Research library',title:'The reading room',blurb:'Research assignments at the library reading table.',rect:{x:196,y:340,w:320,h:208},door:{x:322,y:HALL_Y},colour:'#7f6cc0',shade:'#5a4c8c',icon:'research',
    desks:[seat(336,437,'behind','down'),seat(378,437,'behind','down'),seat(420,437,'behind','down'),seat(352,476,'chair','up'),seat(394,476,'chair','up'),seat(436,476,'chair','up')]},
  {id:'verification',name:'Verification',label:'QA lab',title:'The QA lab',blurb:'Independent candidate checks, not a second coding agent.',rect:{x:526,y:34,w:190,h:212},door:{x:620,y:HALL_Y},colour:'#3f9a8c',shade:'#2c6e64',icon:'check',
    desks:[seat(571,172,'stand','up'),seat(643,172,'stand','up'),seat(572,94,'stand','up'),seat(662,94,'stand','up')]},
  {id:'operations',name:'Operations',label:'Release ops',title:'Release ops',blurb:'The supervisor stages work before it starts.',rect:{x:10,y:34,w:176,h:212},door:{x:142,y:HALL_Y},colour:'#c75454',shade:'#8f3b3b',icon:'dispatch',
    desks:[seat(68,93,'behind','down'),seat(134,93,'behind','down')]},
  {id:'review',name:'Review desk',label:'Code review',title:'The code review room',blurb:'Candidates are sent on for review; this does not imply a merge.',rect:{x:726,y:34,w:224,h:212},door:{x:865,y:HALL_Y},colour:'#d4a83a',shade:'#9c7a28',icon:'dispatch',
    desks:[seat(790,115,'behind','down'),seat(830,115,'behind','down'),seat(870,115,'behind','down'),seat(900,115,'behind','down'),seat(790,164,'chair','up'),seat(830,164,'chair','up'),seat(870,164,'chair','up')]},
  {id:'server',name:'Server room',label:'Server room',title:'The server room',blurb:'Supervisor instance status. Rack LEDs are decorative, not telemetry.',rect:{x:726,y:340,w:224,h:208},door:{x:834,y:HALL_Y},colour:'#6f9fd8',shade:'#4a6f9c',icon:'check',desks:[]},
  {id:'lounge',name:'Lounge',label:'Kitchen · queue',title:'The kitchen queue',blurb:'Queued and quota-waiting assignments wait in line here; they are not working.',rect:{x:10,y:340,w:176,h:208},door:{x:129,y:HALL_Y},colour:'#7d8595',shade:'#5a6170',icon:'dispatch',
    desks:[392,420,448,476,504,532].map(y=>seat(34,y,'stand','up'))},
];
function roomFor(job) {
  if (job.state === 'queued' || job.state === 'waiting_quota') return ROOMS[6];
  if (job.state === 'preparing') return ROOMS[3];
  if (job.state === 'validating') return ROOMS[2];
  if (job.state === 'publishing') return ROOMS[4];
  if (job.state === 'implementing' || job.state === 'repairing') return String(job.role || '').toLowerCase() === 'research' ? ROOMS[1] : ROOMS[0];
  return ROOMS.find(room => room.name === job.department) || ROOMS[0];
}
// Orthogonal route from a slot to the hallway, along aisles kept clear in office-art.js.
function roomPath(room, d) {
  const X = room.door.x, s = d.seat, p = [[d.x, d.y]];
  const via = (...pts) => [...p, ...pts, [X, HALL_Y]];
  switch (room.id) {
    case 'engineering': return s === 'chair' ? via([d.x,172],[X,172]) : d.y > 180 ? via([d.x,186],[X,186]) : via([d.x,62],[X,62]);
    case 'research': return s === 'chair' ? via([d.x,496],[296,496],[296,404],[X,404]) : via([d.x,404],[X,404]);
    case 'verification': return d.y > 150 ? via([d.x,200],[X,200]) : via([d.x,104],[607,104],[607,200],[X,200]);
    case 'operations': return via([d.x,78],[172,78],[172,150],[X,150]);
    case 'review': return s === 'chair' ? via([d.x,190],[X,190]) : via([d.x,100],[930,100],[930,190],[X,190]);
    case 'lounge': return via([60,d.y],[60,380],[X,380]);
    default: return via([X,d.y]);
  }
}
function walkRoute(from, a, to, b) {
  const pts = [...roomPath(from, a), ...roomPath(to, b).reverse()];
  return pts.filter((v, i) => !i || v[0] !== pts[i-1][0] || v[1] !== pts[i-1][1]);
}
// Footprints (feet space) of walls and furniture that a walking worker must not cross.
const OBSTACLES = [
  // partition between rooms and hallway, with door gaps
  ...[[10,120],[164,232],[492,592],[648,846],[884,950]].map(([a,b])=>({x:a,y:246,w:b-a,h:8})),
  ...[[10,110],[148,300],[344,812],[856,950]].map(([a,b])=>({x:a,y:306,w:b-a,h:34})),
  ...[186,516,716].flatMap(x=>[{x,y:0,w:10,h:246},{x,y:340,w:10,h:216}]),
  // engineering
  ...[214,264,334,384].flatMap(x=>[{x,y:78,w:48,h:20},{x,y:122,w:48,h:20}]),
  {x:270,y:210,w:44,h:20},{x:214,y:200,w:54,h:22},{x:410,y:208,w:48,h:18},{x:462,y:172,w:24,h:16},{x:500,y:118,w:12,h:16},
  // release ops
  {x:40,y:98,w:56,h:20},{x:110,y:98,w:48,h:20},{x:16,y:50,w:38,h:22},{x:156,y:176,w:26,h:16},{x:40,y:182,w:36,h:20},{x:156,y:52,w:26,h:20},
  // QA lab
  {x:532,y:52,w:80,h:20},{x:622,y:52,w:80,h:20},{x:548,y:130,w:46,h:22},{x:620,y:130,w:46,h:22},{x:678,y:144,w:30,h:20},{x:688,y:220,w:26,h:22},
  // code review
  {x:762,y:120,w:150,h:24},{x:898,y:204,w:40,h:20},{x:736,y:214,w:26,h:26},
  // research library
  {x:206,y:350,w:62,h:144},{x:312,y:440,w:124,h:20},{x:450,y:378,w:26,h:18},{x:452,y:428,w:16,h:18},{x:280,y:510,w:24,h:16},
  // kitchen
  {x:20,y:342,w:56,h:28},{x:80,y:350,w:20,h:22},{x:72,y:398,w:36,h:20},{x:96,y:460,w:48,h:18},{x:106,y:488,w:28,h:16},{x:160,y:396,w:20,h:24},{x:152,y:460,w:26,h:24},
  // hallway decor
  {x:40,y:296,w:50,h:10},{x:96,y:280,w:12,h:12},{x:888,y:280,w:26,h:14},{x:918,y:280,w:26,h:14},
];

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
  department: ROOMS[dept].name,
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
      [0, 2, 4][phase],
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
    example("review", "Send candidate for review", "platform", 4, "publishing"),
  ];
  return { active, waiting: [example('waiting','Await capacity','backend',6,'waiting_quota')], recent: [], observed_at: 0, instance:{status:'sample'} };
}

// Generated from the approved Signal House sketch by art/tools/port_sketch.py.
// Procedural pixel art: the static building is baked once, then screens, LEDs,
// sky, decorative ambient figures and lighting are drawn per frame.
// Ambient figures and the cat are decoration, not jobs.
const OFFICE_ART = (() => {
const WW=960,WH=556,OL='#12131b';
let g,G,T=0,tod='day',anim=true;
const R=(x,y,w,h,c)=>{if(w<=0||h<=0)return;g.fillStyle=c;g.fillRect(Math.round(x),Math.round(y),Math.round(w),Math.round(h))};
let seed=11;const rnd=()=>{seed=(seed*1664525+1013904223)>>>0;return seed/4294967296};const pick=a=>a[(rnd()*a.length)|0];
const hex=c=>{c=c.replace('#','');return[0,2,4].map(i=>parseInt(c.slice(i,i+2),16))};
const shade=(c,f)=>{const q=v=>Math.max(0,Math.min(255,Math.round(v*f))).toString(16).padStart(2,'0');const[r,gg,b]=hex(c);return'#'+q(r)+q(gg)+q(b)};
const clip=(x,y,w,h,f)=>{g.save();g.beginPath();g.rect(x,y,w,h);g.clip();f();g.restore()};
function outline(c,col){const x=c.getContext('2d'),W=c.width,H=c.height,d=x.getImageData(0,0,W,H),a=d.data,o=new Uint8ClampedArray(a),[r,gg,b]=hex(col);
 for(let y=0;y<H;y++)for(let i=0;i<W;i++){const k=(y*W+i)*4;if(a[k+3]>40)continue;const n=(i>0&&a[k-1]>40)||(i<W-1&&a[k+7]>40)||(y>0&&a[k-W*4+3]>40)||(y<H-1&&a[k+W*4+3]>40);if(n){o[k]=r;o[k+1]=gg;o[k+2]=b;o[k+3]=255}}
 x.putImageData(new ImageData(o,W,H),0,0)}
function spr(w,h,fn,ol=OL){const c=document.createElement('canvas');c.width=w+2;c.height=h+2;const prev=g;g=c.getContext('2d');g.translate(1,1);fn(w,h);g=prev;if(ol)outline(c,ol);c.w=w;c.h=h;return c}
const BOOKS=['#b94a48','#3f7f8c','#d19a4a','#5b6aa8','#8a4f7a','#6f8f4a','#d9c9a0','#2f3f6a','#c46a3a'];
const G3=['#244f33','#2f6b3f','#3f8a4f','#5fae5f','#93d27f'];

/* ================= sprites ================= */
const S={};
S.desk=(w=48,top='#c8955e',kb=true)=>spr(w,28,()=>{R(0,0,w,14,top);R(0,0,w,2,shade(top,1.16));for(let i=0;i<w-8;i+=12)R(i+3,5+(i/12%2)*3,7,1,shade(top,.9));R(0,14,w,6,shade(top,.7));R(0,14,w,1,shade(top,.56));R(2,20,4,8,'#4a4f5e');R(w-6,20,4,8,'#4a4f5e');R(3,20,1,8,'#6b7182');R(w-5,20,1,8,'#6b7182');if(kb){R(w/2-8,8,16,4,'#d8d3c6');R(w/2-8,8,16,1,'#f1ede3');for(let i=0;i<14;i+=2)R(w/2-7+i,10,1,1,'#9e9888');R(w/2+11,8,4,3,'#d8d3c6')}});
S.crt=spr(20,22,()=>{R(1,0,18,15,'#e6e0cf');R(1,0,18,1,'#fbf7ec');R(16,1,3,14,'#c3bba6');R(3,2,13,10,'#2a3040');R(1,15,18,2,'#c3bba6');R(6,17,8,2,'#b0a892');R(4,19,12,3,'#d8d1bd');R(4,19,12,1,'#efe9da');R(14,13,2,1,'#6fd06a')});
S.flat=spr(24,18,()=>{R(0,0,24,14,'#24272f');R(0,0,24,1,'#3c4150');R(2,2,20,10,'#1a2a3a');R(10,14,4,2,'#3a3f4c');R(6,16,12,2,'#2e323c');R(6,16,12,1,'#474c5a')});
S.monBack=spr(20,15,()=>{R(1,0,18,10,'#3a3f4c');R(1,0,18,1,'#5a6070');for(let i=4;i<16;i+=3)R(i,3,1,4,'#2b2f39');R(8,10,4,3,'#2b2f39');R(5,13,10,2,'#2b2f39')});
S.chair=(c='#5fa86a')=>spr(14,16,()=>{R(1,0,12,6,shade(c,.78));R(2,1,10,1,shade(c,1.1));R(0,6,14,5,c);R(1,6,12,1,shade(c,1.25));R(0,10,14,1,shade(c,.7));R(6,11,2,3,'#4a4f5e');R(1,14,12,2,'#3a3f4c');R(1,14,2,2,'#22252e');R(11,14,2,2,'#22252e')});
S.woodChair=spr(12,18,()=>{R(1,0,10,9,'#8a5a36');R(2,1,2,7,'#a8744a');R(5,1,2,7,'#a8744a');R(8,1,2,7,'#a8744a');R(0,8,12,4,'#b07a4c');R(0,8,12,1,'#cc9562');R(1,12,2,6,'#6b4428');R(9,12,2,6,'#6b4428')});
S.plant=(pot='#b8693e')=>spr(26,36,()=>{const leaf=(x,y,dx,dy,n)=>{for(let i=0;i<n;i++){const c=G3[Math.min(4,1+(i>>1))];R(x+dx*i,y+dy*i,3,2,c);if(i>2)R(x+dx*i+1,y+dy*i,1,1,G3[4])}};
 [[13,24,-1.2,-1.5,10],[13,24,1.2,-1.5,10],[13,24,0,-2.1,10],[13,24,-2,-.9,8],[13,24,2,-.9,8],[13,24,-1.7,-2,8],[13,24,1.7,-2,8],[13,24,-.5,-1.9,9],[13,24,.6,-1.8,9]].forEach(a=>leaf(...a));
 R(6,24,14,12,pot);R(6,24,14,2,shade(pot,1.2));R(7,26,1,9,shade(pot,1.25));R(17,25,3,11,shade(pot,.72));R(5,22,16,3,shade(pot,1.05));R(5,22,16,1,shade(pot,1.3))});
S.hang=spr(20,26,()=>{R(9,0,2,4,'#6b7182');R(4,4,12,7,'#e8e2d4');R(4,4,12,1,'#fff');R(13,5,3,6,'#bdb6a6');for(let i=0;i<7;i++){R(2+((i*5)%15),9+i*2,3,3,G3[1+(i%3)]);R(5+((i*7)%11),12+i*2,2,2,G3[2+(i%3)])}R(3,18,2,6,G3[2]);R(15,17,2,8,G3[3]);R(9,20,2,5,G3[1])});
S.wallShelf=(w=54)=>spr(w,24,()=>{for(const sy of [0,12]){let x=2;while(x<w-4){const bw=2+(rnd()*2|0),bh=7+(rnd()*3|0),c=pick(BOOKS);if(rnd()<.08){R(x,sy+10-3,6,3,'#e8dfc6');x+=7;continue}R(x,sy+10-bh,bw,bh,c);R(x,sy+10-bh,1,bh,shade(c,1.3));if(bh>8)R(x,sy+12-bh,bw,1,'#e9d9a0');x+=bw}R(0,sy+10,w,2,'#9a6a44');R(0,sy+10,w,1,'#c08a5a')}});
S.bookcase=(w=60)=>spr(w,36,()=>{R(0,0,w,4,'#7a5236');R(0,0,w,1,'#a07048');R(0,4,w,32,'#4a2f1c');R(0,4,2,32,'#6b4428');R(w-2,4,2,32,'#3a2416');for(const sy of [6,21]){let x=3;while(x<w-4){const bw=2+(rnd()*3|0),bh=8+(rnd()*4|0),c=pick(BOOKS);R(x,sy+12-bh,bw,bh,c);R(x,sy+12-bh,1,bh,shade(c,1.3));R(x,sy+13-bh,bw,1,shade(c,.75));x+=bw+(rnd()<.08?3:0)}R(2,sy+12,w-4,2,'#7a5236')}});
S.frame=(w,h,k)=>spr(w,h,()=>{R(0,0,w,h,'#b88a3a');R(0,0,w,1,'#e6c070');R(1,1,w-2,h-2,'#7a5a24');const x=2,y=2,iw=w-4,ih=h-4;
 if(k==='land'){R(x,y,iw,ih,'#8ec5e8');R(x,y+ih*.55,iw,ih*.45,'#6aa04a');R(x+iw*.2,y+ih*.4,iw*.4,ih*.3,'#4f8a3a');R(x+iw*.65,y+2,3,3,'#f4e07a');R(x,y+ih-2,iw,2,'#c9a060')}
 else if(k==='port'){R(x,y,iw,ih,'#2a2430');R(x+iw/2-3,y+3,6,6,'#d9b38a');R(x+iw/2-5,y+9,10,ih-9,'#5a3a6a');R(x+iw/2-4,y+2,8,3,'#3a2a20')}
 else{R(x,y,iw,ih,'#e9e2cf');R(x+2,y+2,iw/2,ih/2,'#d65a4a');R(x+iw/2,y+ih/2-1,iw/2-2,ih/2-1,'#3a6aa8');R(x+iw/3,y+ih/3,4,4,'#e8c040')}});
S.clock=spr(14,14,()=>{g.fillStyle='#e9e5da';g.beginPath();g.arc(7,7,7,0,7);g.fill();g.fillStyle='#c9c3b2';g.beginPath();g.arc(7,7,7,0.5,2.5);g.fill();g.fillStyle='#f6f3ea';g.beginPath();g.arc(7,7,5.5,0,7);g.fill();R(7,3,1,4,'#2a2d38');R(7,7,3,1,'#2a2d38');R(7,7,1,1,'#c04040')});
S.couchF=(w=46,c='#b53a4e')=>spr(w,22,()=>{R(0,0,w,10,shade(c,.85));R(2,1,w-4,1,shade(c,1.15));R(0,9,w,9,c);R(3,10,(w-8)/2,6,shade(c,1.12));R(w/2+1,10,(w-8)/2,6,shade(c,1.12));R(3,10,(w-8)/2,1,shade(c,1.3));R(w/2+1,10,(w-8)/2,1,shade(c,1.3));R(0,3,4,15,shade(c,.75));R(w-4,3,4,15,shade(c,.75));R(0,18,w,2,shade(c,.6));R(2,20,3,2,'#2b2228');R(w-5,20,3,2,'#2b2228')});
S.couchB=(w=46,c='#b53a4e')=>spr(w,16,()=>{R(0,0,w,12,shade(c,.92));R(0,0,w,2,shade(c,1.2));R(0,12,w,2,shade(c,.62));R(0,0,4,14,shade(c,.75));R(w-4,0,4,14,shade(c,.75));R(2,14,3,2,'#2b2228');R(w-5,14,3,2,'#2b2228')});
S.couchS=(h=40,c='#b53a4e',flip)=>spr(16,h,()=>{const X=flip?0:6;R(X,0,10,h,shade(c,.85));R(flip?10:0,4,6,h-8,c);R(flip?10:0,4,6,1,shade(c,1.3));R(X+(flip?0:0),0,10,2,shade(c,1.15));R(0,h-2,16,2,shade(c,.6))});
S.coffeeTable=spr(28,20,()=>{R(0,0,28,12,'#c8955e');R(0,0,28,2,'#e2b07a');R(0,12,28,4,'#8a5a36');R(2,16,3,4,'#6b4428');R(23,16,3,4,'#6b4428');R(10,3,6,5,'#eeeae0');R(10,3,6,1,'#fff');R(16,4,2,3,'#eeeae0');R(11,4,4,1,'#6b4428');R(19,6,6,3,'#d65a4a')});
S.rug=(w,h,c,b)=>spr(w,h,()=>{R(0,0,w,h,b);R(3,3,w-6,h-6,c);R(5,5,w-10,h-10,shade(c,1.12));for(let i=7;i<w-7;i+=6){R(i,5,2,2,b);R(i,h-7,2,2,b)}for(let j=9;j<h-9;j+=6){R(5,j,2,2,b);R(w-7,j,2,2,b)}R(w/2-6,h/2-3,12,6,b);R(w/2-4,h/2-2,8,4,shade(c,1.25))},null);
S.rack=spr(22,44,()=>{R(0,0,22,4,'#2e333e');R(0,0,22,1,'#4a5160');R(0,4,22,40,'#1b1e26');R(1,4,1,40,'#2e333e');for(let r=0;r<8;r++){R(3,6+r*4.8,16,3,'#2a2f3a');R(3,6+r*4.8,16,1,'#3a404c');R(15,7+r*4.8,3,1,'#181a20')}R(2,41,4,3,'#101216');R(16,41,4,3,'#101216')});
S.bench=(w=80)=>spr(w,30,()=>{R(0,0,w,12,'#eef0ec');R(0,0,w,2,'#ffffff');R(0,12,w,14,'#b9c0c4');R(0,12,w,1,'#8e959a');for(let i=4;i<w-12;i+=20){R(i,15,16,9,'#cfd5d8');R(i,15,16,1,'#e6eaec');R(i+7,18,3,1,'#6b7280')}R(0,26,w,4,'#6b7280');
 R(6,-6+6,4,6,'#9fd6e8');R(6,0,4,1,'#d8f2fa');R(12,-2+4,3,6,'#f2a6c0');R(12,2,3,1,'#fbd4e2');
 R(w-26,-6+6,10,6,'#3a3f4a');R(w-23,-1,4,2,'#3a3f4a');R(w-22,-3,2,3,'#565c6a');R(w-26,4,10,2,'#565c6a'); // microscope
 R(30,2,14,7,'#444a56');R(31,3,12,4,'#0f1a20')});
S.rig=spr(64,48,()=>{R(0,10,64,30,'#c9ced1');R(0,10,64,2,'#eef1f2');R(0,40,64,6,'#7f868c');R(4,0,24,14,'#3a3f4a');R(5,1,22,11,'#0f1a20');R(34,2,26,10,'#3a3f4a');R(35,3,24,8,'#0f1a20');for(let i=0;i<5;i++){g.fillStyle='#565c6a';g.beginPath();g.arc(8+i*12,24,4,0,7);g.fill();R(8+i*12,21,1,3,'#e8c040')}R(4,32,56,4,'#2a2f3a');R(2,46,6,2,'#3a3f4a');R(56,46,6,2,'#3a3f4a')});
S.stand=spr(46,34,()=>{R(0,18,46,8,'#5a606c');R(0,18,46,1,'#7a8090');R(0,26,46,3,'#3a3f4a');R(3,29,3,5,'#2e323c');R(40,29,3,5,'#2e323c');R(2,2,18,14,'#24272f');R(3,3,16,11,'#0f1a20');R(9,16,4,2,'#24272f');R(23,4,9,14,'#24272f');R(24,5,7,11,'#0f1a20');R(36,8,8,10,'#24272f');R(37,9,6,8,'#0f1a20')});
S.tv=spr(110,24,()=>{R(0,0,110,24,'#14161c');R(0,0,110,1,'#3a3f4c');R(3,3,104,18,'#0f1a20')});
S.execDesk=spr(100,32,()=>{const c='#6b3f28';R(0,0,100,16,c);R(0,0,100,2,shade(c,1.3));for(let i=6;i<92;i+=14)R(i,6,8,1,shade(c,.85));R(0,16,100,14,shade(c,.75));R(0,16,100,1,shade(c,.6));R(8,19,22,9,shade(c,.85));R(70,19,22,9,shade(c,.85));R(18,23,3,1,'#d9b23d');R(80,23,3,1,'#d9b23d');R(2,30,4,2,'#2b1e16');R(94,30,4,2,'#2b1e16');
 R(10,4,12,8,'#f2eee4');R(11,5,10,1,'#9a9488');R(11,7,8,1,'#9a9488');R(76,3,5,7,'#2f6b3f');R(75,2,7,2,'#e8c040');R(84,6,8,4,'#c04040');R(85,4,6,2,'#6b4428')});
S.stampTable=spr(46,26,()=>{R(0,0,46,12,'#c8955e');R(0,0,46,2,'#e2b07a');R(0,12,46,6,'#8a5a36');R(2,18,3,8,'#6b4428');R(41,18,3,8,'#6b4428');R(4,2,14,9,'#f2eee4');R(5,3,14,9,'#e6e1d4');R(6,5,9,1,'#a39e90');R(24,3,8,6,'#3a7a4a');R(25,4,6,1,'#5fae6f');R(35,2,8,9,'#6b7182');R(36,3,6,3,'#3a3f4c');R(37,6,4,5,'#c04040')});
S.metalShelf=(w=62)=>spr(w,42,()=>{R(0,0,3,42,'#6b7280');R(w-3,0,3,42,'#6b7280');for(const sy of [8,22,36]){R(0,sy,w,3,'#8a92a0');R(0,sy,w,1,'#aab2c0')}for(const sy of [8,22,36]){let x=4;while(x<w-12){const s=8+(rnd()*5|0);const by=sy-s+1;R(x,by,s+2,s-1,'#b98550');R(x,by,s+2,1,'#d6a26a');R(x+(s>>1),by,2,s-1,'#e2cf9a');R(x+s+1,by,1,s-1,'#8a5a32');x+=s+4}}});
S.parcel=(done)=>spr(12,10,()=>{R(0,0,12,10,done?'#cfa26a':'#b98550');R(0,0,12,2,done?'#e6c08a':'#d6a26a');R(5,0,2,10,'#e2cf9a');R(10,1,2,9,'#8a5a32');if(done){R(1,4,4,4,'#3f9a5a');R(2,5,2,1,'#bff0c8')}else R(1,5,3,2,'#f2eee4')});
S.counter=(w=110)=>spr(w,24,()=>{R(0,0,w,10,'#9aa3b0');R(0,0,w,2,'#c4ccd6');R(0,10,w,14,'#5a6270');R(0,10,w,1,'#434a56');for(let i=6;i<w-6;i+=18)R(i,13,12,8,'#4c5360');R(4,22,w-8,2,'#2e333c')});
S.scale=spr(16,12,()=>{R(0,4,16,8,'#3a3f4a');R(1,2,14,3,'#9aa3b0');R(3,6,10,4,'#0f1a20');R(4,7,6,2,'#6fd06a')});
S.hopper=spr(42,40,()=>{R(0,0,42,10,'#6b7280');R(0,0,42,2,'#9aa3b0');R(4,10,34,16,'#4a505c');R(10,26,22,10,'#3a3f4a');R(14,36,14,4,'#2a2e36');R(6,12,30,2,'#e2b23c');for(let i=6;i<36;i+=6)R(i,12,3,2,'#22252c')});
S.chest=spr(30,36,()=>{R(0,0,30,32,'#c0392f');R(0,0,30,2,'#e05a4a');for(let r=0;r<5;r++){R(2,4+r*5.5,26,4,'#a3302a');R(11,5+r*5.5,8,1,'#d8d8d8')}R(2,32,4,4,'#2a2d36');R(24,32,4,4,'#2a2d36')});
S.workbench=spr(74,30,()=>{R(0,0,74,12,'#a8774e');R(0,0,74,2,'#c99467');R(0,12,74,4,'#74502f');R(2,16,4,14,'#4a4f5e');R(68,16,4,14,'#4a4f5e');R(6,24,62,2,'#4a4f5e');R(6,-2+2,12,8,'#5a606c');R(8,1,8,3,'#8a92a0');R(40,0,18,10,'#3a3f4a');R(42,2,14,6,'#e8c040');R(26,4,10,2,'#c04040');R(28,3,2,4,'#7a5236')});
S.rollBoard=spr(54,40,()=>{R(0,0,54,28,'#7d8394');R(2,2,50,24,'#f3f4f1');R(6,6,20,2,'#3f7fc0');R(6,10,14,2,'#3f7fc0');R(30,6,16,10,'#e8c040');R(31,7,14,8,'#f3f4f1');R(32,9,10,1,'#c05050');R(6,16,30,2,'#c05050');R(6,20,24,2,'#3f8f6a');R(8,28,2,10,'#5a606c');R(44,28,2,10,'#5a606c');R(4,38,10,2,'#2a2d36');R(40,38,10,2,'#2a2d36')});
S.cork=spr(46,22,()=>{R(0,0,46,22,'#7a5a3a');R(1,1,44,20,'#c49a64');for(let i=0;i<5;i++){const x=3+i*8.5,y=3+(i%2)*6;R(x,y,8,9,pick(['#f2e7c6','#f0b6a0','#a7d1c6','#f4d56b','#cfe0f5']));R(x+3,y,2,2,'#c04040');R(x+1,y+4,5,1,'#8a8478');R(x+1,y+6,4,1,'#8a8478')}g.strokeStyle='#c04040';g.lineWidth=1;g.beginPath();g.moveTo(7,5);g.lineTo(24,11);g.lineTo(41,6);g.stroke()});
S.peg=spr(58,22,()=>{R(0,0,58,22,'#c9a77a');for(let j=2;j<22;j+=3)for(let i=2;i<58;i+=3)R(i,j,1,1,'#a08458');R(5,3,2,14,'#7a5236');R(3,3,6,4,'#5a606c');R(14,3,3,12,'#c04040');R(13,14,5,4,'#c04040');R(24,4,10,3,'#8a92a0');R(26,7,2,9,'#8a92a0');R(40,3,2,10,'#3f7fc0');R(38,12,6,5,'#e8c040');R(50,4,4,14,'#3a3f4a')});
S.whiteboard=spr(70,22,()=>{R(0,0,70,22,'#7d8394');R(2,2,66,17,'#f3f4f1');R(5,5,18,1,'#3f7fc0');R(5,8,12,1,'#3f7fc0');R(28,4,14,10,'#c05050');R(29,5,12,8,'#f3f4f1');R(31,8,6,1,'#c05050');R(48,6,16,1,'#3f8f6a');R(48,10,12,1,'#3f8f6a');R(48,14,8,1,'#3f8f6a');R(2,19,66,3,'#5a606c');R(10,19,6,2,'#c05050');R(20,19,6,2,'#3f7fc0')});
S.poster=spr(26,22,()=>{R(0,0,26,22,'#f3f1e6');R(0,0,26,4,'#2f8a5a');g.fillStyle='#e8c040';g.beginPath();g.moveTo(13,6);g.lineTo(21,19);g.lineTo(5,19);g.fill();R(12,10,2,5,'#2a2d38');R(12,16,2,2,'#2a2d38')});
S.flasks=spr(56,16,()=>{R(0,12,56,4,'#e6e8e3');R(0,12,56,1,'#fff');const F=[['#9fd6e8',6],['#f2a6c0',9],['#b8e88a',5],['#e8c040',8],['#c0a0f0',7]];F.forEach(([c,h],i)=>{const x=3+i*11;R(x+2,12-h-3,3,3,'#d8eef4');R(x,12-h,7,h,c);R(x,12-h,7,1,shade(c,1.2));R(x+1,12-h+1,1,h-2,'rgba(255,255,255,.5)')})});
S.extinguisher=spr(8,18,()=>{R(1,3,6,14,'#c0392f');R(2,3,1,14,'#e05a4a');R(2,0,4,3,'#3a3f4a');R(5,1,3,2,'#3a3f4a')});
S.fridge=spr(20,40,()=>{R(0,0,20,40,'#dfe3e6');R(0,0,20,2,'#fff');R(0,14,20,1,'#a9b0b5');R(16,4,2,8,'#8e959a');R(16,18,2,12,'#8e959a');R(4,4,5,4,'#f4d56b');R(3,20,6,5,'#a7d1c6')});
S.kitchen=spr(56,28,()=>{R(0,0,56,10,'#e6e8e3');R(0,0,56,2,'#fff');R(0,10,56,18,'#5a7a9a');R(0,10,56,1,'#4a6680');for(let i=3;i<53;i+=13){R(i,13,11,12,'#6a8aaa');R(i+4,17,3,1,'#d8d8d8')}R(30,2,16,6,'#a9b0b5');R(31,3,14,4,'#7a8590');R(37,-2+2,2,3,'#a9b0b5')});
S.coffee=spr(16,22,()=>{R(0,0,16,22,'#2d313a');R(0,0,16,2,'#4a505c');R(2,3,12,5,'#4a505c');R(3,4,4,3,'#e05a4a');R(4,10,8,8,'#15171c');R(6,14,4,4,'#eeeae0');R(0,20,16,2,'#1b1d22')});
S.cooler=spr(12,30,()=>{R(1,0,10,12,'#8ec8f0');R(2,1,3,10,'#c8e8fa');R(0,12,12,18,'#e6e8e3');R(0,12,12,1,'#fff');R(3,16,2,2,'#3f7fc0');R(7,16,2,2,'#c05050')});
S.arcade=spr(20,36,()=>{R(0,0,20,36,'#3a2e6e');R(0,0,20,1,'#5a4a9e');R(2,2,16,4,'#e05a8a');R(2,8,16,12,'#14121e');R(0,22,20,4,'#2a2050');R(5,23,2,2,'#e05a4a');R(10,23,2,2,'#3fc0e0');R(14,23,2,2,'#e8c040');R(2,28,16,8,'#2a2050')});
S.globe=spr(16,26,()=>{g.fillStyle='#3f7fb0';g.beginPath();g.arc(8,8,7,0,7);g.fill();R(4,4,4,3,'#6aa04a');R(9,8,4,4,'#6aa04a');R(5,11,3,2,'#6aa04a');R(3,3,2,2,'#bfe0f5');R(7,15,2,6,'#b88a3a');R(3,21,10,3,'#7a5a24');g.strokeStyle='#b88a3a';g.beginPath();g.arc(8,8,8.5,-1,2.2);g.stroke()});
S.floorLamp=spr(14,44,()=>{R(1,0,12,8,'#e9d39a');R(2,0,10,1,'#fbeec4');R(6,8,2,32,'#3a3f4a');R(2,40,10,4,'#3a3f4a')});
S.armchair=spr(26,24,()=>{const c='#4f6a5a';R(0,0,26,10,shade(c,.85));R(2,1,22,1,shade(c,1.2));R(0,10,26,9,c);R(4,11,18,6,shade(c,1.15));R(0,3,5,16,shade(c,.75));R(21,3,5,16,shade(c,.75));R(2,19,3,5,'#3a2a1e');R(21,19,3,5,'#3a2a1e')});
S.readTable=spr(124,28,()=>{const c='#8a5a36';R(0,0,124,14,c);R(0,0,124,2,shade(c,1.25));for(let i=4;i<120;i+=16)R(i,6,10,1,shade(c,.85));R(0,14,124,5,shade(c,.7));R(3,19,4,9,'#5a3a22');R(117,19,4,9,'#5a3a22');R(58,19,6,9,'#5a3a22');
 for(const lx of [16,58,100]){R(lx,0-0,10,4,'#2f6b3f');R(lx,0,10,1,'#5fae6f');R(lx+4,4,2,4,'#b88a3a');R(lx+1,8,8,2,'#b88a3a')}R(30,6,14,6,'#f2eee4');R(37,6,1,6,'#b9b4a6');R(76,5,12,7,'#c94a48');R(77,6,10,1,'#e07a70')});
S.console=spr(40,30,()=>{R(0,8,40,14,'#5a606c');R(0,8,40,2,'#7a8090');R(0,22,40,8,'#3a3f4a');R(4,0,32,12,'#24272f');R(5,1,30,9,'#0f1a20');R(4,13,32,4,'#2a2e36')});
S.ac=spr(36,26,()=>{R(0,0,36,26,'#b9c0c4');R(0,0,36,2,'#dfe3e6');for(let j=4;j<22;j+=3)R(3,j,30,1,'#8e959a');R(28,4,5,4,'#3a3f4a')});
S.trash=spr(12,14,()=>{R(0,0,12,3,'#7a8090');R(1,3,10,11,'#5a606c');R(2,4,1,9,'#7a8090');R(5,4,1,9,'#4a505c');R(8,4,1,9,'#4a505c')});
S.crate=spr(18,16,()=>{R(0,0,18,16,'#b98550');R(0,0,18,2,'#d6a26a');R(0,7,18,2,'#8a5a32');R(8,0,2,16,'#e2cf9a');R(16,1,2,15,'#8a5a32')});
S.stool=spr(10,12,()=>{R(0,0,10,4,'#3a3f4a');R(0,0,10,1,'#5a606c');R(4,4,2,6,'#7a8090');R(1,10,8,2,'#3a3f4a')});
S.cartBox=spr(28,22,()=>{R(0,4,28,12,'#5a606c');R(0,4,28,2,'#7a8090');R(3,0,10,8,'#b98550');R(15,1,9,7,'#b98550');R(3,0,10,1,'#d6a26a');R(2,16,4,6,'#2a2d36');R(22,16,4,6,'#2a2d36')});
S.window=(w=54,h=20)=>spr(w,h+3,()=>{R(0,0,w,h,'#e6e2d6');R(0,0,w,1,'#ffffff');R(2,2,w-4,h-4,'#000');R(w/2-1,2,2,h-4,'#e6e2d6');R(2,h/2-1,w-4,2,'#e6e2d6');R(-1,h,w+2,3,'#cfc9ba');R(-1,h,w+2,1,'#f1ede3')});
const CAT=f=>spr(16,10,()=>{const c='#e08a3c',d='#b8662a';R(2,3,10,5,c);R(2,3,10,1,'#f2a85a');R(4,4,2,1,d);R(8,4,2,1,d);R(11,0,5,5,c);R(11,0,1,1,c);R(15,0,1,1,c);R(13,2,1,1,'#2a2d38');R(0,1,2,4,c);if(f===2){R(2,8,10,2,c)}else{R(3+f,8,2,2,d);R(9-f,8,2,2,d)}});
S.cat=[CAT(0),CAT(1),CAT(2)];

/* characters */
const FRONT=["....hhhhhh....","..hhhhhhhhhh..",".hhhhhhhhhhhh.",".hhhhhhhhhhhh.","hhhhsssssshhhh","hhhssssssssshh","hhsssssssssshh","hhsssesssesshh","hhsssesssesshh",".hssssssssssh.",".hsSssmmssSsh.","..ssssssssss..","...SSssssSS...",".....ssss.....","...tttttttt...","..tttttttttt..",".tTttttttttTt.",".tTttttttttTt.",".sTttttttttTs.","..PppppppppP..","..pppPPPPppp.."];
const BACK=["....hhhhhh....","..hhhhhhhhhh..",".hhhhhhhhhhhh.",".hhhhhhhhhhhh.","hhhhhhhhhhhhhh","hhhhhhhhhhhhhh","hhhhhhhhhhhhhh","hhHhhhhhhhhHhh","hhHhhhhhhhhHhh",".hHhhhhhhhhHh.",".hhHhhhhhhHhh.","..hhhhhhhhhh..","...SSssssSS...",".....ssss.....","...tttttttt...","..tttttttttt..",".tTttttttttTt.",".tTttttttttTt.",".sTttttttttTs.","..PppppppppP..","..pppPPPPppp.."];
const SIDE=[".....hhhhh....","...hhhhhhhhh..","..hhhhhhhhhhh.","..hhhhhhhhhhh.",".hhhhhhhssssh.",".hhhhhhsssssss",".hhhhhssssssss",".hhHhhssssesss",".hhHhhssssesss","..hhhsssssssss","..hhssssssmss.","...ssssssssss.","....SSsssss...","......ssss....",".....tttttt...","....tttttttt..","....ttTttttt..","....ttTttttt..","....ttsttttt..","....PppppppP..",".....pppppp..."];
const LEGS={f0:["..ppp....ppp..","..ppp....ppp..","..kkk....kkk.."],f1:["..ppp....ppp..","..ppp....kkk..","..kkk........."],f2:["..ppp....ppp..","..kkk....ppp..",".........kkk.."],
 s0:[".....pp..pp...",".....pp..pp...",".....kkk.kkk.."],s1:["....pp....pp..","...pp......pp.","...kkk.....kkk"],s2:[".....pppp.....",".....pppp.....",".....kkkk....."]};
const HAIR=[['#3b2a24','#24180f'],['#7a4a2c','#553220'],['#1e2030','#0f1018'],['#d8a85a','#a87a38'],['#a83e2e','#7a2a1e'],['#e2dccc','#b9b1a0'],['#2a3a6a','#1a2448']];
const SKIN=[['#f4d2ac','#dcae86'],['#e0ae84','#c08a60'],['#b47a56','#946040'],['#7e5238','#5e3c28']];
const ROLE={eng:'#d9783a',res:'#7f6cc0',qa:'#3f9a8c',ops:'#c75454',rev:'#d4a83a',idle:'#7d8595'};
const cache=new Map();
function charSprite(o,dir,step,seated,sel){
 const key=[o.c,o.role,o.long,dir,step,seated,sel].join('|');if(cache.has(key))return cache.get(key);
 const base=dir==='u'?BACK:(dir==='l'||dir==='r')?SIDE:FRONT;let rows=base.slice();
 if(!seated)rows=rows.concat(LEGS[(dir==='l'||dir==='r'?'s':'f')+step]);
 const [h,H]=HAIR[o.c%HAIR.length],[s,S2]=SKIN[(o.c>>1)%SKIN.length],t=ROLE[o.role];
 const pal={h,H,s,S:S2,e:'#1b1c26',m:'#a8524a',t,T:shade(t,.74),p:'#3b4560',P:'#2c3448',k:'#1e1f27'};
 const c=spr(14,rows.length,()=>{rows.forEach((r,j)=>{for(let i=0;i<14;i++){let ch=r[i];if(ch==='.'){if(o.long&&dir!=='l'&&dir!=='r'&&j>=8&&j<=14&&(i===0||i===13))ch='H';else continue}const ii=dir==='l'?13-i:i;R(ii,j,1,1,pal[ch])}});},sel?'#ffffff':OL);
 cache.set(key,c);return c}

/* ================= floors & walls ================= */
function planks(x,y,w,h,C=['#8b5a3c','#82532f','#946342','#7d5032'],ln='#5a3620'){clip(x,y,w,h,()=>{for(let yy=y,row=0;yy<y+h;yy+=6,row++){let xx=x-((row*17)%40);while(xx<x+w){const L=28+(rnd()*36|0),c=pick(C);R(xx,yy,L,5,c);R(xx,yy,L,1,shade(c,1.1));R(xx,yy+5,L,1,ln);R(xx+L-1,yy,1,5,ln);if(rnd()<.25)R(xx+6+rnd()*(L-12),yy+2,2,1,shade(c,.75));xx+=L}}})}
function concrete(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#8f918d');for(let i=0;i<w*h/10;i++)R(x+rnd()*w,y+rnd()*h,1,1,pick(['#868884','#999b97','#80827e','#a3a5a1']));for(let i=0;i<6;i++){g.fillStyle='rgba(60,60,60,.07)';g.beginPath();g.ellipse(x+rnd()*w,y+rnd()*h,8+rnd()*14,4+rnd()*6,0,0,7);g.fill()}for(let xx=x+64;xx<x+w;xx+=64)R(xx,y,1,h,'#767874');for(let yy=y+64;yy<y+h;yy+=64)R(x,yy,w,1,'#767874')})}
function diamond(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#7b828a');for(let j=0;j<h;j+=8)for(let i=((j/8)%2)*4;i<w;i+=8){R(x+i,y+j+1,3,1,'#a4abb2');R(x+i+1,y+j+2,3,1,'#5c636b')}for(let xx=x+48;xx<x+w;xx+=48)R(xx,y,1,h,'#5c636b')})}
function whiteTile(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#b3b8b1');for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){const c=pick(['#e3e6e0','#dde0da','#e7e9e4']);R(x+i,y+j,15,15,c);R(x+i,y+j,15,1,'#f4f6f2');R(x+i,y+j,1,15,'#f0f2ee')}})}
function parquet(x,y,w,h){clip(x,y,w,h,()=>{for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){const v=((i+j)/16)%2;for(let k=0;k<4;k++){const c=pick(['#6a4433','#734a37','#5f3d2e']);v?R(x+i+k*4,y+j,4,16,c):R(x+i,y+j+k*4,16,4,c);v?R(x+i+k*4,y+j,1,16,'#4f3226'):R(x+i,y+j+k*4,16,1,'#4f3226')}}})}
function carpet(x,y,w,h,c){clip(x,y,w,h,()=>{R(x,y,w,h,c);for(let i=0;i<w*h/6;i++)R(x+rnd()*w,y+rnd()*h,1,1,pick([shade(c,1.08),shade(c,.92),shade(c,1.15)]))})}
function checker(x,y,w,h){clip(x,y,w,h,()=>{for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){const b=((i+j)/16)%2;R(x+i,y+j,16,16,b?'#2c2c32':'#e6e6e3');R(x+i,y+j,16,1,b?'#3a3a42':'#ffffff')}})}
function epoxy(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#3f454d');for(let i=0;i<w*h/7;i++)R(x+rnd()*w,y+rnd()*h,1,1,pick(['#48505a','#363b42','#525a64']));for(let yy=y+60;yy<y+h;yy+=70){R(x,yy,w,6,'#2e333a');R(x,yy,w,1,'#5a616b');for(let i=x+4;i<x+w;i+=10)R(i,yy+2,6,2,'#22262c')}})}
function raised(x,y,w,h){clip(x,y,w,h,()=>{R(x,y,w,h,'#373e46');for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){R(x+i,y+j,15,15,'#59626d');R(x+i,y+j,15,1,'#6a737e');if((i/16+j/16)%3===0)for(let a=3;a<13;a+=3)for(let b=3;b<13;b+=3)R(x+i+a,y+j+b,1,1,'#3e454d')}})}
function vinyl(x,y,w,h){clip(x,y,w,h,()=>{for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){R(x+i,y+j,16,16,((i+j)/16)%2?'#3e434e':'#434957');R(x+i,y+j,16,1,'#4c5262')}})}
function cap(x,y,w,h){R(x,y,w,h,'#141622');R(x,y,w,1,'#2a2f42')}
function face(x,y,w,k){ // y = cap top; face from y+6 to y+34
 cap(x,y,w,6);const fy=y+6,fh=28;
 if(k==='ribbed'){R(x,fy,w,fh,'#47505e');for(let j=fy;j<fy+fh;j+=4){R(x,j,w,1,'#56606f');R(x,j+3,w,1,'#3c4450')}}
 else if(k==='brick'){R(x,fy,w,fh,'#5a2c24');for(let j=0;j<fh;j+=5)for(let i=((j/5)%2)*5;i<w;i+=10)R(x+i,fy+j,9,4,pick(['#8a4536','#7d3d30','#94503f','#80402f']))}
 else if(k==='mint'){R(x,fy,w,fh,'#86b2a8');for(let j=0;j<fh;j+=7)for(let i=0;i<w;i+=7){R(x+i,fy+j,6,6,pick(['#a6d0c6','#a0cbc0','#acd5cb']));R(x+i,fy+j,6,1,'#c4e6dd')}}
 else if(k==='stripe'){R(x,fy,w,fh,'#2b3a55');for(let i=0;i<w;i+=8)R(x+i,fy,3,fh-10,'#33456a');R(x,fy+fh-10,w,10,'#5a3a2a');R(x,fy+fh-10,w,1,'#8a5a3a');for(let i=0;i<w;i+=16)R(x+i,fy+fh-8,1,7,'#4a2e22')}
 else if(k==='navy'){R(x,fy,w,fh,'#2b3a55');R(x,fy,w,3,'#24314a');for(let i=0;i<w*fh/20;i++)R(x+rnd()*w,fy+rnd()*fh,1,1,'#30405e')}
 else if(k==='panel'){R(x,fy,w,fh,'#4a3020');for(let i=0;i<w;i+=20){R(x+i,fy,1,fh,'#3a2416');R(x+i+3,fy+3,14,fh-8,'#553826');R(x+i+3,fy+3,14,1,'#6b4a32')}}
 else if(k==='conduit'){R(x,fy,w,fh,'#30364a');R(x,fy+6,w,3,'#4a5168');R(x,fy+6,w,1,'#646c86');R(x,fy+14,w,2,'#3f465c');for(let i=x+12;i<x+w;i+=40)R(i,fy+4,6,7,'#565e78')}
 else if(k==='steel'){R(x,fy,w,fh,'#3a4250');for(let i=x+8;i<x+w;i+=34){R(i,fy+6,20,12,'#2a303c');for(let j=0;j<12;j+=2)R(i+1,fy+6+j,18,1,'#4a5262')}}
 else if(k==='subway'){R(x,fy,w,fh,'#c9ccc6');for(let j=0;j<fh-3;j+=4)for(let i=((j/4)%2)*4;i<w;i+=8){R(x+i,fy+j,7,3,'#eef0ec');R(x+i,fy+j,7,1,'#ffffff')}}
 else if(k[0]==='#'){R(x,fy,w,fh,k);R(x,fy,w,2,shade(k,1.12));R(x,fy+fh-9,w,6,shade(k,.78));R(x,fy+fh-9,w,1,shade(k,1.05))}
 R(x,fy+fh-3,w,3,'#1a1f2c');R(x,fy+fh-3,w,1,'#30364a');R(x,fy,w,1,'rgba(0,0,0,.3)');
}
function vwall(x,y,h){R(x,y,10,h,'#141622');R(x+8,y,1,h,'#262b3d');R(x+1,y,1,h,'#20253a')}

/* ================= world ================= */
const world=document.createElement('canvas');world.width=WW;world.height=WH;
const props=[],wins=[],screens=[],leds=[],lamps=[];
function put(img,x,y,o={}){const p={img,x,y,base:o.base??y+img.h,scr:o.scr||[],leds:o.leds||[],hide:o.hide};props.push(p);return p}
function wallPut(img,x,y){g.drawImage(img,x-1,y-1)}
function scr(x,y,w,h,k){return[x,y,w,h,k]}
function deskSet(x,y,kind,o={}){ // kind: crt|flat|back
 put(S.desk(o.w||48,o.top),x,y,{base:y+28});
 const w=o.w||48,cx=x+w/2;
 if(kind==='crt')put(S.crt,cx-10,y-12,{base:y+28.4,scr:[[cx-7,y-10,13,10,o.k||'code']],leds:[]});
 if(kind==='flat')put(S.flat,cx-12,y-10,{base:y+28.4,scr:[[cx-10,y-8,20,10,o.k||'code']]});
 if(kind==='back')put(S.monBack,cx-10,y+1,{base:y+28.4});
 if(kind==='dual'){put(S.flatS,cx-19,y-8,{base:y+28.4,scr:[[cx-17,y-6,14,7,o.k||'code']]});put(S.flatS,cx+1,y-8,{base:y+28.4,scr:[[cx+3,y-6,14,7,o.k2||'code2']]})}
 if(kind==='back2'){put(S.monBack,cx-21,y+1,{base:y+28.4});put(S.monBack,cx+1,y+1,{base:y+28.4})}
 if(!kind.startsWith('back'))put(S.chair(o.chair),cx-7,y+30,{base:y+44});else put(S.chair(o.chair),cx-7,y-4,{base:y+9});
 if(o.plant)put(S.plant('#e8e2d4'),x+w-14,y-22,{base:y+28.3});
}

/* ---------- pixel font + software-office sprites ---------- */
const FONT={P:'111101111100100',R:'110101110101101',O:'111101101101111',C:'111100100100111',T:'111010010010010',S:'111100111001111',H:'101101111101101',I:'111010010010111',A:'010101111101101',E:'111100110100111',L:'100100100100111',D:'110101101101110',Q:'111101101111001',V:'101101101101010',N:'110101101101101',K:'101110100110101',G:'111100101101111',U:'101101101101111',B:'110101110101110',F:'111100110100100',M:'101111111101101',Y:'101101010010010',W:'101101111111101','!':'010010010000010',' ':'000000000000000','1':'010110010010111','2':'111001111100111','3':'111001111001111'};
function text(x,y,str,c,s=1){let cx=x;for(const ch of str){const f=FONT[ch]||FONT[' '];for(let j=0;j<5;j++)for(let i=0;i<3;i++)if(f[j*3+i]==='1')R(cx+i*s,y+j*s,s,s,c);cx+=4*s}}
const tw=(str,s=1)=>str.length*4*s-s;
function carpetTiles(x,y,w,h,c){clip(x,y,w,h,()=>{for(let j=0;j<h;j+=16)for(let i=0;i<w;i+=16){const v=((i+j)/16)%2,b=shade(c,1+(rnd()-.5)*.08);R(x+i,y+j,16,16,b);for(let k=1;k<16;k+=3)v?R(x+i+k,y+j,1,16,shade(b,.93)):R(x+i,y+j+k,16,1,shade(b,.93));R(x+i,y+j,16,1,shade(b,.85));R(x+i,y+j,1,16,shade(b,.85))}})}
S.flatS=spr(18,14,()=>{R(0,0,18,11,'#24272f');R(0,0,18,1,'#3c4150');R(2,2,14,7,'#1a2a3a');R(8,11,2,2,'#3a3f4c');R(5,13,8,1,'#2e323c')});
S.mug=spr(4,4,()=>{R(0,0,3,4,'#eeeae0');R(3,1,1,2,'#eeeae0');R(0,0,3,1,'#ffffff')});
S.duck=spr(5,4,()=>{R(1,0,3,2,'#f2d23a');R(0,2,5,2,'#f2d23a');R(4,1,1,1,'#e88a2a')});
S.tvS=(w,h)=>spr(w,h,()=>{R(0,0,w,h,'#14161c');R(0,0,w,1,'#3a3f4c');R(2,2,w-4,h-4,'#0f1a20')});
S.kanban=spr(90,24,()=>{R(0,0,90,24,'#7d8394');R(1,1,88,22,'#f3f4f1');const H=['#c05050','#e8a040','#3f9a5a'];for(let c=0;c<3;c++){const x=2+c*29;R(x,2,27,3,H[c]);if(c)R(x-1,2,1,20,'#c9ccd2');for(let r=0;r<3;r++)for(let k=0;k<2;k++)if(r<3-c||k===0){R(x+2+k*13,7+r*5,11,4,pick(['#f4d56b','#f0b6a0','#a7d1c6','#cfe0f5','#e0c8f0']));R(x+3+k*13,8+r*5,7,1,'rgba(0,0,0,.25)')}}});
S.logo=spr(68,20,()=>{R(0,0,68,20,'#1a1d28');R(0,0,68,1,'#3a3f52');text(7,5,'PROCTOR','#ffb35a',2);R(4,16,60,1,'#2a2f42')});
S.shipIt=spr(40,22,()=>{R(0,0,40,22,'#22283a');text(5,3,'SHIP IT!','#e8c040');R(16,12,8,6,'#e9ecef');R(18,10,4,2,'#e9ecef');R(17,18,2,3,'#e8803a');R(21,18,2,3,'#e8803a');R(19,13,2,2,'#3f7fc0')});
S.bugPoster=spr(24,22,()=>{R(0,0,24,22,'#f3f1e6');R(0,0,24,7,'#c05050');text(9,1,'QA','#ffffff');R(8,11,8,8,'#c05050');R(9,12,2,2,'#e88080');R(10,9,4,2,'#2a2d38');for(const yy of [12,15,18]){R(5,yy,3,1,'#2a2d38');R(16,yy,3,1,'#2a2d38')}R(11,11,2,8,'#7a2a2a')});
S.chalk=spr(32,20,()=>{R(0,0,32,20,'#6b4a32');R(1,1,30,18,'#24302a');text(6,3,'LUNCH','#eef0ec');R(4,11,22,1,'#9ab0a0');R(4,14,16,1,'#9ab0a0')});
S.traffic=spr(8,24,()=>{R(0,0,8,24,'#24272f');R(0,0,8,1,'#3a3f4c');for(let i=0;i<3;i++)R(1,2+i*7,6,6,'#14161c')});
S.testBench=w=>spr(w,26,()=>{R(0,0,w,12,'#eef0ec');R(0,0,w,2,'#ffffff');R(0,12,w,10,'#b9c0c4');R(0,12,w,1,'#8e959a');R(2,22,3,4,'#6b7280');R(w-5,22,3,4,'#6b7280');R(w-20,4,5,7,'#2a2d36');R(w-19,5,3,5,'#3f7fc0');R(w-12,3,5,8,'#2a2d36');R(w-11,4,3,6,'#6fd06a');for(let i=0;i<14;i++)R(w-28+i,10+((i/3|0)%2),1,1,'#3a3f4a')});
S.laptop=spr(16,12,()=>{R(1,0,14,8,'#3a3f4c');R(2,1,12,6,'#0f1a20');R(0,8,16,4,'#b9c0c8');R(0,8,16,1,'#dfe4ea');R(3,9,10,2,'#8e96a0')});
S.laptopB=spr(16,10,()=>{R(1,0,14,7,'#b9c0c8');R(1,0,14,1,'#dfe4ea');R(7,3,2,2,'#eef2f6');R(0,7,16,3,'#8e96a0')});
S.carry=spr(9,6,()=>{R(0,0,9,6,'#b9c0c8');R(0,0,9,1,'#dfe4ea');R(4,2,1,1,'#ffffff')});
S.chargeCart=spr(30,26,()=>{R(0,0,30,18,'#5a606c');R(0,0,30,2,'#7a8090');for(let i=0;i<6;i++){R(3+i*4.4,3,3,9,'#24272f');R(3+i*4.4,4,3,6,i%2?'#3f7fc0':'#2a4a6a');R(4+i*4.4,13,1,1,i%3?'#5fe07a':'#e8c040')}R(2,18,4,6,'#2a2d36');R(24,18,4,6,'#2a2d36')});
S.confTable=w=>spr(w,34,()=>{const c='#b8885a';R(0,0,w,18,c);R(0,0,w,2,shade(c,1.2));for(let i=8;i<w-8;i+=22)R(i,8,14,1,shade(c,.88));R(0,18,w,6,shade(c,.7));R(10,24,6,10,'#3a3f4a');R(w-16,24,6,10,'#3a3f4a');R(w/2-6,7,12,4,'#3a3f4a');R(w/2-5,8,2,1,'#5fe07a');R(20,6,10,7,'#f2eee4');R(21,8,7,1,'#a39e90');R(w-44,5,4,4,'#eeeae0');R(w-30,6,10,7,'#f2eee4');R(w-29,8,7,1,'#a39e90')});
S.sideTable=spr(40,26,()=>{R(0,0,40,10,'#8a5a36');R(0,0,40,2,'#a8744a');R(0,10,40,14,'#6b4428');R(2,12,17,10,'#7a5236');R(21,12,17,10,'#7a5236');R(9,16,2,2,'#d9b23d');R(28,16,2,2,'#d9b23d');R(5,0,5,8,'#cfe8f0');R(6,-0,3,1,'#9aaab0');R(14,4,3,3,'#eeeae0');R(19,4,3,3,'#eeeae0');R(28,2,8,6,'#2f6b3f');R(29,1,6,2,'#5fae6f')});
S.filing=spr(18,32,()=>{R(0,0,18,32,'#8a929e');R(0,0,18,2,'#aab2be');for(let r=0;r<3;r++){R(2,4+r*9,14,7,'#7a828e');R(7,6+r*9,4,1,'#d8dce2')}});
S.printer=spr(26,22,()=>{R(0,4,26,14,'#d8dce2');R(0,4,26,2,'#f2f4f6');R(3,0,20,5,'#b9c0c8');R(5,0,16,2,'#f2eee4');R(4,10,18,3,'#3a3f4a');R(5,13,16,2,'#f2eee4');R(20,7,3,2,'#5fe07a');R(0,18,26,4,'#8e96a0')});
S.barTable=spr(36,26,()=>{R(0,0,36,10,'#c8955e');R(0,0,36,2,'#e2b07a');R(0,10,36,3,'#8a5a36');R(16,13,4,11,'#3a3f4a');R(10,24,16,2,'#3a3f4a');R(6,3,4,4,'#eeeae0');R(24,3,6,5,'#e05a4a')});
S.barStool=spr(10,16,()=>{R(0,0,10,4,'#d9783a');R(0,0,10,1,'#f0a060');R(4,4,2,10,'#7a8090');R(1,14,8,2,'#3a3f4a')});
S.micro=spr(20,12,()=>{R(0,0,20,12,'#dfe3e6');R(0,0,20,1,'#ffffff');R(2,2,12,8,'#2a2d36');R(3,3,6,2,'#4a505c');R(16,3,2,6,'#8e959a')});
S.pingpong=spr(76,40,()=>{R(0,0,76,28,'#2f7a4f');R(0,0,76,2,'#4fa06f');R(1,1,74,1,'#ffffff');R(1,26,74,1,'#ffffff');R(1,1,1,26,'#ffffff');R(74,1,1,26,'#ffffff');R(2,13,72,1,'#cfe8d8');R(0,28,76,4,'#1f5a37');R(4,32,4,8,'#3a3f4a');R(68,32,4,8,'#3a3f4a');R(34,32,8,8,'#3a3f4a');R(37,0,2,28,'#e9ecef');R(36,0,4,2,'#5a606c');R(36,26,4,2,'#5a606c')});
S.beanbag=c=>spr(24,18,()=>{g.fillStyle=shade(c,.8);g.beginPath();g.ellipse(12,11,12,7,0,0,7);g.fill();g.fillStyle=c;g.beginPath();g.ellipse(11,8,10,7,0,0,7);g.fill();g.fillStyle=shade(c,1.2);g.beginPath();g.ellipse(9,6,5,3,0,0,7);g.fill()});
S.booth=spr(30,54,()=>{R(0,0,30,54,'#2a2f3a');R(0,0,30,3,'#4a5060');R(3,5,24,44,'#1a1f28');R(4,6,22,42,'#33506a');R(6,20,18,3,'#8a5a36');R(10,30,10,3,'#d9783a');R(14,33,2,10,'#7a8090');R(6,8,2,30,'#6a8aa6');R(10,8,1,16,'#55738e');R(23,26,2,6,'#cfd3dc');R(0,49,30,5,'#1a1d24');R(12,1,6,1,'#f4e07a')});
S.beacon=spr(8,7,()=>{R(1,0,6,5,'#c04040');R(2,0,3,1,'#f08080');R(0,5,8,2,'#3a3f4a')});
S.hallBench=spr(50,16,()=>{R(0,0,50,6,'#c8955e');R(0,0,50,1,'#e2b07a');R(0,6,50,3,'#8a5a36');R(3,9,3,7,'#3a3f4a');R(44,9,3,7,'#3a3f4a')});

const ROOMS=[
 {id:'ops',n:'01',name:'Release ops',c:'#c75454',x:10,y:34,w:176,h:212},
 {id:'eng',n:'02',name:'Engineering',c:'#d9783a',x:196,y:34,w:320,h:212},
 {id:'qa',n:'03',name:'QA lab',c:'#3f9a8c',x:526,y:34,w:190,h:212},
 {id:'review',n:'04',name:'Code review',c:'#d4a83a',x:726,y:34,w:224,h:212},
 {id:'kitchen',n:'··',name:'Kitchen · queue',c:'#9aa3b5',x:10,y:340,w:176,h:208},
 {id:'library',n:'R',name:'Research library',c:'#7f6cc0',x:196,y:340,w:320,h:208},
 {id:'break',n:'··',name:'Break room',c:'#9aa3b5',x:526,y:340,w:190,h:208},
 {id:'server',n:'∞',name:'Server room',c:'#6f9fd8',x:726,y:340,w:224,h:208},
 {id:'hall',n:'',name:'Hallway',c:'#e2b23c',x:10,y:254,w:940,h:52,hidden:1}];
const DOORS=[[110,148],[300,344],[536,580],[812,856]];
function build(){
 g=world.getContext('2d');seed=11;R(0,0,WW,WH,'#0b0c10');
 // floors
 concrete(10,34,176,212);carpetTiles(196,34,320,212,'#4b5263');whiteTile(526,34,190,212);carpetTiles(726,34,224,212,'#2c3756');
 planks(10,254,940,52,['#c49a6c','#b98f62','#cfa576','#b48a5e'],'#8a6440');
 checker(10,340,176,64);carpet(10,404,176,144,'#3d6aa0');
 planks(196,340,320,208);carpetTiles(526,340,190,208,'#6a5644');raised(726,340,224,208);
 g.drawImage(S.rug(900,20,'#34456a','#25324e'),30,271);
 // walls
 face(10,0,176,'#2f4a5a');face(196,0,320,'brick');face(526,0,190,'mint');face(726,0,224,'stripe');
 face(10,306,176,'subway');face(196,306,320,'panel');face(526,306,190,'#8a6a2a');face(726,306,224,'steel');
 for(const[a,b]of DOORS){const w=b-a;R(a,306,w,34,'#0d0f15');planks(a+3,326,w-6,14,['#c49a6c','#b98f62','#cfa576'],'#8a6440');R(a+3,326,w-6,3,'rgba(0,0,0,.45)');R(a,306,3,34,'#8a8f9c');R(a+1,306,1,34,'#b4b9c4');R(b-3,306,3,34,'#6a6f7c');R(a,306,w,4,'#8a8f9c');R(a,306,w,1,'#b4b9c4');R(a+3,310,6,20,'#5a4a3a');R(a+4,311,4,18,'#7a6248');R(a+7,320,1,2,'#d9b23d');R(a,338,w,2,'#5a5f6c')}
 const segs=[[10,120,'w'],[120,164,'-'],[164,232,'w'],[232,492,'-'],[492,536,'w'],[536,592,'g'],[592,648,'-'],[648,706,'g'],[706,736,'w'],[736,846,'g'],[846,884,'-'],[884,940,'g'],[940,950,'w']];
 for(const[a,b,t]of segs){if(t==='w')cap(a,246,b-a,8);else if(t==='g'){R(a,246,b-a,8,'rgba(160,215,235,.32)');R(a,246,b-a,1,'#e6f6fc');R(a,249,b-a,2,'rgba(255,255,255,.3)');R(a,253,b-a,1,'#2a3a48');for(let i=a;i<b;i+=28)R(i,246,2,8,'#5a6a78');R(b-2,246,2,8,'#5a6a78')}else{R(a,246,2,8,'#5a6a78');R(b-2,246,2,8,'#5a6a78')}}
 vwall(0,0,WH);vwall(950,0,WH);for(const x of [186,516,716]){vwall(x,0,254);vwall(x,306,250)}cap(0,548,WW,8);
 // wall decor: top row
 const tvS=S.tvS(44,22);[['graph',0],['status',1],['ci',2]].forEach(([k,i])=>{const x=18+i*48;wallPut(tvS,x,7);screens.push([x+2,9,40,18,k])});wallPut(S.clock,164,12);
 wallPut(S.kanban,204,7);wallPut(S.window(50,20),302,9);wins.push([304,11,46,16]);wallPut(S.logo,360,8);lamps.push([394,18]);wallPut(S.whiteboard,432,8);wallPut(S.extinguisher,505,16);
 wallPut(S.tvS(56,22),534,7);screens.push([536,9,52,18,'ci']);wallPut(S.bugPoster,618,8);wallPut(S.window(46,20),650,9);wins.push([652,11,42,16]);
 wallPut(S.frame(18,16,'port'),736,9);wallPut(S.tv,762,7);screens.push([765,10,104,18,'diff']);wallPut(S.frame(22,16,'land'),886,9);wallPut(S.hang,920,4);
 // wall decor: bottom row
 wallPut(S.chalk,152,312);
 wallPut(S.wallShelf(56),204,312);wallPut(S.frame(22,16,'land'),268,314);wallPut(S.whiteboard,352,312);wallPut(S.hang,430,308);wallPut(S.clock,488,316);
 wallPut(S.shipIt,590,312);wallPut(S.tvS(40,22),640,311);screens.push([642,313,36,18,'game']);wallPut(S.frame(16,16,'port'),690,314);
 R(740,318,26,12,'#e2b23c');R(742,320,22,8,'#22252c');R(744,322,18,1,'#e2b23c');R(744,325,12,1,'#e2b23c');
 // queue spots by the coffee machine
 [392,420,448,476,504,532].forEach((y,i)=>{R(26,y-4,16,8,'#e2b23c');R(27,y-3,14,6,'#2a3a55');text(33,y-3,String(i+1),'#e2b23c')});
 // ===== Release ops =====
 put(S.filing,16,40);put(S.filing,36,40);
 deskSet(40,90,'back2',{w:56,chair:'#c75454'});deskSet(110,90,'back',{chair:'#c75454'});
 put(S.beacon,146,84,{base:118.5,leds:[[149,85,0,'#ff6a6a',2]]});put(S.mug,118,93,{base:118.3});
 put(S.plant(),156,36,{base:72});put(S.printer,156,170);put(S.barTable,40,176,{base:202});put(S.barStool,34,198);put(S.barStool,66,198);
 put(S.plant(),16,206,{base:242});put(S.trash,172,226);
 // ===== Engineering =====
 for(const px of [214,334]){deskSet(px,70,'back2');deskSet(px+50,70,'back2');deskSet(px,114,'dual');deskSet(px+50,114,'dual',{k:'code2',k2:'diff'});
  put(S.mug,px+4,73,{base:98.3});put(S.duck,px+90,117,{base:142.3});put(S.mug,px+6,117,{base:142.3})}
 put(S.rollBoard,214,182);put(S.desk(44),270,202,{base:230});put(S.monBack,282,203,{base:230.4});
 put(S.couchF(48,'#3e5a7a'),410,204);put(S.beanbag('#c75454'),462,170);put(S.cooler,500,104);put(S.plant(),486,210,{base:246});
 // ===== QA lab =====
 put(S.testBench(80),532,46,{base:72});put(S.laptop,540,40,{base:72.3,scr:[[542,41,12,6,'code']]});put(S.laptop,560,40,{base:72.3,scr:[[562,41,12,6,'device']]});
 put(S.testBench(80),622,46,{base:72});put(S.laptop,630,40,{base:72.3,scr:[[632,41,12,6,'ci']]});put(S.laptop,650,40,{base:72.3,scr:[[652,41,12,6,'phone']]});
 put(S.traffic,600,8,{base:8,leds:[[602,10,.1,'#ff5a5a',4],[602,17,.45,'#ffd34a',4],[602,24,.8,'#5fe07a',4]]});
 for(const x of [548,620])put(S.stand,x,118,{scr:[[x+3,121,16,11,'device'],[x+24,123,7,11,'phone'],[x+37,127,6,8,'phone']]});
 put(S.chargeCart,678,138);put(S.plant('#e8e2d4'),688,206,{base:242});put(S.trash,534,226);
 // ===== Code review (glass room) =====
 put(S.confTable(150),762,112,{base:146});
 for(const cx of [790,870,900])put(S.chair('#3a4a6a'),cx-7,108,{base:121});put(S.chair('#3a4a6a'),823,108,{base:121});
 put(S.laptopB,822,114,{base:146.5});for(const cx of [790,830,870])put(S.chair('#3a4a6a'),cx-7,150,{base:164});
 put(S.sideTable,898,198);put(S.plant(),736,40,{base:72});put(S.plant(),924,40,{base:72});put(S.plant(),736,204,{base:240});
 // ===== Hallway =====
 put(S.plant(),888,258,{base:294});put(S.hallBench,40,290,{base:306});put(S.plant(),918,258,{base:294});put(S.cooler,96,262,{base:294});
 // ===== Kitchen · queue =====
 put(S.kitchen,20,342,{base:370});put(S.coffee,24,322,{base:370.5});put(S.micro,52,332,{base:370.6});put(S.fridge,80,332,{base:372});
 put(S.barTable,72,394,{base:418});put(S.barStool,68,418);put(S.barStool,98,418);put(S.arcade,160,384);
 put(S.couchF(48),96,456);put(S.coffeeTable,106,486,{base:506});put(S.couchB(48),96,516);put(S.plant(),152,448,{base:484});put(S.cooler,164,500);
 // ===== Research library =====
 put(S.rug(150,64,'#2f6b3f','#1f4a2a'),300,410,{base:0});
 put(S.bookcase(62),206,350);put(S.bookcase(62),206,404);put(S.bookcase(62),206,458);
 put(S.readTable,312,434,{base:462});for(const cx of [330,372,414]){put(S.woodChair,cx,418,{base:436});put(S.woodChair,cx+16,462,{base:480})}
 put(S.armchair,450,372);put(S.floorLamp,480,358,{base:402});lamps.push([487,362]);put(S.globe,452,420);put(S.plant(),488,500);put(S.plant(),380,344,{base:380});put(S.beanbag('#7f6cc0'),280,508);
 lamps.push([333,436],[375,436],[417,436]);
 // ===== Break room =====
 put(S.arcade,600,346,{base:382});put(S.pingpong,584,410,{base:450});put(S.beanbag('#d9783a'),540,494);put(S.beanbag('#3f7fc0'),568,508);
 put(S.booth,682,346);put(S.booth,682,470);put(S.plant(),630,500,{base:536});
 // ===== Server room =====
 for(let r=0;r<2;r++)for(let c=0;c<8;c++){const x=736+c*26,y=354+r*74;const L=[];for(let k=0;k<8;k++)L.push([x+5+((k*7)%10),y+7+k*4.8,rnd(),k%5===0?'#e8c040':'#5fe07a']);put(S.rack,x,y,{leds:L})}
 for(let i=736;i<944;i+=8){R(i,412,4,3,'#e2b23c');R(i+4,412,4,3,'#22252c')}
 put(S.console,748,492,{scr:[[753,493,30,9,'status']]});put(S.ac,900,500);put(S.trash,800,524);
}
const SKY={day:['#78b8e8','#cde8f8'],dusk:['#d9784e','#f2be78'],night:['#0b1430','#1a2650']};
function drawSky(x,y,w,h){const[a,b]=SKY[tod],gr=G.createLinearGradient(0,y,0,y+h);gr.addColorStop(0,a);gr.addColorStop(1,b);G.fillStyle=gr;G.fillRect(x,y,w,h);g=G;if(tod==='night'){for(let i=0;i<6;i++)R(x+((i*37+x)%w),y+((i*23)%h),1,1,Math.sin(T*2+i)>.3?'#fff':'#7d88b8');R(x+w-10,y+3,4,4,'#f2ecd0')}else{const cx=x+((T*4+x)%(w+16))-12;R(cx,y+4,10,3,'rgba(255,255,255,.85)');R(cx+3,y+2,5,2,'rgba(255,255,255,.85)')}if(tod!=='night')R(x+4,y+h-5,w-8,5,'rgba(90,140,90,.6)')}
function drawScreen([x,y,w,h,k],i){g=G;R(x,y,w,h,'#0e1a22');const t=anim?T:0;
 if(k==='code'||k==='code2'){for(let r=1;r<h-1;r+=2){const L=((Math.sin(i*3.1+r*1.7+((t*1.4)|0))+1.4)*w/3.2)|0;R(x+1+(r%4===1?2:0),y+r,Math.min(L,w-3),1,r%6===1?'#e8c070':k==='code2'?'#9fd0ff':'#7fd3c6')}if(((t*2)|0)%2)R(x+3,y+h-3,2,1,'#fff')}
 else if(k==='list'){for(let r=1;r<h-1;r+=2)R(x+1,y+r,w-2,1,(r+((t*2)|0))%5?'#9bb3c9':'#f0b46a')}
 else if(k==='diff'){for(let r=1;r<h-1;r++){const c=(r+((t*.7)|0))%4===0?'#2f6a3f':(r+((t*.7)|0))%7===0?'#6a2f2f':'#15232b';R(x+1,y+r,w-2,1,c);R(x+3,y+r,((Math.sin(r*2.3)+1.3)*w/4)|0,1,c==='#15232b'?'#3a5260':shade(c,1.6))}R(x+w-28,y+1,26,3,'#d4a83a')}
 else if(k==='scope'){for(let c=0;c<w;c++)R(x+c,y+h/2+Math.sin(c*.7+t*6)*h*.35,1,1,'#9ff08a')}
 else if(k==='device'){const ph=((t*.6+i*.37)|0)%4;R(x,y,w,2,['#4f7fc0','#c05050','#3f8f6a','#c09a40'][ph]);R(x+1,y+4,w-2,1,'#cfd6dc');R(x+1,y+6,(w-2)*.6,1,'#cfd6dc');R(x+1,y+8,(w-2)*.4,1,'#cfd6dc');if(ph===2)R(x+w-4,y+h-3,3,2,'#7fe07f')}
 else if(k==='phone'){const ph=((t*.8+i*.53)|0)%3;R(x,y,w,h,['#1a2a3a','#2a1a3a','#1a3a2a'][ph]);R(x+1,y+2,w-2,1,'#cfd6dc');R(x+1,y+4,w-3,1,'#cfd6dc');R(x+2,y+h-2,w-4,1,'#7fd3c6')}
 else if(k==='graph'){for(let c=1;c<w-1;c++){const v=Math.sin(c/5+t*1.2)*.3+Math.sin(c/2.1+i)*.12;R(x+c,y+h/2-v*h,1,1,'#7fd3c6')}R(x+2,y+2,8,2,'#e8c070')}
 else if(k==='ci'){const n=Math.floor((w-2)/7);for(let r=0;r<3;r++)for(let c=0;c<n;c++){const run=r===0&&c===((t*1.5|0)%n);const col=run?(((t*4)|0)%2?'#e8c040':'#6a5a20'):((c*7+r*3+i)%9===0?'#c05050':'#3f9a5a');R(x+1+c*7,y+2+r*5,6,3,col)}}
 else if(k==='game'){const bx=x+2+((t*14)%(w-6)),by=y+2+Math.abs(Math.sin(t*2.3))*(h-6);R(x+1,y+h/2-3,1,6,'#e9ecef');R(x+w-2,y+h/2-2,1,6,'#e9ecef');R(bx,by,2,2,'#ffd34a');R(x+w/2,y+1,1,h-2,'#3a4a5a')}
 else if(k==='status'){R(x+2,y+2,3,3,Math.sin(t*3)>0?'#5fe07a':'#2a5a33');R(x+7,y+3,16,1,'#cfd6dc');R(x+7,y+5,10,1,'#7fd3c6')}}
const catState={x:50,y:480,i:0,nap:0,pts:[[84,500],[84,540],[150,540],[150,500],[84,500]]};
function stepCat(dt){const c=catState;if(c.nap>0){c.nap-=dt;return}const[tx2,ty2]=c.pts[c.i],dx=tx2-c.x,dy=ty2-c.y,d=Math.hypot(dx,dy);if(d<1){c.i=(c.i+1)%c.pts.length;if(c.i===0)c.nap=7}else{c.x+=dx/d*dt*16;c.y+=dy/d*dt*16}}

/* ---------- plugin renderer ---------- */
const players=[{c:7,role:'idle',bx:572,x:572,y:440,dir:'r',pp:1},{c:20,role:'idle',bx:670,x:670,y:440,dir:'l',pp:-1,long:1}];
function bake(){
  build();
  g=world.getContext('2d');
  for(const p of props.slice().sort((a,b)=>a.base-b.base)) g.drawImage(p.img,p.x-1,p.y-1);
}
let baked=false;
function draw(ctx,t,period,animate,dt){
  if(!baked){bake();baked=true}
  G=ctx;T=t;tod=period==='dawn'?'dusk':period;anim=animate;g=G;
  try {
  G.setTransform(1,0,0,1,0,0);G.imageSmoothingEnabled=false;
  G.drawImage(world,0,0);
  for(const w of wins){const[x,y,ww,hh]=w;drawSky(x,y,ww/2-1,hh/2-1);drawSky(x+ww/2+1,y,ww/2-1,hh/2-1);drawSky(x,y+hh/2+1,ww/2-1,hh/2-1);drawSky(x+ww/2+1,y+hh/2+1,ww/2-1,hh/2-1)}
  screens.forEach(drawScreen);
  for(const p of props){p.scr.forEach((sc,i)=>drawScreen(sc,i+p.x));for(const[x,y,ph,c,sz]of p.leds){g=G;const on=!anim||(sz?Math.sin(T*1.6+ph*6)>-.2:Math.sin(T*4+ph*20)>-.1);R(x,y,sz||2,sz||1,on?(c||'#5fe07a'):(sz?'#2a2d36':'#24352a'))}}
  // decorative break-room players and cat (not jobs)
  if(anim)stepCat(dt||0);
  const c=catState;G.drawImage(S.cat[c.nap>0||!anim?2:(((T*8)|0)%2)],Math.round(c.x)-8,Math.round(c.y)-10);
  for(const p of players){if(anim)p.x=p.bx+Math.sin(T*2.6+(p.pp>0?0:Math.PI))*2;const img=charSprite(p,p.dir,0,false,false),x=Math.round(p.x-8),y=Math.round(p.y-img.h);g=G;R(p.x-6,p.y-1,13,3,'rgba(0,0,0,.25)');G.drawImage(img,x-1,y-1);R(p.x+(p.pp>0?6:-9),y+13,4,4,'#c04040');R(p.x+(p.pp>0?7:-8),y+17,2,3,'#7a5236')}
  {const u=anim?(T*1.3)%2:.5,f=u<1?u:2-u,bx=592+f*60,arc=Math.sin(Math.PI*(u%1));g=G;R(bx,424,3,2,'rgba(0,0,0,.3)');R(bx,419-arc*12,2,2,'#ffffff')}
  if(tod!=='day'){
    G.fillStyle=tod==='night'?'rgba(10,16,44,.58)':'rgba(140,70,40,.18)';G.fillRect(0,0,WW,WH);
    G.globalCompositeOperation='lighter';const k=tod==='night'?1:.45;
    const glow=(x,y,r,col)=>{const gr=G.createRadialGradient(x,y,0,x,y,r);gr.addColorStop(0,col);gr.addColorStop(1,'rgba(0,0,0,0)');G.fillStyle=gr;G.fillRect(x-r,y-r,2*r,2*r)};
    for(const p of props)for(const s of p.scr)glow(s[0]+s[2]/2,s[1]+s[3]/2,Math.max(22,s[2]*1.8),`rgba(110,200,215,${.38*k})`);
    for(const s of screens)glow(s[0]+s[2]/2,s[1]+s[3],50,`rgba(90,190,160,${.15*k})`);
    for(const[x,y]of lamps)glow(x,y,34,`rgba(255,196,110,${.5*k})`);
    G.globalCompositeOperation='source-over';
  }
  } finally { G=null; g=null; }
}
return {W:WW,H:WH,draw};

})();

// 14 × 24 pixel workers rendered as merged SVG runs so they stay crisp and clickable.
const PO_FRONT=["....hhhhhh....","..hhhhhhhhhh..",".hhhhhhhhhhhh.",".hhhhhhhhhhhh.","hhhhsssssshhhh","hhhssssssssshh","hhsssssssssshh","hhsssesssesshh","hhsssesssesshh",".hssssssssssh.",".hsSssmmssSsh.","..ssssssssss..","...SSssssSS...",".....ssss.....","...tttttttt...","..tttttttttt..",".tTttttttttTt.",".tTttttttttTt.",".sTttttttttTs.","..PppppppppP..","..pppPPPPppp.."];
const PO_BACK=["....hhhhhh....","..hhhhhhhhhh..",".hhhhhhhhhhhh.",".hhhhhhhhhhhh.","hhhhhhhhhhhhhh","hhhhhhhhhhhhhh","hhhhhhhhhhhhhh","hhHhhhhhhhhHhh","hhHhhhhhhhhHhh",".hHhhhhhhhhHh.",".hhHhhhhhhHhh.","..hhhhhhhhhh..","...SSssssSS...",".....ssss.....","...tttttttt...","..tttttttttt..",".tTttttttttTt.",".tTttttttttTt.",".sTttttttttTs.","..PppppppppP..","..pppPPPPppp.."];
const PO_SIDE=[".....hhhhh....","...hhhhhhhhh..","..hhhhhhhhhhh.","..hhhhhhhhhhh.",".hhhhhhhssssh.",".hhhhhhsssssss",".hhhhhssssssss",".hhHhhssssesss",".hhHhhssssesss","..hhhsssssssss","..hhssssssmss.","...ssssssssss.","....SSsssss...","......ssss....",".....tttttt...","....tttttttt..","....ttTttttt..","....ttTttttt..","....ttsttttt..","....PppppppP..",".....pppppp..."];
const PO_LEGS={f0:["..ppp....ppp..","..ppp....ppp..","..kkk....kkk.."],f1:["..ppp....ppp..","..ppp....kkk..","..kkk........."],f2:["..ppp....ppp..","..kkk....ppp..",".........kkk.."],
  s0:[".....pp..pp...",".....pp..pp...",".....kkk.kkk.."],s1:["....pp....pp..","...pp......pp.","...kkk.....kkk"],s2:[".....pppp.....",".....pppp.....",".....kkkk....."]};
const PO_HAIR=[['#3b2a24','#24180f'],['#7a4a2c','#553220'],['#1e2030','#0f1018'],['#d8a85a','#a87a38'],['#a83e2e','#7a2a1e'],['#e2dccc','#b9b1a0'],['#2a3a6a','#1a2448']];
const PO_SKIN=[['#f4d2ac','#dcae86'],['#e0ae84','#c08a60'],['#b47a56','#946040'],['#7e5238','#5e3c28']];
const poRuns = new Map();
function poSeed(id) { let seed = 0; for (const c of String(id)) seed = (seed * 31 + c.charCodeAt(0)) >>> 0; return seed; }
function poShade(c, f) { const n = parseInt(c.slice(1), 16), q = v => Math.max(0, Math.min(255, Math.round(v * f))).toString(16).padStart(2, '0'); return '#' + q(n >> 16) + q((n >> 8) & 255) + q(n & 255); }
// Returns [x, y, width, colour] runs. Feet sit on y=0 (standing) or the seat (seated).
function workerRuns(seed, shirt, dir, step, mode, chosen) {
  const key = [seed % PO_HAIR.length, (seed >>> 3) % PO_SKIN.length, seed % 3 === 0, shirt, dir, step, mode, chosen].join('|');
  if (poRuns.has(key)) return poRuns.get(key);
  const side = dir === 'left' || dir === 'right', seated = mode === 'chair';
  let rows = (dir === 'up' ? PO_BACK : side ? PO_SIDE : PO_FRONT).slice();
  if (!seated) rows = rows.concat(PO_LEGS[(side ? 's' : 'f') + step]);
  const n = rows.length, top = seated ? 2 - n : -n;
  const keep = mode === 'behind' ? n - 3 : n; // the desk hides the legs
  const [hair, hairDark] = PO_HAIR[seed % PO_HAIR.length], [skin, skinDark] = PO_SKIN[(seed >>> 3) % PO_SKIN.length];
  const pal = {h:hair,H:hairDark,s:skin,S:skinDark,e:'#1b1c26',m:'#a8524a',t:shirt,T:poShade(shirt,.74),p:'#3b4560',P:'#2c3448',k:'#1e1f27'};
  const long = seed % 3 === 0, grid = [];
  for (let j = 0; j < keep; j++) {
    const row = [];
    for (let i = 0; i < 14; i++) {
      const src = dir === 'left' ? 13 - i : i;
      let ch = rows[j][src];
      if (ch === '.' && long && !side && j >= 8 && j <= 14 && (src === 0 || src === 13)) ch = 'H';
      row.push(ch === '.' ? null : pal[ch]);
    }
    grid.push(row);
  }
  const at = (i, j) => j >= 0 && j < keep && i >= 0 && i < 14 && grid[j][i];
  const ink = chosen ? '#ffffff' : '#12131b', runs = [];
  for (let j = -1; j <= keep; j++) {
    if (j === keep && mode === 'behind') break;
    let run = null;
    for (let i = -1; i <= 14; i++) {
      const c = at(i, j) || (at(i-1, j) || at(i+1, j) || at(i, j-1) || at(i, j+1) ? ink : null);
      if (run && run[3] === c) { run[2]++; continue; }
      if (run && run[3]) runs.push(run);
      run = [i - 7, top + j, 1, c];
    }
    if (run && run[3]) runs.push(run);
  }
  poRuns.set(key, runs);
  return runs;
}
const WorkerPixels = memo(function WorkerPixels({seed, shirt, facing, step, mode, chosen}) {
  return workerRuns(seed, shirt, facing, step, mode, chosen).map(([rx, ry, w, c], i) => rect(rx, ry, w, 1, c, { key: i }));
});
function Sprite({ j, dept, x, y, seat, dir, chosen, moving, index, choose }) {
  const prev = useRef([x, y, dept, seat]),
    [route, setRoute] = useState(null),
    [pose, setPose] = useState(null);
  useLayoutEffect(() => {
    const [a, b, oldDept, oldSeat] = prev.current;
    prev.current = [x, y, dept, seat];
    if (a === x && b === y) return;
    if (!moving || window.matchMedia('(prefers-reduced-motion: reduce)').matches) { setRoute(null); setPose(null); return; }
    const points = walkRoute(ROOMS[oldDept], {x:a, y:b, seat:oldSeat}, ROOMS[dept], {x, y, seat});
    const distance = points.slice(1).reduce((sum, v, i) => sum + Math.hypot(v[0]-points[i][0], v[1]-points[i][1]), 0);
    setRoute({points, distance, duration: Math.min(4.5, Math.max(.3, distance / 170))});
  }, [x, y, dept]);
  useLayoutEffect(() => { if (!moving) { setRoute(null); setPose(null); } }, [moving]);
  useLayoutEffect(() => {
    if (!route || !moving) return;
    let frameId, start = performance.now();
    function tick(now) {
      const fraction = Math.min(1, (now - start) / (route.duration * 1000));
      let left = route.distance * fraction, point = route.points[0], facing = 'down';
      for (let i = 1; i < route.points.length; i++) {
        const next = route.points[i], dx = next[0]-point[0], dy = next[1]-point[1], len = Math.hypot(dx, dy);
        if (!len) { point = next; continue; }
        facing = Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? 'right' : 'left') : (dy > 0 ? 'down' : 'up');
        if (left <= len) { point = [point[0]+dx*left/len, point[1]+dy*left/len]; break; }
        left -= len; point = next;
      }
      if (fraction >= 1) { setPose(null); setRoute(null); return; }
      setPose({dx: point[0]-x, dy: point[1]-y, dir: facing, frame: Math.max(0, Math.floor((now-start)/130)) % 4});
      frameId = requestAnimationFrame(tick);
    }
    frameId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frameId);
  }, [route, x, y]);
  const seed = poSeed(j.id), room = ROOMS[dept];
  const mode = pose ? 'walk' : seat, facing = pose ? pose.dir : dir;
  const step = pose ? [1,0,2,0][pose.frame] : 0;
  const skin = PO_SKIN[(seed >>> 3) % PO_SKIN.length][0];
  const key = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choose(); } };
  return h('g', { transform: `translate(${x} ${y})` },
    h('g', { className: route && moving ? 'po-walk' : '', transform: pose ? `translate(${pose.dx} ${pose.dy})` : undefined, 'data-facing': pose?.dir, 'data-walk-frame': pose?.frame },
      h('g', { className: 'po-worker', role: 'button', tabIndex: 0, 'aria-pressed': chosen, 'aria-label': 'Inspect ' + j.id + ' · ' + j.title, onClick: choose, onKeyDown: key },
        h('title', null, `${j.role || j.department} · ${j.title} · ${label(j.state)}${j.step ? ' · ' + label(j.step) : ''}`),
        rect(-10, -27, 20, 30, 'transparent', { className: 'hit' }),
        mode !== 'behind' && mode !== 'chair' && h('ellipse', { cx: 0, cy: 0, rx: 7, ry: 2, fill: '#000', opacity: .25 }),
        h('g', { 'data-sprite': j.id, className: moving ? 'po-moving' : '', style: { animationDelay: `-${index * .17}s` }, shapeRendering: 'crispEdges' },
          h(WorkerPixels, {seed, shirt:room.colour, facing, step, mode, chosen}),
          mode === 'behind' && h('g', { className: moving ? 'po-hand' : '' }, rect(-6, -4, 2, 1, skin), rect(4, -4, 2, 1, skin)),
          room.id === 'lounge' && !pose && h('g', { className: 'po-lounge-life' }, rect(5, -9, 3, 4, '#eeeae0'), rect(5, -9, 3, 1, '#ffffff')),
        ),
      ),
    ),
  );
}

// Canvas paints the building (office-art.js); the SVG overlay holds every interactive element.
function OfficeCanvas({ period, moving }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const ctx = ref.current?.getContext('2d');
    if (!ctx) return;
    let id = 0, start = performance.now(), last = start, painted = 0, visible = false, cssVisible = false, stopped = false;
    const paint = (now) => {
      id = 0;
      if (stopped || !visible || !cssVisible || document.hidden) return;
      if (now - painted >= 33 || !painted) {
        OFFICE_ART.draw(ctx, (now - start) / 1000, period, moving, Math.min(.1, (now - last) / 1000));
        last = now; painted = now;
      }
      if (moving) id = requestAnimationFrame(paint);
    };
    const update = () => {
      cancelAnimationFrame(id); id = 0;
      cssVisible = visible && !document.hidden && getComputedStyle(ctx.canvas).visibility !== 'hidden';
      if (cssVisible) { painted = 0; last = performance.now(); paint(last); }
    };
    // IntersectionObserver does not report visibility:hidden. Poll only while intersecting.
    const visibilityTimer = setInterval(() => {
      if (visible && !document.hidden && (getComputedStyle(ctx.canvas).visibility !== 'hidden') !== cssVisible) update();
    }, 500);
    const observer = new IntersectionObserver(entries => { visible = entries[0].isIntersecting; update(); });
    observer.observe(ref.current);
    document.addEventListener('visibilitychange', update);
    return () => { stopped = true; clearInterval(visibilityTimer); cancelAnimationFrame(id); observer.disconnect(); document.removeEventListener('visibilitychange', update); };
  }, [period, moving]);
  return h('canvas', { ref, className: 'po-world', width: WORLD_W, height: WORLD_H, 'aria-hidden': true });
}
function FloorMap({data, dept, chooseRoom, selected, select, zoom, deck, moving, clock}) {
  const placements = [];
  const wrap = useRef(null), stage = useRef(null), drag = useRef(null), dragged = useRef(false), [mapWidth, setMapWidth] = useState(WORLD_W);
  useLayoutEffect(() => { const obs = new ResizeObserver(entries => setMapWidth(entries[0].contentRect.width)); obs.observe(wrap.current); return () => obs.disconnect(); }, []);
  useLayoutEffect(() => {
    const el = stage.current, limits = [];
    for (let p = el.parentElement; p && p !== document.documentElement; p = p.parentElement) {
      if (/^(auto|scroll|hidden|clip)$/.test(getComputedStyle(p).overflowY)) limits.push(p);
    }
    const fit = () => {
      // Measure from the unscrolled layout so scrolling the page never enlarges the map.
      let top = el.getBoundingClientRect().top, room = Infinity;
      for (const pane of limits) {
        top += pane.scrollTop;
        room = Math.min(room, pane.getBoundingClientRect().top + pane.clientTop + pane.clientHeight - top);
      }
      room = Math.min(room, window.innerHeight - top - (limits.includes(document.scrollingElement) ? 0 : window.scrollY));
      el.style.setProperty('--floor-fit-height', Math.max(120, Math.floor(room) - 12) + 'px');
    };
    fit();
    const observer = new ResizeObserver(fit);
    for (const node of [...limits, el.parentElement.previousElementSibling, el.closest('.po')?.querySelector('.po-head')]) if (node) observer.observe(node);
    window.addEventListener('resize', fit);
    return () => { observer.disconnect(); window.removeEventListener('resize', fit); };
  }, []);
  ROOMS.forEach((room, i) => {
    const cap = room.desks.length, jobs = room.id === 'lounge' ? data.waiting : data.active.filter(j => roomFor(j) === room);
    if (!cap) return;
    [...jobs].sort((a, b) => a.id.localeCompare(b.id)).slice(deck * cap, deck * cap + cap)
      .forEach((j, n) => placements.push({j, dept: i, ...room.desks[n]}));
  });
  const hour = clock.getHours(), period = hour < 6 || hour >= 21 ? 'night' : hour < 9 ? 'dawn' : hour < 18 ? 'day' : 'dusk';
  const k = mapWidth / WORLD_W;
  const bubbles = placements.map((v, i) => {
    const head = v.y - (v.seat === 'chair' ? 20 : 25);
    const crowded = placements.some((p, n) => n !== i && Math.abs(p.x - v.x) * k < 125 && Math.abs(p.y - v.y) * k < 30);
    const text = label(v.j.state) + (v.j.step && v.j.step !== v.j.state ? ' · ' + label(v.j.step) : '');
    return h('button', {key: v.j.id, type: 'button', className: 'po-bubble' + (crowded ? ' crowded' : ''), title: text, 'aria-label': `Status ${v.j.id}: ${text}`,
      style: {left: `${v.x / WORLD_W * 100}%`, top: `${head / WORLD_H * 100}%`, transform: `translate(${v.x < 90 ? '-14px' : v.x > WORLD_W - 90 ? 'calc(-100% + 14px)' : '-50%'},calc(-100% - 2px))`, '--room': ROOMS[v.dept].colour}, onClick: () => select(v.j)},
      h('span', {className: 'po-bubble-dot'}, '•'), h('span', {className: 'po-bubble-text'}, text));
  });
  // Drag to pan when the floor is wider than the frame; a short press still clicks.
  const down = (e) => { const s = stage.current; if (!s || e.button !== 0 || s.scrollWidth <= s.clientWidth + 1 && s.scrollHeight <= s.clientHeight + 1) return; drag.current = {x: e.clientX, y: e.clientY, l: s.scrollLeft, t: s.scrollTop, on: false}; };
  const move = (e) => { const d = drag.current, s = stage.current; if (!d) return; const dx = e.clientX - d.x, dy = e.clientY - d.y; if (!d.on && Math.hypot(dx, dy) < 5) return; d.on = true; s.scrollLeft = d.l - dx; s.scrollTop = d.t - dy; };
  const up = () => { if (drag.current?.on) { dragged.current = true; setTimeout(() => { dragged.current = false; }, 0); } drag.current = null; };
  return h('div', {className: 'po-stage', ref: stage, onPointerDown: down, onPointerMove: move, onPointerUp: up, onPointerLeave: () => { drag.current = null; }, onClickCapture: (e) => { if (dragged.current) { e.preventDefault(); e.stopPropagation(); } }},
    h('div', {className: 'po-canvas' + (zoom ? ' zoom' : '')}, h('div', {className: 'po-map-wrap', ref: wrap},
      h(OfficeCanvas, {period, moving}),
      h('svg', {'data-office-map': '', className: 'po-overlay po-light-' + period, viewBox: `0 0 ${WORLD_W} ${WORLD_H}`, role: 'group', 'aria-label': 'Signal House interactive floor plan'},
        h('title', null, 'Signal House. Server LEDs, the cat and the break-room players are decorative, not telemetry.'),
        ROOMS.map((room, i) => { const {x, y, w, h: height} = room.rect, tw = room.label.length * 5.6 + 12; return h('g', {key: room.id},
          rect(x, y, w, height, 'transparent', {onClick: () => chooseRoom(i), cursor: 'pointer', 'aria-hidden': true}),
          h('g', {pointerEvents: 'none'}, rect(x + 4, y + height - 17, tw, 13, '#0e0f16', {rx: 2, opacity: .82}), rect(x + 8, y + height - 13, 3, 5, room.colour),
            h('text', {x: x + 15, y: y + height - 7.5, fill: '#f1ead8', className: 'po-maplabel'}, room.label.toUpperCase())),
          dept === i && h('rect', {x: x + 1, y: y + 1, width: w - 2, height: height - 2, fill: 'none', stroke: room.colour, strokeWidth: 2, pointerEvents: 'none'})); }),
        placements.map((v, i) => h(Sprite, {...v, key: v.j.id, index: i, chosen: selected === v.j.id, moving, choose: () => select(v.j)})),
      ),
      bubbles)));
}

function Inspector({j,dept,demo,groups,available,instance,openLog,close}) {
  const focusTarget = useRef(null);
  useLayoutEffect(() => { focusTarget.current?.focus(); }, [j?.id, dept]);
  const room=ROOMS[dept];
  const fields=j ? [['Room',room?.name],['Project',j.project],['Role',j.role],['State',label(j.state)],['Step',label(j.step)],['Round',j.round ?? '—'],['Model · assigned',j.model || 'Not recorded'],['Harness',j.harness || 'Not recorded']] : [];
  let seed=0; for(const c of (j?.id||'')) seed=(seed*31+c.charCodeAt(0))>>>0;
  const hair=['#674443','#3d3f49','#a56b48','#d8b18b'][seed%4],skin=['#e5b992','#c9926f','#ad7c63','#f0cba1'][(seed>>>3)%4];
  return h('aside',{className:'po-detail','aria-label':'Inspector'},
    button('Close inspector',close,{className:'po-btn po-close-inspector',ref:focusTarget}),
    h('div',{className:'po-inspector-head'},
      j && h('svg',{className:'po-portrait',viewBox:'0 0 16 16','aria-hidden':true},rect(3,2,10,7,hair),rect(4,5,8,6,skin),rect(3,3,9,3,hair),rect(2,11,12,5,room?.colour||'#d8a66f'),rect(5,7,1,1,'#30303c'),rect(10,7,1,1,'#30303c')),
      h('div',null,h('div',{className:'po-meta'},j ? (demo?'Sample assignment':'Assignment') : 'Room / '+(room?.name||'')),h('h2',null,j ? j.title : room?.title),j && h('span',{className:'po-state-chip','data-state':j.state},label(j.state)))),
    !j && h('p',{className:'po-desc'},room?.blurb),
    !j && room?.id==='server' && h('p',null,'Instance status: ',demo?'Sample':(instance?.status || 'unknown')),
    !j && room?.id!=='server' && h('p',{className:'po-desc'},available ? `${groups[dept]?.length || 0} ${room?.id==='lounge'?'waiting':'occupants'}` : 'Occupancy unavailable'),
    !j && groups[dept]?.map(v=>h('div',{key:v.id,className:'po-event'},v.title)),
    j && h('dl',null,fields.flatMap(([k,v])=>[h('dt',{key:k},k),h('dd',{key:k+'v'},v ?? '—')])),
    j && h('div',{className:'po-meta'},'Recorded events'),
    j && (j.events||[]).map((e,i)=>h('div',{key:i,className:'po-event'},h('time',null,demo?'Sample':when(e.ts)),label(e.kind))),
    j && !(j.events||[]).length && h('small',null,'No events recorded.'),
    j && button('Open logs',openLog,{className:'po-btn po-open-logs'})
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
    [rawDeck, setDeck] = useState(0),
    [ambient, setAmbient] = useState(true),
    [reduced, setReduced] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches),
    [clock, setClock] = useState(() => new Date(window.__poNow || Date.now()));
  useLayoutEffect(()=>{const q=window.matchMedia('(prefers-reduced-motion: reduce)');const update=()=>setReduced(q.matches);q.addEventListener('change',update);return ()=>q.removeEventListener('change',update)},[]);
  const returnFocus = useRef(null);
  useLayoutEffect(() => {
    const t = setInterval(() => setClock(new Date(window.__poNow || Date.now())), 60000);
    return () => clearInterval(t);
  }, []);
  useLayoutEffect(() => {
    const key = e => { if (e.key === 'Escape' && !opened && (selected || dept !== null)) { setSelected(null); setDept(null); returnFocus.current?.focus(); } };
    window.addEventListener('keydown',key); return () => window.removeEventListener('keydown',key);
  }, [opened,selected,dept]);
  const data = demo ? samples(phase) : live,
    empty = { active: [], waiting: [], recent: [] },
    d = data || empty;
  const available = !!data && (demo || live?.instance?.status !== 'not-detected');
  const groups = ROOMS.map((room) =>
      (room.id === 'lounge' ? d.waiting : d.active.filter((j) => roomFor(j) === room))
        .slice().sort((a, b) => a.id.localeCompare(b.id)),
    ),
    cap = (i) => Math.max(1, ROOMS[i].desks.length),
    pages = Math.max(1, ...groups.map((g, i) => Math.ceil(g.length / cap(i)))),
    deck = Math.min(rawDeck, pages - 1);
  const all = [...d.active, ...d.waiting, ...d.recent],
    job = all.find((j) => j.id === selected),
    room = job ? ROOMS.indexOf(roomFor(job)) : dept;
  function select(j) {
    returnFocus.current = document.activeElement;
    setSelected(j.id);
    const i = ROOMS.indexOf(roomFor(j));
    setDept(i);
    const n = groups[i]?.findIndex((v) => v.id === j.id);
    if (n >= 0) setDeck(Math.floor(n / cap(i)));
  }
  function chooseRoom(i) {
    returnFocus.current = document.activeElement;
    setDept(i);
    setSelected(null);
  }
  function mode(v) {
    openLog(null);
    setDemo(v);
    phaseTo(0);
    setDept(null);
    setSelected(null);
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
    { className: "po", 'data-ambient':ambient && !reduced?'playing':'paused' },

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
            h('span',{className:'po-tag'},`Local time · ${clock.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})} · ${clock.getHours()<6||clock.getHours()>=21?'night':clock.getHours()<9?'dawn':clock.getHours()<18?'day':'dusk'}`),
            button(reduced?'Motion reduced':ambient?'Pause ambient':'Play ambient',()=>setAmbient(!ambient),{disabled:reduced,'aria-pressed':ambient&&!reduced}),
            button(zoom ? "Fit floor" : "Zoom in", () => setZoom(!zoom)),
          ),
        ),
        h('div',{className:'po-floor-layout'},h(FloorMap, {
          data: d,
          dept: room,
          selected,
          select,
          chooseRoom,
          zoom,
          deck,
          clock,
          moving: ambient && !reduced && (demo || (!stale && live?.instance?.status === "running")),
        }), (selected || dept !== null) && h(Inspector,{j:job,dept:room,demo,groups,available,instance:d.instance,openLog:()=>openLog(job),close:()=>{setSelected(null);setDept(null);returnFocus.current?.focus();}})),
        h('p',{className:'po-floor-caption'},demo ? 'Screens, lights and break-room figures are decorative. Workers and badges are sample assignments.' : 'Screens, lights and break-room figures are decorative. Workers and badges come from the ledger.'),
        h(
          "div",
          { className: "po-index" },
          ROOMS.map(({name}, i) =>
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
                    available ? groups[i].length : "—",
                  ),
                  data && groups[i].length > cap(i) && h('small',{className:'po-extra'},`+${groups[i].length - Math.min(cap(i),Math.max(0,groups[i].length-deck*cap(i)))} more`),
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
            !available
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
              ? button("Next handoff →", (e) => {
                  returnFocus.current = e.currentTarget;
                  phaseTo((phase + 1) % 3);
                  setSelected("demo-build");
                  setDeck(0);
                })
              : !d.active.length &&
                  button("Preview a shift →", () => mode(true)),
          ),
        ),
      ),
      h('div',{className:'po-dossier'},...['active','waiting','recent'].map(t=>
        h('section',{key:t,className:'po-roster-card'},
          h('h2',null,{active:'On the floor',waiting:'Waiting',recent:'Recent jobs'}[t],h('span',null,available ? d[t].length : '—',available && d[t+'_more']?'+':'')),
          h('div',{className:'po-list'},available && d[t].length ? d[t].map(j=>button(
            h('span',null,h('b',null,j.title),h('small',null,(j.role||j.department)+' · '+label(j.state))),
            ()=>select(j),{className:'po-row',key:j.id,'aria-pressed':selected===j.id})) :
            h('p',{className:'po-msg'},!available?'Occupancy unavailable.':{active:'No occupied desks.',waiting:'No jobs waiting.',recent:'No recent jobs in this view.'}[t])),
          d[t+'_more'] && h('small',null,'Showing ',d[t].length,' jobs.')
        )))
    ),
  );
}

let officeMountSequence = 0;
function Office({ ctx, connection, profile, inst, online, onFloorFault }) {
  const [mount] = useState(() => ++officeMountSequence);
  const instance = typeof inst?.key === 'string' && inst.key && inst.key !== 'none' ? inst.key : null;
  const enabled = !!instance && online && connection != null;
  const same = () =>
    enabled &&
    connection === host.state.connectionId.get() &&
    profile === host.state.profile.get();
  const q = useQuery({
    queryKey: [ID, 'house-floor', connection, profile, instance, mount, online],
    enabled,
    queryFn: async () => {
      if (!same()) throw Error("Connection changed");
      const d = await ctx.rest("/floor?" + new URLSearchParams({instance}), { timeoutMs: 8000 });
      if (
        !same() || d?.instance?.key !== instance ||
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
  useLayoutEffect(()=>{ if (q.isError) onFloorFault(true); else if (q.isSuccess) onFloorFault(false); },[q.isError, q.isSuccess, onFloorFault]);
  return h(House, {
    key: JSON.stringify([instance, enabled, q.isError]),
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
    live: enabled && !q.isError && q.data?.instance?.key === instance ? q.data : online && inst?.key === 'none' ? {instance:inst,active:[],waiting:[],recent:[]} : null,
    stale: (!enabled && inst?.key !== 'none') || !online || q.isError,
    refresh: () => { if (enabled) q.refetch(); },
    busy: q.isFetching,
    connected: enabled,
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
 const status=card.state==='open'?'Needs approval':card.state==='consumed'?(card.action==='approve'?'Approved':card.action==='deny'?'Denied':'Outcome unverified'):label(card.state);
 const candidates=candidateRows(card.cands);
 return h('article',{className:'pb-sheet'},
  h('header',{className:'pb-header'},h('div',{className:'pb-byline'},h('span',null,card.project),h('span',{className:'pb-id'},card.aid),h('span',{className:'pb-status'},status)),h('h3',null,card.title)),
  h('div',{className:'pb-body'},briefFields(card).map((f,i)=>h('section',{key:i,className:'pb-field','data-field':f.name},f.name&&h('h4',null,names[f.name]),h('div',{className:'pb-prose'},briefMarkdown(f.lines.join('\n')))))),
  candidates.length>0&&h('section',{className:'pb-candidates'},h('h4',null,'Candidate scope'),candidates.map(([j,sha])=>h('div',{key:j},h('code',null,j),h('code',null,sha||'No candidate recorded')))),
  h('details',{className:'pb-source'},h('summary',null,'View original Markdown'),h('pre',null,card.body)),
  children&&h('div',{className:'pb-footer'},children));
}

const activeStates = [
    "preparing",
    "implementing",
    "validating",
    "repairing",
    "publishing",
  ],
  waitingStates = ["queued", "waiting_quota"];
const relativeTime = (t) => {
  if (!t || !Number.isFinite(Number(t))) return '—';
  const seconds = Math.max(0, Math.floor(Date.now()/1000-Number(t)));
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return Math.floor(seconds/60)+'m ago';
  if (seconds < 86400) return Math.floor(seconds/3600)+'h ago';
  return Math.floor(seconds/86400)+'d ago';
};
const toDate = (t) =>
  t
    ? new Date(t * 1000).toLocaleString([], {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
const btn = (text, fn, props = {}) =>
  button(text, fn, { className: "pc-btn", ...props });
const meta = (t) => h("span", { className: "pc-kicker" }, t);
const chip = (s) =>
  h(
    "span",
    { className: "pc-chip", "data-active": activeStates.includes(s), "data-state": s },
    label(s),
  );
const field = (name, node) => h("label", { className: "pc-field" }, name, node);
const opt = (value, text) => h("option", { value, key: value }, text);
function safeRest(ctx, connection, profile) {
  return async (path, opts = {}) => {
    const current = () =>
      connection != null &&
      host.state.connectionId.get() === connection &&
      host.state.profile.get() === profile;
    if (!current()) throw Error("Connection changed");
    const out = await ctx.rest(path, { timeoutMs: 24000, ...opts });
    if (!current()) throw Error("Connection changed");
    return out;
  };
}
function readDiagnostic(err, profile, path = '/console') {
  const text = String(err?.message ?? err ?? "");
  const code = Number(
    err?.status ??
      err?.statusCode ??
      err?.response?.status ??
      text.match(/\b([45]\d\d)\b/)?.[1],
  );
  const detail =
    Number.isInteger(code) && code >= 400 && code < 600
      ? "HTTP " +
        code +
        " · " +
        ({
          401: "Plugin request not authenticated",
          403: "Plugin access denied",
          404: "Console route not found for this profile",
          503: "Console service unavailable",
        }[code] || "Gateway returned an error")
      : /not enabled|disabled in this profile/i.test(text)
        ? "Plugin disabled in this profile"
        : /forbidden|permission|denied/i.test(text)
          ? "Plugin access denied"
          : /not found/i.test(text)
            ? "Console route not found"
            : /unauthorized|unauthenticated/i.test(text)
              ? "Plugin request not authenticated"
              : /timeout|timed out|abort/i.test(text)
                ? "Request timed out"
                : /bridge unavailable|ctx.rest is not a function/i.test(text)
                  ? "Plugin REST bridge unavailable"
                  : /connection changed/i.test(text)
                    ? "Desktop connection changed during request"
                    : /non-json|unexpected token|json parse|invalid json/i.test(
                          text,
                        )
                      ? "Gateway returned non-JSON"
                      : /Console unavailable/i.test(text)
                        ? "Unexpected console response format"
                        : /fetch|network|refused/i.test(text)
                          ? "Plugin HTTP transport failed"
                          : "Plugin request failed; Desktop supplied no recognized status";
  return (
    "Proctor diagnostic: " +
    detail +
    " · profile " +
    (typeof profile === "string" && /^[a-zA-Z0-9_.-]{1,64}$/.test(profile)
      ? profile
      : "unspecified") +
    " · GET " + path
  );
}

function RunsView({ sel, projects, say, setForm, form, inspect, setState, pageTo, setTerm, data, project, state, term, debouncedTerm, id, rest, body, writable, rows, scope, done, inst, pages, choose }) {
  const setFilter = s => {setState(s);pageTo([]);inspect(null);};
  const counts = Object.keys(data.states || {}).sort().map(s => [s, (sel ? sel.states?.[s] : data.states[s]) || 0]);
  const search = value => {setTerm(value);pageTo([]);inspect(null);};
  return h('section', {className:'pc-runs'},
    h('div',{className:'pc-headrow'},h('div',null,meta(sel ? 'PROJECT / '+sel.id : 'ALL PROJECTS'),h('h2',null,sel?.name || 'Run ledger')),
      btn('New run',()=>{say('');setForm(!form);inspect(null);},{className:'pc-btn pc-primary',disabled:!projects.some(v=>v.enabled&&v.registered)})),
    sel && h('p',{className:'pc-sub'},sel.registered ? h('span',null,'Configured, not proof of which model ran: ',[sel.branch,sel.harness,sel.task_model||sel.model,...(sel.roles||[])].filter(Boolean).join(' · '),sel.checks?.length ? ' | Checks: '+sel.checks.join(', ') : '') : 'Configuration unavailable'),
    form && h(Intake,{projects,project,body,writable,rest,close:()=>setForm(false),done,unit:inst.unit}),
    !id && h('div',{className:'pc-toolbar'},
      h('div',{className:'pc-filter'},field('Project',h('select',{value:project,onChange:e=>choose(e.target.value)},opt('','All projects'),...projects.map(v=>opt(v.id,v.id)))),
        field('Find a run',h('span',{className:'pc-search'},h('span',{'aria-hidden':true},'⌕'),h('input',{type:'search',maxLength:120,placeholder:'Title or run ID',value:term,onChange:e=>search(e.target.value)}),term && btn('Clear',()=>search(''),{className:'pc-search-clear','aria-label':'Clear search'})))),
      h('div',{className:'pc-state-filters','aria-label':'Filter by state'},btn('Every state',()=>setFilter(''),{'aria-pressed':state==='',className:'pc-state-filter'}),...counts.map(([s,n])=>btn(label(s)+' · '+n,()=>setFilter(s),{key:s,'aria-pressed':state===s,'data-state':s,className:'pc-state-filter'})))),
    id ? h(Dossier,{key:id,id,rest,body,writable:writable&&!rows.isError,scope,back:()=>inspect(null),done}) :
      h('div',null,
        rows.isError && h('div',{role:'alert',className:'pc-note'},rows.data && h('strong',{className:'pc-stale'},'Stale data · '),readDiagnostic(rows.error,scope[1],'/runs'),' ',btn('Retry',()=>rows.refetch())),
        rows.isError&&!rows.data ? null : rows.isFetching&&!rows.data ? h('div',{role:'status',className:'pc-loading'},'Reading runs…',h('div',{'aria-hidden':true},h('i'),h('i'),h('i'))) : !(rows.data?.rows||[]).length ? h('p',{className:'pc-empty'},'No runs match this view. Try another project or clear the filters.') :
        h('div',{className:'pc-ledger'},
          h('div',{className:'pc-ledger-head','aria-hidden':true},...['Run / ID','Project','Role','State','Model / harness','Round','Created'].map(x=>h('span',{key:x},x))),
          ...rows.data.rows.map(r=>btn(h('span',{className:'pc-runline'},
            h('span',{className:'pc-run-title'},h('strong',null,r.title||r.id),h('small',null,r.id)),
            h('span',{className:'pc-cell','data-label':'Project'},r.project||'—'),h('span',{className:'pc-cell','data-label':'Role'},r.role||'—'),
            chip(r.state),h('span',{className:'pc-cell','data-label':'Model / harness'},r.model||'—',r.harness ? h('small',null,r.harness) : null),
            h('span',{className:'pc-cell','data-label':'Round'},r.round??'—'),h('span',{className:'pc-cell','data-label':'Created',title:toDate(r.created_at)},relativeTime(r.created_at))),
          ()=>{inspect(r.id);setForm(false);say('');},{className:'pc-run',key:r.id,'data-active':activeStates.includes(r.state)}))),
        h('div',{className:'pc-paging'},btn('Newer runs',()=>pageTo(pages.slice(0,-1)),{disabled:term!==debouncedTerm||!pages.length}),h('span',null,'Page '+(pages.length+1)),btn('Older runs',()=>pageTo([...pages,rows.data.next]),{disabled:term!==debouncedTerm||!rows.data?.next}))));
}

function ProjectsView({ projects, choose }) {
  return h("section", {className: "pc-directory"},
    h("div", {className: "pc-section-heading"}, meta("WORKSPACE / DIRECTORY"), h("h2", null, "Project directory"), h("p", {className: "pc-sub"}, "Registered projects and projects retained in run history.")),
    h("div", {className: "pc-project-grid"}, ...projects.map(p => btn(
      h("span", null,
        h("span", {className: "pc-project-top"}, h("strong", null, p.name), h("span", {className: "pc-project-badge"}, p.registered ? p.enabled ? "Enabled" : "Disabled" : "Ledger only")),
        h("small", null, p.id),
        h("span", {className: "pc-project-count"}, h("b", null, number(p.total)), " runs"),
        h("span", {className: "pc-state-bar", "aria-label": Object.entries(p.states || {}).map(([k,v]) => label(k) + ': ' + v).join(', ')},
          ...Object.entries(p.states || {}).filter(([,v]) => v > 0).map(([k,v]) => h("i", {key:k, 'data-state':k, style:{flexGrow:v}}))),
        h("small", null, p.registered ? ((p.roles || []).join(' · ') || 'No roles configured') : 'Configuration unavailable'),
        p.registered && h("small", null, (p.checks || []).length + ' configured checks')
      ), () => choose(p.id), {className:"pc-project pc-project-card", key:p.id}))),
    !projects.length && h("p", {className:"pc-empty"}, "No projects found. Register a project to get started.")
  );
}

function ProjectConfig({project:p}) {
 return h('section',{className:'pc-project-config'},meta('PROJECT / '+p.id),h('h2',null,p.name),h('h3',null,'Project configuration'),h('p',{className:'pc-sub'},p.registered && (p.task_model || p.model) ? 'Default routing is configured, not proof of which model ran.' : 'Routing unavailable'),
 h('dl',{className:'pc-facts'},...[["Registration",p.registered?(p.enabled?'Registered · enabled':'Registered · disabled'):'Ledger only'],['Branch',p.branch],['Harness',p.harness],['Default model',p.task_model||p.model],['Roles',(p.roles||[]).join(', ')],['Checks',(p.checks||[]).join(', ')]].map(([k,v])=>h('div',{key:k},h('dt',null,k),h('dd',null,v||(p.registered?'Not configured':'Configuration unavailable'))))));
}

function UsageView({ projects, choose }) {
  const [table, setTable] = useState(false);
  const max = Math.max(0, ...projects.map(p => p.cost_usd == null ? 0 : p.cost_usd));
  const states = Object.entries(projects.reduce((all,p)=>{for(const [s,n] of Object.entries(p.states||{})) all[s]=(all[s]||0)+n;return all;},{})).sort((a,b)=>b[1]-a[1]);
  const requestMax=Math.max(0,...projects.map(p=>p.requests||0));
  const stateMax=Math.max(0,...states.map(([,n])=>n));
  const bar=(value,max,labelText)=>h('svg',{viewBox:'0 0 100 10',preserveAspectRatio:'none',role:'img','aria-label':labelText},h('rect',{x:0,y:2,width:100,height:6,rx:2,className:'pc-chart-track'}),h('rect',{x:0,y:2,width:max?value/max*100:0,height:6,rx:2,className:'pc-chart-bar'}));
  return h("section", {className:"pc-usage"},
    meta("WORKSPACE / USAGE"), h("h2", null, "Gateway usage"),
    h("p", {className:"pc-sub"}, "List-price estimate from recorded gateway requests — not an invoice. Missing usage is unknown."),
    h("div", {className:"pc-headrow"}, h("h3", null, "Estimated cost by project"), btn(table ? "Show chart" : "Show as table", () => setTable(!table), {'aria-pressed':table})),
    table ? h("div", {className:"pc-table-wrap"}, h("table", {className:"pc-usage-table"}, h("thead", null, h("tr", null, ...['Project','Requests','Estimated cost'].map(x => h('th',{key:x,scope:'col'},x)))), h("tbody", null, ...projects.map(p => h('tr',{key:p.id}, h('th',{scope:'row'},p.name), h('td',null,number(p.requests)), h('td',null,p.cost_usd == null ? 'Unknown' : money(p.cost_usd))))))) :
    h("div", {className:"pc-usage-chart"}, ...projects.map(p => h("div", {className:"pc-usage-row", key:p.id},
      btn(p.name, () => choose(p.id), {className:"pc-chart-label"}),
      h("svg", {viewBox:"0 0 100 10", preserveAspectRatio:"none", role:"img", "aria-label":p.name + ': ' + (p.cost_usd == null ? 'unknown cost' : money(p.cost_usd))}, h("rect", {x:0,y:2,width:100,height:6,rx:2,className:"pc-chart-track"}), p.cost_usd != null && h("rect", {x:0,y:2,width:max ? Math.max(0,p.cost_usd)/max*100 : 0,height:6,rx:2,className:"pc-chart-bar"})),
      h("span", null, p.cost_usd == null ? 'Unknown' : money(p.cost_usd)), h("small", null, number(p.requests) + ' requests')))),
    h('p',{className:'pc-note'},'Model and token totals are unavailable in the console aggregate; individual run details may contain recorded model usage. Runs by state below are counts, not usage.'),
    h('h3',null,'Requests by project'),
    table ? h('table',{className:'pc-usage-table'},h('thead',null,h('tr',null,h('th',{scope:'col'},'Project'),h('th',{scope:'col'},'Requests'))),h('tbody',null,...projects.map(p=>h('tr',{key:p.id},h('th',{scope:'row'},p.name),h('td',null,number(p.requests)))))) : h('div',{className:'pc-usage-chart'},...projects.map(p=>h('div',{className:'pc-usage-row',key:p.id},h('span',null,p.name),bar(p.requests||0,requestMax,p.name+': '+number(p.requests)+' requests'),h('span',null,number(p.requests))))),
    h('h3',null,'Runs by state'),
    table ? h('table',{className:'pc-usage-table'},h('thead',null,h('tr',null,h('th',{scope:'col'},'State'),h('th',{scope:'col'},'Runs'))),h('tbody',null,...states.map(([s,n])=>h('tr',{key:s},h('th',{scope:'row'},label(s)),h('td',null,number(n)))))) : h('div',{className:'pc-usage-chart'},...states.map(([s,n])=>h('div',{className:'pc-usage-row',key:s},h('span',null,label(s)),bar(n,stateMax,label(s)+': '+n+' runs'),h('span',null,number(n))))),
    !projects.length && h("p", {className:"pc-empty"}, "No recorded project usage available.")
  );
}

// Each mounted console gets a fresh verification; cached observers from a previous
// local-mode visit must not supply authority or start subordinate reads.
let consoleMountSequence = 0;
function ConsolePage({ ctx, connection, profile }) {
  const [mount] = useState(() => ++consoleMountSequence);
  const rest = safeRest(ctx, connection, profile);
  const q = useQuery({
    queryKey: [ID, "console", connection, profile, mount],
    enabled: connection != null,
    queryFn: async () => {
      const v = await rest("/console");
      if (!v?.instance || !Array.isArray(v.projects))
        throw Object.assign(
          Error(
            typeof v?.detail === "string" ? v.detail : "Console unavailable",
          ),
          { status: v?.status || v?.statusCode },
        );
      return v;
    },
    refetchInterval: 10000,
    retry: false,
    networkMode: "always",
  });
  return h(Workspace, {
    key: q.data?.instance?.key || "pending",
    ctx,
    mount,
    connection,
    profile,
    rest,
    q,
  });
}
function Workspace({ ctx, connection, profile, rest, q, mount }) {
  const [tab, tabTo] = useState("Runs"),
    [project, setP] = useState(""),
    [state, setState] = useState(""),
    [term, setTerm] = useState(""),
    [paging, setPaging] = useState({key:'', pages:[]}),
    [id, inspect] = useState(null),
    [form, setForm] = useState(false),
    [notice, say] = useState(""),
    [floorFault, setFloorFault] = useState(false);
  const [clock, setClock] = useState(Date.now()), [debouncedTerm, setDebouncedTerm] = useState(term);
  useLayoutEffect(() => { const timer = setTimeout(() => setDebouncedTerm(term), 250); return () => clearTimeout(timer); }, [term]);
  useLayoutEffect(() => { const timer = setInterval(() => setClock(Date.now()), 30000); return () => clearInterval(timer); }, []);
  const data = q.data,
    inst = data?.instance,
    projects = data?.projects || [],
    sel = projects.find((x) => x.id === project),
    pset = (tab === "Runs" || tab === "Projects") && sel ? [sel] : projects;
  const filterKey = JSON.stringify([connection, profile, inst?.key, project, state, debouncedTerm]);
  const pages = paging.key === filterKey ? paging.pages : [];
  const pageTo = next => setPaging({key:filterKey, pages:typeof next === 'function' ? next(pages) : next});
  const before = pages.at(-1),
    scope = [connection, profile, inst?.key];
  const choose = (p) => {
    setP(p);
    pageTo([]);
    setState("");
    setTerm("");
    inspect(null);
    setForm(false);
    tabTo("Runs");
  };
  const nav = (t) => {
    if (!data) return;
    if (t === 'Projects') {setP('');pageTo([]);setState('');}
    tabTo(t);
    setForm(false);
    inspect(null);
    say("");
  };
  const rows = useQuery({
    queryKey: [ID, "runs", ...scope, project, state, debouncedTerm, before ?? null],
    enabled: (tab === "Runs" || (tab === 'Projects' && !!sel)) && !!inst && inst.key !== "none",
    queryFn: async () => {
      const states = state === '__active' ? activeStates : state === '__waiting' ? waitingStates : [state];
      const results = await Promise.all(states.map(s => rest("/runs?" + new URLSearchParams({instance: inst.key, project, state:s, q:debouncedTerm, ...(before ? {before} : {})}))));
      if (results.length === 1) return results[0];
      const sorted = results.flatMap(r => r.rows).sort((a,b) => b.cursor - a.cursor);
      const seen = new Set();
      const all = sorted.filter(r => { if (seen.has(r.id)) return false; seen.add(r.id); return true; });
      const rows = all.slice(0,40);
      return {rows, next: (all.length > 40 || results.some(r => r.next)) && rows.length ? rows[rows.length-1].cursor : null};
    },
    refetchInterval: before ? false : 10000,
    retry: false,
    networkMode: "always",
  });
  const approvalCount = useQuery({queryKey:[ID,'approvals',...scope,'pending',null],enabled:!!inst && inst.key!=='none',queryFn:()=>rest('/approvals?'+new URLSearchParams({instance:inst.key,group:'pending'})),refetchInterval:8000,retry:false,networkMode:'always'});
  const storageEnabled = tab === 'Runs' && !q.isError && inst?.status === 'running' && typeof inst.key === 'string' && inst.key !== 'none';
  const storage = useQuery({queryKey:[ID,'storage',...scope],enabled:storageEnabled,
    queryFn:async()=>{
      const v=await rest('/storage?'+new URLSearchParams({instance:inst.key}));
      const fields=['available_bytes','threshold_bytes','reserved_bytes','preview_eligible_bytes','last_recovered_bytes'];
      if (!v || v.instance!==inst.key || !['low','ok','unknown'].includes(v.status) ||
          typeof v.observed_at!=='number' || !Number.isFinite(v.observed_at) || v.observed_at*1000>Date.now() || Date.now()-v.observed_at*1000>60000 ||
          fields.some(k=>v[k]!==null && (typeof v[k]!=='number' || !Number.isFinite(v[k]) || v[k]<0)) ||
          (v.status!=='unknown' && (v.available_bytes===null || v.threshold_bytes===null || (v.available_bytes<v.threshold_bytes)!==(v.status==='low')))) throw Error('Invalid storage reading');
      return v;
    },refetchInterval:10000,retry:false,networkMode:'always'});
  const writable = !!data?.controls && !q.isError && !floorFault && inst?.status === "running";
  const body = { instance: inst?.key, ticket: data?.ticket };
  const refresh = () => {
    q.refetch();
    if ((tab === "Runs" || tab === 'Projects') && inst?.key && inst.key !== "none") rows.refetch();
    if (storageEnabled) storage.refetch();
  };
  const tally = (ss) =>
    pset.reduce(
      (n, p) => n + ss.reduce((s, k) => s + (p.states[k] || 0), 0),
      0,
    );
  const total = pset.reduce((s, p) => s + p.total, 0);
  const stats = [
    ["All runs", total],
    ["In progress", tally(activeStates)],
    ["Waiting", tally(waitingStates)],
    ["Ready for review", tally(["ready_for_review"])],
    ["Failed", tally(["failed"])],
  ];
  const done = (s) => {
    setForm(false);
    say(s);
    refresh();
  };
  return h(
    "div",
    { className: "po pc" },

    h(
      "div",
      { className: "pc-main" },
      h(
        "header",
        { className: "pc-header" },
        h(
          "div",
          null,
          meta("WORKSPACE  /  OPERATIONS"),
          h("h1", null, "Proctor"),
        ),
        h(
          "div",
          { className: "pc-actions" },
          h("span", {className:"pc-instance", "data-running": inst?.status === "running" && !q.isError}, h("i", {"aria-hidden":true}), inst?.unit || "Stored ledger", " · ", q.isError ? "Updates paused" : label(inst?.status || "Connecting")),
          h("span", {className:"pc-status"}, writable ? "Controls enabled" : "Inspection mode"),
          h("span", {className:"pc-status"}, q.dataUpdatedAt ? "Refreshed " + Math.max(0, Math.floor((clock - q.dataUpdatedAt) / 60000)) + " min ago" : "Awaiting refresh"),
          btn("Refresh console", refresh),
        ),
      ),
      h(
        "nav",
        { className: "pc-nav pc-tabs", role: "tablist", "aria-label": "Proctor sections" },
        ...["Runs", "Approvals", "Projects", "Usage", "Workflows", "Signal House"].map((t, index, tabs) =>
          btn(h('span',{className:'pc-tab-content'},h('svg',{viewBox:'0 0 16 16',width:15,height:15,'aria-hidden':true,fill:'none',stroke:'currentColor',strokeWidth:1.5},h('path',{d:['M2 3h12v3H2z M2 9h12v4H2z','M3 2h10v12H3z M5 6l2 2 4-4','M2 4h5l2 2h5v7H2z','M2 13h12 M4 11V7 M8 11V3 M12 11V5','M2 4h4v4H2z M10 8h4v4h-4z M6 6h3v4h1','M2 8l6-5 6 5v6H2z'][index]})),t, (t==='Runs' || t==='Approvals') && h('span',{'aria-hidden':true,className:'pc-tab-count'},t==='Runs'?projects.reduce((n,p)=>n+activeStates.reduce((s,k)=>s+(p.states?.[k]||0),0),0):(approvalCount.isError||!approvalCount.data?'—':approvalCount.data.counts?.pending??0))), () => nav(t), { key: t, 'aria-label':t, role: "tab", disabled:!data, "aria-selected": t === tab, tabIndex: t === tab ? 0 : -1,
            onKeyDown: (e) => {
              if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
              e.preventDefault();
              const next = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : (index + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
              nav(tabs[next]);
              e.currentTarget.parentElement.querySelectorAll('[role=tab]')[next]?.focus();
            },
          }),
        ),
      ),
      tab === "Signal House"
        ? h(Office, { key:JSON.stringify([inst?.key,!q.isError]), ctx, connection, profile, inst, online:!!data && !q.isError, onFloorFault:setFloorFault })
        : tab === "Workflows"
          ? h('div',{className:'pc-content'},h(WorkflowsView,{key:JSON.stringify([...scope,!!data && !q.isError && !floorFault]),rest,inst,scope,mount,online:!!data && !q.isError && !floorFault}))
        : !data
          ? q.isError ? h('div',{className:'pc-note',role:'alert'}, readDiagnostic(q.error,profile),' ',btn('Retry console',()=>q.refetch()))
            : connection == null ? h('p',{role:'status'},'Connect to a gateway to view Proctor.')
            : h('div',{role:'status',className:'pc-loading'},h('span',null,'Reading the supervisor ledger…'),h('div',{'aria-hidden':true},h('i'),h('i'),h('i')))
          : h(
              "div", {className:'pc-layout'},
              h("div", {className:'pc-content'},
              q.isError &&
                h(
                  "p",
                  { role: "alert", className:'pc-note' },
                  h('strong',{className:'pc-stale'},'Stale data'), ' ', readDiagnostic(q.error, profile) +
                    " · Showing last successful read; controls locked. ", btn('Retry console',()=>q.refetch()),
                ),
              inst.key === "none" &&
                h(
                  "p",
                  { role: "status" },
                  "No local supervisor ledger found. Signal House has a separate demo shift.",
                ),
              tab === 'Runs' && !id && h(
                "div",
                { className: "pc-strip" },
                ...stats.map(([k, v], i) =>
                  btn(h("span", null, meta(k), h("strong", null, v)), () => {setState(['','__active','__waiting','ready_for_review','failed'][i]);pageTo([]);inspect(null);tabTo('Runs');}, {key:k, className:'pc-kpi', 'data-kind':i, 'aria-label':'Filter '+k.toLowerCase(), 'aria-pressed':state===['','__active','__waiting','ready_for_review','failed'][i]}),
                ),
              ),
              tab === 'Runs' && !id && h(StoragePanel,{query:storage,enabled:storageEnabled}),
              notice &&
                h("p", { className: "pc-note", role: "status" }, notice),
              tab === "Approvals"
                ? h(ApprovalDesk, {
                    key: scope.join("/"),
                    rest,
                    scope,
                    inst,
                    online: !q.isError && !floorFault,
                  })
                : tab === "Projects"
                  ? sel ? h('div',null,
                       btn('← Project directory',()=>{setP('');inspect(null);pageTo([]);}),
                       h(ProjectConfig,{project:sel}),
                       h(RunsView, { sel, projects, say, setForm, form, inspect, setP, setState, pageTo, setTerm, data, project, state, term, debouncedTerm, id, rest, body, writable, rows, scope, done, inst, pages, choose }))
                    : h(ProjectsView, { projects, choose:(p)=>{choose(p);tabTo('Projects');} })
                  : tab === "Usage"
                    ? h(UsageView, { projects, choose })
                    : h(RunsView, { sel, projects, say, setForm, form, inspect, setP, setState, pageTo, setTerm, data, project, state, term, debouncedTerm, id, rest, body, writable, rows, scope, done, inst, pages, choose }),
              ),
              h(ConsoleRail, {key:JSON.stringify([inst?.key,!q.isError]), rest, scope, inst, projects, mount, online:!q.isError, onFloorFault:setFloorFault}),
            ),
    ),
  );
}

function StoragePanel({query,enabled}) {
  const [now,setNow]=useState(Date.now());
  useLayoutEffect(()=>{const timer=setInterval(()=>setNow(Date.now()),1000);return ()=>clearInterval(timer)},[]);
  const v=query.data, age=v ? now-v.observed_at*1000 : Infinity;
  const valid=enabled && !query.isError && !query.isFetching && v && age>=0 && age<=60000;
  const status=valid?v.status:'unknown';
  const reason={low:'Available capacity is below the supervisor minimum.',ok:'Available capacity meets the supervisor minimum.',unknown:'Storage reading is unavailable or could not be verified.'}[status];
  const amount=key=>valid && v[key]!==null ? (v[key]/1073741824).toFixed(2)+' GiB' : 'Unknown';
  return h('section',{'data-storage':true,'data-fetching':String(query.isFetching),className:'pc-note','aria-label':'Storage capacity'},
    h('strong',null,'Storage: '+status),h('p',null,reason),
    h('p',null,...[['Available','available_bytes'],['Minimum','threshold_bytes'],['Reserved','reserved_bytes'],['Preview eligible','preview_eligible_bytes'],['Last recovered','last_recovered_bytes']].map(([name,key],i)=>h('span',{key},i?' · ':'',name+' '+amount(key)))));
}

// This is an advisory identity report, never evidence that a model used a skill.
// Recheck the public contract at the display boundary; do not render raw metadata.
function displaySkillIdentity(w) {
  const v=w?.skill_identity, nodes=w?.nodes;
  const record=x=>x!==null && typeof x==='object' && !Array.isArray(x);
  const sha=x=>typeof x==='string' && /^[0-9a-f]{64}(?![\s\S])/.test(x);
  if (!record(v) || !Array.isArray(nodes) || !nodes.length || nodes.length>32 ||
      !Object.hasOwn(v,'declared_sha256') || !(v.declared_sha256===null || sha(v.declared_sha256)) ||
      !Object.hasOwn(v,'checkout') || !record(v.job_metadata)) return null;
  const pin=v.declared_sha256, checkout=v.checkout;
  if (checkout!==null && (!record(checkout) || typeof checkout.version!=='string' ||
      checkout.version.length>64 || !/^[0-9]+\.[0-9]+\.[0-9]+(?![\s\S])/.test(checkout.version) ||
      !sha(checkout.manifest_sha256))) return null;
  const expected=pin===null?'unpinned':checkout===null?'unverifiable':checkout.manifest_sha256===pin?'match':'drift';
  if (v.comparison!==expected) return null;
  const ids=new Set();
  for (const n of nodes) {
    if (!record(n) || typeof n.id!=='string' || !/^[a-z][a-z0-9_-]{0,31}(?![\s\S])/.test(n.id) || ids.has(n.id) ||
        !Object.hasOwn(v.job_metadata,n.id)) return null;
    ids.add(n.id);
    const submitted=n.eligibility==='submitted';
    if (!['submitted','ambiguous','eligible','blocked'].includes(n.eligibility) ||
        (submitted ? typeof n.job_id!=='string' || !/^[A-Za-z0-9_-]{1,96}(?![\s\S])/.test(n.job_id) : n.job_id!==null)) return null;
    const allowed=pin===null?['not_applicable']:submitted?['match','mismatch','unverifiable']:
      n.eligibility==='ambiguous'?['unverifiable']:['not_submitted'];
    if (!allowed.includes(v.job_metadata[n.id])) return null;
  }
  if (Object.keys(v.job_metadata).length!==ids.size) return null;
  return {pin,checkout,comparison:expected,metadata:v.job_metadata};
}
const skillComparisonLabel={match:'match',drift:'drift',unverifiable:'unavailable',unpinned:'unpinned'};
const nodePinLabel={match:'match',mismatch:'mismatch',unverifiable:'unavailable',not_submitted:'not submitted',not_applicable:'not applicable'};

// Each visit and each loss of console verification gets a separate query epoch.
// Late responses from an earlier epoch cannot authorize the current view.
let workflowMountSequence = 0;
function WorkflowsView({rest, inst, scope, mount, online}) {
  const [workflowMount] = useState(() => ++workflowMountSequence);
  const enabled = online && !!inst && inst.key !== 'none';
  const q = useQuery({queryKey:[ID,'workflows',...scope,mount,workflowMount], enabled,
    queryFn:async()=>{
      const result=await rest('/workflows?'+new URLSearchParams({instance:inst.key}));
      if (Number(result?.status || result?.statusCode) >= 400) throw Object.assign(Error('HTTP '+(result.status || result.statusCode)),{status:result.status || result.statusCode});
      if (typeof result?.supported !== 'boolean' || !Array.isArray(result.workflows)) throw Error('Unexpected workflows response');
      if (result.workflows.some(w=>Array.isArray(w?.nodes) && w.nodes.some(n=>n && Object.prototype.hasOwnProperty.call(n,'capacity_wait') && typeof n.capacity_wait !== 'boolean'))) throw Error('Unexpected capacity wait');
      if (result.workflows.some(w=>Array.isArray(w?.nodes) && w.nodes.some(n=>((result.mode==='plan-only' || n?.eligibility==='plan-only') && n?.capacity_wait===true) || (result.mode==='plan-only' && (n?.eligibility==='submitted' || n?.job_id!=null))))) throw Error('Contradictory plan-only response');
      return result;
    },retry:false,networkMode:'always'});
  const errorText=String(q.error?.message || q.error || '');
  const notFound=Number(q.error?.status || q.error?.statusCode || q.error?.response?.status)===404 || /\b404\b/.test(errorText);
  return h('section',{className:'pc-workflows'},
    h('div',{className:'pc-actions'},h('h2',null,'Workflows'),btn('Refresh workflows',()=>q.refetch(),{disabled:!enabled || q.isFetching})),
    !enabled && h('p',{role:'status'},'Connect to a readable supervisor ledger to inspect workflows.'),
    enabled && q.isFetching && h('p',{role:'status'},'Loading workflows…'),
    enabled && q.isError && h('p',{role:'alert'},notFound ? 'Workflows are unavailable on this gateway. A backend upgrade is needed.' : 'Workflow read failed. Refresh and check the gateway connection.'),
    enabled && !q.isFetching && !q.isError && q.data?.supported === false && h('p',{role:'status'},'Workflows unsupported. '+(q.data.reason || 'A backend upgrade may be needed.')),
    enabled && !q.isFetching && !q.isError && q.data?.supported === true && h('div',null,
      h('p',{className:'pc-note'},'Read-only: workflow advance is not enabled.'),
      q.data.mode && h('p',null,'Mode: ',q.data.mode),
      q.data.reason && h('p',null,q.data.reason),
      !q.data.workflows.length && h('p',null,'No workflows found.'),
      ...q.data.workflows.map((w,i)=>{const identity=displaySkillIdentity(w); return h('article',{className:'pc-panel pc-workflow',key:w.project+'/'+w.id+'/'+i},
        h('h3',null,w.title || w.id),h('p',null,'Project: ',w.project,' · Workflow: ',w.id),
        h('p',null,'Skill identity: '+(identity ? skillComparisonLabel[identity.comparison] : 'unknown')),
        identity && identity.pin!==null && h('p',null,'Declared SHA-256: ',identity.pin),
        identity && identity.checkout && h('p',null,'Checkout version: ',identity.checkout.version,' · Manifest SHA-256: ',identity.checkout.manifest_sha256),
        h('p',{className:'pc-note'},'Advisory identity and job metadata only; not proof of model use.'),
        ...(Array.isArray(w.nodes)?w.nodes:[]).map((n,j)=>h('div',{className:'pc-workflow-node',key:n.id+'/'+j},
          h('strong',null,n.id), ' · ', label(n.eligibility), ' · ', label(n.role),
          h('p',null,'Dependencies: ',Array.isArray(n.depends_on) && n.depends_on.length ? n.depends_on.join(', ') : 'None'),
          n.reason && h('p',null,n.reason), n.job_id && h('p',null,'Job: ',n.job_id),
          n.capacity_wait === true && h('p',null,'Recorded disk capacity wait (advisory; not a current measurement).'),
          h('p',null,'Node pin metadata: '+(identity ? nodePinLabel[identity.metadata[n.id]] : 'unknown'))
        )))}) )
  );
}

let railMountSequence = 0;
class FloorInstanceMismatch extends Error {}
function ConsoleRail({rest, scope, inst, projects, mount, online, onFloorFault}) {
  const [railMount] = useState(() => ++railMountSequence);
  const enabled=online && typeof inst?.key === 'string' && !!inst.key && inst.key !== 'none';
  const floor=useQuery({queryKey:[ID,'rail-floor',...scope,mount,railMount,online],enabled,queryFn:async()=>{
    if (!enabled) throw Error('Instance unavailable');
    const d=await rest('/floor?'+new URLSearchParams({instance:inst.key}));
    if (d?.instance?.key !== inst.key) throw new FloorInstanceMismatch('Floor instance mismatch');
    if (!Array.isArray(d.active) || !Array.isArray(d.waiting) || !Array.isArray(d.recent)) throw Error('Floor unavailable');
    return d;
  },refetchInterval:10000,retry:false,networkMode:'always'});
  useLayoutEffect(()=>{ if (floor.isError) onFloorFault(true); else if (floor.isSuccess) onFloorFault(false); },[floor.isError, floor.isSuccess, onFloorFault]);
  const approval=useQuery({queryKey:[ID,'approvals',...scope,'pending',null],enabled,queryFn:()=>rest('/approvals?'+new URLSearchParams({instance:inst.key,group:'pending'})),refetchInterval:8000,retry:false,networkMode:'always'});
  const matching = !!floor.data && floor.data.instance?.key === inst?.key && !floor.isError && online;
  const isLive = matching && inst?.status === 'running' && floor.data.instance?.status === 'running';
  const live = matching ? (floor.data.active || []).filter(r=>activeStates.includes(r.state)) : [];
  const activity = !online || !enabled ? 'Activity unavailable' : floor.error instanceof FloorInstanceMismatch ? 'Activity unavailable: snapshot does not match this instance.' : floor.isError ? 'Activity unavailable' : !floor.data ? 'Loading activity…' : !matching ? 'Activity unavailable: snapshot does not match this instance.' : live.length ? null : isLive ? 'No active work in the live snapshot.' : 'No active work in the stored snapshot.';
  const recorded=projects.filter(p=>p.cost_usd!=null);
  const cost=recorded.length ? recorded.reduce((n,p)=>n+p.cost_usd,0) : null;
  return h('aside',{className:'pc-rail','aria-label':'Console context'},
    h('div',{className:'pc-rail-intro'},meta(isLive?'SUPERVISOR / LIVE':'SUPERVISOR / LEDGER'),h('h3',null,isLive?'Live activity':'Ledger activity')),
    h('div',{className:'pc-rail-section'},h('strong',null,'In progress'),live.length>0 && h('p',{className:'pc-rail-summary'},live.length+' active in '+(isLive?'live':'stored')+' snapshot'),activity ? h('p',null,activity) : live.slice(0,6).map(r=>h('div',{className:'pc-rail-run',key:r.id},h('strong',null,r.title||r.id),h('small',null,label(r.state),' · ',relativeTime(r.started_at||r.created_at))))),
    h('div',{className:'pc-rail-section'},h('strong',null,'Approvals'),h('p',null,approval.isError || !approval.data ? 'Pending count unavailable' : (approval.data.counts?.pending??0)+' pending')),
    h('div',{className:'pc-rail-section'},h('strong',null,'Supervisor'),h('p',null,online?label(inst.status):'Updates paused')),
    h('div',{className:'pc-rail-section'},h('strong',null,'Recorded list-price estimate'),h('p',null,cost==null?'Unknown':money(cost)+(recorded.length<projects.length?' · partial':'') ),h('small',null,'All recorded requests; today’s total is unavailable.')));
}

function Intake({
  project,
  projects,
  writable,
  rest,
  body,
  done,
  close,
  unit,
}) {
  const enabled = projects.filter((p) => p.registered && p.enabled);
  const [pid, set] = useState(
      enabled.some((p) => p.id === project) ? project : enabled[0]?.id || "",
    ),
    [title, t] = useState(""),
    [goal, g] = useState(""),
    [criteria, c] = useState(""),
    [role, rr] = useState(""),
    [review, rev] = useState(false),
    [busy, b] = useState(false),
    [error, err] = useState("");
  const dialog = useRef(null);
  useLayoutEffect(() => { const previous=document.activeElement; const el=dialog.current; el.showModal(); el.querySelector('select,input,button')?.focus(); return () => { el.close(); previous?.focus(); }; }, []);
  const lock = useRef(false),
    key = useRef(null),
    p = enabled.find((v) => v.id === pid),
    accept = criteria
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
  const ok =
    title.trim() &&
    goal.trim().length >= 15 &&
    accept.length > 0 &&
    accept.length <= 12 &&
    accept.every((x) => x.length <= 1000) &&
    accept.join("").length >= 10;
  async function send() {
    if (!ok || !writable || lock.current) return;
    lock.current = true;
    b(true);
    err("");
    try {
      key.current ??= Array.from(
        crypto.getRandomValues(new Uint8Array(16)),
        (v) => v.toString(16).padStart(2, "0"),
      )
        .join("")
        .replace(
          /^(........)(....)(....)(....)(............)$/,
          "$1-$2-$3-$4-$5",
        );
      const r = await rest("/actions/submit", {
        method: "POST",
        body: {
          ...body,
          project: pid,
          role,
          title,
          goal,
          accept,
          key: key.current,
        },
      });
      if (!r?.id) throw Error();
      done("Submitted " + r.id + " · " + label(r.state));
    } catch (e) {
      err(
        "Submission not confirmed. Check the run ledger and project policy before retrying.",
      );
    } finally {
      lock.current = false;
      b(false);
    }
  }
  return h(
    "div", {className:'pc-drawer-backdrop'},
    h("dialog",
    { className: "pc-panel pc-drawer", 'aria-label':'New development run', ref:dialog, onCancel:e=>{e.preventDefault();if(!busy)close();} },
    meta("INTAKE"),
    h("h3", null, review ? "Confirm new run" : "New development run"),
    !writable &&
      h(
        "p",
        { className: "pc-note" },
        "Inspection mode: you can draft here. A host administrator must enable desktop actions before submission.",
      ),
    review
      ? h(
          "div",
          null,
          h("strong", null, title),
          h("p", null, goal),
          h("ul", null, ...accept.map((x, i) => h("li", { key: i }, x))),
          h(
            "p",
            { className: "pc-sub" },
            `${pid} · ${role || "project defaults"} · ${unit || "stored ledger"}. This can start a worker and use model quota.`,
          ),
        )
      : h(
          "div",
          { className: "pc-form" },
          field(
            "Target project",
            h(
              "select",
              {
                value: pid,
                onChange: (e) => {
                  set(e.target.value);
                  rr("");
                },
              },
              ...enabled.map((x) => opt(x.id, x.id)),
            ),
          ),
          field(
            "Role",
            h(
              "select",
              { value: role, onChange: (e) => rr(e.target.value) },
              opt("", "Project default"),
              ...(p?.roles || []).map((r) => opt(r, r)),
            ),
          ),
          field(
            "Title",
            h("input", {
              value: title,
              maxLength: 120,
              onChange: (e) => t(e.target.value),
            }),
          ),
          field(
            "Goal",
            h("textarea", {
              value: goal,
              maxLength: 4000,
              onChange: (e) => g(e.target.value),
            }),
          ),
          field(
            "Acceptance criteria",
            h("textarea", {
              value: criteria,
              placeholder: "One testable outcome per line",
              onChange: (e) => c(e.target.value),
            }),
          ),
        ),
    error && h("p", { role: "alert" }, error),
    h(
      "div",
      { className: "pc-actions" },
      btn("Close draft", close, { disabled: busy }),
      review &&
        btn(
          "Edit draft",
          () => {
            rev(false);
            key.current = null;
          },
          { disabled: busy },
        ),
      btn(
        review ? "Confirm submission" : "Review submission",
        review ? send : () => rev(true),
        {
          className: "pc-btn pc-primary",
          disabled: !ok || busy || (review && !writable),
        },
      ),
    ),
    )
  );
}

function Dossier({ id, rest, body, writable, scope, back, done }) {
  const [section, view] = useState("Overview"),
    [before, older] = useState(null),
    [confirm, ask] = useState(false),
    [busy, b] = useState(false),
    [msg, say] = useState("");
  const lock = useRef(false);
  const q = useQuery({
    queryKey: [ID, "dossier", ...scope, id, before],
    queryFn: () =>
      rest(
        "/jobs/" +
          encodeURIComponent(id) +
          "?" +
          new URLSearchParams({
            instance: body.instance,
            ...(before ? { before } : {}),
          }),
      ),
    retry: false,
    refetchInterval: before ? false : 5000,
    networkMode: "always",
  });
  const d = q.data,
    j = d?.job,
    cancelable =
      writable &&
      !q.isError &&
      j &&
      !j.cancel_requested &&
      [...activeStates, ...waitingStates].includes(j.state);
  async function stop() {
    if (!cancelable || lock.current) return;
    lock.current = true;
    b(true);
    try {
      const r = await rest("/actions/cancel", {
        method: "POST",
        body: { ...body, job: id, project: j.project },
      });
      if (r?.id !== id || (!r.cancel_requested && r.state !== "cancelled"))
        throw Error();
      ask(false);
      say("Cancellation requested.");
      done("Cancellation requested for " + id);
      q.refetch();
    } catch {
      say("Cancellation not confirmed. Refresh to check this run.");
    } finally {
      lock.current = false;
      b(false);
    }
  }
  return h(
    "article",
    { className: "pc-panel" },
    btn("← Run list", back),
    !j
      ? h(
          "p",
          { role: "status" },
          q.isError ? h('span',null,readDiagnostic(q.error,scope[1],'/jobs'),' ',btn('Retry run',()=>q.refetch())) : "Reading run…",
        )
      : h(
          "div",
          null,
          h('div',{className:'pc-dossier-hero'},meta(j.id + " / " + j.project),h("h2", null, j.title),chip(j.state),
            h('div',{className:'pc-identifiers'},...[["Run ID",j.id],["Base",j.base_commit||j.base_branch],["Candidate",j.candidate_commit]].filter(([,v])=>v).map(([name,value])=>h('div',{key:name},h('small',null,name),h('code',null,value),btn('Copy '+name,()=>navigator.clipboard?.writeText(String(value)).catch(()=>say('Copy unavailable.')),{className:'pc-btn'}))))),
          h(
            "div",
            { className: "pc-nav" },
            ...["Overview", "Checks & attempts", "Logs & usage"].map((s) =>
              btn(s, () => view(s), { key: s, "aria-pressed": section === s }),
            ),
          ),
          section === "Logs & usage"
            ? h(LogView, {
                data: d,
                error: q.isError,
                older,
                back: () => older(null),
                historical: before != null,
                retry: () => q.refetch(),
              })
            : section === "Checks & attempts"
              ? h(
                  "div",
                  null,
                  h("h3", null, "Independent checks"),
                  ...(d.checks || []).map((c, i) =>
                    h(
                      "p",
                      { key: i, className:'pc-check-stage', 'data-result':c.status },
                      h("strong", null, c.name),
                      " · ",
                      c.stage,
                      " · ",
                      c.status,
                      " · exit ",
                      c.exit_code ?? "—",
                      c.required ? " · required" : "",
                    ),
                  ),
                  !d.checks?.length && h("p", null, "No checks recorded."),
                  d.checks_more && h("small", null, "Latest 100 checks shown."),
                  h("h3", null, "Worker attempts"),
                  ...(d.attempts || []).map((a) =>
                    h(
                      "p",
                      { key: a.seq },
                      "#" +
                        a.seq +
                        " · " +
                        a.kind +
                        " · " +
                        a.status +
                        " · " +
                        toDate(a.started_at),
                    ),
                  ),
                  !d.attempts?.length && h("p", null, "No attempts recorded."),
                  d.attempts_more &&
                    h("small", null, "Latest 50 attempts shown."),
                )
              : h(
                  "div",
                  null,
                  h('h3',null,'Goal'),
                  h("p", { className: "pc-goal" }, j.goal || 'No goal recorded.'),
                  h('h3',null,'Acceptance criteria'),
                  h(
                    "ul",
                    {className:'pc-criteria'},
                    ...(j.acceptance || []).map((a, i) =>
                      h("li", { key: i }, a),
                    ),
                  ),
                  j.reason && h("p", { className: "pc-note" }, j.reason),
                  h(
                    "dl",
                    { className: "pc-facts" },
                    ...[
                      ["Role", j.role],
                      ["Harness", j.harness],
                      ["Assigned model", j.model],
                      ["Step", j.step],
                      ["Base", j.base_commit || j.base_branch],
                      ["Candidate", j.candidate_commit],
                      ["Started", toDate(j.started_at)],
                      ["Finished", toDate(j.finished_at)],
                    ].map(([k, v]) =>
                      h(
                        "div",
                        { key: k },
                        h("dt", null, k),
                        h("dd", null, v || "—"),
                      ),
                    ),
                  ),
                ),
          j.cancel_requested
            ? h("p", null, "Cancellation requested.")
            : cancelable &&
                h(
                  "div",
                  { className: "pc-actions" },
                  confirm
                    ? h("span", null, "Request cancellation of " + id + "?")
                    : null,
                  btn(
                    confirm ? "Confirm cancellation" : "Cancel run",
                    confirm ? stop : () => ask(true),
                    { disabled: busy },
                  ),
                  confirm &&
                    btn("Keep running", () => ask(false), { disabled: busy }),
                ),
          msg && h("p", { role: "status" }, msg),
          q.isError &&
            h("p", {className:'pc-note',role:'alert'}, h('strong',null,'Stale data · '), readDiagnostic(q.error,scope[1],'/jobs'), ' · Refresh before acting. ',btn('Retry run',()=>q.refetch())),
        ),
  );
}

function ApprovalDesk({ rest, scope, inst, online }) {
  const [group, setGroup] = useState("pending"),
    [pages, setPages] = useState([]),
    [selection, select] = useState(null),
    [choice, choose] = useState(null),
    [msg, say] = useState(""),
    [busy, setBusy] = useState(false),
    lock = useRef(false);
  const before = pages.at(-1);
  const q = useQuery({
    queryKey: [ID, "approvals", ...scope, group, before || null],
    queryFn: () =>
      rest(
        "/approvals?" +
          new URLSearchParams({
            instance: inst.key,
            group,
            ...(before ? { before } : {}),
          }),
      ),
    refetchInterval: 8000,
    retry: false,
    networkMode: "always",
  });
  const data = q.data,
    card = data?.rows?.find(
      (r) => r.card_id === selection?.card_id && r.digest === selection.digest,
    ),
    counts = data?.counts || {};
  const clear = () => {
    select(null);
    choose(null);
  };
  const move = (g) => {
    setGroup(g);
    setPages([]);
    clear();
    say("");
  };
  const canAct =
    online &&
    !q.isError &&
    inst.status === "running" &&
    data?.can_decide &&
    card?.state === "open" &&
    group === "pending";
  async function record() {
    if (!canAct || !choice || lock.current) return;
    lock.current = true;
    setBusy(true);
    try {
      const r = await rest("/approvals/decide", {
        method: "POST",
        body: {
          instance: inst.key,
          ticket: data.ticket,
          project: card.project,
          aid: card.aid,
          card: card.card_id,
          digest: card.digest,
          decision: choice,
        },
      });
      if (!r?.recorded || r.card !== card.card_id || r.decision !== choice)
        throw Error();
      say(
        (choice === "approve" ? "Recorded approval" : "Recorded denial") +
          " for " +
          card.project +
          " " +
          card.aid +
          ".",
      );
      clear();
      await q.refetch();
    } catch {
      choose(null);
      say("Decision not confirmed. Refresh and check history before retrying.");
      q.refetch();
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  const groups = [
    ["pending", "Needs approval"],
    ["approved", "Approved work"],
    ["other", "Other history"],
  ];
  return h(
    "section",
    null,
    h(
      "div",
      { className: "pc-headrow" },
      h("h2", null, "Owner approvals"),
      btn("Refresh approvals", () => q.refetch(), { disabled: busy }),
    ),
    h(
      "p",
      { className: "pc-sub" },
      "Decide owner requests here. Approval records your decision for the planner; it does not merge a job.",
    ),
    h(
      "div",
      { className: "pc-nav pc-approval-tabs", role:'tablist', 'aria-label':'Approval groups' },
      ...groups.map(([k, t]) =>
        btn(t + (data ? " · " + (counts[k] || 0) : ""), () => move(k), {
          key: k,
          role:'tab', 'aria-selected': group === k, tabIndex: group === k ? 0 : -1,
          onKeyDown:e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const i=groups.findIndex(g=>g[0]===k);const n=e.key==='Home'?0:e.key==='End'?groups.length-1:(i+(e.key==='ArrowRight'?1:-1)+groups.length)%groups.length;move(groups[n][0]);e.currentTarget.parentElement.querySelectorAll('[role=tab]')[n]?.focus();},
          disabled: busy,
        }),
      ),
    ),
    msg && h("p", { role: "status" }, msg),
    q.isError
      ? h(
          "p",
          { role: "alert", className:'pc-note' },
          readDiagnostic(q.error,scope[1],'/approvals'), ' · Approval store unavailable. ',btn('Retry approvals',()=>q.refetch()),
        )
      : !data
        ? h("p", null, "Reading approvals…")
        : h(
            "div",
            null,
            group === "approved" &&
              h(
                "p",
                { className: "pc-sub" },
                "Confirmed owner approvals only. A QA pass, closed card or published branch is not an owner approval.",
              ),
            group === "other" &&
              h(
                "p",
                { className: "pc-sub" },
                "Denied, inactive and processing cards. A closed card without a decision receipt has no verified outcome here.",
              ),
            group === "pending" &&
              !data.can_decide &&
              h(
                "p",
                { className: "pc-note" },
                "Read-only for this sign-in. The host must bind a verified dashboard account before it can approve or deny.",
              ),
            !data.rows.length &&
              h(
                "p",
                null,
                group === "pending"
                  ? "Nothing is waiting for your approval."
                  : "No receipts in this view.",
              ),
            ...data.rows.map((r) =>
              btn(
                h(
                  "span",
                  null,
                  h('span',{className:'pc-approval-card-top'},h('small',null,r.project+' / '+r.aid),h('span',{className:'pc-project-badge'},r.state==='consumed'?label(r.action):label(r.state))),
                  h("strong", null, r.title),
                  h('small',null,relativeTime(r.updated_at)),
                ),
                () => {
                  select(r);
                  choose(null);
                  say("");
                },
                {
                  key: r.card_id,
                  className:
                    "pc-project pc-approval-card" +
                    (card?.card_id === r.card_id ? " pb-selected" : ""),
                  "aria-pressed": card?.card_id === r.card_id,
                  disabled: busy,
                },
              ),
            ),
            card &&
              h(
                ApprovalBrief,
                { card },
                canAct &&
                  (choice
                    ? h(
                        "div",
                        null,
                        h(
                          "p",
                          null,
                          (choice === "approve" ? "Approve " : "Deny ") +
                            card.project +
                            " " +
                            card.aid +
                            " for the scope shown above?",
                        ),
                        btn(
                          choice === "approve"
                            ? "Confirm approval"
                            : "Confirm denial",
                          record,
                          { disabled: busy },
                        ),
                        btn("Go back", () => choose(null), { disabled: busy }),
                      )
                    : h(
                        "div",
                        { className: "pc-actions" },
                        btn("Approve request", () => choose("approve"), {
                          className: "pc-btn pc-primary",
                        }),
                        btn("Deny request", () => choose("deny")),
                      )),
              ),
            h(
              "div",
              { className: "pc-paging" },
              btn(
                "Newer approvals",
                () => {
                  setPages(pages.slice(0, -1));
                  clear();
                },
                { disabled: busy || !pages.length },
              ),
              btn(
                "Older approvals",
                () => {
                  setPages([...pages, data.next]);
                  clear();
                },
                { disabled: busy || !data.next },
              ),
            ),
          ),
  );
}

function candidateRows(s){try{const a=JSON.parse(s);return Array.isArray(a)?a.filter(x=>Array.isArray(x)&&typeof x[0]==='string'):[];}catch{return [];}}

function Page({ ctx }) {
  const connection = useValue(host.state.connectionId),
    profile = useValue(host.state.profile),
    [mode, setMode] = useState("connected");
  return h('div', {className:'po-onboarding'},
    h('style', null, CSS),
    h('details', {className:'po-entrance'},
      h('summary', null, 'Explore locally'),
      h('p', null, 'Choose a local demo or a saved receipt, or return to the connected experience.'),
      h('div', {className:'po-entrance-actions', 'aria-label':'Experience'},
        ...[['connected','Connected experience'],['demo','Local demo'],['receipt','Saved receipt']].map(([value,name]) =>
          button(name, () => setMode(value), {key:value, 'aria-pressed':mode===value})))),
    mode === 'connected'
      ? h(ConsolePage, {key:JSON.stringify([connection,profile]), ctx, connection, profile})
      : h(LocalSnapshot, {key:JSON.stringify([connection,profile,mode]), mode}));
}

// JSON.parse alone silently accepts duplicate keys. Scan the already-valid JSON
// as a flat object, decoding each key before checking for duplicates. File size
// is capped before this runs; nested values are never part of the receipt schema.
function parseReceipt(text) {
  const value = JSON.parse(text), keys = new Set();
  let i = 0;
  const whitespace = () => { while (/[\x20\t\r\n]/.test(text[i] || '\0')) i++; };
  const string = () => {
    if (text[i] !== '"') throw Error('Invalid receipt');
    const start = i++;
    while (i < text.length) {
      if (text[i] === '\\') { i += 2; continue; }
      if (text[i++] === '"') return text.slice(start, i);
    }
    throw Error('Invalid receipt');
  };
  whitespace();
  if (text[i++] !== '{') throw Error('Invalid receipt');
  whitespace();
  while (text[i] !== '}') {
    const key = JSON.parse(string());
    if (keys.has(key)) throw Error('Duplicate receipt key');
    keys.add(key); whitespace();
    if (text[i++] !== ':') throw Error('Invalid receipt');
    whitespace();
    if (text[i] === '"') string();
    else {
      if (text[i] === '{' || text[i] === '[') throw Error('Invalid receipt');
      while (i < text.length && text[i] !== ',' && text[i] !== '}') i++;
    }
    whitespace();
    if (text[i] === ',') { i++; whitespace(); }
    else if (text[i] !== '}') throw Error('Invalid receipt');
  }
  return value;
}
// A receipt is an inert, exact first-run snapshot, not a general API dump.
function receiptSnapshot(value) {
  const exact = (v, keys) => v !== null && typeof v === 'object' && !Array.isArray(v) &&
    Object.keys(v).length === keys.length && keys.every(k => Object.hasOwn(v,k));
  const identifier = v => typeof v === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}(?![\s\S])/.test(v);
  if (!exact(value,['schema','project','job_id','candidate_sha','check','passed']) || value.schema !== 1 ||
      !identifier(value.project) || !identifier(value.check) ||
      typeof value.job_id !== 'string' || !/^(?:j[0-9]{4}-[0-9a-f]{6}|sample-[0-9a-f]{32})(?![\s\S])/.test(value.job_id) ||
      typeof value.candidate_sha !== 'string' || !/^[0-9a-f]{40}(?![\s\S])/.test(value.candidate_sha) ||
      typeof value.passed !== 'boolean')
    throw Error('Invalid receipt');
  return {schema:value.schema, project:value.project, job_id:value.job_id, candidate_sha:value.candidate_sha, check:value.check, passed:value.passed};
}
function LocalSnapshot({mode}) {
  const [receipt, setReceipt] = useState(null), [invalid, setInvalid] = useState(false), generation = useRef(0);
  useLayoutEffect(() => () => { generation.current++; }, []);
  const select = async e => {
    const file = e.target.files?.[0], current = ++generation.current;
    e.target.value = '';
    setReceipt(null); setInvalid(false);
    if (!file) return;
    try {
      if (file.size > 65536) throw Error('Too large');
      const value = receiptSnapshot(parseReceipt(await file.text()));
      if (current === generation.current) setReceipt(value);
    } catch (_) { if (current === generation.current) setInvalid(true); }
  };
  const demo = mode === 'demo' ? samples(0) : null;
  const shown = demo ? {active:demo.active.length, waiting:demo.waiting.length, recent:demo.recent.length} : receipt &&
    {project:receipt.project, job_id:receipt.job_id, candidate_sha:receipt.candidate_sha, check:receipt.check, passed:receipt.passed ? 'Yes' : 'No'};
  return h('section',{className:'po-local','aria-label':mode === 'demo' ? 'Local demo' : 'Saved receipt'},
    h('h1',null,mode === 'demo' ? 'Synthetic demo · not live' : 'Saved receipt'),
    h('p',null,'Local only: no upload, persistence, live queries, or actions.'),
    mode === 'receipt' && h('div',null,
      h('label',{className:'po-file-label'},'Choose receipt JSON',
        h('input',{className:'po-file',type:'file',accept:'.json,application/json','aria-label':'Choose receipt JSON',onChange:select})),
      invalid && h('p',{role:'alert'},'Invalid receipt. Choose a valid receipt JSON.')),
    shown && h('section',{'data-local-snapshot':true,'aria-label':'Local snapshot'},
      h('h2',null,mode === 'demo' ? 'Sample assignments' : 'Saved receipt · local snapshot'),
      !demo && h('p',null,'Unverified, unauthenticated receipt; not proof of a run.'),
      h('dl',{className:'po-local-counts'},...Object.entries(shown).map(([key,value])=>
        h('div',{key},h('dt',null,({job_id:'Job ID',candidate_sha:'Candidate SHA'}[key] || label(key))),h('dd',null,value)))),
      demo && h('ul',null,...demo.active.map(row=>h('li',{key:row.id},row.title)))));
}
export default {
  id: ID,
  name: "Proctor",
  version: "1.5.1",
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
