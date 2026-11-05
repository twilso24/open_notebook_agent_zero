import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HTML = (ROOT / 'webui' / 'canvas-panel.html').read_text()
CSS = (ROOT / 'webui' / 'open_notebook.css').read_text()
HEAD = (ROOT / 'extensions' / 'webui' / 'page-head' / 'open_notebook-head.html').read_text()


def button_tag_for(label):
    for m in re.finditer(r'<button\b[^>]*>.*?</button>', HTML, re.S):
        if label in m.group(0):
            return m.group(0)
    raise AssertionError('no button element contains ' + label)


def class_list(tag):
    m = re.search(r'class="([^"]*)"', tag)
    assert m, 'button has no class attribute: ' + tag
    return m.group(1).split()


def test_new_notebook_uses_notebook_emoji_not_plus():
    tag = button_tag_for('New Notebook')
    assert '📓 New Notebook' in tag
    assert '+ New Notebook' not in tag


def test_homepage_actions_share_sizing_class():
    notebook_tag = button_tag_for('📓 New Notebook')
    podcast_tag = button_tag_for('🎙️ Generate Podcast')
    shared = set(class_list(notebook_tag)) & set(class_list(podcast_tag))
    # exclude the generic button classes; the shared sizing class must be specific
    specific = shared - {'on-btn', 'on-btn--primary'}
    assert specific, 'homepage actions must share a dedicated sizing class'


def _shared_sizing_class():
    notebook_tag = button_tag_for('📓 New Notebook')
    podcast_tag = button_tag_for('🎙️ Generate Podcast')
    shared = set(class_list(notebook_tag)) & set(class_list(podcast_tag))
    specific = shared - {'on-btn', 'on-btn--primary'}
    assert len(specific) == 1, f'expected one shared sizing class, got {specific}'
    return next(iter(specific))


def test_shared_sizing_class_fixes_equal_height_in_both_style_copies():
    cls = _shared_sizing_class()
    for text in (CSS, HEAD):
        m = re.search(re.escape('.' + cls) + r'\s*\{([^}]*)\}', text)
        assert m, f'missing .{cls} rule in style copy'
        body = m.group(1)
        assert re.search(r'height\s*:', body), f'.{cls} must fix height'
        assert re.search(r'line-height\s*:', body), f'.{cls} must fix line-height'
        assert 'box-sizing' in body and 'border-box' in body, (
            f'.{cls} must use border-box so the fixed height includes padding/border'
        )
