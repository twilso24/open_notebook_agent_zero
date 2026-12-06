// Behavior tests for the Notebooks chip store.
// Run with: node tests/test_chip_context_behavior.mjs
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import assert from 'node:assert/strict';

const HERE = dirname(fileURLToPath(import.meta.url));
const STORE_PATH = process.env.STORE_PATH || join(HERE, '..', 'webui', 'a0-context-store-v2.js');
const V3_KEY = 'open_notebook:a0-context:v3';
const V4_KEY = 'open_notebook:a0-context:v4';

class MemoryStorage {
    constructor() { this.data = {}; }
    getItem(key) { return Object.hasOwn(this.data, key) ? this.data[key] : null; }
    setItem(key, value) { this.data[key] = String(value); }
    removeItem(key) { delete this.data[key]; }
    clear() { this.data = {}; }
}

const localStorage = new MemoryStorage();
globalThis.localStorage = localStorage;
globalThis.document = { addEventListener() {} };
globalThis.window = {
    Alpine: null,
    getContext: () => 'ctx-test',
    smartFetch: async () => ({ ok: true, json: async () => ({}) }),
};

const source = readFileSync(STORE_PATH, 'utf8').replace(
    'export const store = null;',
    'export { makeStore };'
);
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(source).toString('base64');
const { makeStore } = await import(moduleUrl);

function response(data) {
    return { ok: true, json: async () => data };
}

async function testV3MigrationPreservesSourcesAndTurnsNotesOff() {
    localStorage.clear();
    localStorage.setItem(V3_KEY, JSON.stringify({
        nb1: {
            sources: { s1: 'full', s2: 'insights' },
            insights: { s2: { i1: false } },
            notes: { n1: true, n2: true },
        },
    }));
    const store = makeStore();
    store.loadLocalSelection();

    assert.equal(store.selection.nb1.sources.s1, 'full');
    assert.equal(store.selection.nb1.sources.s2, 'insights');
    assert.equal(store.selection.nb1.insights.s2.i1, false);
    assert.equal(store.selection.nb1.notes.n1, false);
    assert.equal(store.selection.nb1.notes.n2, false);
    assert.ok(localStorage.getItem(V4_KEY), 'v4 selection is persisted');
    console.log('ok - v3 migration preserves sources and turns notes off');
}

async function testV4KeepsExplicitNoteSelections() {
    localStorage.clear();
    localStorage.setItem(V4_KEY, JSON.stringify({
        nb1: { sources: { s1: 'off' }, insights: {}, notes: { n1: true } },
    }));
    const store = makeStore();
    store.loadLocalSelection();
    assert.equal(store.isNoteEnabled('nb1', 'n1'), true);
    assert.equal(store.isNoteEnabled('nb1', 'missing'), false);
    console.log('ok - v4 keeps explicit notes and treats missing notes as off');
}

async function testLegacyAndServerFallbackTurnNotesOff() {
    const store = makeStore();
    const adopted = store._adopt({
        nb1: {
            sources: { s1: 'full', s2: 'insights' },
            insights: { s2: { i1: false } },
            notes: { n1: true, n2: false },
        },
    });
    assert.equal(adopted.nb1.sources.s1, 'off');
    assert.equal(adopted.nb1.sources.s2, 'off');
    assert.equal(adopted.nb1.insights.s2.i1, false);
    assert.equal(adopted.nb1.notes.n1, false);
    assert.equal(adopted.nb1.notes.n2, false);
    console.log('ok - legacy/server fallback keeps sources and notes off');
}

async function testLoadedSourcesAndNotesDefaultOff() {
    localStorage.clear();
    window.smartFetch = async (_url, opts) => {
        const req = JSON.parse(opts.body);
        if (req.path === '/api/sources?notebook_id=nb1') {
            return response([{ id: 's1', title: 'Source 1', insights_count: 0 }]);
        }
        if (req.path === '/api/notes?notebook_id=nb1') {
            return response([{ id: 'n1', title: 'Note 1' }]);
        }
        if (req.path === '/api/sources/s1/insights') return response([]);
        return response({});
    };
    const store = makeStore();
    await store.loadNotebookData('nb1');
    assert.equal(store.sourceMode('nb1', 's1'), 'off');
    assert.equal(store.isNoteEnabled('nb1', 'n1'), false);
    console.log('ok - newly loaded sources and notes default off');
}

async function testSourceBulkActions() {
    const store = makeStore();
    store.cache.sources.nb1 = [{ id: 's1' }, { id: 's2' }];
    store.ensureState('nb1');
    let commits = 0;
    store.commit = () => { commits += 1; };

    store.setAllSources('nb1');
    assert.equal(store.sourceMode('nb1', 's1'), 'full');
    assert.equal(store.sourceMode('nb1', 's2'), 'full');
    assert.equal(commits, 1);

    store.setNoSources('nb1');
    assert.equal(store.sourceMode('nb1', 's1'), 'off');
    assert.equal(store.sourceMode('nb1', 's2'), 'off');
    assert.equal(commits, 2);
    console.log('ok - source All and None are persistent bulk actions');
}

async function testNoteBulkActionsAndCounts() {
    const store = makeStore();
    store.cache.notes.nb1 = [{ id: 'n1' }, { id: 'n2' }];
    store.ensureState('nb1');
    let commits = 0;
    store.commit = () => { commits += 1; };

    store.setAllNotes('nb1');
    assert.equal(store.isNoteEnabled('nb1', 'n1'), true);
    assert.equal(store.isNoteEnabled('nb1', 'n2'), true);
    assert.equal(commits, 1);

    store.setNoNotes('nb1');
    assert.equal(store.isNoteEnabled('nb1', 'n1'), false);
    assert.equal(store.isNoteEnabled('nb1', 'n2'), false);
    assert.equal(commits, 2);

    store.selection = {
        nb1: {
            sources: { s1: 'full' },
            insights: {},
            notes: { n1: true, n2: false },
        },
    };
    assert.match(store.countsLabel, /1 notes$/);
    console.log('ok - note All/None and counts include only explicit selections');
}


async function testNotebookExpansionIsIndependentFromSelection() {
    localStorage.clear();
    const store = makeStore();
    let loads = 0;
    store.loadNotebookData = async () => { loads += 1; };
    store.commit = () => { throw new Error('expansion must not commit'); };

    await store.toggleNotebookExpanded('nb1');
    assert.equal(store.isNotebookExpanded('nb1'), true);
    assert.equal(store.selection.nb1, undefined, 'expanding must not create a selection');
    assert.equal(loads, 1, 'first expansion loads options');

    await store.toggleNotebookExpanded('nb1');
    assert.equal(store.isNotebookExpanded('nb1'), false);
    assert.equal(loads, 1, 'collapse does not reload');
    console.log('ok - notebook expansion never selects or clears context');
}

async function testActiveNotebooksDerivedFromChildren() {
    const store = makeStore();
    store.cache.sources.nb1 = [{ id: 's1' }, { id: 's2' }];
    store.cache.notes.nb1 = [{ id: 'n1' }];
    store.cache.insights.s1 = [];
    store.cache.insights.s2 = [];
    store.ensureState('nb1');
    let commits = 0;
    store.commit = () => { commits += 1; };

    assert.equal(store.isNotebookActive('nb1'), false);
    assert.equal(store.activeNotebookCount, 0);
    store.setSourceMode('nb1', 's1', 'full');
    assert.equal(store.isNotebookActive('nb1'), true);
    assert.equal(store.activeNotebookCount, 1);
    store.setSourceMode('nb1', 's1', 'off');
    assert.equal(store.isNotebookActive('nb1'), false, 'last removed child makes notebook inactive');
    store.toggleNote('nb1', 'n1');
    assert.equal(store.isNotebookActive('nb1'), true);
    assert.equal(store.activeNotebookCount, 1);
    store.setNoNotes('nb1');
    assert.equal(store.isNotebookActive('nb1'), false);
    assert.equal(commits, 4);
    console.log('ok - notebook activity and counts are derived from children');
}

async function testOnlyActiveNotebooksAreSyncedAndPersisted() {
    localStorage.clear();
    const store = makeStore();
    store.selection = {
        empty: { sources: { s: 'off' }, insights: {}, notes: { n: false } },
        active: { sources: { s: 'full' }, insights: {}, notes: {} },
    };
    let sent = null;
    store.syncToServer = () => { sent = JSON.parse(JSON.stringify(store.selection)); };
    store.commit();
    assert.deepEqual(Object.keys(sent), ['active']);
    assert.deepEqual(Object.keys(JSON.parse(localStorage.getItem(V4_KEY))), ['active']);
    assert.equal(store.selection.empty, undefined, 'empty notebook is pruned');
    console.log('ok - only notebooks with selected children are saved and mirrored');
}

async function testLoadedNotebookDataDoesNotCreateEmptySelection() {
    localStorage.clear();
    window.smartFetch = async (_url, opts) => {
        const req = JSON.parse(opts.body);
        if (req.path === '/api/sources?notebook_id=nb1') {
            return response([{ id: 's1', title: 'Source 1', insights_count: 0 }]);
        }
        if (req.path === '/api/notes?notebook_id=nb1') {
            return response([{ id: 'n1', title: 'Note 1' }]);
        }
        if (req.path === '/api/sources/s1/insights') return response([]);
        return response({});
    };
    const store = makeStore();
    await store.loadNotebookData('nb1');
    assert.equal(store.selection.nb1, undefined, 'loaded all-Off notebook is not selected');
    assert.equal(store.sourceMode('nb1', 's1'), 'off');
    assert.equal(store.isNoteEnabled('nb1', 'n1'), false);
    console.log('ok - loaded defaults stay independent and unselected');
}

const tests = [
    testV3MigrationPreservesSourcesAndTurnsNotesOff,
    testV4KeepsExplicitNoteSelections,
    testLegacyAndServerFallbackTurnNotesOff,
    testLoadedSourcesAndNotesDefaultOff,
    testSourceBulkActions,
    testNoteBulkActionsAndCounts,
    testNotebookExpansionIsIndependentFromSelection,
    testActiveNotebooksDerivedFromChildren,
    testOnlyActiveNotebooksAreSyncedAndPersisted,
    testLoadedNotebookDataDoesNotCreateEmptySelection,
];

let failed = 0;
for (const test of tests) {
    try {
        await test();
    } catch (error) {
        failed += 1;
        console.error('FAIL - ' + test.name + ': ' + error.message);
    }
}
console.log(`\n${tests.length - failed}/${tests.length} passed`);
process.exit(failed ? 1 : 0);
