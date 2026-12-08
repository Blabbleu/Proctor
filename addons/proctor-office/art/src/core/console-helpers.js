const activeStates = [
    "preparing",
    "implementing",
    "validating",
    "repairing",
    "publishing",
  ],
  waitingStates = ["queued", "waiting_quota"];
const relativeTime = (t) => {
  if (!t || !Number.isFinite(Number(t))) return '—';
  const seconds = Math.max(0, Math.floor(Date.now()/1000-Number(t)));
  if (seconds < 60) return 'just now';
  if (seconds < 3600) return Math.floor(seconds/60)+'m ago';
  if (seconds < 86400) return Math.floor(seconds/3600)+'h ago';
  return Math.floor(seconds/86400)+'d ago';
};
const toDate = (t) =>
  t
    ? new Date(t * 1000).toLocaleString([], {
        month: "short",
        day: "numeric",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
const btn = (text, fn, props = {}) =>
  button(text, fn, { className: "pc-btn", ...props });
const meta = (t) => h("span", { className: "pc-kicker" }, t);
const chip = (s) =>
  h(
    "span",
    { className: "pc-chip", "data-active": activeStates.includes(s), "data-state": s },
    label(s),
  );
const field = (name, node) => h("label", { className: "pc-field" }, name, node);
const opt = (value, text) => h("option", { value, key: value }, text);
function safeRest(ctx, connection, profile) {
  return async (path, opts = {}) => {
    const current = () =>
      connection != null &&
      host.state.connectionId.get() === connection &&
      host.state.profile.get() === profile;
    if (!current()) throw Error("Connection changed");
    const out = await ctx.rest(path, { timeoutMs: 24000, ...opts });
    if (!current()) throw Error("Connection changed");
    return out;
  };
}
function readDiagnostic(err, profile, path = '/console') {
  const text = String(err?.message ?? err ?? "");
  const code = Number(
    err?.status ??
      err?.statusCode ??
      err?.response?.status ??
      text.match(/\b([45]\d\d)\b/)?.[1],
  );
  const detail =
    Number.isInteger(code) && code >= 400 && code < 600
      ? "HTTP " +
        code +
        " · " +
        ({
          401: "Plugin request not authenticated",
          403: "Plugin access denied",
          404: "Console route not found for this profile",
          503: "Console service unavailable",
        }[code] || "Gateway returned an error")
      : /not enabled|disabled in this profile/i.test(text)
        ? "Plugin disabled in this profile"
        : /forbidden|permission|denied/i.test(text)
          ? "Plugin access denied"
          : /not found/i.test(text)
            ? "Console route not found"
            : /unauthorized|unauthenticated/i.test(text)
              ? "Plugin request not authenticated"
              : /timeout|timed out|abort/i.test(text)
                ? "Request timed out"
                : /bridge unavailable|ctx.rest is not a function/i.test(text)
                  ? "Plugin REST bridge unavailable"
                  : /connection changed/i.test(text)
                    ? "Desktop connection changed during request"
                    : /non-json|unexpected token|json parse|invalid json/i.test(
                          text,
                        )
                      ? "Gateway returned non-JSON"
                      : /Console unavailable/i.test(text)
                        ? "Unexpected console response format"
                        : /fetch|network|refused/i.test(text)
                          ? "Plugin HTTP transport failed"
                          : "Plugin request failed; Desktop supplied no recognized status";
  return (
    "Proctor diagnostic: " +
    detail +
    " · profile " +
    (typeof profile === "string" && /^[a-zA-Z0-9_.-]{1,64}$/.test(profile)
      ? profile
      : "unspecified") +
    " · GET " + path
  );
}
