// Agent Zero chat context selector store for Open Notebook.
// Feeds the Notebooks chip in the chat-input progress row.
// Selection is kept per browser in localStorage and mirrored to the server.

const STORAGE_KEY = 'open_notebook:a0-context:v4';
const V3_STORAGE_KEY = 'open_notebook:a0-context:v3';
const LEGACY_STORAGE_KEY = 'open_notebook:a0-context';
const PROXY_URL = '/api/plugins/open_notebook/proxy';

function stateIsActive(state) {
  if (!state || typeof state !== 'object') return false;
  const sources = state.sources && typeof state.sources === 'object' ? state.sources : {};
  const notes = state.notes && typeof state.notes === 'object' ? state.notes : {};
  return Object.values(sources).some((mode) => mode === 'full' || mode === 'insights')
    || Object.values(notes).some((on) => on === true);
}

function doFetch(...args) {
  return (window.smartFetch || window.fetch)(...args);
}

async function api(method, path, body) {
  const resp = await doFetch(PROXY_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ method: method, path: path, body: body ?? null, headers: {} }),
  });
  if (!resp.ok) throw new Error('HTTP ' + resp.status);
  return resp.json();
}

function makeStore() {
  return {
    isOpen: false,
    loadingNotebooks: false,
    notebooks: [],
    storeError: '',
    mountOk: false,
    // selection[notebookId] = { sources: {id: 'off'|'full'|'insights'}, insights: {srcId: {insId: bool}}, notes: {id: bool} }
    selection: {},
    // Transient expansion state. Notebook rows are navigation, not selection.
    expanded: {},
    // cache for loaded lists, not persisted
    cache: { sources: {}, notes: {}, insights: {} },

    onMount() {
      this.mountOk = true;
      this.loadLocalSelection();
      if (!Object.keys(this.selection).length) this.loadFromServer();
      Object.keys(this.selection).forEach((nb) => this.loadNotebookData(nb));
    },

    // Load persisted selection. v3 auto-selected every note, so the one-time
    // v4 migration clears notes while preserving sources and insight choices.
    // Older legacy selections still reset every source to 'off'.
    loadLocalSelection() {
      let raw = null;
      try {
        raw = localStorage.getItem(STORAGE_KEY);
      } catch (e) {}
      if (!raw) {
        let v3Raw = null;
        try {
          v3Raw = localStorage.getItem(V3_STORAGE_KEY);
        } catch (e) {}
        if (v3Raw) {
          try {
            this.selection = this._migrateV3(JSON.parse(v3Raw) || {});
            this.save();
            this.commit();
          } catch (e) {
            this.selection = {};
          }
          return;
        }
        try {
          raw = localStorage.getItem(LEGACY_STORAGE_KEY);
        } catch (e) {}
        if (raw) {
          try {
            this.selection = this._adopt(JSON.parse(raw) || {});
            this.save();
            this.commit();
          } catch (e) {
            this.selection = {};
          }
          return;
        }
      }
      try {
        const parsed = JSON.parse(raw || '{}') || {};
        this.selection = this._prune(parsed);
        if (Object.keys(this.selection).length !== Object.keys(parsed).length) {
          this.save();
        }
      } catch (e) {
        this.selection = {};
      }
    },

    // Sanitize a legacy or server selection: force every source mode and note
    // off, keeping only insight maps. Used when no v4 local selection exists.
    _adopt(sel) {
      const out = {};
      if (!sel || typeof sel !== 'object') return out;
      for (const nbId of Object.keys(sel)) {
        const st = sel[nbId];
        if (!st || typeof st !== 'object') continue;
        const sources = {};
        for (const srcId of Object.keys(st.sources || {})) {
          sources[srcId] = 'off';
        }
        const notes = {};
        for (const noteId of Object.keys(st.notes || {})) {
          notes[noteId] = false;
        }
        out[nbId] = { sources: sources, insights: st.insights || {}, notes: notes };
      }
      return out;
    },

    // v3 automatically enabled every loaded note, so saved note booleans
    // cannot be distinguished from explicit choices. Reset them once; the
    // source modes and per-insight toggles remain valid.
    _migrateV3(sel) {
      const out = {};
      if (!sel || typeof sel !== 'object') return out;
      for (const nbId of Object.keys(sel)) {
        const st = sel[nbId];
        if (!st || typeof st !== 'object') continue;
        const notes = {};
        for (const noteId of Object.keys(st.notes || {})) {
          notes[noteId] = false;
        }
        out[nbId] = {
          sources: st.sources || {},
          insights: st.insights || {},
          notes: notes,
        };
      }
      return out;
    },

    cleanup() {},

    // Drop notebooks with no selected children. They must not be persisted,
    // mirrored, counted, or sent to the backend as an include-all empty config.
    _prune(sel) {
      const out = {};
      if (!sel || typeof sel !== 'object') return out;
      for (const nbId of Object.keys(sel)) {
        const state = sel[nbId];
        if (stateIsActive(state)) out[nbId] = state;
      }
      return out;
    },

    _pruneSelection() {
      this.selection = this._prune(this.selection);
    },

    save() {
      this._pruneSelection();
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(this.selection));
      } catch (e) {
        this.storeError = 'Could not save selection: ' + e.message;
      }
    },

    // Persist and mirror to the server. Only user actions call this.
    commit() {
      try {
        this.save();
      } catch (e) {
        this.storeError = 'save failed: ' + e.message;
      }
      try {
        this.syncToServer();
      } catch (e) {
        this.storeError = 'sync failed: ' + e.message;
      }
    },

    // Adopt the server mirror when local storage is empty (for example, a new browser).
    async loadFromServer() {
      const ctxId = (typeof window.getContext === 'function' && window.getContext()) || '';
      if (!ctxId) return;
      try {
        const resp = await doFetch('/api/plugins/open_notebook/context_selection?context_id=' + encodeURIComponent(ctxId));
        if (!resp.ok) return;
        const data = await resp.json();
        if (!Object.keys(this.selection).length && data && data.selection && typeof data.selection === 'object') {
          this.selection = this._adopt(data.selection);
          this.save();
        }
      } catch (e) {
        console.warn('[OpenNotebook] server selection load failed:', e.message);
      }
    },

    // Mirror the selection to the server, keyed by the active chat's context id,
    // so the opennotebook_chat tool can read it. Failures are non-fatal.
    syncToServer() {
      let ctxId = '';
      try {
        ctxId = (typeof window.getContext === 'function' && window.getContext()) || '';
      } catch (e) {
        console.warn('[OpenNotebook] context lookup failed:', e.message);
        return;
      }
      if (!ctxId) return;
      doFetch('/api/plugins/open_notebook/context_selection', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ context_id: ctxId, selection: this.selection }),
      }).catch((e) => console.warn('[OpenNotebook] context sync failed:', e.message));
    },

    toggleOpen() {
      this.isOpen = !this.isOpen;
      if (this.isOpen) this.loadNotebooks();
    },

    close() {
      this.isOpen = false;
    },

    async loadNotebooks() {
      this.loadingNotebooks = true;
      try {
        const data = await api('GET', '/api/notebooks');
        this.notebooks = Array.isArray(data) ? data : (data.data || []);
      } catch (e) {
        console.warn('[OpenNotebook] load notebooks failed:', e.message);
        this.notebooks = [];
        this.storeError = 'Could not load notebooks: ' + e.message;
      } finally {
        this.loadingNotebooks = false;
      }
    },

    async loadNotebookData(nbId) {
      try {
        const sources = await api('GET', '/api/sources?notebook_id=' + encodeURIComponent(nbId));
        const notes = await api('GET', '/api/notes?notebook_id=' + encodeURIComponent(nbId));
        const srcList = Array.isArray(sources) ? sources : (sources.data || []);
        const noteList = Array.isArray(notes) ? notes : (notes.data || []);
        this.cache.sources[nbId] = srcList;
        this.cache.notes[nbId] = noteList;
        const state = this.selection[nbId];
        for (const src of srcList) {
          await this.loadInsights(src.id);
          src.has_insights = (src.insights_count || 0) > 0 || (this.cache.insights[src.id] || []).length > 0;
          if (state && !state.sources[src.id]) {
            state.sources[src.id] = 'off';
          }
        }
        for (const note of noteList) {
          if (state && state.notes[note.id] === undefined) state.notes[note.id] = false;
        }
        if (state) this.commit();
      } catch (e) {
        console.warn('[OpenNotebook] load notebook data failed:', e.message);
      }
    },

    async loadInsights(srcId) {
      const main = (typeof window !== 'undefined' && window.Alpine && window.Alpine.store) ? window.Alpine.store('openNotebookStore') : null;
      if (main && typeof main.loadInsights === 'function') {
        await main.loadInsights(srcId);
        if (main.insightCache && main.insightCache[srcId]) {
          this.cache.insights[srcId] = main.insightCache[srcId];
        }
        return;
      }
      // DEGRADED FALLBACK: when the canvas panel is closed (main store not loaded),
      // v2 fetches insights directly. The main store is the single source of truth
      // whenever it is loaded. This path should not be reached in normal use.
      if (this.cache.insights[srcId]) return;
      try {
        const data = await api('GET', '/api/sources/' + encodeURIComponent(srcId) + '/insights');
        this.cache.insights[srcId] = Array.isArray(data) ? data : (data.data || []);
      } catch (e) {
        this.cache.insights[srcId] = [];
      }
    },

    ensureState(nbId) {
      if (!this.selection[nbId]) {
        this.selection[nbId] = { sources: {}, insights: {}, notes: {} };
      }
      return this.selection[nbId];
    },

    isNotebookActive(nbId) {
      return stateIsActive(this.selection[nbId]);
    },

    isNotebookExpanded(nbId) {
      return this.expanded[nbId] === true;
    },

    async toggleNotebookExpanded(nbId) {
      try {
        this.expanded[nbId] = !this.isNotebookExpanded(nbId);
        if (this.isNotebookExpanded(nbId) && !this.cache.sources[nbId]) {
          await this.loadNotebookData(nbId);
        }
      } catch (e) {
        this.storeError = 'Notebook expansion failed: ' + e.message;
      }
    },

    sourcesFor(nbId) {
      return this.cache.sources[nbId] || [];
    },

    notesFor(nbId) {
      return this.cache.notes[nbId] || [];
    },

    insightsFor(nbId, srcId) {
      return this.cache.insights[srcId] || [];
    },

    sourceMode(nbId, srcId) {
      const state = this.selection[nbId];
      return (state && state.sources[srcId]) || 'off';
    },

    setSourceMode(nbId, srcId, mode) {
      this.ensureState(nbId).sources[srcId] = mode;
      this.commit();
      if (mode === 'insights') this.loadInsights(srcId);
    },

    setAllSources(nbId) {
      this._setSources(nbId, 'full');
    },

    setNoSources(nbId) {
      this._setSources(nbId, 'off');
    },

    _setSources(nbId, mode) {
      const state = this.ensureState(nbId);
      const sourceIds = new Set([
        ...this.sourcesFor(nbId).map((src) => src.id),
        ...Object.keys(state.sources || {}),
      ]);
      for (const srcId of sourceIds) state.sources[srcId] = mode;
      this.commit();
    },

    isInsightEnabled(nbId, srcId, insId) {
      const state = this.selection[nbId];
      const map = state && state.insights[srcId];
      return !map || map[insId] !== false;
    },

    toggleInsight(nbId, srcId, insId) {
      const state = this.ensureState(nbId);
      state.insights[srcId] = state.insights[srcId] || {};
      state.insights[srcId][insId] = !this.isInsightEnabled(nbId, srcId, insId);
      this.commit();
    },

    isNoteEnabled(nbId, noteId) {
      const state = this.selection[nbId];
      return !!state && state.notes[noteId] === true;
    },

    toggleNote(nbId, noteId) {
      const state = this.ensureState(nbId);
      state.notes[noteId] = !this.isNoteEnabled(nbId, noteId);
      this.commit();
    },

    setAllNotes(nbId) {
      this._setNotes(nbId, true);
    },

    setNoNotes(nbId) {
      this._setNotes(nbId, false);
    },

    _setNotes(nbId, enabled) {
      const state = this.ensureState(nbId);
      const noteIds = new Set([
        ...this.notesFor(nbId).map((note) => note.id),
        ...Object.keys(state.notes || {}),
      ]);
      for (const noteId of noteIds) state.notes[noteId] = enabled;
      this.commit();
    },

    get activeNotebookCount() {
      return Object.keys(this.selection).filter((nbId) => this.isNotebookActive(nbId)).length;
    },

    get selectedCount() {
      return this.activeNotebookCount;
    },

    get chipTitle() {
      return this.activeNotebookCount ? 'Notebook context: ' + this.countsLabel : 'Choose notebook context';
    },

    get countsLabel() {
      let full = 0;
      let insights = 0;
      let notes = 0;
      Object.keys(this.selection).forEach((nb) => {
        const state = this.selection[nb];
        Object.values(state.sources).forEach((mode) => {
          if (mode === 'full') full += 1;
        });
        Object.keys(state.sources).forEach((srcId) => {
          if (state.sources[srcId] !== 'insights') return;
          (this.cache.insights[srcId] || []).forEach((ins) => {
            if (this.isInsightEnabled(nb, srcId, ins.id)) insights += 1;
          });
        });
        Object.values(state.notes).forEach((on) => {
          if (on === true) notes += 1;
        });
      });
      return this.activeNotebookCount + ' notebook(s), ' + full + ' full, ' + insights + ' insights, ' + notes + ' notes';
    },
  };
}

if (window.Alpine) {
  Alpine.store('openNotebookContext', makeStore());
  console.info('[OpenNotebookContext] store registered (direct)');
} else {
  document.addEventListener('alpine:init', () => {
    Alpine.store('openNotebookContext', makeStore());
  });
}

export const store = null;
