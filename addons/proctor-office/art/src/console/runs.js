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
