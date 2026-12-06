"""Contract tests for the Notebooks chip bulk context controls."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = ROOT / "webui" / "a0-context-store-v2.js"
CHIP = (
    ROOT
    / "extensions"
    / "webui"
    / "chat-input-progress-start"
    / "open_notebook-context.html"
)


def test_sources_have_all_and_none_buttons():
    src = CHIP.read_text()
    assert "setAllSources(nb.id)" in src
    assert "setNoSources(nb.id)" in src
    assert ">All</button>" in src
    assert ">None</button>" in src


def test_notes_have_all_and_none_buttons():
    src = CHIP.read_text()
    assert "setAllNotes(nb.id)" in src
    assert "setNoNotes(nb.id)" in src


def test_bulk_controls_have_accessible_labels():
    src = CHIP.read_text()
    for label in (
        "Select all sources",
        "Deselect all sources",
        "Select all notes",
        "Deselect all notes",
    ):
        assert f'aria-label="{label}"' in src


def test_bulk_controls_are_grouped_by_section():
    src = CHIP.read_text()
    assert 'aria-label="Source selection"' in src
    assert 'aria-label="Note selection"' in src


def test_notes_are_opt_in():
    src = STORE.read_text()
    assert "state.notes[note.id] = false;" in src
    assert "state.notes[noteId] === true" in src
    assert "on === true" in src, "counts must not treat a missing note as included"


def test_store_exposes_bulk_actions():
    src = STORE.read_text()
    for method in (
        "setAllSources(nbId) {",
        "setNoSources(nbId) {",
        "setAllNotes(nbId) {",
        "setNoNotes(nbId) {",
    ):
        assert method in src


def test_storage_v4_migrates_v3_notes_to_off():
    src = STORE.read_text()
    assert "open_notebook:a0-context:v4" in src
    assert "V3_STORAGE_KEY" in src
    assert "'open_notebook:a0-context:v3'" in src


def test_chip_busts_store_cache_with_v4_query():
    src = CHIP.read_text()
    assert "a0-context-store-v2.js?v=4" in src


def test_notebook_row_expands_without_selecting():
    src = CHIP.read_text()
    start = src.index('<button type="button" class="on-ctx-nb__row"')
    row = src[start : start + 700]
    assert '@click.prevent.stop="$store.openNotebookContext.toggleNotebookExpanded(nb.id)"' in row
    assert ':aria-expanded="$store.openNotebookContext.isNotebookExpanded(nb.id)"' in row
    assert 'role="checkbox"' not in row
    assert 'aria-checked' not in row
    assert 'isNotebookSelected' not in row
    assert 'on-ctx-nb__box' not in row


def test_notebook_details_follow_expansion_not_selection():
    src = CHIP.read_text()
    assert 'x-if="$store.openNotebookContext.isNotebookExpanded(nb.id)"' in src


def test_active_notebooks_are_derived_from_children():
    src = STORE.read_text()
    assert "get activeNotebookCount()" in src
    assert "this.isNotebookActive(nbId)" in src
    assert "mode === 'full' || mode === 'insights'" in src
    assert "on === true" in src


def test_notebook_expansion_does_not_mutate_selection():
    src = STORE.read_text()
    start = src.index("toggleNotebookExpanded(nbId) {")
    body = src[start : src.index("sourcesFor(nbId) {", start)]
    assert "this.expanded[nbId]" in body
    assert "this.commit()" not in body
    assert "this.ensureState(nbId)" not in body
    assert "delete this.selection" not in body


def test_load_notebook_data_does_not_create_selection():
    src = STORE.read_text()
    start = src.index("async loadNotebookData(nbId) {")
    body = src[start : src.index("async loadInsights(", start)]
    assert "this.ensureState(nbId)" not in body
    assert "const state = this.selection[nbId];" in body
    assert "if (state) this.commit();" in body
