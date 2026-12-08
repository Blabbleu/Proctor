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
  CSS = `__FLOOR_CSS__`,
  PNG = "data:image/png;base64,__FLOOR_PNG__";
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
/*__CONSOLE__*/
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
