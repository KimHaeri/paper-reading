// Stand-in for the claude.ai runtime when the Reading Desk runs on localhost (see serve.py).
// claude.use("db") talks to the local JSON store; claude.use("sample") runs headless Claude Code.
(() => {
  const H = { "Content-Type": "application/json", "X-Desk-Token": window.__DESK_TOKEN };
  // the server makes a new token each time it restarts: on a 403, fetch the page again for the new one and retry
  // (no reload, so nothing typed is lost); if the page comes back without a token (logged out), reload to the login page
  let refreshing = null;
  const refreshToken = () => refreshing ||= (async () => {
    try {
      const html = await (await fetch("/", { cache: "no-store" })).text();
      const m = html.match(/__DESK_TOKEN=("[^"]*")/);
      if (m) { const t = JSON.parse(m[1]); const changed = t !== H["X-Desk-Token"]; H["X-Desk-Token"] = window.__DESK_TOKEN = t; return changed; }
      location.reload();
    } catch {}
    return false;
  })().finally(() => setTimeout(() => { refreshing = null; }, 2000));
  const send = (url, body, extra) => fetch(url, body === undefined ? { headers: H, ...extra } : { method: "POST", headers: H, body: JSON.stringify(body), ...extra });
  const api = async (url, body) => {
    let r = await send(url, body);
    if (r.status === 403 && await refreshToken()) r = await send(url, body);
    if (!r.ok) throw Object.assign(new Error(await r.text()), { code: "server_error" });
    return r.json();
  };
  const copy = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));
  let currentSlug = null;

  // poll once a second; call back only when the content changed (picks up edits made from the terminal)
  function watch(fetcher, cb, err) {
    let last = null, stop = false, t;
    const tick = async () => {
      if (stop) return;
      try { const v = await fetcher(); const s = JSON.stringify(v); if (s !== last) { last = s; cb(v); } }
      catch (e) { err && err(e); }
      if (!stop) t = setTimeout(tick, 1000);
    };
    tick();
    return () => { stop = true; clearTimeout(t); };
  }
  const docSnap = (path, r) => ({ id: path.split("/").pop(), exists: !!r.exists, data: () => copy(r.data), metadata: { hasPendingWrites: false } });
  const colSnap = (r) => ({ docs: r.docs.map((d) => ({ id: d.id, exists: true, data: () => copy(d.data) })), size: r.docs.length, empty: !r.docs.length });
  const getDoc = (path) => api("/api/doc?path=" + encodeURIComponent(path));
  const getCol = (path) => api("/api/col?path=" + encodeURIComponent(path));

  function doc(path) {
    return {
      id: path.split("/").pop(), path,
      get: async () => docSnap(path, await getDoc(path)),
      onSnapshot(cb, err) {
        const m = path.match(/^papers\/([^/]+)$/); if (m) currentSlug = m[1];
        return watch(() => getDoc(path), (r) => cb(docSnap(path, r)), err);
      },
      set: (data) => api("/api/write", { op: "set", path, data }),
      update: (data) => api("/api/write", { op: "update", path, data }),
      delete: () => api("/api/write", { op: "delete", path }),
    };
  }
  function collection(path) {
    return {
      path,
      doc: (id) => doc(path + "/" + id),
      add: async (data) => doc(path + "/" + (await api("/api/write", { op: "add", path, data })).id),
      get: async () => colSnap(await getCol(path)),
      onSnapshot: (cb, err) => watch(() => getCol(path), (r) => cb(colSnap(r)), err),
    };
  }
  const db = { doc, collection };

  // chat: send only the newest user message; Claude Code keeps the history in its own session per paper
  const textSent = {};
  async function sample(input, opts = {}) {
    const turns = typeof input === "string" ? [{ role: "user", content: input }] : input;
    const last = turns[turns.length - 1];
    const slug = currentSlug;
    const pm = String(turns[0]?.content || "").match(/<paper>\n([\s\S]*)\n<\/paper>\s*$/);
    const paperText = pm && !textSent[slug] && !pm[1].startsWith("(still loading") ? pm[1] : undefined;
    let text = "", status = "";
    const show = () => opts.onText?.({ text: text || (status ? `_${status}_` : ""), delta: "" });
    let res;
    try {
      const body = { slug, text: last.content, paperText };
      res = await send("/api/sample", body, { signal: opts.signal });
      if (res.status === 403 && await refreshToken()) res = await send("/api/sample", body, { signal: opts.signal });
    } catch (e) { throw { code: opts.signal?.aborted ? "cancelled" : "server_error", message: String(e) }; }
    if (!res.ok) throw { code: "server_error", message: await res.text() };
    if (paperText) textSent[slug] = true;
    const reader = res.body.getReader(), dec = new TextDecoder();
    let buf = "", done = null;
    try {
      for (;;) {
        const { value, done: end } = await reader.read();
        if (end) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n")) >= 0) {
          const line = buf.slice(0, i); buf = buf.slice(i + 1);
          if (!line.trim()) continue;
          const ev = JSON.parse(line);
          if (ev.t === "text") { text = ev.text; show(); }
          else if (ev.t === "status") { status = ev.text; if (!text) show(); }
          else if (ev.t === "done") done = ev;
          else if (ev.t === "error") throw { code: "server_error", message: ev.message, text: ev.text || text };
        }
      }
    } catch (e) {
      if (opts.signal?.aborted) throw { code: "cancelled", text };
      throw e.code ? e : { code: "server_error", message: String(e), text };
    }
    if (!done) throw { code: "server_error", message: "The answer stopped early.", text };
    const out = (done.text || text) + (done.notesEdited ? "\n\n_✓ Updated the notes_" : "");
    return { text: out, truncated: false };
  }
  sample.limits = async () => ({ tools: false, images: false });
  sample.json = async (i, o) => JSON.parse((await sample(i, o)).text);

  window.claude = { use: async (name) => ({ db, sample })[name] || null };
  window.deskApi = api; // desk-only endpoints (Agent page): POST /api/agent, /api/restart

  // tell the terminal what the reader is looking at: open paper, visible page, last selection
  let lastSel = null, lastSent = "", tm;
  function report() {
    const sel = getSelection();
    const txt = sel && !sel.isCollapsed ? sel.toString().trim() : "";
    if (txt) lastSel = { text: txt.slice(0, 4000), page: +(sel.anchorNode?.parentElement?.closest?.(".page")?.dataset.page) || null };
    const viewer = document.getElementById("viewer");
    let visiblePage = null;
    if (viewer) {
      const top = viewer.getBoundingClientRect().top + 40;
      for (const p of viewer.querySelectorAll(".page")) { if (p.getBoundingClientRect().bottom > top) { visiblePage = +p.dataset.page; break; } }
    }
    const body = { slug: currentSlug, visiblePage, selection: lastSel };
    const s = JSON.stringify(body);
    if (s === lastSent || !currentSlug) return;
    lastSent = s;
    api("/api/state", body).catch(() => {});
  }
  const later = () => { clearTimeout(tm); tm = setTimeout(report, 400); };
  document.addEventListener("selectionchange", later);
  document.addEventListener("scroll", later, true);
})();
