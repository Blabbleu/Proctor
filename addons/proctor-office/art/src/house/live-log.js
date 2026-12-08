function LiveLog({ id, reader, scope }) {
  const [before, setBefore] = useState(null);
  const q = useQuery({
    queryKey: [ID, "job-log", ...scope, id, before],
    queryFn: () => reader(id, before),
    refetchInterval: before == null ? 5000 : false,
    refetchIntervalInBackground: false,
    retry: false,
    gcTime: 0,
    networkMode: "always",
  });
  return h(LogView, {
    data: q.data,
    error: q.isError,
    older: setBefore,
    back: () => setBefore(null),
    historical: before != null,
    retry: () => q.refetch(),
  });
}
