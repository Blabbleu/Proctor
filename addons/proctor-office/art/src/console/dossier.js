function Dossier({ id, rest, body, writable, scope, back, done }) {
  const [section, view] = useState("Overview"),
    [before, older] = useState(null),
    [confirm, ask] = useState(false),
    [busy, b] = useState(false),
    [msg, say] = useState("");
  const lock = useRef(false);
  const q = useQuery({
    queryKey: [ID, "dossier", ...scope, id, before],
    queryFn: () =>
      rest(
        "/jobs/" +
          encodeURIComponent(id) +
          "?" +
          new URLSearchParams({
            instance: body.instance,
            ...(before ? { before } : {}),
          }),
      ),
    retry: false,
    refetchInterval: before ? false : 5000,
    networkMode: "always",
  });
  const d = q.data,
    j = d?.job,
    cancelable =
      writable &&
      !q.isError &&
      j &&
      !j.cancel_requested &&
      [...activeStates, ...waitingStates].includes(j.state);
  async function stop() {
    if (!cancelable || lock.current) return;
    lock.current = true;
    b(true);
    try {
      const r = await rest("/actions/cancel", {
        method: "POST",
        body: { ...body, job: id, project: j.project },
      });
      if (r?.id !== id || (!r.cancel_requested && r.state !== "cancelled"))
        throw Error();
      ask(false);
      say("Cancellation requested.");
      done("Cancellation requested for " + id);
      q.refetch();
    } catch {
      say("Cancellation not confirmed. Refresh to check this run.");
    } finally {
      lock.current = false;
      b(false);
    }
  }
  return h(
    "article",
    { className: "pc-panel" },
    btn("← Run list", back),
    !j
      ? h(
          "p",
          { role: "status" },
          q.isError ? h('span',null,readDiagnostic(q.error,scope[1],'/jobs'),' ',btn('Retry run',()=>q.refetch())) : "Reading run…",
        )
      : h(
          "div",
          null,
          h('div',{className:'pc-dossier-hero'},meta(j.id + " / " + j.project),h("h2", null, j.title),chip(j.state),
            h('div',{className:'pc-identifiers'},...[["Run ID",j.id],["Base",j.base_commit||j.base_branch],["Candidate",j.candidate_commit]].filter(([,v])=>v).map(([name,value])=>h('div',{key:name},h('small',null,name),h('code',null,value),btn('Copy '+name,()=>navigator.clipboard?.writeText(String(value)).catch(()=>say('Copy unavailable.')),{className:'pc-btn'}))))),
          h(
            "div",
            { className: "pc-nav" },
            ...["Overview", "Checks & attempts", "Logs & usage"].map((s) =>
              btn(s, () => view(s), { key: s, "aria-pressed": section === s }),
            ),
          ),
          section === "Logs & usage"
            ? h(LogView, {
                data: d,
                error: q.isError,
                older,
                back: () => older(null),
                historical: before != null,
                retry: () => q.refetch(),
              })
            : section === "Checks & attempts"
              ? h(
                  "div",
                  null,
                  h("h3", null, "Independent checks"),
                  ...(d.checks || []).map((c, i) =>
                    h(
                      "p",
                      { key: i, className:'pc-check-stage', 'data-result':c.status },
                      h("strong", null, c.name),
                      " · ",
                      c.stage,
                      " · ",
                      c.status,
                      " · exit ",
                      c.exit_code ?? "—",
                      c.required ? " · required" : "",
                    ),
                  ),
                  !d.checks?.length && h("p", null, "No checks recorded."),
                  d.checks_more && h("small", null, "Latest 100 checks shown."),
                  h("h3", null, "Worker attempts"),
                  ...(d.attempts || []).map((a) =>
                    h(
                      "p",
                      { key: a.seq },
                      "#" +
                        a.seq +
                        " · " +
                        a.kind +
                        " · " +
                        a.status +
                        " · " +
                        toDate(a.started_at),
                    ),
                  ),
                  !d.attempts?.length && h("p", null, "No attempts recorded."),
                  d.attempts_more &&
                    h("small", null, "Latest 50 attempts shown."),
                )
              : h(
                  "div",
                  null,
                  h('h3',null,'Goal'),
                  h("p", { className: "pc-goal" }, j.goal || 'No goal recorded.'),
                  h('h3',null,'Acceptance criteria'),
                  h(
                    "ul",
                    {className:'pc-criteria'},
                    ...(j.acceptance || []).map((a, i) =>
                      h("li", { key: i }, a),
                    ),
                  ),
                  j.reason && h("p", { className: "pc-note" }, j.reason),
                  h(
                    "dl",
                    { className: "pc-facts" },
                    ...[
                      ["Role", j.role],
                      ["Harness", j.harness],
                      ["Assigned model", j.model],
                      ["Step", j.step],
                      ["Base", j.base_commit || j.base_branch],
                      ["Candidate", j.candidate_commit],
                      ["Started", toDate(j.started_at)],
                      ["Finished", toDate(j.finished_at)],
                    ].map(([k, v]) =>
                      h(
                        "div",
                        { key: k },
                        h("dt", null, k),
                        h("dd", null, v || "—"),
                      ),
                    ),
                  ),
                ),
          j.cancel_requested
            ? h("p", null, "Cancellation requested.")
            : cancelable &&
                h(
                  "div",
                  { className: "pc-actions" },
                  confirm
                    ? h("span", null, "Request cancellation of " + id + "?")
                    : null,
                  btn(
                    confirm ? "Confirm cancellation" : "Cancel run",
                    confirm ? stop : () => ask(true),
                    { disabled: busy },
                  ),
                  confirm &&
                    btn("Keep running", () => ask(false), { disabled: busy }),
                ),
          msg && h("p", { role: "status" }, msg),
          q.isError &&
            h("p", {className:'pc-note',role:'alert'}, h('strong',null,'Stale data · '), readDiagnostic(q.error,scope[1],'/jobs'), ' · Refresh before acting. ',btn('Retry run',()=>q.refetch())),
        ),
  );
}
