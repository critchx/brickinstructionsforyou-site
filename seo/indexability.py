"""Keep generated SEO controls aligned with published instruction guides.

The laptop generator remains the source of the website.  This maintenance pass
runs after generated output reaches GitHub and repairs three failure modes:

* placeholder instruction pages without a published video must be noindex;
* the set sitemap must contain only indexable, self-canonical video guides;
* search results must remain crawlable long enough for their noindex directive
  to be processed.

Existing sitemap entries and lastmod values are preserved for eligible pages.
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse


BASE = "https://www.brickinstructionsforyou.com"
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
ET.register_namespace("", SITEMAP_NS)

ROBOTS_META_RE = re.compile(
    r'<meta\b[^>]*\bname=["\']robots["\'][^>]*>', re.IGNORECASE
)
CANONICAL_RE = re.compile(
    r'<link\b[^>]*\brel=["\'][^"\']*\bcanonical\b[^"\']*["\'][^>]*>',
    re.IGNORECASE,
)
HREF_RE = re.compile(r'\bhref=["\']([^"\']+)["\']', re.IGNORECASE)
CONTENT_RE = re.compile(r'\bcontent=["\']([^"\']*)["\']', re.IGNORECASE)
VIDEO_RE = re.compile(r'["\']@type["\']\s*:\s*["\']VideoObject["\']', re.IGNORECASE)


@dataclass
class Result:
    placeholder_pages_fixed: int = 0
    search_pages_fixed: int = 0
    sitemap_urls_removed: int = 0
    robots_rules_removed: int = 0

    @property
    def changed(self) -> bool:
        return any(vars(self).values())


def _directives(html: str) -> set[str]:
    match = ROBOTS_META_RE.search(html)
    if not match:
        return set()
    content = CONTENT_RE.search(match.group(0))
    if not content:
        return set()
    return {part.strip().lower() for part in content.group(1).split(",")}


def _canonical(html: str) -> str:
    match = CANONICAL_RE.search(html)
    if not match:
        return ""
    href = HREF_RE.search(match.group(0))
    return href.group(1).strip() if href else ""


def _add_noindex(html: str) -> str:
    match = ROBOTS_META_RE.search(html)
    if match:
        directives = _directives(html)
        if "noindex" in directives or "none" in directives:
            return html
        directives.discard("index")
        directives.add("noindex")
        if "nofollow" not in directives:
            directives.add("follow")
        ordered = [name for name in ("noindex", "follow", "nofollow") if name in directives]
        replacement = f'<meta name="robots" content="{",".join(ordered)}">'
        return html[: match.start()] + replacement + html[match.end() :]

    tag = '<meta name="robots" content="noindex,follow">'
    charset = re.search(r"<meta\b[^>]*\bcharset=[^>]*>", html, re.IGNORECASE)
    if charset:
        return html[: charset.end()] + "\n" + tag + html[charset.end() :]
    head = re.search(r"<head\b[^>]*>", html, re.IGNORECASE)
    if head:
        return html[: head.end()] + "\n" + tag + html[head.end() :]
    raise ValueError("HTML page has no <head> or charset meta tag")


def _write_if_changed(path: Path, old: str, new: str, check: bool) -> bool:
    if old == new:
        return False
    if not check:
        path.write_text(new, encoding="utf-8")
    return True


def _page_for_url(public: Path, url: str) -> Path | None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "www.brickinstructionsforyou.com":
        return None
    relative = unquote(parsed.path).strip("/")
    if not relative.startswith("lego-instructions/"):
        return None
    return public / relative / "index.html"


def _eligible(html: str, url: str) -> bool:
    directives = _directives(html)
    return (
        bool(VIDEO_RE.search(html))
        and "noindex" not in directives
        and "none" not in directives
        and _canonical(html).rstrip("/") == url.rstrip("/")
    )


def fix_instruction_pages(public: Path, check: bool, result: Result) -> None:
    root = public / "lego-instructions"
    if not root.is_dir():
        raise FileNotFoundError(f"Missing instruction directory: {root}")
    for path in root.glob("*/index.html"):
        html = path.read_text(encoding="utf-8")
        if VIDEO_RE.search(html):
            continue
        updated = _add_noindex(html)
        if _write_if_changed(path, html, updated, check):
            result.placeholder_pages_fixed += 1


def fix_search_page(public: Path, check: bool, result: Result) -> None:
    path = public / "search" / "index.html"
    if not path.exists():
        return
    html = path.read_text(encoding="utf-8")
    updated = _add_noindex(html)
    if _write_if_changed(path, html, updated, check):
        result.search_pages_fixed += 1


def fix_set_sitemap(public: Path, check: bool, result: Result) -> None:
    path = public / "sitemap-sets.xml"
    tree = ET.parse(path)
    root = tree.getroot()
    removed = 0
    for entry in list(root.findall(f"{{{SITEMAP_NS}}}url")):
        loc = entry.findtext(f"{{{SITEMAP_NS}}}loc", default="").strip()
        page = _page_for_url(public, loc)
        if page is None or not page.exists():
            root.remove(entry)
            removed += 1
            continue
        html = page.read_text(encoding="utf-8")
        if not _eligible(html, loc):
            root.remove(entry)
            removed += 1
    if not removed:
        return
    result.sitemap_urls_removed = removed
    if not check:
        ET.indent(tree, space="  ")
        tree.write(path, encoding="utf-8", xml_declaration=True, short_empty_elements=True)


def fix_robots(public: Path, check: bool, result: Result) -> None:
    path = public / "robots.txt"
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    kept = [line for line in lines if line.strip().lower() != "disallow: /search/"]
    result.robots_rules_removed = len(lines) - len(kept)
    updated = "\n".join(kept).rstrip() + "\n"
    _write_if_changed(path, text, updated, check)


def run(root: Path, check: bool = False) -> Result:
    public = root / "public"
    if not public.is_dir():
        raise FileNotFoundError(f"Missing public directory: {public}")
    result = Result()
    fix_instruction_pages(public, check, result)
    fix_search_page(public, check, result)
    fix_set_sitemap(public, check, result)
    fix_robots(public, check, result)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    result = run(args.root.resolve(), check=args.check)
    print(
        "Indexability maintenance: "
        f"placeholder pages={result.placeholder_pages_fixed}, "
        f"search pages={result.search_pages_fixed}, "
        f"sitemap URLs removed={result.sitemap_urls_removed}, "
        f"robots rules removed={result.robots_rules_removed}"
    )
    return 1 if args.check and result.changed else 0


if __name__ == "__main__":
    sys.exit(main())
