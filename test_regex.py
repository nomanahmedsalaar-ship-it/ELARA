import re
DOCS_DIR = '/home/salaar/ELARA/docs'
doc_text = ''
from pathlib import Path
for md in Path(DOCS_DIR).rglob('*.md'):
    doc_text += md.read_text(encoding='utf-8') + '\n'

# Check for auth_routes in docs with backticks
pattern = r'`[^`]*auth_routes[^`]*`'
for m in re.finditer(pattern, doc_text):
    print(m.group(0))

print("---")

# Check all backtick paths
for pattern in (
    r"`?/api/[a-z0-9_/-]+`?",
):
    for m in re.finditer(pattern, doc_text):
        candidate = m.group(0).strip("`")
        if "//" in candidate or "://" in candidate:
            continue
        if re.search(r"\d+\.\d+/", candidate):
            continue
        if re.fullmatch(r"/\d+", candidate):
            continue
        print(candidate)