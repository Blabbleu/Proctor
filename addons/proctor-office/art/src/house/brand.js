function Brand() {
  return h(
    "svg",
    {
      viewBox: "0 0 20 20",
      className: "po-mark",
      "aria-hidden": true,
      shapeRendering: "crispEdges",
    },
    h("path", {
      d: "M1 8h2V6h2V4h2V2h6v2h2v2h2v2h2v2h-2v8H3v-8H1zm4 2v6h4v-4h3v4h3v-6z",
      fill: "currentColor",
    }),
  );
}
