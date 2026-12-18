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
