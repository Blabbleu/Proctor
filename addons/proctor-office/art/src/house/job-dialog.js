function JobDialog({ job, demo, reader, scope, close }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const node = ref.current;
    node.showModal();
    return () => node.close();
  }, []);
  const sample = demo
    ? {
        job,
        usage: {
          cost_usd: 0.0124,
          requests: 2,
          input: 1800,
          output: 240,
          cache_read: 320,
          cache_write: 0,
        },
        models: [
          {
            model: "Example model",
            lane: "worker",
            requests: 2,
            cost_usd: 0.0124,
          },
        ],
        events: [
          {
            id: 2,
            ts: 0,
            kind: job.state,
            message: `${job.department} is handling “${job.title}”.`,
          },
          {
            id: 1,
            ts: 0,
            kind: "submit",
            message: "Sample assignment entered the queue.",
          },
        ],
        older_before: null,
      }
    : null;
  return h(
    "dialog",
    {
      ref,
      className: "po-logdialog",
      "aria-label": "Job logs and usage",
      onCancel: (e) => {
        e.preventDefault();
        close();
      },
      onClick: (e) => {
        if (e.target === ref.current) {
          const r = ref.current.getBoundingClientRect();
          if (
            e.clientX < r.left ||
            e.clientX > r.right ||
            e.clientY < r.top ||
            e.clientY > r.bottom
          )
            close();
        }
      },
    },
    h(
      "header",
      { className: "po-logtitle" },
      h(
        "div",
        null,
        h(
          "div",
          { className: "po-meta" },
          (demo ? "Demo logs" : "Job logs") + " / " + job.id,
        ),
        h("h2", null, job.title),
        h(
          "small",
          null,
          [job.project, job.role || job.department, label(job.state)].join(
            " · ",
          ),
        ),
      ),
      button("Close", close, { "aria-label": "Close logs", autoFocus: true }),
    ),
    demo
      ? h(LogView, { data: sample, demo: true })
      : h(LiveLog, { key: job.id, id: job.id, reader, scope }),
  );
}
