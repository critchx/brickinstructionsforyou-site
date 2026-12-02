import tempfile
import unittest
from pathlib import Path

from indexability import BASE, run


VIDEO = '<script type="application/ld+json">{"@type":"VideoObject"}</script>'


def page(url: str, *, video: bool = False, robots: str = "") -> str:
    meta = f'<meta name="robots" content="{robots}">' if robots else ""
    structured = VIDEO if video else ""
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        f'{meta}<link rel="canonical" href="{url}"></head>'
        f'<body>{structured}</body></html>'
    )


class IndexabilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.public = self.root / "public"
        (self.public / "lego-instructions").mkdir(parents=True)
        (self.public / "search").mkdir()
        (self.public / "search" / "index.html").write_text(
            '<html><head><meta charset="utf-8"></head></html>', encoding="utf-8"
        )
        (self.public / "robots.txt").write_text(
            "User-agent: *\nAllow: /\nDisallow: /search/\n", encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def add_page(self, slug: str, **kwargs) -> str:
        url = f"{BASE}/lego-instructions/{slug}/"
        folder = self.public / "lego-instructions" / slug
        folder.mkdir()
        (folder / "index.html").write_text(page(url, **kwargs), encoding="utf-8")
        return url

    def write_sitemap(self, urls):
        body = "".join(
            f"<url><loc>{url}</loc><lastmod>{date}</lastmod></url>" for url, date in urls
        )
        (self.public / "sitemap-sets.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            f"{body}</urlset>",
            encoding="utf-8",
        )

    def test_repairs_placeholders_search_and_sitemap(self):
        good = self.add_page("123-good", video=True)
        placeholder = self.add_page("124-coming-soon")
        wrong = self.add_page("125-wrong-canonical", video=True)
        wrong_path = self.public / "lego-instructions" / "125-wrong-canonical" / "index.html"
        wrong_path.write_text(
            wrong_path.read_text(encoding="utf-8").replace(wrong, good), encoding="utf-8"
        )
        self.write_sitemap([(good, "2026-01-02"), (placeholder, "2026-01-03"), (wrong, "2026-01-04")])

        result = run(self.root)

        self.assertEqual(result.placeholder_pages_fixed, 1)
        self.assertEqual(result.search_pages_fixed, 1)
        self.assertEqual(result.sitemap_urls_removed, 2)
        self.assertEqual(result.robots_rules_removed, 1)
        placeholder_html = (
            self.public / "lego-instructions" / "124-coming-soon" / "index.html"
        ).read_text(encoding="utf-8")
        self.assertIn('content="noindex,follow"', placeholder_html)
        self.assertIn('content="noindex,follow"', (self.public / "search" / "index.html").read_text(encoding="utf-8"))
        sitemap = (self.public / "sitemap-sets.xml").read_text(encoding="utf-8")
        self.assertIn(good, sitemap)
        self.assertIn("2026-01-02", sitemap)
        self.assertNotIn(placeholder, sitemap)
        self.assertNotIn(wrong, sitemap)
        self.assertNotIn("Disallow: /search/", (self.public / "robots.txt").read_text(encoding="utf-8"))

    def test_is_idempotent(self):
        good = self.add_page("123-good", video=True)
        self.write_sitemap([(good, "2026-01-02")])
        run(self.root)
        second = run(self.root)
        self.assertFalse(second.changed)


if __name__ == "__main__":
    unittest.main()
