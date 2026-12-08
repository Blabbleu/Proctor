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
