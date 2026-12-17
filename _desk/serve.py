#!/usr/bin/env python3
"""Local Reading Desk.

Serves _desk/reading-desk.html at http://localhost:8765 with local-shim.js standing in
for the claude.ai runtime:
  - db: JSON files under _desk/local/db/, except each paper's `notes`, which is the paper's .md file
  - sample (chat): headless Claude Code (`claude -p`) run in Readings/, one session per paper
  - Agent page (click "Reading Desk"): one desk-wide Claude Code session in auto permission mode, run in a
    background thread (/api/agent); progress and history live in db meta/agent
Papers added from the page's Add field (`requests/<id>`) are filed by a background Claude Code run,
one at a time: queued -> adding -> done | failed. Logs go to _desk/local/logs/<id>.log.
The page also reports the open paper, visible page and last selection to _desk/local/state.json,
so Claude Code in the terminal can see what the reader is looking at.

Run:  python3 _desk/serve.py        (DESK_PORT=xxxx to change the port)

DESK_HOST=0.0.0.0 makes it reachable from other devices on the network (e.g. a phone). This machine
itself never needs a passcode; every other device must log in once with the passcode in
_desk/local/passcode (created on first start), which sets a 30-day cookie.
"""
import hashlib, hmac, json, os, re, secrets, socket, subprocess, threading, time
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

DESK = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(DESK)
LOCAL = os.path.join(DESK, "local")
DB = os.path.join(LOCAL, "db")
STATE = os.path.join(LOCAL, "state.json")
SESSIONS = os.path.join(LOCAL, "sessions.json")
TEXT = os.path.join(LOCAL, "text")
PORT = int(os.environ.get("DESK_PORT", "8765"))
HOST = os.environ.get("DESK_HOST", "127.0.0.1")
LAN = HOST not in ("127.0.0.1", "localhost", "::1")
PASSFILE = os.path.join(LOCAL, "passcode")
SECRETFILE = os.path.join(LOCAL, "cookie-secret")
LOCAL_HOSTS = (f"localhost:{PORT}", f"127.0.0.1:{PORT}")
TOKEN = secrets.token_urlsafe(24)  # per run; injected into the page, required on every API call
SEG = re.compile(r"^[A-Za-z0-9_\-.~:@+]{1,200}$")
LOGS = os.path.join(LOCAL, "logs")
TOOLS = ["Read", "Grep", "Glob", "Edit", "Write", "WebFetch", "WebSearch"]
ADD_TOOLS = TOOLS + ["Bash(curl:*)", "Bash(mkdir:*)", "Bash(mv:*)", "Bash(ls:*)", "Bash(file:*)"]
ADD_TIMEOUT = 20 * 60
lock = threading.Lock()
wake = threading.Event()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def segs(path):
    parts = path.strip("/").split("/")
    if not parts or any(p in (".", "..") or not SEG.match(p) for p in parts):
        raise ValueError("bad path")
    return parts


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def inside_root(rel, ext):
    full = os.path.realpath(os.path.join(ROOT, rel))
    if not full.startswith(ROOT + os.sep) or not full.endswith(ext):
        raise ValueError("path outside Readings")
    return full


def paper_meta(slug):
    meta = load(os.path.join(DB, "papers", slug + ".json"))
    if meta is None:
        raise KeyError(slug)
    return meta


def md_path(meta):
    return inside_root(meta["localMd"], ".md")


def review_path(meta):
    # the final review you write in the Review tab: <paper>.review.md next to the notes
    return inside_root(meta["localMd"][:-3] + ".review.md", ".md")


def write_text(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


# ---------- reading status: keep the notes' Status line and CATALOGUE.md in step ----------
CATALOGUE = os.path.join(ROOT, "CATALOGUE.md")
STATUS_SECTIONS = {"reading": "## 📖 Reading", "want to read": "## 📌 Want to Read",
                   "skimmed": "## ⚡ Quick Skim", "read": "## ✅ Read"}


def sync_status(meta, status):
    mdf = md_path(meta)
    if os.path.exists(mdf):
        with open(mdf, encoding="utf-8") as fh:
            text = fh.read()
        new = re.sub(r"^(- \*\*Status:\*\*).*$", lambda m: m.group(1) + " " + status, text, count=1, flags=re.M)
        if new != text:
            write_text(mdf, new)
    if status not in STATUS_SECTIONS or not os.path.exists(CATALOGUE):
        return
    with open(CATALOGUE, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    link = "](" + meta["localMd"] + ")"
    idx = next((i for i, l in enumerate(lines) if l.startswith("|") and link in l), None)
    if idx is None:
        return
    # which section is the row in now?
    sec = next((lines[i] for i in range(idx, -1, -1) if lines[i].startswith("## ")), "")
    target = STATUS_SECTIONS[status]
    if sec.strip() == target:
        return
    cells = [c.strip() for c in lines[idx].strip().strip("|").split("|")]
    was_read, to_read = sec.strip() == STATUS_SECTIONS["read"], status == "read"
    if was_read and not to_read and len(cells) >= 6:
        del cells[4]                                     # drop "Finished"
    if to_read and not was_read and len(cells) >= 5:
        cells.insert(4, datetime.now().strftime("%Y-%m-%d"))
    row = "| " + " | ".join(cells) + " |"
    del lines[idx]
    try:
        t = next(i for i, l in enumerate(lines) if l.strip() == target)
    except StopIteration:                                # create the section before "## ✅ Read" (or at the end)
        hdr = ["", target, "", "| Paper | Topic | Tags | Added | Notes |", "|-------|-------|------|-------|-------|"]
        r = next((i for i, l in enumerate(lines) if l.strip() == STATUS_SECTIONS["read"]), len(lines))
        lines[r:r] = hdr[1:] + [""]
        t = r
    # end of the table that follows the heading
    j = t + 1
    while j < len(lines) and not lines[j].startswith("|"):
        j += 1
    while j < len(lines) and lines[j].startswith("|"):
        j += 1
    lines.insert(j, row)
    write_text(CATALOGUE, "\n".join(lines))


def sync_projects(meta, projects):
    """Project tags: the notes' Tags line and the CATALOGUE.md Tags cell list them."""
    tags = ", ".join(projects)
    mdf = md_path(meta)
    if os.path.exists(mdf):
        with open(mdf, encoding="utf-8") as fh:
            text = fh.read()
        new = re.sub(r"^(- \*\*Tags:\*\*).*$", lambda m: m.group(1) + (" " + tags if tags else " "), text, count=1, flags=re.M)
        if new != text:
            write_text(mdf, new)
    if not os.path.exists(CATALOGUE):
        return
    with open(CATALOGUE, encoding="utf-8") as fh:
        lines = fh.read().split("\n")
    link = "](" + meta["localMd"] + ")"
    for i, l in enumerate(lines):
        if l.startswith("|") and link in l:
            parts = l.split("|")
            if len(parts) > 4:
                parts[3] = " " + tags + " "
                lines[i] = "|".join(parts)
                write_text(CATALOGUE, "\n".join(lines))
            return


# ---------- project notes: one shared .md per project, Readings/projects/<id>.md ----------
def project_id(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-") or "project"


def project_path(pid):
    if not re.match(r"^[a-z0-9-]{1,120}$", pid):
        raise ValueError("bad project id")
    return inside_root(os.path.join("projects", pid + ".md"), ".md")


# ---------- db ----------
def doc_get(path):
    p = segs(path)
    if len(p) % 2:
        raise ValueError("not a document path")
    if len(p) == 2 and p[0] == "projects":
        f = project_path(p[1])
        if not os.path.exists(f):
            return {"exists": False}
        with open(f, encoding="utf-8") as fh:
            text = fh.read()
        at = datetime.fromtimestamp(os.path.getmtime(f), timezone.utc).isoformat().replace("+00:00", "Z")
        return {"exists": True, "data": {"text": text, "updatedAt": at}}
    if len(p) == 2 and p[0] == "papers":
        try:
            meta = paper_meta(p[1])
        except KeyError:
            return {"exists": False}
        mdf = md_path(meta)
        if os.path.exists(mdf):
            with open(mdf, encoding="utf-8") as f:
                meta["notes"] = f.read()
            meta["notesUpdatedAt"] = datetime.fromtimestamp(os.path.getmtime(mdf), timezone.utc).isoformat().replace("+00:00", "Z")
        rvf = review_path(meta)
        if os.path.exists(rvf):
            with open(rvf, encoding="utf-8") as f:
                meta["review"] = f.read()
            meta["reviewUpdatedAt"] = datetime.fromtimestamp(os.path.getmtime(rvf), timezone.utc).isoformat().replace("+00:00", "Z")
        return {"exists": True, "data": meta}
    data = load(os.path.join(DB, *p) + ".json")
    return {"exists": data is not None, "data": data}


def col_get(path):
    p = segs(path)
    if not len(p) % 2:
        raise ValueError("not a collection path")
    d = os.path.join(DB, *p)
    docs = []
    if os.path.isdir(d):
        for name in sorted(os.listdir(d)):
            if name.endswith(".json"):
                data = load(os.path.join(d, name))
                if data is not None:
                    docs.append({"id": name[:-5], "data": data})
    return {"docs": docs}


def write(op, path, data):
    p = segs(path)
    with lock:
        if op == "add":
            if not len(p) % 2:
                raise ValueError("not a collection path")
            new_id = secrets.token_hex(10)
            save(os.path.join(DB, *p, new_id + ".json"), data)
            if p == ["requests"]:
                wake.set()
            return {"id": new_id}
        if len(p) % 2:
            raise ValueError("not a document path")
        if len(p) == 2 and p[0] == "projects":
            pf = project_path(p[1])
            if op == "delete":
                return {}                                # project notes are never deleted from the page
            os.makedirs(os.path.dirname(pf), exist_ok=True)
            write_text(pf, str((data or {}).get("text", "")))
            return {}
        f = os.path.join(DB, *p) + ".json"
        if op == "delete":
            if os.path.exists(f):
                os.remove(f)
            return {}
        cur = load(f, {}) if op == "update" else {}
        old_status, old_projects = cur.get("status"), cur.get("projects")
        cur.update(data or {})
        if len(p) == 2 and p[0] == "papers":
            # notes go to the paper's .md; everything else stays in the metadata file
            notes = cur.pop("notes", None)
            review = cur.pop("review", None)
            cur.pop("notesUpdatedAt", None)
            cur.pop("reviewUpdatedAt", None)
            meta = cur if "localMd" in cur else paper_meta(p[1])
            if notes is not None:
                write_text(md_path(meta), notes)
            if review is not None:
                write_text(review_path(meta), review)
            if cur.get("status") and cur.get("status") != old_status:
                try:
                    sync_status(meta, cur["status"])
                except Exception as e:  # the desk status still saves; the md/catalogue just lag
                    print("status sync failed:", e, flush=True)
            if "projects" in (data or {}) and cur.get("projects") != old_projects:
                try:
                    sync_projects(meta, cur.get("projects") or [])
                except Exception as e:
                    print("project sync failed:", e, flush=True)
        save(f, cur)
        return {}


# ---------- chat via headless Claude Code ----------
def project_lines(meta):
    return "".join("\n- Project note for \"%s\", shared by every paper tagged with that project (the reader's; change only when asked): projects/%s.md"
                   % (n, project_id(n)) for n in meta.get("projects") or [])


def system_prompt(slug, meta):
    pdf = meta["localMd"][:-3] + ".pdf"
    return f"""You are answering in the chat panel of the reader's local Reading Desk page (PDF on the left, notes and chat on the right). The reader is studying: {meta.get('title', slug)} ({meta.get('venue', '')}).

Files, relative to the working directory:
- Notes (shown live on the page): {meta['localMd']}
- PDF: {pdf}
- Extracted text of the PDF, faster than reading the PDF itself: _desk/local/text/{slug}.txt
{project_lines(meta).lstrip(chr(10))}
- The reader's highlights and comments: _desk/local/db/papers/{slug}/annotations/*.json
- What the reader has selected right now: _desk/local/state.json

How to answer:
- Ground answers in the paper and cite pages like (p. 4). Say plainly when the paper doesn't say something, and mark outside knowledge as such.
- Be concise and direct: short paragraphs or bullets, Markdown, no LaTeX.
- Never add to the notes on your own. When one of the reader's questions is settled (your answer covers it, or they say thanks / got it / move on to something new), end that reply with exactly this line on its own: "Add this to your notes?" Ask once per question; skip small talk and points already in the notes.
- If the reader says yes, add to the end of the "## Discussion Highlights" section of the notes file, with the Edit tool, a heading "### <title>" (the reader's main curiosity, a short phrase) followed by one paragraph that answers their question on its own: the answer first, then the reason, with page cites, written so it makes sense later without the chat. Cover the whole exchange on that question, not only your last reply. Then just say it's added. If they say no, drop it.
- Change other parts of the notes only when asked.
- For filing new papers or changing the workflow, follow PROCESS.md."""


def run_claude(slug, text, emit, alive):
    """Run one chat turn; emit(dict) streams events to the page. Returns nothing."""
    meta = paper_meta(slug)
    sessions = load(SESSIONS, {})
    sid = sessions.get(slug)
    for attempt in (0, 1):
        cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
               "--permission-mode", "acceptEdits", "--append-system-prompt", system_prompt(slug, meta),
               "--allowedTools", *TOOLS]
        if sid:
            cmd[2:2] = ["--resume", sid]
        proc = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, bufsize=1)
        proc.stdin.write(text)
        proc.stdin.close()
        chunks, cur, tool, notes_edited, result = [], "", None, False, None
        try:
            for line in proc.stdout:
                if not alive():
                    proc.terminate()
                    return
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("session_id"):
                    sessions = load(SESSIONS, {})
                    sessions[slug] = ev["session_id"]
                    save(SESSIONS, sessions)
                t = ev.get("type")
                if t == "stream_event":
                    e = ev.get("event", {})
                    if e.get("type") == "content_block_start":
                        cb = e.get("content_block", {})
                        if cb.get("type") == "tool_use":
                            tool = cb.get("name")
                            emit({"t": "status", "text": f"using {tool}…"})
                        elif cb.get("type") == "text" and cur:
                            chunks.append(cur)
                            cur = ""
                    elif e.get("type") == "content_block_delta" and e.get("delta", {}).get("type") == "text_delta":
                        cur += e["delta"]["text"]
                        emit({"t": "text", "text": "\n\n".join(chunks + [cur])})
                elif t == "assistant":
                    for c in ev.get("message", {}).get("content", []):
                        if c.get("type") == "tool_use" and c.get("name") in ("Edit", "Write") \
                                and str(c.get("input", {}).get("file_path", "")).endswith(meta["localMd"]):
                            notes_edited = True
                elif t == "result":
                    result = ev
        finally:
            proc.wait()
        if cur:
            chunks.append(cur)
        out = "\n\n".join(chunks).strip() or (result or {}).get("result", "") or ""
        if result and not result.get("is_error"):
            emit({"t": "done", "text": out, "notesEdited": notes_edited})
            return
        if sid and attempt == 0 and not out:
            # stale or missing session: start a fresh one once
            sessions = load(SESSIONS, {})
            sessions.pop(slug, None)
            save(SESSIONS, sessions)
            sid = None
            continue
        err = (result or {}).get("result") or proc.stderr.read().strip()[-500:] or "claude exited without an answer"
        emit({"t": "error", "message": err, "text": out})
        return


# ---------- Agent page: a desk-wide Claude Code session, like a terminal session in Readings/ ----------
AGENT_DOC = os.path.join(DB, "meta", "agent.json")
AGENT_KEY = "__agent__"  # its session id in sessions.json
agent = {"proc": None, "stop": False}


def agent_prompt():
    return f"""You are the reader's Claude Code agent, reached from the Agent page of their local Reading Desk (http://localhost:{PORT}) instead of a terminal. Work exactly as you would in a terminal session in this folder: file and organize papers, write summaries, edit notes, CATALOGUE.md and PROCESS.md, and change the Desk itself (_desk/).

- PROCESS.md describes the workflow and folder layout; follow it, and update it when the workflow changes.
- What the reader has open on the Desk right now: _desk/local/state.json (open paper slug, visible page, last selection).
- The Desk server (_desk/serve.py) runs this session as a child process. Never stop or restart it yourself (desk.sh stop/restart, pkill, kill): that would end this session mid-task. After changing serve.py or desk.sh, end your reply with the line "Restart the server to apply this." and the reader will press Restart server on the page. Changes to reading-desk.html or local-shim.js only need a page reload; say so.
- review/ holds confidential submissions: keep their contents local, never search the web about them.
- Commit or push only when the reader asks.
- The reader sees your replies rendered as Markdown in a chat column: be concise, no LaTeX."""


def agent_doc():
    return load(AGENT_DOC, None) or {"messages": [], "running": False}


def agent_save(d):
    os.makedirs(os.path.dirname(AGENT_DOC), exist_ok=True)
    d["updatedAt"] = now()
    save(AGENT_DOC, d)


def tool_label(name, inp):
    inp = inp or {}
    arg = inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("url") or inp.get("query") \
        or inp.get("description") or ""
    arg = str(arg).replace(ROOT + "/", "")
    return f"{name} {arg[:140]}".strip()


def agent_run(text):
    """One agent turn in a background thread; progress goes to meta/agent so any open page sees it."""
    sessions = load(SESSIONS, {})
    sid = sessions.get(AGENT_KEY)
    with lock:
        d = agent_doc()
        d["messages"] = d["messages"][-400:] + [{"role": "user", "content": text, "at": now()}]
        d["running"], d["live"] = True, {"text": "", "steps": []}
        agent_save(d)
    out, steps, err = "", [], ""
    os.makedirs(LOGS, exist_ok=True)
    try:
        for attempt in (0, 1):
            cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                   "--permission-mode", "auto", "--append-system-prompt", agent_prompt()]
            if sid:
                cmd[2:2] = ["--resume", sid]
            with open(os.path.join(LOGS, "agent.stderr.log"), "a") as log:
                proc = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=log, text=True, bufsize=1)
            agent["proc"], agent["stop"] = proc, False
            proc.stdin.write(text)
            proc.stdin.close()
            chunks, cur, result, last_save = [], "", None, 0.0
            for line in proc.stdout:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if ev.get("session_id") and ev["session_id"] != sid:
                    sid = ev["session_id"]
                    sessions = load(SESSIONS, {})
                    sessions[AGENT_KEY] = sid
                    save(SESSIONS, sessions)
                t = ev.get("type")
                changed = False
                if t == "stream_event":
                    e = ev.get("event", {})
                    if e.get("type") == "content_block_start" and e.get("content_block", {}).get("type") == "text" and cur:
                        chunks.append(cur)
                        cur = ""
                    elif e.get("type") == "content_block_delta" and e.get("delta", {}).get("type") == "text_delta":
                        cur += e["delta"]["text"]
                        changed = True
                elif t == "assistant" and not ev.get("parent_tool_use_id"):
                    for c in ev.get("message", {}).get("content", []):
                        if c.get("type") == "tool_use":
                            steps.append(tool_label(c.get("name", ""), c.get("input")))
                            changed = True
                elif t == "result":
                    result = ev
                if changed and time.time() - last_save > 0.4:
                    last_save = time.time()
                    with lock:
                        d = agent_doc()
                        d["live"] = {"text": "\n\n".join(chunks + [cur]), "steps": steps[-60:]}
                        agent_save(d)
            proc.wait()
            if cur:
                chunks.append(cur)
            out = "\n\n".join(chunks).strip() or (result or {}).get("result", "") or ""
            if agent["stop"]:
                err = "Stopped."
                break
            if result and not result.get("is_error"):
                break
            if sid and attempt == 0 and not out and not steps:
                sessions = load(SESSIONS, {})  # stale session: start a fresh one once
                sessions.pop(AGENT_KEY, None)
                save(SESSIONS, sessions)
                sid = None
                continue
            err = (result or {}).get("result") or f"claude exited without an answer (see {os.path.relpath(LOGS, ROOT)}/agent.stderr.log)"
            break
    except OSError as e:
        err = f"couldn't start claude: {e}"
    finally:
        agent["proc"] = None
        with lock:
            d = agent_doc()
            msg = {"role": "assistant", "content": out, "steps": steps, "at": now()}
            if err:
                msg["error"] = err
            d["messages"].append(msg)
            d["running"] = False
            d.pop("live", None)
            agent_save(d)


def agent_post(body):
    if body.get("stop"):
        p = agent["proc"]
        if p and p.poll() is None:
            agent["stop"] = True
            p.terminate()
        return {}
    if agent.get("thread") and agent["thread"].is_alive():
        raise ValueError("the agent is still working")
    if body.get("reset"):
        d = agent_doc()
        if d.get("messages"):
            os.makedirs(LOGS, exist_ok=True)
            save(os.path.join(LOGS, "agent-" + now().replace(":", "") + ".json"), d)  # keep old conversations
        sessions = load(SESSIONS, {})
        sessions.pop(AGENT_KEY, None)
        save(SESSIONS, sessions)
        agent_save({"messages": [], "running": False})
        return {}
    text = str(body.get("text", "")).strip()
    if not text:
        raise ValueError("empty message")
    agent["thread"] = threading.Thread(target=agent_run, args=(text,), daemon=True)
    agent["thread"].start()
    return {}


def restart_server():
    """Restart the desk: a detached helper waits for this process to exit, then runs desk.sh start.
    (desk.sh restart can't be used from here: pkill never signals its own ancestors, i.e. this server.)"""
    def go():
        time.sleep(0.5)  # let the response go out
        os.makedirs(LOGS, exist_ok=True)
        with open(os.path.join(LOGS, "restart.log"), "a") as log:
            log.write(f"--- {now()}\n")
            log.flush()
            script = f'while kill -0 {os.getpid()} 2>/dev/null; do sleep 0.2; done; exec /bin/zsh "$0" start'
            subprocess.Popen(["/bin/zsh", "-c", script, os.path.join(DESK, "desk.sh")], cwd=ROOT,
                             env={**os.environ, "DESK_NO_OPEN": "1"}, start_new_session=True,
                             stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        os._exit(0)
    threading.Thread(target=go, daemon=True).start()
    return {}


# ---------- Add queue: file requested papers with headless Claude Code ----------
NO_SUMMARY = "<!-- summary: not written yet (use Create summary on the Desk) -->"


def add_prompt(req):
    if req["category"] == "undefined":
        cat = ("none was given. Choose the best fit among the existing top-level categories (see the topic tree in _desk/local/TOPICS.md, "
               "and `ls`). Only if none fits, create one new broad top-level category (one word or two joined by a hyphen, no "
               "subfolders) and add it to the topic tree in _desk/local/TOPICS.md. Never use review/ or undefined/.")
    else:
        cat = req["category"]
    return f"""File a new paper into this reading folder, end to end, without asking questions (nobody is watching this run).

Category: {cat}
URL: {req['url']}
Today: {datetime.now().strftime('%Y-%m-%d')}

Follow PROCESS.md steps 2-6 (read PROCESS.md and CATALOGUE.md first), but do NOT read or summarise the paper: the reader asks for the summary later.
1. Download the PDF with curl (for arXiv abs links use https://arxiv.org/pdf/<id>). Create the category folder with mkdir -p if needed. Check the file really is a PDF (`file`).
2. Name the pair <short-title-or-method>-<firstauthor><year>.pdf/.md in the category folder.
3. Write the .md with only the header of the notes template: the "# <Paper Title>" line and the bullet list (Authors, Venue / Year, Link, Topic, Status: want to read, Tags: empty, Date read: empty), filled from the first page or the abstract page. After the bullets put a blank line and then exactly this line, and nothing else:
{NO_SUMMARY}
4. Add a row under "Want to Read" in CATALOGUE.md, with the Tags and Notes cells empty.
5. Register it on the Reading Desk by writing _desk/local/db/papers/<name>.json with keys: title, short (e.g. "CTC (Graves et al., 2006)"), venue, topic, status ("want to read"), added (today), pdf ("papers/<name>.pdf"), localMd (path of the .md relative to the Readings folder), projects ([]). Copy the shape of the existing files there.

If anything fails (download blocked, not a paper, etc.), stop and explain why in one sentence.
The very last line of your reply must be exactly `SLUG: <name>` on success or `FAILED: <reason>` otherwise."""


def summary_prompt(slug, meta):
    return f"""Write the summary notes for one paper in this reading folder, without asking questions (nobody is watching this run).

Paper: {meta.get('title', slug)}
Notes file: {meta['localMd']}
PDF: {meta['localMd'][:-3]}.pdf (the extracted text, if present and faster: _desk/local/text/{slug}.txt)

1. Read PROCESS.md (the notes template) and one finished .md in another folder as the style reference.
2. Read the paper.
3. Edit the notes file: keep the title and header bullets (fix any that are wrong or empty, but leave Status and Tags as they are). Replace the line
{NO_SUMMARY}
(or, if it is missing, append after the header) with the template sections 1. Main Takeaway, 2. Summary, 3. Methodology, 4. Results, with real content and page cites, then "## Discussion Highlights" with the template comment. If the file already has a Discussion Highlights section, keep it and its content unchanged.
4. In CATALOGUE.md, fill the Notes cell of this paper's row (the row linking to {meta['localMd']}) with a one-line takeaway in the style of the other rows. Change nothing else there.{review_draft_step(meta)}

The very last line of your reply must be exactly `DONE` on success or `FAILED: <reason>` otherwise."""


def review_draft_step(meta):
    """Papers under review/<venue>/ also get Claude's review draft at the end of the notes (never the reader's .review.md)."""
    topic = str(meta.get("topic") or "")
    if not topic.startswith("review/"):
        return ""
    venue = topic.split("/", 1)[1] if "/" in topic else "the venue"
    return f"""
5. This is a submission the reader is reviewing for {venue} (confidential: keep everything local, no web searches about this paper). After Discussion Highlights, add a "## <Venue> Review Draft" section (e.g. "## ICASSP Review Draft") in the same shape as the drafts in the other notes under {topic}/ (read one first): the italic draft disclaimer line, **Summary.**, **Scores (draft scale, adjust)**, a **References** block answering exactly "*Are the references appropriate, without any significant omissions?*" and "*Are there any references that do not appear to be relevant?*", then **Strengths**, **Weaknesses** (most important first), **Questions for the authors** and **Minor issues**. Do not raise anonymity or author-identity issues. Do not create or touch {meta['localMd'][:-3]}.review.md (that is the reader's own review)."""


def set_req(rid, **fields):
    with lock:
        f = os.path.join(DB, "requests", rid + ".json")
        cur = load(f)
        if cur is not None:
            cur.update(fields)
            save(f, cur)


def summarize_request(rid, req):
    set_req(rid, status="adding", startedAt=now(), note=None)
    try:
        meta = paper_meta(req["slug"])
    except (KeyError, ValueError, TypeError):
        return set_req(rid, status="failed", note="no such paper on the desk", finishedAt=now())
    os.makedirs(LOGS, exist_ok=True)
    cmd = ["claude", "-p", "--output-format", "json", "--permission-mode", "acceptEdits", "--allowedTools", *TOOLS]
    try:
        with open(os.path.join(LOGS, rid + ".log"), "w", encoding="utf-8") as log:
            proc = subprocess.run(cmd, cwd=ROOT, input=summary_prompt(req["slug"], meta), stdout=subprocess.PIPE,
                                  stderr=log, text=True, timeout=ADD_TIMEOUT)
            log.write("\n--- stdout ---\n" + proc.stdout)
        out = (load_json_str(proc.stdout) or {}).get("result", "") or ""
    except subprocess.TimeoutExpired:
        return set_req(rid, status="failed", note="took longer than 20 minutes", finishedAt=now())
    except OSError as e:
        return set_req(rid, status="failed", note=f"couldn't start claude: {e}", finishedAt=now())
    try:
        with open(md_path(meta), encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        text = ""
    if re.search(r"^DONE\s*$", out, re.M) and NO_SUMMARY not in text and "## 1." in text:
        return set_req(rid, status="done", title=meta.get("short") or meta.get("title"), finishedAt=now())
    f = re.search(r"^FAILED:\s*(.+)$", out, re.M)
    note = f.group(1).strip() if f else "the summary wasn't written (see the log)"
    set_req(rid, status="failed", note=note, finishedAt=now())


def file_request(rid, req):
    if req.get("kind") == "summarize":
        return summarize_request(rid, req)
    set_req(rid, status="adding", startedAt=now(), note=None)
    os.makedirs(LOGS, exist_ok=True)
    log_path = os.path.join(LOGS, rid + ".log")
    cmd = ["claude", "-p", "--output-format", "json", "--permission-mode", "acceptEdits", "--allowedTools", *ADD_TOOLS]
    try:
        with open(log_path, "w", encoding="utf-8") as log:
            proc = subprocess.run(cmd, cwd=ROOT, input=add_prompt(req), stdout=subprocess.PIPE, stderr=log,
                                  text=True, timeout=ADD_TIMEOUT)
            log.write("\n--- stdout ---\n" + proc.stdout)
        out = (load_json_str(proc.stdout) or {}).get("result", "") or ""
    except subprocess.TimeoutExpired:
        return set_req(rid, status="failed", note="took longer than 20 minutes", finishedAt=now())
    except OSError as e:
        return set_req(rid, status="failed", note=f"couldn't start claude: {e}", finishedAt=now())
    m = re.search(r"^SLUG:\s*([A-Za-z0-9_\-.]+)\s*$", out, re.M)
    if m:
        slug = m.group(1)
        try:
            meta = paper_meta(slug)
            if os.path.exists(inside_root(meta["localMd"][:-3] + ".pdf", ".pdf")):
                return set_req(rid, status="done", slug=slug, title=meta.get("short") or meta.get("title"), finishedAt=now())
        except (KeyError, ValueError, TypeError):
            pass
        return set_req(rid, status="failed", note=f"Claude said {slug} but the desk record or PDF is missing", finishedAt=now())
    f = re.search(r"^FAILED:\s*(.+)$", out, re.M)
    note = f.group(1).strip() if f else (out.strip().splitlines() or ["no answer"])[-1][:300]
    set_req(rid, status="failed", note=note, finishedAt=now())


def load_json_str(s):
    try:
        return json.loads(s)
    except ValueError:
        return None


def add_worker():
    # requests left "adding" by a server that was stopped mid-run go back in the queue
    for d in col_get("requests")["docs"]:
        if d["data"].get("status") == "adding":
            set_req(d["id"], status="queued")
    while True:
        queued = sorted((d for d in col_get("requests")["docs"] if d["data"].get("status") == "queued"),
                        key=lambda d: d["data"].get("createdAt", ""))
        if not queued:
            wake.wait()
            wake.clear()
            continue
        d = queued[0]
        try:
            file_request(d["id"], d["data"])
        except Exception as e:  # keep the worker alive whatever happens
            set_req(d["id"], status="failed", note=f"server error: {e}", finishedAt=now())


# ---------- passcode for other devices (only when DESK_HOST isn't loopback) ----------
def read_or_create(path, make):
    try:
        with open(path, encoding="utf-8") as f:
            v = f.read().strip()
        if v:
            return v
    except OSError:
        pass
    v = make()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(v + "\n")
    return v


def new_passcode():
    abc = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes, easy to type on a phone
    return "-".join("".join(secrets.choice(abc) for _ in range(4)) for _ in range(3))


PASSCODE = read_or_create(PASSFILE, new_passcode) if LAN else None
# the cookie is derived from the passcode, so changing the passcode logs every device out
SESSION = hmac.new(read_or_create(SECRETFILE, lambda: secrets.token_hex(32)).encode(), (PASSCODE or "").encode(),
                   hashlib.sha256).hexdigest() if LAN else None
fails = {}  # ip -> (count, locked_until)


def lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("10.255.255.255", 1))
            return sk.getsockname()[0]
    except OSError:
        return None


def login_page(msg=""):
    note = f'<p class="err">{msg}</p>' if msg else ""
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reading Desk</title><style>
:root{{--bg:#e9ecf0;--panel:#fff;--ink:#1a1e25;--muted:#5e6774;--line:#d8dce3;--accent:#1f7a5c;--danger:#b3261e}}
@media (prefers-color-scheme:dark){{:root{{--bg:#15181d;--panel:#1d2128;--ink:#e6e9ee;--muted:#9aa3b0;--line:#30363f;--accent:#4cc49a;--danger:#f2867e}}}}
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--ink);font:15px system-ui,-apple-system,sans-serif;padding:16px;box-sizing:border-box}}
form{{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:24px;width:min(340px,100%);display:grid;gap:12px}}
h1{{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0}}
input{{font:16px ui-monospace,Menlo,monospace;padding:10px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--ink)}}
button{{font:inherit;padding:10px;border:0;border-radius:6px;background:var(--accent);color:#fff;cursor:pointer}}
p{{margin:0;color:var(--muted);font-size:13px;line-height:1.45}} .err{{color:var(--danger)}}
</style></head><body><form method="post" action="/login">
<h1>Reading Desk</h1><p>Enter the passcode from <code>_desk/local/passcode</code> on this computer.</p>{note}
<input name="passcode" autocomplete="current-password" autocapitalize="off" autocorrect="off" spellcheck="false" autofocus aria-label="Passcode">
<button type="submit">Open the desk</button></form></body></html>"""


# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def from_this_mac(self):
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1") and self.headers.get("Host") in LOCAL_HOSTS

    def allowed_host(self):
        if not LAN:
            return self.headers.get("Host") in LOCAL_HOSTS
        return bool(re.match(r"^[A-Za-z0-9.\-\[\]:]{1,255}$", self.headers.get("Host") or ""))

    def logged_in(self):
        if self.from_this_mac():
            return True
        if not LAN:
            return False
        m = re.search(r"(?:^|;\s*)desk_session=([0-9a-f]{64})", self.headers.get("Cookie") or "")
        return bool(m) and hmac.compare_digest(m.group(1), SESSION)

    def authed(self):
        origin = self.headers.get("Origin")
        return self.allowed_host() and self.logged_in() and self.headers.get("X-Desk-Token") == TOKEN and \
            (origin is None or origin == "http://" + self.headers.get("Host"))

    def login(self):
        ip = self.client_address[0]
        count, until = fails.get(ip, (0, 0))
        if until > time.time():
            return self.send(429, login_page("Too many wrong tries. Wait a few minutes."), "text/html; charset=utf-8")
        form = parse_qs(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)).decode("utf-8", "replace"))
        given = (form.get("passcode") or [""])[0].strip().lower()
        if not hmac.compare_digest(given.encode(), PASSCODE.encode()):
            count += 1
            fails[ip] = (count, time.time() + 300 if count >= 5 else 0)
            time.sleep(1)
            return self.send(401, login_page("Wrong passcode."), "text/html; charset=utf-8")
        fails.pop(ip, None)
        self.send_response(303)
        self.send_header("Set-Cookie", f"desk_session={SESSION}; HttpOnly; SameSite=Strict; Path=/; Max-Age=2592000")
        self.send_header("Location", "/")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (json.dumps(body) if ctype == "application/json" else body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.allowed_host():
            return self.send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if not self.logged_in():
            if LAN and u.path in ("/", "/login"):
                return self.send(200, login_page(), "text/html; charset=utf-8")
            return self.send(403, {"error": "forbidden"})
        try:
            if u.path == "/":
                with open(os.path.join(DESK, "reading-desk.html"), encoding="utf-8") as f:
                    page = f.read()
                html = ('<!doctype html><html><head><meta charset="utf-8">'
                        '<meta name="viewport" content="width=device-width,initial-scale=1">'
                        f'<script>window.__DESK_TOKEN={json.dumps(TOKEN)};</script>'
                        '<script src="/local-shim.js"></script></head><body>' + page + "</body></html>")
                return self.send(200, html, "text/html; charset=utf-8")
            if u.path == "/local-shim.js":
                with open(os.path.join(DESK, "local-shim.js"), "rb") as f:
                    return self.send(200, f.read(), "text/javascript; charset=utf-8")
            m = re.match(r"^/papers/([A-Za-z0-9_\-.]+)\.pdf$", u.path)
            if m:
                pdf = inside_root(paper_meta(m.group(1))["localMd"][:-3] + ".pdf", ".pdf")
                with open(pdf, "rb") as f:
                    return self.send(200, f.read(), "application/pdf")
            if not self.authed():
                return self.send(403, {"error": "forbidden"})
            if u.path == "/api/doc":
                return self.send(200, doc_get(q["path"]))
            if u.path == "/api/col":
                return self.send(200, col_get(q["path"]))
            self.send(404, {"error": "not found"})
        except (KeyError, ValueError, OSError) as e:
            self.send(400, {"error": str(e)})

    def do_POST(self):
        if LAN and self.path == "/login" and self.allowed_host():
            return self.login()
        if not self.authed():
            return self.send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            u = urlparse(self.path)
            if u.path == "/api/write":
                return self.send(200, write(body["op"], body["path"], body.get("data")))
            if u.path == "/api/state":
                save(STATE, {**body, "at": now()})
                return self.send(200, {})
            if u.path == "/api/sample":
                return self.sample(body)
            if u.path == "/api/agent":
                return self.send(200, agent_post(body))
            if u.path == "/api/restart":
                if agent.get("thread") and agent["thread"].is_alive():
                    raise ValueError("the agent is still working; stop it first")
                return self.send(200, restart_server())
            self.send(404, {"error": "not found"})
        except (KeyError, ValueError, OSError) as e:
            self.send(400, {"error": str(e)})

    def sample(self, body):
        slug = body["slug"]
        segs(slug)
        paper_meta(slug)
        if body.get("paperText"):
            os.makedirs(TEXT, exist_ok=True)
            with open(os.path.join(TEXT, slug + ".txt"), "w", encoding="utf-8") as f:
                f.write(body["paperText"])
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        ok = [True]

        def emit(ev):
            if not ok[0]:
                return
            try:
                self.wfile.write((json.dumps(ev) + "\n").encode())
                self.wfile.flush()
            except OSError:
                ok[0] = False  # page closed the request (Stop): the run is terminated on the next event

        run_claude(slug, body.get("text", ""), emit, lambda: ok[0])


if __name__ == "__main__":
    os.makedirs(DB, exist_ok=True)
    _d = load(AGENT_DOC, None)
    if _d and _d.get("running"):
        _d["running"] = False
        _d.pop("live", None)
        _d["messages"].append({"role": "assistant", "content": "", "error": "Interrupted: the server restarted.", "at": now()})
        agent_save(_d)
    threading.Thread(target=add_worker, daemon=True).start()
    # With DESK_HOST=0.0.0.0, also hold 127.0.0.1:PORT ourselves. Otherwise another program (seen: a VS Code
    # extension) can bind that more specific address later and silently take every localhost request.
    if HOST in ("0.0.0.0", ""):
        try:
            loop = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
            threading.Thread(target=loop.serve_forever, daemon=True).start()
        except OSError as e:
            print(f"WARNING: 127.0.0.1:{PORT} is held by another program ({e}); localhost:{PORT} will not reach the desk. "
                  f"Find it with: lsof -nP -iTCP:{PORT} -sTCP:LISTEN", flush=True)
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Reading Desk: http://localhost:{PORT}  (Ctrl-C to stop)", flush=True)
    if LAN:
        ip = lan_ip()
        print(f"Other devices: http://{ip or '<this machine IP>'}:{PORT}  passcode: {PASSCODE}  (in {PASSFILE})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
