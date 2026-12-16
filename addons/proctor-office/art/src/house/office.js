let officeMountSequence = 0;
function Office({ ctx, connection, profile, inst, online, onFloorFault }) {
  const [mount] = useState(() => ++officeMountSequence);
  const instance = typeof inst?.key === 'string' && inst.key && inst.key !== 'none' ? inst.key : null;
  const enabled = !!instance && online && connection != null;
  const same = () =>
    enabled &&
    connection === host.state.connectionId.get() &&
    profile === host.state.profile.get();
  const q = useQuery({
    queryKey: [ID, 'house-floor', connection, profile, instance, mount, online],
    enabled,
    queryFn: async () => {
      if (!same()) throw Error("Connection changed");
      const d = await ctx.rest("/floor?" + new URLSearchParams({instance}), { timeoutMs: 8000 });
      if (
        !same() || d?.instance?.key !== instance ||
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
  useLayoutEffect(()=>{ if (q.isError) onFloorFault(true); else if (q.isSuccess) onFloorFault(false); },[q.isError, q.isSuccess, onFloorFault]);
  return h(House, {
    key: JSON.stringify([instance, enabled, q.isError]),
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
    live: enabled && !q.isError && q.data?.instance?.key === instance ? q.data : online && inst?.key === 'none' ? {instance:inst,active:[],waiting:[],recent:[]} : null,
    stale: (!enabled && inst?.key !== 'none') || !online || q.isError,
    refresh: () => { if (enabled) q.refetch(); },
    busy: q.isFetching,
    connected: enabled,
  });
}
