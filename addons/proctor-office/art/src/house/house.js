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
