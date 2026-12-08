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
