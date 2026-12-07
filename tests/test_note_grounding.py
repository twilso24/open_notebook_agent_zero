"""Note grounding integration tests; run from the Agent Zero runtime."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest


@pytest.fixture
def backend(monkeypatch, tmp_path):
    pytest.importorskip('usr.plugins.open_notebook')
    import httpx
    from usr.plugins.open_notebook import client, config
    from usr.plugins.open_notebook.api import context_selection

    insight_notebooks = [f'notebook:insight-{n}' for n in range(3)]
    selection = {
        **{nb_id: {'sources': {'source:one': 'insights'}} for nb_id in insight_notebooks},
        'notebook:note': {'notes': {'note:on': True, 'note:off': False}},
    }
    monkeypatch.setattr(context_selection, 'DATA_DIR', tmp_path)
    (tmp_path / 'test-chat.json').write_text(json.dumps(selection))
    agent = SimpleNamespace(context=SimpleNamespace(id='test-chat', data={}))
    monkeypatch.setattr(config, 'get_api_url', lambda _: 'https://notebook.test')
    inactive = {'id': 'note:off', 'title': 'Off note', 'content': 'Unselected text'}
    selected = {'id': 'note:on', 'title': 'Selected note', 'content': 'Selected note body'}

    def handle(request):
        notebook = request.url.params.get('notebook_id')
        if request.url.path == '/api/sources':
            return httpx.Response(200, json=[{'id': 'source:one'}] if notebook in insight_notebooks else [])
        if request.url.path == '/api/notes':
            return httpx.Response(200, json=[selected, inactive] if notebook == 'notebook:note' else [])
        assert request.method == 'POST' and request.url.path == '/api/chat/context'
        payload = json.loads(request.content)
        if payload['notebook_id'] in insight_notebooks:
            assert payload['context_config']['sources'] == {'source:one': 'insights'}
            context = {'sources': [{'id': 'source:one', 'title': 'Selected source', 'insights': ['Selected insight body']}], 'notes': []}
        else:
            assert payload['context_config']['notes'] == {'note:on': 'full content', 'note:off': 'not in'}
            # Unexpected extra notes must not enter the grounding block.
            context = {'sources': [], 'notes': [selected, inactive]}
        return httpx.Response(200, json={'context': context})

    return agent, client, httpx, handle


def _ground_prompt(backend, monkeypatch):
    from usr.plugins.open_notebook.extensions.python.system_prompt import _20_notebook_grounding as hook

    agent, client, httpx, handle = backend
    prompt = []

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http_client:
            monkeypatch.setattr(client, 'get_client', AsyncMock(return_value=http_client))
            await hook.NotebookGrounding(agent).execute(system_prompt=prompt)

    asyncio.run(run())
    assert len(prompt) == 1
    return prompt[0]


def test_hook_grounds_note_from_fourth_notebook(backend, monkeypatch):
    prompt = _ground_prompt(backend, monkeypatch)
    assert prompt.count('Selected insight body') == 3
    assert 'Selected note body' in prompt
    assert '## Note: Selected note' in prompt
    assert 'Unselected text' not in prompt
    assert 'Grounding warnings:' not in prompt


@pytest.mark.parametrize('budget, expected', [
    (3 * len('## Selected source\nSelected insight body'), '1 remaining selected notebook omitted'),
    (1, 'selected item omitted due to the remaining grounding budget'),
])
def test_hook_warns_when_text_budget_omits_selections(backend, monkeypatch, budget, expected):
    from usr.plugins.open_notebook.extensions.python.system_prompt import _20_notebook_grounding as hook

    monkeypatch.setattr(hook, 'GROUNDING_BUDGET', budget)
    prompt = _ground_prompt(backend, monkeypatch)
    assert 'Selected note body' not in prompt
    assert 'Grounding warnings:' in prompt
    assert expected in prompt.partition('Grounding warnings:')[2]


def test_formatter_warns_when_per_item_cap_shortens_note():
    from usr.plugins.open_notebook.tools import grounding

    note = {'title': 'Long note', 'content': 'x' * grounding.FULL_TEXT_CAP + 'tail'}
    text, meta = grounding.build_grounding([], notes=[note])
    assert len(text) == grounding.FULL_TEXT_CAP
    assert 'tail' not in text
    assert '1 selected item shortened' in meta['warning'] and 'per-item' in meta['warning']
    assert len(meta['warning']) < 200


@pytest.mark.parametrize('failure', ['http', 'deadline', 'malformed'])
def test_hook_preserves_earlier_grounding_on_later_backend_failure(backend, monkeypatch, failure):
    from usr.plugins.open_notebook.extensions.python.system_prompt import _20_notebook_grounding as hook

    agent, client, httpx, handle = backend
    if failure == 'deadline':
        monkeypatch.setattr(hook, 'GROUNDING_TIMEOUT', 0.25, raising=False)

    async def fail_last(request):
        if request.method == 'POST' and json.loads(request.content)['notebook_id'] == 'notebook:note':
            if failure == 'deadline':
                await asyncio.sleep(0.5)
            if failure == 'malformed':
                return httpx.Response(200, json={'context': {'sources': [], 'notes': 1}})
            return httpx.Response(503)
        return handle(request)

    prompt = _ground_prompt((agent, client, httpx, fail_last), monkeypatch)
    assert prompt.count('Selected insight body') == 3
    assert 'Selected note body' not in prompt
    warning = prompt.partition('Grounding warnings:')[2]
    assert ('time limit' if failure == 'deadline' else 'could not load') in warning
    assert not agent.context.data.get(hook.CACHE_KEY)


def test_formatter_skips_oversized_title_and_keeps_later_note():
    from usr.plugins.open_notebook.tools import grounding

    text, meta = grounding.build_grounding([], budget=70, notes=[
        {'title': 'x' * 70, 'content': 'Omitted body'},
        {'title': 'Short note', 'content': 'Kept body'},
    ])
    assert text == '## Note: Short note\nKept body'
    assert '1 selected item omitted due to the remaining grounding budget' in meta['warning']


def test_formatter_bounds_warnings_for_omitted_items():
    from usr.plugins.open_notebook.tools import grounding

    notes = [{'title': str(i) + 'x' * grounding.FULL_TEXT_CAP, 'content': 'body'} for i in range(10)]
    text, meta = grounding.build_grounding([], notes=notes)
    assert not text
    assert '10' in meta['warning'] and 'omitted' in meta['warning']
    assert len(meta['warning']) < 200


def test_ask_grounds_note_only_selection(backend, monkeypatch):
    from usr.plugins.open_notebook.tools import opennotebook_chat as chat

    agent, client, httpx, handle = backend
    monkeypatch.setattr(chat, 'resolve_notebook_id', AsyncMock(return_value='notebook:note'))
    tool = chat.OpenNotebookChat(agent, 'opennotebook_chat', None, {}, '', None)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http_client:
            monkeypatch.setattr(client, 'get_client', AsyncMock(return_value=http_client))
            return await tool.execute(notebook_id='notebook:note', message='Summarize the note')

    result = asyncio.run(run())
    assert 'Selected note body' in result.message
    assert '1 notes grounded' in result.message
    assert 'Unselected text' not in result.message
