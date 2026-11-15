# Paper Reading Process

How papers are collected, read, and revised in this folder.
**Keep this file current:** whenever the workflow changes, update the steps below and add an entry to the change log.

_Last updated: 2026-11-14_

## Workflow

1. **Link**: the user sends a link to the paper, either here or in the Reading Desk's **Add** field as `{category} {url}`. On the local Desk, the Add field files the paper by itself: the server runs Claude Code in the background (one paper at a time) to do steps 2–6, and the paper appears in the Desk's list when it is done (log: `_desk/local/logs/<id>.log`). A failed request shows its reason in the header; re-add it or ask Claude in the terminal.
2. **Topic**: Claude sorts the paper into a topic, unless the user names one.
3. **Download and file**: save the PDF under its topic folder.
   - Topics can be nested, e.g. `Readings/s2t/ctc/`.
   - The topic tree will change over time. When it does, move the affected files and update the [Topic Tree](#topic-tree) below.
4. **Name the files**: each paper is saved as a pair, a PDF and a notes file, with the same name.
   - Use a readable name instead of the arXiv ID, e.g. `ctc-graves2006.pdf` + `ctc-graves2006.md` rather than `arxiv.1234.pdf`.
   - Naming convention: `<short-title-or-method>-<firstauthor><year>`
5. **Read together** on the Reading Desk (source: `_desk/reading-desk.html`). The main version runs locally: start it with `_desk/desk.sh`, which runs it in the background and opens http://localhost:8765 (`_desk/desk.sh stop` / `restart` / `status`). `_desk/local/desk.env` sets `DESK_HOST=0.0.0.0`, so a phone on the same network can open `http://<Mac IP>:8765` after entering the passcode in `_desk/local/passcode`; this Mac never needs it. `_desk/desk.sh lid on` keeps the Mac awake with the lid closed (`lid off` undoes it).
   - **Local Desk:** notes are the paper's `.md` file itself, so there is nothing to sync, and edits made from the terminal show up on the page within a second. Highlights, chat and queued papers are kept in `_desk/local/db/`. The chat pane runs Claude Code headless in `Readings/`, one session per paper. The page writes the open paper, the visible page and the last selection to `_desk/local/state.json`, so the terminal Claude can see what is selected.
   - **Review tab (papers under `review/`):** where the final review is written, beside the PDF. It starts from template headings (One-line claim, Summary, Strengths, Weaknesses) and saves as you type to `<paper>.review.md` next to the notes, so Claude's draft section in the notes stays as it was. The side-by-side button (two-panel icon, top of the right panel) shows the review in its own column next to Notes/Highlights/Chat. In Highlights, or on a highlight's popup, **Review ▾** adds the passage as a bullet to Summary, Strengths, Weaknesses or Questions: the passage, its section and page, then your comment, e.g. `- passage (Sec. 3.2, p. 4) — comment`. The heading is created if missing. **Insert draft** pulls in Claude's draft. A status (Drafting / Final / Submitted) shows as a tag in the paper list. "Copy plain" strips Markdown for forms that don't render it. In a highlight's popup, Enter saves the comment and Shift+Enter starts a new line.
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

- **Statuses** (exactly one per paper): `want to read`, `reading`, `read`
- **Tags** (any number per paper; the list is still undecided): <a id="tags"></a>
  - _Candidates:_ `implementation`, `previous work`
  - _In use:_ (none yet)

## Notes File Template (`<paper>.md`)

_The template will change over time; edit it here when it does._

```markdown
# <Paper Title>

- **Authors:** 
- **Venue / Year:** 
- **Link:** 
- **Topic:** <topic/subtopic>
- **Status:** want to read | reading | read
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
alignment/
└── audiovisual/
class/
└── introLTI/
interp/
└── reasoning/
review/
└── <venue>/   (one folder per review venue)
s2t/
├── ctc/
├── representation/
└── techreport/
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
| 2026-11-12 | Added topic alignment/audiovisual |
