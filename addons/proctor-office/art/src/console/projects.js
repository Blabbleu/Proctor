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
