import base64
from datetime import datetime, timezone
import json
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from latest_published import BASE, fetch, index_candidates, inspect_published, rewrite

NOW = datetime(2026, 12, 28, tzinfo=timezone.utc)

def record(i, year="2026", when=None):
    return {"set_number": str(i), "name": "Model & " + str(i), "theme": "Icons",
            "year": year, "page_url": f"/lego-instructions/{i}-test/",
            "image": f"/images/cards/{i}.webp?v=abc",
            "video_url": f"https://www.youtube.com/watch?v=abcdefghij{i}",
            "published_at": when or f"2026-12-{i+10:02d}T00:00:00Z"}

def page(row, noindex=False, wrong_date=False, wrong_canonical=False, no_video=False):
    video = row["video_url"].split("=")[-1]
    schema = {"@graph":[{"@type":"VideoObject", "embedUrl":"https://www.youtube-nocookie.com/embed/"+video,
                         "uploadDate":"2026-01-01T00:00:00Z" if wrong_date else row["published_at"]}]}
    return ('<html><head><link rel="canonical" href="' + BASE +
            ("/wrong/" if wrong_canonical else row["page_url"]) + '">' +
            ('<meta name="googlebot" content="noindex">' if noindex else '') +
            ('<script type="application/ld+json">' + json.dumps(schema) + '</script>' if not no_video else '') +
            '</head><body></body></html>')

def latest():
    return ('<html><head><title>Latest 2027 LEGO Instructions</title>'
            '<meta name="description" content="2027 video guides">'
            '<meta property="og:title" content="Latest 2027 LEGO Instructions">'
            '<meta property="og:description" content="2027 videos">'
            '<meta name="twitter:title" content="Latest 2027 LEGO Instructions">'
            '<meta name="twitter:description" content="2027 videos">'
            '<link rel="canonical" href="' + BASE + '/latest/"></head>'
            '<header>LATEST 2027 VIDEOS</header>'
            '<main id="pageContent"><h1>Latest LEGO Instructions</h1><div class="grid">OLD</div></main><footer>Keep</footer></html>')

class TestLatestPublished(unittest.TestCase):
    def setUp(self):
        self.rows = [record(i, year="2025" if i==7 else "2027" if i==6 else "2026") for i in range(1,8)]
        self.source = json.dumps(self.rows)
        self.pages = {r["page_url"]: page(r) for r in self.rows}

    def test_newest_across_all_years(self):
        guides = index_candidates(self.source, NOW)
        self.assertEqual([g.year for g in guides[:3]], ["2025","2027","2026"])
        self.assertEqual([g.number for g in guides], list("7654321"))
        out, report = rewrite(self.source, latest(), self.pages, NOW)
        self.assertEqual(report["published_guides"], 7)
        self.assertLess(out.index('href="/lego-instructions/7-test/"'), out.index('href="/lego-instructions/6-test/"'))
        self.assertIn("Model &amp; 7", out)
        self.assertIn('<footer>Keep</footer>', out)
        self.assertIn('id="latestPublishedItemList"', out)

    def test_filters_invalid_video_and_noindex(self):
        self.pages[self.rows[6]["page_url"]] = page(self.rows[6], noindex=True)
        self.pages[self.rows[5]["page_url"]] = page(self.rows[5], no_video=True)
        out, report = rewrite(self.source, latest(), self.pages, NOW)
        self.assertEqual(report["published_guides"], 5)
        self.assertNotIn('href="/lego-instructions/7-test/"', out)
        self.assertNotIn('href="/lego-instructions/6-test/"', out)

    def test_canonical_and_date_mismatch(self):
        guide = index_candidates(self.source, NOW)[0]
        self.assertFalse(inspect_published(guide, page(self.rows[-1], wrong_canonical=True)))
        self.assertFalse(inspect_published(guide, page(self.rows[-1], wrong_date=True)))

    def test_future_upload_and_duplicate(self):
        future = record(8, "2027", "2027-01-01T00:00:00Z")
        guides = index_candidates(json.dumps(self.rows + [future,self.rows[-1]]), NOW)
        self.assertEqual(len(guides), 7)
        self.assertNotIn("8", [g.number for g in guides])

    def test_idempotent(self):
        output, _ = rewrite(self.source, latest(), self.pages, NOW)
        second, _ = rewrite(self.source, output, self.pages, NOW)
        self.assertEqual(output, second)

    def test_refuses_tiny_catalogue(self):
        with self.assertRaises(ValueError):
            index_candidates("[]", NOW)

    def test_large_search_index_blob_fallback(self):
        with patch("latest_published.api", side_effect=[{"sha":"abc","encoding":"none"},
                   {"encoding":"base64","content":base64.b64encode(b"[]").decode()}]) as api:
            self.assertEqual(fetch("public/data/search-index.json","ref"), ("[]","abc"))
            api.assert_any_call("GET","git/blobs/abc")


if __name__ == "__main__":
    unittest.main()
