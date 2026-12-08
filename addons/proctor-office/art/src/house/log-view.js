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
