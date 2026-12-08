const example = (id, title, role, dept, state) => ({
  id: "demo-" + id,
  project: "Signal House / sample",
  title,
  role,
  department: ROOMS[dept].name,
  state,
  step: state,
  model: dept < 2 ? "Sample coding model" : "Not a model phase",
  harness: "demo",
  round: 0,
  events: [{ ts: 0, kind: state }],
});
function samples(phase) {
  const active = [
    example(
      "build",
      "Add keyboard navigation",
      "frontend",
      [0, 2, 4][phase],
      ["implementing", "validating", "publishing"][phase],
    ),
    example(
      "research",
      "Compare indexing strategies",
      "research",
      1,
      "implementing",
    ),
    example(
      "checks",
      "Verify the frozen candidate",
      "backend",
      2,
      "validating",
    ),
    example("dispatch", "Prepare the workspace", "platform", 3, "preparing"),
    example("review", "Send candidate for review", "platform", 4, "publishing"),
  ];
  return { active, waiting: [example('waiting','Await capacity','backend',6,'waiting_quota')], recent: [], observed_at: 0, instance:{status:'sample'} };
}
