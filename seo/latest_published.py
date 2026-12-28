"""Maintain /latest/ with the newest verified instruction videos across all years."""
from __future__ import annotations

import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape
from html.parser import HTMLParser
import json
import os
import re
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

REPO = "critchx/brickinstructionsforyou-site"
BASE = "https://www.brickinstructionsforyou.com"
SEARCH_INDEX = "public/data/search-index.json"
LATEST_PAGE = "public/latest/index.html"
LIMIT = 35
CANDIDATE_LIMIT = LIMIT * 3

def api(method: str, path: str, payload: dict | None = None) -> dict:
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN missing")
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "bify-latest-published/1.0",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    url = f"https://api.github.com/repos/{REPO}/{path}"
    with urlopen(Request(url, data=body, method=method, headers=headers), timeout=25) as r:
        return json.load(r)


def fetch(path: str, ref: str | None = None) -> tuple[str, str]:
    suffix = "?ref=" + quote(ref, safe="") if ref else ""
    obj = api("GET", "contents/" + quote(path, safe="/") + suffix)
    sha = obj["sha"]
    if obj.get("encoding") == "none":
        obj = api("GET", "git/blobs/" + sha)
    if obj.get("encoding") != "base64":
        raise RuntimeError(f"Unexpected encoding for {path}")
    return base64.b64decode(obj["content"]).decode("utf-8"), sha


def save(path: str, text: str, sha: str) -> None:
    api("PUT", "contents/" + quote(path, safe="/"), {
        "message": "SEO: keep Latest page focused on published video guides",
        "branch": "main",
        "sha": sha,
        "content": base64.b64encode(text.encode("utf-8")).decode("ascii"),
    })



def timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except ValueError:
        return None


def video_id(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        url = urlsplit(value)
        if url.scheme != "https":
            return None
        if url.hostname == "youtu.be":
            ident = url.path.strip("/")
        elif url.hostname in {"youtube.com", "www.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"}:
            ident = parse_qs(url.query).get("v", [""])[0] if url.path == "/watch" else (
                url.path.removeprefix("/embed/") if url.path.startswith("/embed/") else "")
        else:
            return None
        return ident if re.fullmatch(r"[A-Za-z0-9_-]{11}", ident) else None
    except ValueError:
        return None


@dataclass(frozen=True)
class Guide:
    link: str
    title: str
    number: str
    name: str
    theme: str
    year: str
    image: str
    video: str
    published: datetime


def index_candidates(source: str, now: datetime) -> list[Guide]:
    rows = json.loads(source)
    if not isinstance(rows, list):
        raise ValueError("Search index must be a list of set records")
    candidates = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        link = row.get("page_url", "")
        published = timestamp(row.get("published_at"))
        video = video_id(row.get("video_url"))
        if (not isinstance(link, str) or not re.fullmatch(r"/lego-instructions/[a-z0-9-]+/", link)
                or not published or published > now or not video):
            continue
        year = str(row.get("year") or "")
        number = str(row.get("set_number") or "").strip()
        name = str(row.get("name") or "").strip()
        if not number or not name or not re.fullmatch(r"20\d{2}|19\d{2}", year):
            continue
        image = row.get("image_480") or row.get("image") or ""
        if not isinstance(image, str) or not re.fullmatch(r"/images/[A-Za-z0-9/_\-.]+(?:\?v=[A-Za-z0-9]+)?", image) or ".." in image:
            image = "/assets/brick-instructions-logo.svg"
        candidates.append(Guide(link, number + " " + name, number, name, str(row.get("theme") or "LEGO"),
                                year, image, video, published))
    candidates.sort(key=lambda guide: (guide.published, guide.link), reverse=True)
    seen = set()
    unique = []
    for guide in candidates:
        if guide.link not in seen:
            seen.add(guide.link)
            unique.append(guide)
    if len(unique) < 5:
        raise ValueError("Fewer than five published candidates; refusing to change Latest")
    return unique[:CANDIDATE_LIMIT]


class PageFacts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.canonicals = []
        self.robots = []
        self.scripts = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        d = {k.lower(): v or "" for k, v in attrs}
        if tag == "link" and "canonical" in d.get("rel", "").lower().split():
            self.canonicals.append(d.get("href", ""))
        if tag == "meta" and d.get("name", "").lower() in ("robots", "googlebot"):
            self.robots.append(d.get("content", "").lower())
        if tag == "script" and d.get("type", "").lower() == "application/ld+json":
            self.current = []

    def handle_endtag(self, tag):
        if tag == "script" and self.current is not None:
            try:
                self.scripts.append(json.loads("".join(self.current)))
            except ValueError:
                pass
            self.current = None

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)


def walk_json(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            yield from walk_json(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from walk_json(value)


def inspect_published(guide: Guide, page: str) -> bool:
    facts = PageFacts()
    facts.feed(page)
    if facts.canonicals != [BASE + guide.link] or re.search(r"\b(noindex|none)\b", " ".join(facts.robots)):
        return False
    for item in walk_json(facts.scripts):
        kind = item.get("@type")
        if kind == "VideoObject" or isinstance(kind, list) and "VideoObject" in kind:
            if video_id(item.get("embedUrl")) == guide.video and timestamp(item.get("uploadDate")) == guide.published:
                return True
    return False


def card(guide: Guide, now: datetime) -> str:
    esc = escape
    published = guide.published.strftime("%d %b %Y").lstrip("0")
    badge = '<span class="badge-new">NEW</span>' if (now - guide.published).days < 14 else ""
    return ('<a class="set-card" href="' + esc(guide.link, quote=True) + '">' + badge +
            '<img src="' + esc(guide.image, quote=True) + '" alt="' +
            esc("LEGO " + guide.theme + " " + guide.title + " building instructions", quote=True) +
            '" width="320" height="180" loading="lazy" decoding="async" referrerpolicy="no-referrer" ' +
            'onerror="this.onerror=null;this.src=\'/assets/brick-instructions-logo.svg\';">' +
            '<div class="set-info"><div class="set-number">' + esc(guide.number) +
            '</div><div class="set-name">' + esc(guide.name) +
            '</div><div class="set-meta">' + esc(guide.theme + " • " + guide.year) +
            '</div><div class="set-meta">Video published ' + published + '</div></div></a>')


def replacement_main(guides: list[Guide], now: datetime) -> str:
    year = str(now.year)
    return ('<main id="pageContent"><div class="results-header"><div>'
            '<h1>Latest LEGO Building Instructions</h1>'
            '<p>Discover the newest published instruction videos across all set years, ordered by video publication date.</p>'
            '</div><a class="btn-outline" href="/' + year + '/">BROWSE ' + year + ' SETS</a></div>'
            '<section class="latest-video-section" aria-label="Newest instruction videos">'
            '<div class="results-header"><div><h2>Newest instruction videos</h2>'
            '<p>Includes older builds and upcoming sets with published videos.</p></div></div>'
            '<div class="grid">' + '\n'.join(card(g, now) for g in guides) + '</div></section>'
            '<p style="margin-top:24px;">Looking for sets not yet available? '
            '<a href="/upcoming/">Browse upcoming LEGO sets</a>.</p></main>')


def replace_meta(page: str, label: str, old_pattern: str, new_html: str) -> str:
    out, count = re.subn(old_pattern, lambda _: new_html, page, count=1, flags=re.I | re.S)
    if count != 1:
        raise ValueError(f"Cannot find exactly one {label} in /latest/ page")
    return out


def rewrite(source: str, latest: str, pages: dict[str, str], now: datetime) -> tuple[str, dict]:
    guides = []
    skipped = []
    for guide in index_candidates(source, now):
        if guide.link not in pages:
            skipped.append((guide.link, "HTML unavailable"))
        elif not inspect_published(guide, pages[guide.link]):
            skipped.append((guide.link, "canonical, indexability or video/date mismatch"))
        else:
            guides.append(guide)
            if len(guides) == LIMIT:
                break
    if len(guides) < 5:
        raise ValueError("Not enough verified published guides to replace Latest")
    title = "Latest LEGO Building Instructions – New Video Guides"
    desc = "Browse the latest published step-by-step LEGO instruction videos across all set years, ordered by video publication date."
    out = replace_meta(latest, "HTML title", r'<title>[\s\S]*?</title>', '<title>' + title + '</title>')
    out = replace_meta(out, "description", r'<meta name="description" content="[^"]*"\s*/?>', '<meta name="description" content="' + escape(desc, quote=True) + '">')
    for prop, value in (("og:title", title), ("twitter:title", title), ("og:description", desc), ("twitter:description", desc)):
        out = replace_meta(out, prop, r'<meta (?:name|property)="' + re.escape(prop) + r'" content="[^"]*"\s*/?>',
                           '<meta ' + ('property' if prop.startswith('og:') else 'name') + '="' + prop + '" content="' + escape(value, quote=True) + '">')
    out = re.sub(r'LATEST\s+20\d{2}\s+VIDEOS', 'LATEST VIDEO GUIDES', out, flags=re.I)
    out = replace_meta(out, "main page content", r'<main id="pageContent">[\s\S]*?</main>', replacement_main(guides, now))
    schema = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": BASE + "/latest/#webpage",
        "url": BASE + "/latest/",
        "name": title,
        "description": desc,
        "isPartOf": {"@id": BASE + "/#website"},
        "mainEntity": {
            "@type": "ItemList",
            "itemListElement": [{"@type": "ListItem", "position": i, "url": BASE + g.link, "name": g.title}
                                for i, g in enumerate(guides, 1)],
        },
    }
    script = '<script id="latestPublishedItemList" type="application/ld+json">' + json.dumps(schema, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c") + '</script>'
    if 'id="latestPublishedItemList"' in out:
        out = replace_meta(out, "latest JSON-LD", r'<script id="latestPublishedItemList" type="application/ld\+json">[\s\S]*?</script>', script)
    else:
        out = replace_meta(out, "head closing tag", r'</head>', script + '\n</head>')
    return out, {"published_guides": len(guides), "newest": [g.title for g in guides], "skipped": skipped}


def main() -> None:
    if os.environ.get("GITHUB_REPOSITORY") != REPO:
        raise RuntimeError("This script is restricted to the correct website repository")
    ref = api("GET", "git/ref/heads/main")["object"]["sha"]
    source, source_sha = fetch(SEARCH_INDEX, ref)
    latest, sha = fetch(LATEST_PAGE, ref)
    now = datetime.now(timezone.utc)
    candidates = index_candidates(source, now)

    def read(guide):
        try:
            return fetch("public" + guide.link + "index.html", ref)[0]
        except Exception as exc:
            print(f"WARN: cannot read {guide.link} ({type(exc).__name__})")
            return None

    pages = {}
    verified = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        for start in range(0, len(candidates), 12):
            batch = candidates[start:start + 12]
            for guide, page in zip(batch, pool.map(read, batch)):
                if page is not None:
                    pages[guide.link] = page
                    verified += int(inspect_published(guide, page))
            if verified >= LIMIT:
                break
    updated, result = rewrite(source, latest, pages, now)
    print(json.dumps(result, ensure_ascii=False))
    current = api("GET", "contents/" + quote(SEARCH_INDEX, safe="/"))
    if current["sha"] != source_sha:
        raise RuntimeError("Search index changed during validation; newer push must refresh Latest")
    if updated == latest:
        print("Latest hub already up to date; no commit")
    else:
        save(LATEST_PAGE, updated, sha)
        print("Updated /latest/ page in GitHub; automatic site deployment can publish it")


if __name__ == "__main__":
    main()
