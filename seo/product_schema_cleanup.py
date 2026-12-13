"""Remove unsupported Product rich-result nodes from instruction pages.

The site has catalogue RRPs, not verified retail offers or customer reviews.
Preserve genuine offers/reviews if a future page supplies them.
"""
from __future__ import annotations

import json
from pathlib import Path
import re
import sys

SCRIPT = re.compile(r'(<script\b[^>]*\btype\s*=\s*[\"\x27]application/ld\+json[\"\x27][^>]*>)(.*?)(</script\s*>)', re.I | re.S)


def unsupported(node):
    if not isinstance(node, dict):
        return False
    types = node.get('@type', [])
    if isinstance(types, str):
        types = [types]
    return 'Product' in types and not any(node.get(k) for k in ('offers', 'review', 'aggregateRating'))


def rewrite(page):
    removed_ids = set()
    count = 0
    drop = object()

    def remove(value):
        nonlocal count
        if isinstance(value, dict):
            if unsupported(value):
                count += 1
                if value.get('@id'):
                    removed_ids.add(value['@id'])
                return drop
            out = {}
            for key, child in value.items():
                new = remove(child)
                if new is not drop:
                    out[key] = new
            return out
        if isinstance(value, list):
            return [new for child in value if (new := remove(child)) is not drop]
        return value

    # Parse all JSON-LD before changing anything; malformed JSON fails the build.
    matches = list(SCRIPT.finditer(page))
    parsed = [json.loads(m.group(2)) for m in matches]
    cleaned = [remove(value) for value in parsed]
    if not count:
        return page, 0

    def prune(value):
        if value is drop:
            return drop
        if isinstance(value, dict):
            if set(value) == {'@id'} and value['@id'] in removed_ids:
                return drop
            out = {}
            for key, child in value.items():
                new = prune(child)
                if new is not drop and not (new == [] and child != []):
                    out[key] = new
            return out
        if isinstance(value, list):
            return [new for child in value if (new := prune(child)) is not drop]
        return value

    out = page
    for match, value in reversed(list(zip(matches, cleaned))):
        value = prune(value)
        replacement = '' if value is drop else (match.group(1) + json.dumps(value, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c') + match.group(3))
        out = out[:match.start()] + replacement + out[match.end():]
    return out, count


def main():
    roots = [Path(p) for p in sys.argv[1:]] or [Path('public/lego-instructions')]
    pages = nodes = 0
    pending = []
    for root in roots:
        for path in sorted(root.glob('*/index.html')):
            source = path.read_bytes().decode('utf-8')
            updated, removed = rewrite(source)
            if removed:
                # The operation is idempotent; no unsupported Product remains.
                assert rewrite(updated) == (updated, 0), str(path)
                pending.append((path, updated))
                nodes += removed
    for path, updated in pending:
        path.write_bytes(updated.encode('utf-8'))
        pages += 1
    print(f'Removed {nodes} unsupported Product nodes from {pages} instruction pages')


if __name__ == '__main__':
    main()
