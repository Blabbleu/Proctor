function ApprovalDesk({ rest, scope, inst, online }) {
  const [group, setGroup] = useState("pending"),
    [pages, setPages] = useState([]),
    [selection, select] = useState(null),
    [choice, choose] = useState(null),
    [msg, say] = useState(""),
    [busy, setBusy] = useState(false),
    lock = useRef(false);
  const before = pages.at(-1);
  const q = useQuery({
    queryKey: [ID, "approvals", ...scope, group, before || null],
    queryFn: () =>
      rest(
        "/approvals?" +
          new URLSearchParams({
            instance: inst.key,
            group,
            ...(before ? { before } : {}),
          }),
      ),
    refetchInterval: 8000,
    retry: false,
    networkMode: "always",
  });
  const data = q.data,
    card = data?.rows?.find(
      (r) => r.card_id === selection?.card_id && r.digest === selection.digest,
    ),
    counts = data?.counts || {};
  const clear = () => {
    select(null);
    choose(null);
  };
  const move = (g) => {
    setGroup(g);
    setPages([]);
    clear();
    say("");
  };
  const canAct =
    online &&
    !q.isError &&
    inst.status === "running" &&
    data?.can_decide &&
    card?.state === "open" &&
    group === "pending";
  async function record() {
    if (!canAct || !choice || lock.current) return;
    lock.current = true;
    setBusy(true);
    try {
      const r = await rest("/approvals/decide", {
        method: "POST",
        body: {
          instance: inst.key,
          ticket: data.ticket,
          project: card.project,
          aid: card.aid,
          card: card.card_id,
          digest: card.digest,
          decision: choice,
        },
      });
      if (!r?.recorded || r.card !== card.card_id || r.decision !== choice)
        throw Error();
      say(
        (choice === "approve" ? "Recorded approval" : "Recorded denial") +
          " for " +
          card.project +
          " " +
          card.aid +
          ".",
      );
      clear();
      await q.refetch();
    } catch {
      choose(null);
      say("Decision not confirmed. Refresh and check history before retrying.");
      q.refetch();
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  const groups = [
    ["pending", "Needs approval"],
    ["approved", "Approved work"],
    ["other", "Other history"],
  ];
  return h(
    "section",
    null,
    h(
      "div",
      { className: "pc-headrow" },
      h("h2", null, "Owner approvals"),
      btn("Refresh approvals", () => q.refetch(), { disabled: busy }),
    ),
    h(
      "p",
      { className: "pc-sub" },
      "Decide owner requests here. Approval records your decision for the planner; it does not merge a job.",
    ),
    h(
      "div",
      { className: "pc-nav pc-approval-tabs", role:'tablist', 'aria-label':'Approval groups' },
      ...groups.map(([k, t]) =>
        btn(t + (data ? " · " + (counts[k] || 0) : ""), () => move(k), {
          key: k,
          role:'tab', 'aria-selected': group === k, tabIndex: group === k ? 0 : -1,
          onKeyDown:e=>{if(!['ArrowLeft','ArrowRight','Home','End'].includes(e.key))return;e.preventDefault();const i=groups.findIndex(g=>g[0]===k);const n=e.key==='Home'?0:e.key==='End'?groups.length-1:(i+(e.key==='ArrowRight'?1:-1)+groups.length)%groups.length;move(groups[n][0]);e.currentTarget.parentElement.querySelectorAll('[role=tab]')[n]?.focus();},
          disabled: busy,
        }),
      ),
    ),
    msg && h("p", { role: "status" }, msg),
    q.isError
      ? h(
          "p",
          { role: "alert", className:'pc-note' },
          readDiagnostic(q.error,scope[1],'/approvals'), ' · Approval store unavailable. ',btn('Retry approvals',()=>q.refetch()),
        )
      : !data
        ? h("p", null, "Reading approvals…")
        : h(
            "div",
            null,
            group === "approved" &&
              h(
                "p",
                { className: "pc-sub" },
                "Confirmed owner approvals only. A QA pass, closed card or published branch is not an owner approval.",
              ),
            group === "other" &&
              h(
                "p",
                { className: "pc-sub" },
                "Denied, inactive and processing cards. A closed card without a decision receipt has no verified outcome here.",
              ),
            group === "pending" &&
              !data.can_decide &&
              h(
                "p",
                { className: "pc-note" },
                "Read-only for this sign-in. The host must bind a verified dashboard account before it can approve or deny.",
              ),
            !data.rows.length &&
              h(
                "p",
                null,
                group === "pending"
                  ? "Nothing is waiting for your approval."
                  : "No receipts in this view.",
              ),
            ...data.rows.map((r) =>
              btn(
                h(
                  "span",
                  null,
                  h('span',{className:'pc-approval-card-top'},h('small',null,r.project+' / '+r.aid),h('span',{className:'pc-project-badge'},r.state==='consumed'?label(r.action):label(r.state))),
                  h("strong", null, r.title),
                  h('small',null,relativeTime(r.updated_at)),
                ),
                () => {
                  select(r);
                  choose(null);
                  say("");
                },
                {
                  key: r.card_id,
                  className:
                    "pc-project pc-approval-card" +
                    (card?.card_id === r.card_id ? " pb-selected" : ""),
                  "aria-pressed": card?.card_id === r.card_id,
                  disabled: busy,
                },
              ),
            ),
            card &&
              h(
                ApprovalBrief,
                { card },
                canAct &&
                  (choice
                    ? h(
                        "div",
                        null,
                        h(
                          "p",
                          null,
                          (choice === "approve" ? "Approve " : "Deny ") +
                            card.project +
                            " " +
                            card.aid +
                            " for the scope shown above?",
                        ),
                        btn(
                          choice === "approve"
                            ? "Confirm approval"
                            : "Confirm denial",
                          record,
                          { disabled: busy },
                        ),
                        btn("Go back", () => choose(null), { disabled: busy }),
                      )
                    : h(
                        "div",
                        { className: "pc-actions" },
                        btn("Approve request", () => choose("approve"), {
                          className: "pc-btn pc-primary",
                        }),
                        btn("Deny request", () => choose("deny")),
                      )),
              ),
            h(
              "div",
              { className: "pc-paging" },
              btn(
                "Newer approvals",
                () => {
                  setPages(pages.slice(0, -1));
                  clear();
                },
                { disabled: busy || !pages.length },
              ),
              btn(
                "Older approvals",
                () => {
                  setPages([...pages, data.next]);
                  clear();
                },
                { disabled: busy || !data.next },
              ),
            ),
          ),
  );
}
