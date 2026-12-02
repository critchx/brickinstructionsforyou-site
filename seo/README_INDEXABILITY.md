# Generated indexability maintenance

The website generator remains the source of page content. After each generated
publish, `indexability.py` keeps the deployed SEO controls consistent:

- pages without a published `VideoObject` receive `noindex,follow`;
- `sitemap-sets.xml` retains only self-canonical, indexable video-guide pages;
- sitemap `lastmod` values are preserved rather than regenerated;
- `/search/` stays `noindex,follow` and crawlable, allowing Google to process the
  directive instead of being blocked before it can see it.

The GitHub workflow is idempotent. Its repair commit may trigger one follow-up
run, which exits without another commit once the generated output is clean.

Run locally from the repository root:

```bash
python3 -m unittest discover -s seo -p 'test_indexability.py' -v
python3 seo/indexability.py --check
python3 seo/indexability.py
```
