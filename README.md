# 🎙️ Open Notebook Plugin for Agent Zero

> **Version: 0.7.0**

> **Browse notebooks, manage sources, take notes, find content by name, and generate AI podcast episodes — all from the Agent Zero sidebar.**

A knowledge management plugin that bridges [Open Notebook](https://github.com/lfnovo/open-notebook) into Agent Zero's WebUI, providing a full sidebar panel with notebook browsing, source management, notes CRUD, name-based lookup, and async podcast generation.

---

## ✨ Features

### Notebooks
- Browse all notebooks with source/note counts and last-updated timestamps
- Hierarchical tree view for a bird's-eye overview
- Create notebooks from chat or sidebar — natural-language requests like `create a notebook named tester` and `open notebook tester` map to the create flow automatically
- Name-based resolution for notebooks (case-insensitive, emoji-stripped); case-insensitive substring matching for source and note names
- Inline rename UI (no browser `prompt()` dialogs)

### Sources
- Import by **URL**, **raw text**, or **local file path**
- Auto-detection cascade: URL → File → Text
- Local files with known extensions (`.pdf`, `.doc`, `.docx`, `.txt`, `.md`, `.rtf`, `.odt`, `.epub`, `.html`, `.htm`, `.csv`) are automatically read and uploaded — no manual file handling needed
- Processing status with colored badges (`✅ completed`, `⏳ processing`, `❌ failed`)
- Source detail panel with metadata and full content viewer
- Delete sources from the panel

### Notes
- Full CRUD: list, create, read, update, delete
- Collaborative note creation — say "note this down" and the agent composes the note from conversation context
- Confirmation gates on destructive operations
- Inline editing — edit note title and content from the ⋮ menu in the Notes tab
- Row ⋮ menus (notes, sources, notebooks, episodes, sessions) anchor to their trigger: they open below when there is room and flip above when the row sits near the bottom, staying inside the scrolling list and the viewport on mobile

### Chat Context
- Chat window context panel (Chat tab → **Context** button) controls what a notebook chat can see
- Each source can be set to **Off**, **Full text**, or **Insights**; in Insights mode each insight toggles individually
- Each note toggles **On** or **Off** independently
- Footer counts enabled insights, full-text sources, and included notes
- Selections persist per notebook in browser storage and are restored on reload
- Chat requests send only the enabled items as a structured context object

### Notebook Chat Bridge
- `opennotebook_chat:ask` answers from the notebook's selected sources, insights and notes. Agent Zero's own model writes the answer.
- Selection comes from the Notebooks chip in the chat input: per-source Off / Full text / Insights, per-insight toggles, and note On/Off. It is stored per chat on the server.
- Notebook rows only **expand/collapse** their options. They do not select or clear notebook context. Sources and notes are independent, following the same workflow as the canvas Chat Context panel.
- A notebook is active only when at least one source or note is selected. Expanded or all-Off notebooks are omitted from the badge, footer counts, stored selection, and server mirror.
- The chip has **All** / **None** buttons for sources (All = Full text) and for notes. Notes are **Off by default** and only explicit choices are grounded.
- Sources default to Off. Insights mode uses a source's existing insights when present, otherwise full text. Automatic grounding considers every selected notebook in selection order, with up to 8,000 characters per item and 20,000 characters of content total. The chat is told to warn when selected content is shortened or omitted. If retrieval fails or reaches its shared 30-second deadline, earlier results are kept and the chat is told what happened.
- Only explicit selections are sent. Every known source and note is named in the request, and an empty selection is never sent as include-all.
- No notebook LLM call is made per turn. The notebook's providers run only for transformations or podcast generation.
- `ask` never creates a chat session. `new_session` and `history` remain for app-level conversations.

### Name-Based Lookup
- Substring search for sources and notes by name within a notebook
- Case-insensitive; the query may match a title or a title may contain the query
- Returns unified results with type, name, ID, and status

### Podcast Generation
- Async multi-stage pipeline: outline → transcript → TTS audio
- Episode profile selection (format/style)
- Speaker config auto-injected from episode profile — no manual speaker selection needed
- Real-time pipeline-stage detection (sources loaded → outline → transcript → TTS)
- Episode management: list, get details, retry failed, delete
- Send transcript to Agent Zero chat
- Homepage generation with notebook selector dropdown; notebook tab shows episode list only

### Infrastructure
- **Reverse proxy** for remote access — frontend calls route through Agent Zero's API so remote clients can reach the Open Notebook backend without direct `localhost:5055` access
- **File upload bridge** — base64 multipart encoding allows file uploads through the proxy
- **Read-only mode** — optionally prevent all write/delete operations
- **Confirmation gates** — optionally require confirmation before destructive operations
- **Shared HTTP client** — lazy-singleton `httpx.AsyncClient` with connection pooling

---

## 🏗️ Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                    AGENT ZERO FRAMEWORK                          │
│                                                                  │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐          │
│  │  browse   │  │  manage  │  │  notes   │  │  sources │          │
│  │ 🔍        │  │ ⚙️        │  │ 📝       │  │ 📚       │          │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘          │
│       └──────────────┴──────────────┴──────────────┘              │
│                          │                                       │
│                   ┌──────▼──────┐                                │
│                   │   query     │     ┌────────────┐             │
│                   │ 🤖 find     │     │  podcasts  │             │
│                   └──────┬──────┘     │ 🎙️ async   │             │
│                          │            └─────┬──────┘             │
│                          ▼                  ▼                     │
│              ┌──────────────────────────────────┐               │
│              │       REVERSE PROXY (api/)        │               │
│              │   JSON + binary + file uploads    │               │
│              └───────────────┬──────────────────┘               │
│                              │                                   │
└──────────────────────────────┼───────────────────────────────────┘
                               │
                    ┌──────────▼──────────┐
                    │   OPEN NOTEBOOK      │
                    │   host:5055          │
                    │   Notebooks · RAG    │
                    │   TTS · Embeddings   │
                    └─────────────────────┘
```

### Plugin Components

| Component | File(s) | Purpose |
|-----------|---------|---------|
| **Tools** (7) | `tools/opennotebook_*.py` | Agent-facing tools with method routing |
| **Reverse Proxy** | `api/proxy.py` | Bridges frontend ↔ Open Notebook backend |
| **HTTP Client** | `client.py` | Lazy-singleton `httpx.AsyncClient` with pooling |
| **Config** | `config.py`, `default_config.yaml` | Typed settings with env-var fallback, plus custom URL validation and active-backend resolution |
| **Settings UI** | `webui/config.html` | Plugin settings screen (API URL, custom URL list, active backend) |
| **Shared Helpers** | `shared.py` | Date/status formatting, name resolution, error translation |
| **Error Handler** | `errors.py` | HTTP/httpx exceptions → human-readable messages |
| **WebUI Store** | `webui/open_notebook-store.js` | Alpine.js reactive store (1,711 lines) |
| **Canvas Panel** | `webui/canvas-panel.html` | Sidebar UI template (646 lines) |
| **Styles** | `webui/open_notebook.css` | Panel styling |
| **Skills** (3) | `skills/` | Meta-skill, podcast workflow, research workflow |
| **Prompts** (6) | `prompts/default/` | Tool descriptions injected into agent context |
| **Hooks** | `hooks.py` | Lifecycle hooks: agent_init, uninstall, config resolution |

---

## 🔧 Installation

### Prerequisites

- [Agent Zero](https://github.com/frdel/AgentZero) running (Docker or local)
- [Open Notebook](https://github.com/lfnovo/open-notebook) backend running on port `5055`

### Steps

1. **Install the plugin** from the Agent Zero Plugins UI, or clone into your plugins directory:
   ```bash
   cd /a0/usr/plugins/
   git clone https://github.com/twilso24/open_notebook_agent_zero.git open_notebook
   ```

2. **Restart Agent Zero** — the plugin auto-initializes via `hooks.py`, checking backend connectivity and dependencies.

3. **Verify connection** — in the Agent Zero chat:
   ```json
   {
       "tool_name": "opennotebook_manage",
       "tool_args": { "action": "status" }
   }
   ```

### Configuration

Settings are managed via the Plugins UI or `default_config.yaml`:

| Setting | Default | Description |
|---------|---------|-------------|
| `api_url` | `http://host.docker.internal:5055` | Open Notebook backend URL (Docker Desktop) |
| `read_only` | `false` | Prevents all write/delete operations |
| `confirmations` | `true` | Requires confirmation before destructive operations |
| `custom_urls` | `[]` | Optional list of named backend URLs (`name` + `url`), up to 10 |
| `custom_urls_active` | `""` | Name of the custom URL to use as the active backend; empty uses `api_url` |

Environment variable `OPEN_NOTEBOOK_API_URL` overrides `api_url` if set.

### Custom URL options

Open **Settings → Plugins → Open Notebook** to manage multiple named Open Notebook
backends. Each entry has a name and an `http://` or `https://` base URL (no query
string, fragment, or embedded credentials). Up to 10 entries are allowed; the list
is optional and defaults to empty.

Pick one entry as the **active backend** to switch the plugin to it. Leaving the
active backend on *Default API URL* (or removing the selected entry) falls back to
`api_url`, then `OPEN_NOTEBOOK_API_URL`, then the built-in default. Existing
installs need no migration: a missing `custom_urls` value reads as an empty list.

> **Non-Docker setups:** Set `api_url` to `http://localhost:5055` if Agent Zero and Open Notebook run on the same host.

---

## 🛠️ Tools Reference

| Tool | Actions | Description |
|------|---------|-------------|
| `opennotebook_browse` | `notebooks`, `notebook`, `tree` | Explore notebooks, inspect details, hierarchical overview |
| `opennotebook_manage` | `status`, `config`, `create` | Check connectivity, view settings, create notebooks |
| `opennotebook_sources` | `list`, `add`, `read`, `delete` | Manage content sources with auto-type detection |
| `opennotebook_notes` | `list`, `create`, `read`, `update`, `delete` | Full CRUD for notebook notes |
| `opennotebook_query` | `find` | Name-based substring lookup for sources and notes |
| `opennotebook_chat` | `ask`, `history`, `new_session`, `search` | Chat with a notebook using grounded context, with no notebook LLM call per turn |
| `opennotebook_podcasts` | `profiles`, `list`, `get`, `generate`, `status`, `retry`, `delete` | Async podcast episode generation and management |

### Skills

| Skill | Trigger | Purpose |
|-------|---------|---------|
| `open_notebook` | "open notebook", "knowledge base", "notebooks" | Meta-skill: tool map, user journeys, setup guidance |
| `open_notebook-podcast` | "create podcast", "podcast generation" | Full async workflow with polling strategy and timing |
| `open_notebook-research` | "find source", "research topic", "look up" | Name-based lookup workflow with cross-tool navigation |

---

## 📋 Usage Examples

### Browse Notebooks
```json
{
    "tool_name": "opennotebook_browse",
    "tool_args": { "action": "notebooks" }
}
```

### Add a Source (URL)
```json
{
    "tool_name": "opennotebook_sources",
    "tool_args": {
        "action": "add",
        "notebook_id": "notebook:uiv698qm1c0kkbfpdp4u",
        "content": "https://example.com/article"
    }
}
```

### Add a Source (Local File)
```json
{
    "tool_name": "opennotebook_sources",
    "tool_args": {
        "action": "add",
        "notebook_id": "notebook:uiv698qm1c0kkbfpdp4u",
        "content": "/path/to/report.pdf"
    }
}
```
The file is automatically detected, read, and uploaded — no manual processing needed.

### Create a Note
```json
{
    "tool_name": "opennotebook_notes",
    "tool_args": {
        "action": "create",
        "notebook_id": "notebook:uiv698qm1c0kkbfpdp4u",
        "title": "Key Findings",
        "content": "The clarity optimization improved average scores by 18.7 points."
    }
}
```

### Find an Item by Name
```json
{
    "tool_name": "opennotebook_query",
    "tool_args": {
        "action": "find",
        "notebook_id": "notebook:uiv698qm1c0kkbfpdp4u",
        "name": "clarity"
    }
}
```

### Generate a Podcast
```json
{
    "tool_name": "opennotebook_podcasts",
    "tool_args": {
        "action": "generate",
        "episode_profile": "tech_discussion",
        "episode_name": "Deep Dive: Clarity Optimization",
        "notebook_id": "notebook:uiv698qm1c0kkbfpdp4u"
    }
}
```
Returns a `job_id` — wait 3–5 minutes, then check status:
```json
{
    "tool_name": "opennotebook_podcasts",
    "tool_args": { "action": "status", "job_id": "returned-job-id" }
}
```

---

## 🎙️ Podcast Pipeline

Podcast generation is a **multi-stage async workflow**:

```
Sources → Outline → Transcript → TTS Audio → Episode
```

| Stage | Typical Duration |
|-------|----------------|
| Outline generation | 2–5 min |
| Transcript generation | 3–8 min |
| TTS audio rendering | 5–15 min |
| **Total** | **10–25 min** |

**Speaker configuration** is automatically fetched from the selected episode profile's `speaker_config` — the proxy injects it transparently for backend compatibility. No separate speaker selection is needed from the plugin.

---

## 📐 Design Principles

- **Action guidance** — every tool response tells the user what to do next
- **Cross-tool navigation** — messages reference related tools (e.g., "Use `opennotebook_browse:notebooks` to see all notebooks")
- **Inline comments** — every method has docstrings explaining purpose and behavior
- **Error recovery** — HTTP exceptions are translated into human-readable messages with suggested fixes
- **Confirmation gates** — destructive operations require explicit confirmation when enabled

---

## 🔄 Changelog

Key milestones from the commit history:

| Commit | Description |
|--------|-------------|
| `0.5.2` | Fix: row ⋮ menus lost their anchoring (transform-offset compensation) and were too low; menus now flip above the trigger and stay inside the clipping pane; mobile taps open menus again (store/panel version lockstep, target-based close guard, safe menu measuring) |
| `0.7.0` | Feature: custom URL options — named Open Notebook backends in plugin settings (up to 10, optional, add/remove rows, inline validation), active-backend selector, server-side URL validation/normalization, proxy and agent_init resolve the active URL, settings screen at `webui/config.html` |
| `0.6.1` | Fix: ground selected notes even from note-only notebooks; remove the three-notebook cap; warn when budget or retrieval limits omit selected content |
| `0.6.0` | Notebooks chip: notebook rows expand/collapse independently; source and note selections are independent with All/None controls; notes default Off; active notebooks derive from selected children; v4 migration preserves sources/insights and resets auto-selected notes |
| `0.5.1` | Mobile tap targets and inline row menus; source insights panel; mobile preset dropdown; store consolidation and review fixes |
| `0.5.0` | Grounded notebook chat from Agent Zero with no per-turn notebook LLM calls; chat input Notebooks context selector; `ask` no longer creates sessions |
| `a0c5f22` | Fix: new sources default off and stay off; only explicit selections are grounded (empty config no longer means include-all); Insights button enables from `insights_count`; storage key v3 with legacy migration |
| `audit-0.3.0` | **Audit fix: qualified imports, telemetry wiring, hooks.py, prompt action key, proxy config** |
| `933d062` | Feature: inline note editing UI for existing notes (version 0.2.1) |
| `e8c425b` | Fix rename notebook/session: replace `prompt()` with inline UI |
| `185b408` | Proxy auto-inject: dynamically fetch `speaker_config` from episode profile for backend compatibility |
| `a2c8cc0` | Remove `speaker_profile` from podcast generation — only pass episode name, profile, content, and instructions |
| `81ad72e` | Refactor: remove generation features from Podcasts tab (episodes list only) |
| `4e85c61` | Fix: restore homepage podcast with notebook selector dropdown |
| `6929366` | Feature: notebook-scoped podcast generation with source content mode toggle |
| `9707af9` | Feature: source detail panel with metadata and content viewer |
| `b006908` | Fix: enable file uploads through base64 multipart proxy bridge |
| `0bce212` | Feature: notebook list refresh button |
| `9941298` | Major plugin overhaul: fix CRUD workflow, remove beta features, fix UI |
| `845379b` | Fix: resolve 6 bugs in sources and query tools |

---

## 📁 Project Structure

```
open_notebook/
├── plugin.yaml              # Plugin manifest
├── config.py                # Settings access (api_url, read_only, confirmations, custom URLs)
├── default_config.yaml      # Default configuration values
├── client.py                # Shared httpx.AsyncClient singleton
├── shared.py                # Formatting, name resolution, error routing
├── errors.py                # HTTP/httpx exception translator
├── hooks.py                 # Lifecycle hooks (agent_init, uninstall)
├── requirements.txt         # httpx>=0.24.0
├── LICENSE                  # MIT
│
├── api/
│   └── proxy.py             # Reverse proxy (JSON + binary + uploads)
│
├── tools/
│   ├── opennotebook_browse.py     # Notebook discovery (272 lines)
│   ├── opennotebook_manage.py     # Status, config, create (215 lines)
│   ├── opennotebook_sources.py    # Source management (785 lines)
│   ├── opennotebook_notes.py      # Notes CRUD (536 lines)
│   ├── opennotebook_query.py      # Name-based lookup (159 lines)
│   ├── opennotebook_podcasts.py   # Podcast generation (654 lines)
│
├── prompts/default/               # Agent tool descriptions (6 files)
│
├── skills/
│   ├── open_notebook/SKILL.md           # Meta-skill
│   ├── open_notebook-podcast/SKILL.md   # Async podcast workflow
│   └── open_notebook-research/SKILL.md  # Name-based lookup workflow
│
├── webui/
│   ├── open_notebook-store.js      # Alpine.js store (1,674 lines)
│   ├── canvas-panel.html           # Sidebar UI template (622 lines)
│   ├── open_notebook.css           # Panel styles
│   ├── config.html                 # Plugin settings screen (custom URL options)
│   └── thumbnail.jpg              # Plugin thumbnail
│
└── extensions/
    ├── python/                    # Backend lifecycle hooks
    └── webui/                     # Frontend lifecycle hooks
```

---

## 📄 License

MIT — see [LICENSE](LICENSE)

---

*Built for [Agent Zero](https://github.com/frdel/AgentZero) • Powered by [Open Notebook](https://github.com/lfnovo/open-notebook)*
