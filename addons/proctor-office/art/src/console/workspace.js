function ConsolePage({ ctx, connection, profile }) {
  const rest = safeRest(ctx, connection, profile);
  const q = useQuery({
    queryKey: [ID, "console", connection, profile],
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
    connection,
    profile,
    rest,
    q,
  });
}
function Workspace({ ctx, connection, profile, rest, q }) {
  const [tab, tabTo] = useState("Runs"),
    [project, setP] = useState(""),
    [state, setState] = useState(""),
    [term, setTerm] = useState(""),
    [paging, setPaging] = useState({key:'', pages:[]}),
    [id, inspect] = useState(null),
    [form, setForm] = useState(false),
    [notice, say] = useState("");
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
  const writable = !!data?.controls && !q.isError && inst?.status === "running";
  const body = { instance: inst?.key, ticket: data?.ticket };
  const refresh = () => {
    q.refetch();
    if ((tab === "Runs" || tab === 'Projects') && inst?.key && inst.key !== "none") rows.refetch();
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
    h("style", null, CSS),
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
          btn(h('span',{className:'pc-tab-content'},h('svg',{viewBox:'0 0 16 16',width:15,height:15,'aria-hidden':true,fill:'none',stroke:'currentColor',strokeWidth:1.5},h('path',{d:['M2 3h12v3H2z M2 9h12v4H2z','M3 2h10v12H3z M5 6l2 2 4-4','M2 4h5l2 2h5v7H2z','M2 13h12 M4 11V7 M8 11V3 M12 11V5','M2 4h4v4H2z M10 8h4v4h-4z M6 6h3v4h1','M2 8l6-5 6 5v6H2z'][index]})),t, (t==='Runs' || t==='Approvals') && h('span',{'aria-hidden':true,className:'pc-tab-count'},t==='Runs'?projects.reduce((n,p)=>n+activeStates.reduce((s,k)=>s+(p.states?.[k]||0),0),0):(approvalCount.isError||!approvalCount.data?'—':approvalCount.data.counts?.pending??0))), () => nav(t), { key: t, 'aria-label':t, role: "tab", "aria-selected": t === tab, tabIndex: t === tab ? 0 : -1,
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
        ? h(Office, { ctx, connection, profile })
        : tab === "Workflows"
          ? h('div',{className:'pc-content'},h(WorkflowsView,{key:scope.join('/'),rest,inst,scope,online:!!data && !q.isError}))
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
              notice &&
                h("p", { className: "pc-note", role: "status" }, notice),
              tab === "Approvals"
                ? h(ApprovalDesk, {
                    key: scope.join("/"),
                    rest,
                    scope,
                    inst,
                    online: !q.isError,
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
              h(ConsoleRail, {rest, scope, inst, projects, online:!q.isError}),
            ),
    ),
  );
}

function WorkflowsView({rest, inst, scope, online}) {
  const [selected, select] = useState(null), [busy, setBusy] = useState(false),
    [message, setMessage] = useState(''), [failure, setFailure] = useState(''), [copied, setCopied] = useState('');
  const lock = useRef(false), dialog = useRef(null);
  const enabled = online && !!inst && inst.key !== 'none';
  const q = useQuery({queryKey:[ID,'workflows',...scope], enabled,
    queryFn:async()=>{
      const result=await rest('/workflows?'+new URLSearchParams({instance:inst.key}));
      if (Number(result?.status || result?.statusCode) >= 400) throw Object.assign(Error('HTTP '+(result.status || result.statusCode)),{status:result.status || result.statusCode});
      if (typeof result?.supported !== 'boolean' || !Array.isArray(result.workflows)) throw Error('Unexpected workflows response');
      return result;
    },retry:false,networkMode:'always'});
  useLayoutEffect(()=>{
    if (!selected || !dialog.current) return;
    const previous=document.activeElement, el=dialog.current; el.showModal();
    return ()=>{el.close(); previous?.focus();};
  },[selected]);
  async function advance() {
    const current = q.data?.workflows?.find(w=>w.project===selected?.project && w.id===selected?.id && w.definition_sha256===selected?.digest);
    if (!selected || !enabled || q.isError || q.isFetching || q.data?.supported !== true || q.data?.can_advance !== true || !current?.nodes?.some(n=>n.id===selected.node && n.eligibility==='eligible') || lock.current) return;
    lock.current=true; setBusy(true); setFailure('');
    try {
      const r=await rest('/workflows/advance',{method:'POST',body:{instance:inst.key,project:selected.project,id:selected.id,node:selected.node,definition_sha256:selected.digest}});
      if (Number(r?.status || r?.statusCode) >= 400) throw Error('Advance rejected');
      const fresh=await q.refetch();
      if (fresh.isError) throw Error('Readback failed');
      select(null); setMessage('Advance requested. Workflow state refreshed from the gateway.');
    } catch (_) {setFailure('Advance not confirmed. Refresh and inspect workflow state before retrying.');}
    finally {lock.current=false; setBusy(false);}
  }
  const errorText=String(q.error?.message || q.error || '');
  const notFound=Number(q.error?.status || q.error?.statusCode || q.error?.response?.status)===404 || /\b404\b/.test(errorText);
  return h('section',{className:'pc-workflows'},
    h('div',{className:'pc-actions'},h('h2',null,'Workflows'),btn('Refresh workflows',()=>{setMessage('');q.refetch();},{disabled:!enabled || q.isFetching})),
    !enabled && h('p',{role:'status'},'Connect to a readable supervisor ledger to inspect workflows.'),
    enabled && q.isLoading && h('p',{role:'status'},'Loading workflows…'),
    q.isError && h('p',{role:'alert'},notFound ? 'Workflows are unavailable on this gateway. A backend upgrade is needed.' : 'Workflow read failed. Refresh and check the gateway connection.'),
    !q.isError && q.data?.supported === false && h('p',{role:'status'},'Workflows unsupported. '+(q.data.reason || 'A backend upgrade may be needed.')),
    message && h('p',{role:'status'},message),
    !q.isError && q.data?.supported === true && h('div',null,
      q.data.can_advance !== true && h('p',{className:'pc-note'},'Read-only: workflow advance is not enabled.'),
      !q.data.workflows.length && h('p',null,'No workflows found.'),
      ...q.data.workflows.map((w,i)=>h('article',{className:'pc-panel pc-workflow',key:w.project+'/'+w.id+'/'+i},
        h('h3',null,w.title || w.id),h('p',null,'Project: ',w.project,' · Workflow: ',w.id),
        ...(Array.isArray(w.nodes)?w.nodes:[]).map((n,j)=>h('div',{className:'pc-workflow-node',key:n.id+'/'+j},
          h('strong',null,n.id), ' · ', label(n.eligibility), ' · ', label(n.role),
          h('p',null,'Dependencies: ',Array.isArray(n.depends_on) && n.depends_on.length ? n.depends_on.join(', ') : 'None'),
          n.reason && h('p',null,n.reason), n.job_id && h('p',null,'Job: ',n.job_id),
          enabled && q.data.can_advance === true && n.eligibility === 'eligible' && typeof w.definition_sha256 === 'string' && /^[a-fA-F0-9]{64}$/.test(w.definition_sha256) &&
            btn('Advance '+n.id,()=>{setMessage('');setFailure('');select({project:w.project,id:w.id,node:n.id,digest:w.definition_sha256});})
        ))))),
    h('section',{className:'pc-panel pc-demo'},h('h3',null,'Local swarm demo'),
      h('p',null,'A separate local demo, not live workflow activity. Run it yourself in a terminal or ask in chat.'),
      h('code',null,'hermes proctor swarm-demo'), ' ',btn('Copy demo command',async()=>{try {await navigator.clipboard.writeText('hermes proctor swarm-demo');setCopied('Copied');} catch (_) {setCopied('Copy unavailable; select the command above.');}}),
      copied && h('span',{role:'status'},copied),h('p',null,'Chat: “Run the Proctor swarm demo”')),
    selected && h('dialog',{ref:dialog,className:'pc-panel', 'aria-label':'Confirm workflow advance',onCancel:e=>{e.preventDefault();if(!busy) select(null);}},
      h('h3',null,'Confirm workflow advance'),h('p',null,'Project: ',selected.project,' · Node: ',selected.node),
      h('p',null,'This may start work and use model quota.'), failure && h('p',{role:'alert'},failure),
      btn('Close',()=>select(null),{disabled:busy}), ' ',btn('Confirm advance',advance,{disabled:busy || !!failure || !enabled || q.isError}))
  );
}

function ConsoleRail({rest, scope, inst, projects, online}) {
  const enabled=!!inst && inst.key !== 'none';
  const floor=useQuery({queryKey:[ID,'rail-floor',...scope],enabled,queryFn:()=>rest('/floor'),refetchInterval:10000,retry:false,networkMode:'always'});
  const approval=useQuery({queryKey:[ID,'approvals',...scope,'pending',null],enabled,queryFn:()=>rest('/approvals?'+new URLSearchParams({instance:inst.key,group:'pending'})),refetchInterval:8000,retry:false,networkMode:'always'});
  const matching = !!floor.data && floor.data.instance?.key === inst?.key && !floor.isError && online;
  const isLive = matching && inst?.status === 'running' && floor.data.instance?.status === 'running';
  const live = matching ? (floor.data.active || []).filter(r=>activeStates.includes(r.state)) : [];
  const activity = !online || floor.isError || !enabled ? 'Activity unavailable' : !floor.data ? 'Loading activity…' : !matching ? 'Activity unavailable: snapshot does not match this instance.' : live.length ? null : isLive ? 'No active work in the live snapshot.' : 'No active work in the stored snapshot.';
  const recorded=projects.filter(p=>p.cost_usd!=null);
  const cost=recorded.length ? recorded.reduce((n,p)=>n+p.cost_usd,0) : null;
  return h('aside',{className:'pc-rail','aria-label':'Console context'},
    h('div',{className:'pc-rail-intro'},meta(isLive?'SUPERVISOR / LIVE':'SUPERVISOR / LEDGER'),h('h3',null,isLive?'Live activity':'Ledger activity')),
    h('div',{className:'pc-rail-section'},h('strong',null,'In progress'),live.length>0 && h('p',{className:'pc-rail-summary'},live.length+' active in '+(isLive?'live':'stored')+' snapshot'),activity ? h('p',null,activity) : live.slice(0,6).map(r=>h('div',{className:'pc-rail-run',key:r.id},h('strong',null,r.title||r.id),h('small',null,label(r.state),' · ',relativeTime(r.started_at||r.created_at))))),
    h('div',{className:'pc-rail-section'},h('strong',null,'Approvals'),h('p',null,approval.isError || !approval.data ? 'Pending count unavailable' : (approval.data.counts?.pending??0)+' pending')),
    h('div',{className:'pc-rail-section'},h('strong',null,'Supervisor'),h('p',null,online?label(inst.status):'Updates paused')),
    h('div',{className:'pc-rail-section'},h('strong',null,'Recorded list-price estimate'),h('p',null,cost==null?'Unknown':money(cost)+(recorded.length<projects.length?' · partial':'') ),h('small',null,'All recorded requests; today’s total is unavailable.')));
}
