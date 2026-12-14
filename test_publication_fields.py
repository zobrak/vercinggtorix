"""The creation screen keeps every field of 0.29.2, the description included."""
import re
import vcgtest
from pathlib import Path

source=vcgtest.source()
start = source.index("class PublicationScreen(")
end = source.find("\nclass ", start + 1)
screen = source[start:end if end > 0 else len(source)]
EXPECTED = ['pub-actions', 'pub-body', 'pub-browser', 'pub-cancel', 'pub-category', 'pub-close', 'pub-create', 'pub-custom-category', 'pub-defaults', 'pub-description', 'pub-detect', 'pub-fetch', 'pub-form', 'pub-identities', 'pub-key', 'pub-keywords', 'pub-mode', 'pub-nav', 'pub-nfo-review', 'pub-nfo-section', 'pub-nfo-status', 'pub-output', 'pub-parent', 'pub-password', 'pub-preview', 'pub-progress', 'pub-relays', 'pub-report', 'pub-retry', 'pub-root', 'pub-root-button', 'pub-save-draft', 'pub-send', 'pub-source', 'pub-status', 'pub-subcategory', 'pub-technical', 'pub-title', 'pub-tracker-add', 'pub-tracker-all', 'pub-tracker-remove', 'pub-tracker-url', 'pub-trackers', 'pub-tree', 'pub-url']
missing = [name for name in EXPECTED if f'id="{name}"' not in screen]
assert not missing, f"fields missing from the creation screen: {missing}"
assert 'yield TextArea(id="pub-description")' in screen, "the description field is not an editable text area"
form = screen[screen.index('VerticalScroll(id="pub-form")'):]
# 0.29.12: the description comes right after the title.
assert form.index('id="pub-title"') < form.index('id="pub-description"') < form.index('id="pub-url"') < form.index('id="pub-keywords"'), "description not right under the title"
between = form[form.index('id="pub-title"'):form.index('id="pub-description"')]
assert between.count("yield ") == 2, "something stands between the title and the description"
print(f"Écran de création : {len(EXPECTED)} éléments de la 0.29.2 présents, description comprise OK")
