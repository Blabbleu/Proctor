function Intake({
  project,
  projects,
  writable,
  rest,
  body,
  done,
  close,
  unit,
}) {
  const enabled = projects.filter((p) => p.registered && p.enabled);
  const [pid, set] = useState(
      enabled.some((p) => p.id === project) ? project : enabled[0]?.id || "",
    ),
    [title, t] = useState(""),
    [goal, g] = useState(""),
    [criteria, c] = useState(""),
    [role, rr] = useState(""),
    [review, rev] = useState(false),
    [busy, b] = useState(false),
    [error, err] = useState("");
  const dialog = useRef(null);
  useLayoutEffect(() => { const previous=document.activeElement; const el=dialog.current; el.showModal(); el.querySelector('select,input,button')?.focus(); return () => { el.close(); previous?.focus(); }; }, []);
  const lock = useRef(false),
    key = useRef(null),
    p = enabled.find((v) => v.id === pid),
    accept = criteria
      .split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
  const ok =
    title.trim() &&
    goal.trim().length >= 15 &&
    accept.length > 0 &&
    accept.length <= 12 &&
    accept.every((x) => x.length <= 1000) &&
    accept.join("").length >= 10;
  async function send() {
    if (!ok || !writable || lock.current) return;
    lock.current = true;
    b(true);
    err("");
    try {
      key.current ??= Array.from(
        crypto.getRandomValues(new Uint8Array(16)),
        (v) => v.toString(16).padStart(2, "0"),
      )
        .join("")
        .replace(
          /^(........)(....)(....)(....)(............)$/,
          "$1-$2-$3-$4-$5",
        );
      const r = await rest("/actions/submit", {
        method: "POST",
        body: {
          ...body,
          project: pid,
          role,
          title,
          goal,
          accept,
          key: key.current,
        },
      });
      if (!r?.id) throw Error();
      done("Submitted " + r.id + " · " + label(r.state));
    } catch (e) {
      err(
        "Submission not confirmed. Check the run ledger and project policy before retrying.",
      );
    } finally {
      lock.current = false;
      b(false);
    }
  }
  return h(
    "div", {className:'pc-drawer-backdrop'},
    h("dialog",
    { className: "pc-panel pc-drawer", 'aria-label':'New development run', ref:dialog, onCancel:e=>{e.preventDefault();if(!busy)close();} },
    meta("INTAKE"),
    h("h3", null, review ? "Confirm new run" : "New development run"),
    !writable &&
      h(
        "p",
        { className: "pc-note" },
        "Inspection mode: you can draft here. A host administrator must enable desktop actions before submission.",
      ),
    review
      ? h(
          "div",
          null,
          h("strong", null, title),
          h("p", null, goal),
          h("ul", null, ...accept.map((x, i) => h("li", { key: i }, x))),
          h(
            "p",
            { className: "pc-sub" },
            `${pid} · ${role || "project defaults"} · ${unit || "stored ledger"}. This can start a worker and use model quota.`,
          ),
        )
      : h(
          "div",
          { className: "pc-form" },
          field(
            "Target project",
            h(
              "select",
              {
                value: pid,
                onChange: (e) => {
                  set(e.target.value);
                  rr("");
                },
              },
              ...enabled.map((x) => opt(x.id, x.id)),
            ),
          ),
          field(
            "Role",
            h(
              "select",
              { value: role, onChange: (e) => rr(e.target.value) },
              opt("", "Project default"),
              ...(p?.roles || []).map((r) => opt(r, r)),
            ),
          ),
          field(
            "Title",
            h("input", {
              value: title,
              maxLength: 120,
              onChange: (e) => t(e.target.value),
            }),
          ),
          field(
            "Goal",
            h("textarea", {
              value: goal,
              maxLength: 4000,
              onChange: (e) => g(e.target.value),
            }),
          ),
          field(
            "Acceptance criteria",
            h("textarea", {
              value: criteria,
              placeholder: "One testable outcome per line",
              onChange: (e) => c(e.target.value),
            }),
          ),
        ),
    error && h("p", { role: "alert" }, error),
    h(
      "div",
      { className: "pc-actions" },
      btn("Close draft", close, { disabled: busy }),
      review &&
        btn(
          "Edit draft",
          () => {
            rev(false);
            key.current = null;
          },
          { disabled: busy },
        ),
      btn(
        review ? "Confirm submission" : "Review submission",
        review ? send : () => rev(true),
        {
          className: "pc-btn pc-primary",
          disabled: !ok || busy || (review && !writable),
        },
      ),
    ),
    )
  );
}
