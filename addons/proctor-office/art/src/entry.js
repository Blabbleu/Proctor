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
      const value = receiptSnapshot(JSON.parse(await file.text()));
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
  version: "1.5.0",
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
