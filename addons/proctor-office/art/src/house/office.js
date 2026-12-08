function Office({ ctx, connection, profile }) {
  const same = () =>
    connection === host.state.connectionId.get() &&
    profile === host.state.profile.get();
  const q = useQuery({
    queryKey: [ID, connection, profile],
    enabled: connection != null,
    queryFn: async () => {
      if (!same()) throw Error("Connection changed");
      const d = await ctx.rest("/floor", { timeoutMs: 8000 });
      if (
        !same() ||
        !Array.isArray(d?.active) ||
        !Array.isArray(d?.recent) ||
        !Array.isArray(d?.waiting)
      )
        throw Error("Floor unavailable");
      return d;
    },
    refetchInterval: 5000,
    retry: false,
    networkMode: "always",
    refetchIntervalInBackground: false,
  });
  const instance = q.data?.instance?.key;
  return h(House, {
    key: instance || "pending",
    reader: async (id, before) => {
      if (!same()) throw Error("Connection changed");
      const r = await ctx.rest(
        "/jobs/" +
          encodeURIComponent(id) +
          "?instance=" +
          encodeURIComponent(instance) +
          (before == null ? "" : "&before=" + encodeURIComponent(before)),
        { timeoutMs: 8000 },
      );
      if (
        !same() ||
        r?.job?.id !== id ||
        !r.usage ||
        !Array.isArray(r.models) ||
        !Array.isArray(r.events)
      )
        throw Error("Job details unavailable");
      return r;
    },
    scope: [connection, profile, instance],
    live: q.data,
    stale: q.isError,
    refresh: () => q.refetch(),
    busy: q.isFetching,
    connected: connection != null,
  });
}
