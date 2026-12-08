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
