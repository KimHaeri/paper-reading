# Paper Reading Process

How papers are collected, read, and revised in this folder.
**Keep this file current:** whenever the workflow changes, update the steps below and add an entry to the change log.

_Last updated: 2026-11-14_

## Workflow

1. **Link**: the user sends a link to the paper, either here or in the **Add** field at the top of the Reading Desk's Library sidebar as `{category} {url}`, or just `{url}` to let Claude choose the category (an existing one, or a new broad one if none fits). On the local Desk, the Add field files the paper by itself: the server runs Claude Code in the background (one paper at a time) to do steps 2–6 **without summarising it**. The note gets only its title and header bullets until you press **Create summary** in the Summary tab, which runs another background job to write sections 1–4 and the catalogue's Notes cell (for papers under `review/<venue>/`, also the review draft at the end of the notes; the reader's `.review.md` is never touched). The paper appears in the Desk's list when it is done (log: `_desk/local/logs/<id>.log`). A failed request shows under the Add field (click it for the reason); re-add it or ask Claude in the terminal.
2. **Topic**: Claude sorts the paper into a topic, unless the user names one. It prefers an existing top-level topic and creates a new broad one only when nothing fits.
3. **Download and file**: save the PDF under its topic folder.
   - Keep topics broad (a handful of top-level folders, see the [Topic Tree](#topic-tree)). Finer detail goes in project tags, not subfolders; only `review/<venue>/` nests.
   - The topic tree will change over time. When it does, move the affected files and update the [Topic Tree](#topic-tree) below.
4. **Name the files**: each paper is saved as a pair, a PDF and a notes file, with the same name.
   - Use a readable name instead of the arXiv ID, e.g. `ctc-graves2006.pdf` + `ctc-graves2006.md` rather than `arxiv.1234.pdf`.
   - Naming convention: `<short-title-or-method>-<firstauthor><year>`
5. **Read together** on the Reading Desk (source: `_desk/reading-desk.html`). The main version runs locally: start it with `_desk/desk.sh`, which runs it in the background and opens http://localhost:8765 (`_desk/desk.sh stop` / `restart` / `status`). It is reachable only from this Mac (`_desk/local/desk.env` sets `DESK_HOST=127.0.0.1`, since 2026-12-07). Setting `DESK_HOST=0.0.0.0` would open it to other devices on the network, which log in with the passcode in `_desk/local/passcode`; that would also expose the Agent. `_desk/desk.sh lid on` keeps the Mac awake with the lid closed (`lid off` undoes it).
   - **Local Desk:** notes are the paper's `.md` file itself, so there is nothing to sync, and edits made from the terminal show up on the page within a second. Highlights, chat and queued papers are kept in `_desk/local/db/`. The expand icon at the top of the notes panel hides the paper so Notes/Highlights/Chat/Review fill the window (Esc or the icon again brings the paper back; clicking a highlight does too). The chat pane runs Claude Code headless in `Readings/`, one session per paper. The page writes the open paper, the visible page and the last selection to `_desk/local/state.json`, so the terminal Claude can see what is selected.
   - **Review tab (papers under `review/`):** where the final review is written, beside the PDF. It starts from template headings (One-line claim, Summary, Strengths, Weaknesses) and saves as you type to `<paper>.review.md` next to the notes, so Claude's draft section in the notes stays as it was. The side-by-side button (two-panel icon, top of the right panel) shows the review in its own column next to Notes/Highlights/Chat. In Highlights, or on a highlight's popup, **Review ▾** adds the passage as a bullet to Summary, Strengths, Weaknesses or Questions: the passage, its section and page, then your comment, e.g. `- passage (Sec. 3.2, p. 4) — comment`. The heading is created if missing. **Insert draft** pulls in Claude's draft. A status (Drafting / Final / Submitted) shows as a tag in the paper list. "Copy plain" strips Markdown for forms that don't render it. In a highlight's popup, Enter saves the comment and Shift+Enter starts a new line.
   - **Summary tab:** the paper's `.md` (Claude's templated notes; Edit to change it). Your own writing goes in the shared Project note.
   - **Reading** (click the paper title in the header): the papers you have open. A paper joins when you open it or when an Add finishes, and stays until you close it with ×; closing the paper on screen moves to the next one. *Close others* keeps only the current paper. The list is kept in `_desk/local/db/meta/reading.json`, so it is the same on every device.
   - **Library sidebar** (☰ Library, or the \ key): the paper tree with a text and status/project filter (filtering keeps the folder structure), plus the add box and queue status at the top. It stays open until you hide it, can be dragged wider, and ⤢ expands it to a full-screen table of every paper by category, with venue, status and date added.
   - **Project note:** papers with a project tag get a *Project* tab: one shared note per project, saved as you type to `projects/<project>.md`, so every paper tagged with that project opens the same note. With several projects, a menu picks which one. The strip at the bottom lists the project's papers; click one to open it. Chat can read the note but changes it only when asked.
   - **Agent** (click *Reading Desk* at the top left, or open `localhost:8765/#agent`): Claude Code for the whole folder, so no terminal session is needed. It runs in `Readings/` like a terminal session (reads PROCESS.md, CATALOGUE.md and memory) in auto permission mode, so risky actions are refused instead of asking. It runs on the server: you can close the page mid-task, and a pulsing dot by *Reading Desk* shows it is still working. **Stop** ends a task; **New conversation** starts fresh (old ones are kept in `_desk/local/logs/agent-*.json`); **Restart server** applies changes to `serve.py`/`desk.sh` (the Agent can't restart the server it runs in, so it asks you to press it).
   - **Links to a paper:** `localhost:8765/#paper=<slug>` (slug = `_desk/local/db/papers/<slug>.json`) opens that paper on load or when the hash changes; Research Desk's References tab uses these. Unknown slugs are ignored.
   - **PDF links** work: web links open in a new tab; citation, figure and section links jump within the paper, and **↩ Back** (or Alt+←) returns to where you clicked.
   - **Failed adds:** click "N failed" in the header to see why and dismiss them.
   - **Paper list:** topics A–Z, then `undefined/` (legacy; new papers get a category automatically), then `review/` at the bottom. A dot after a paper shows its status (blue reading, amber skimmed, green read).
   - **Adding a paper (local):** write `_desk/local/db/papers/<name>.json` (title, short, venue, topic, status, added, pdf `papers/<name>.pdf`, localMd).
   - The [claude.ai artifact](https://claude.ai/artifact/DvAFB6V7SPrY7sQiM1GhbF) is a copy for reading away from this machine (e.g. on a phone). It doesn't sync by itself: say "update the artifact" and Claude merges anything new from it into the local Desk, then copies the local Desk (page, PDFs, notes, highlights, chat) to it. Last synced 2026-11-14. The notes below about it still apply:
   - **Left:** the PDF. Select text to Highlight, Comment or Ask Claude.
   - **Top right:** the notes (plus a Highlights tab), updated live.
   - **Bottom right:** chat with Claude about the paper. When a question is settled, Claude asks "Add this to your notes?" (with Yes/No buttons). On yes it adds a `### title` (your main question) and one paragraph answering it to *Discussion Highlights*; nothing is added without asking.   - **Adding a paper:** Claude republishes the page with the PDF at `papers/<name>.pdf` and writes a `papers/<name>` record (metadata plus notes) to the page's store.
   - **Sync:** the page's store holds the live notes. When the user says "sync", Claude copies the notes, highlights and chat takeaways back into the local `.md` file. Questions asked in the terminal are written to both.
6. **Catalogue**: every paper gets a row in [CATALOGUE.md](CATALOGUE.md) under its status. Move the row when the status changes.
   - New papers go under `reading` if we start right away, otherwise under `want to read`.
   - When a paper moves to `read`, fill in the Finished date.

## Statuses & Tags

- **Statuses** (exactly one per paper): `want to read`, `reading`, `skimmed`, `read`. The status menu next to the paper title in the local Desk header sets it, updates the note's Status line and moves the CATALOGUE.md row.
- **Tags** are project tags (any number per paper): <a id="tags"></a>
  - _Projects:_ `CTC`, `owsm`, `membership inference`. The list lives in `_desk/local/db/meta/projects.json`.
  - Set them from the 🏷 Project button next to the status menu on the local Desk; it can also create a new project. The Desk updates the note's Tags line and the CATALOGUE.md Tags cell, and the Library sidebar and table can filter by project.

## Notes File Template (`<paper>.md`)

_The template will change over time; edit it here when it does._

```markdown
# <Paper Title>

- **Authors:** 
- **Venue / Year:** 
- **Link:** 
- **Topic:** <topic/subtopic>
- **Status:** want to read | reading | skimmed | read
- **Tags:** 
- **Date read:** YYYY-MM-DD

## 1. Main Takeaway

## 2. Summary

## 3. Methodology

## 4. Results

## Discussion Highlights
<!-- Q&A with Claude you chose to keep: a ### title (the question) and a paragraph answering it -->
```

## Topic Tree

```
asr/           ASR models and training
audio/         general audio and multimodal
evaluation/    benchmarks, robustness, contamination
llm/           reasoning and language models
review/
└── <venue>/   (one folder per review venue)
speech-data/   speech datasets and curation
```

## Change Log
| Date | Change |
|------|--------|
| 2026-10-21 | Created file |
| 2026-10-21 | Defined the 5-step workflow, the notes template (takeaway / summary / methodology / results) and the naming convention |
| 2026-10-21 | Added CATALOGUE.md (status: want to read / reading / read), with tags left open for later |
| 2026-10-21 | Added the Reading Desk page (PDF, live notes and chat side by side) and the sync step |
| 2026-10-26 | Added the Claude Code route on the Reading Desk (comments sent to the watching session) |
| 2026-10-26 | Removed the Claude Code route because replies were too slow. Questions that need full tools are asked in the terminal. |
| 2026-10-26 | Added the Add field on the Reading Desk (`{category} {url}` goes to a queue that Claude processes) |
| 2026-10-28 | Added the local Reading Desk (`_desk/serve.py`): notes are the .md files, chat runs Claude Code headless, and the selection is shared with the terminal. It is now the main Desk; the claude.ai artifact is frozen. |
| 2026-10-29 | The local Desk's Add field now files papers automatically (background Claude Code run: queued → adding → done/failed). Chat became a tab beside Notes and Highlights, and highlights can be red, yellow or green and filtered by colour. |
| 2026-10-29 | Added topic review/ (papers being reviewed), one subfolder per venue |
| 2026-10-30 | The claude.ai artifact is no longer frozen: "update the artifact" syncs it from the local Desk for phone use |
| 2026-11-06 | Added `_desk/desk.sh` to start, stop and check the local Desk |
| 2026-11-06 | Added topic interp/reasoning |
| 2026-11-06 | Added topic s2t/techreport |
| 2026-11-06 | Added topic s2t/representation |
| 2026-11-07 | Local Desk reachable from other devices (passcode login), and kept awake while running; `desk.sh lid on/off` for lid-closed use |
| 2026-11-08 | Review submissions get a Claude review draft in their notes |
| 2026-11-09 | Local Desk: a Review tab for review/ papers, where final reviews are written and saved to `<paper>.review.md` with a Drafting/Final/Submitted status |
| 2026-11-14 | Review: highlights add quoted bullets (section, page, comment) to Summary/Strengths/Weaknesses/Questions; review starts blank; side-by-side view; Enter saves highlight comments |
| 2026-11-14 | Chat asks before adding to the notes; kept answers are a titled paragraph instead of a Q → A bullet |
| 2026-11-15 | Notes panel can fill the whole window (expand icon, Esc to return) |
| 2026-11-17 | Status menu on the Desk (Read later / Reading / Quick skim / Read; new status `skimmed`); Add works without a category (→ undefined/); review/ sorts last |
| 2026-11-12 | Added topic alignment/audiovisual |
| 2026-11-17 | Added topic s2t/caption |
| 2026-11-17 | Added topic s2t/NA |
| 2026-11-24 | Notes tab renamed Summary; new Notes tab for your own notes (`.mynotes.md`); Library page by category; failed adds can be dismissed; clickable PDF links with Back; paper list and add box moved into a Library sidebar |
| 2026-11-18 | Added topic s2t/owsm |
| 2026-11-23 | Added topic contam |
| 2026-11-24 | Reorganised 12 topics into 5 broad ones (asr, speech-data, evaluation, audio, llm; review unchanged); tags are now project tags (CTC, owsm, membership inference), set from the Desk |
| 2026-11-24 | Adds without a category are auto-classified; new papers are filed without a summary (Create summary button in the Summary tab); sidebar filter keeps the folder tree |
| 2026-11-24 | Shared project notes (`projects/<project>.md`) in a Project tab on every tagged paper |
| 2026-11-30 | Reading list of open papers (header dropdown, × to close) |
| 2026-11-30 | Removed the per-paper Notes tab (`.mynotes.md`); the Project note covers own writing |
| 2026-12-07 | Agent page (click *Reading Desk*): Claude Code for the whole desk without a terminal; Restart server button |
| 2026-12-07 | Desk is this-Mac-only (`DESK_HOST=127.0.0.1`); no access from other devices |
