"""Print Python roost's frontmatter reading of each file given, as JSON keyed by the path."""
import json, sys
from roost.core.mdfiles import frontmatter

out = {}
for path in sys.argv[1:]:
    with open(path, encoding="utf-8") as fh:
        out[path] = frontmatter(fh.read())
print(json.dumps(out, ensure_ascii=False))
