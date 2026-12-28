# Latest LEGO instruction videos — evergreen landing page

The addon repairs the existing `/latest/` page after the website builder publishes to GitHub, without editing the MSI's `Build_Website.py` or individual set pages.

## How it works

- Reads the complete `public/data/search-index.json` catalogue, not a single homepage year section.
- Selects the newest guides by actual video publication timestamp, regardless of the LEGO set's year or release date.
- Checks candidate pages for the exact canonical URL, no noindex directive, a matching YouTube video ID and the same upload date in VideoObject structured data.
- Rejects future or missing upload timestamps and unpublished placeholders; includes already-published guides for future-year sets.
- Displays up to 35 verified guides in newest-first order; preserves the website's surrounding navigation and updates the Latest page's descriptions and ItemList in the same order.
- Refuses to overwrite the hub if fewer than five guides pass validation. Uses a pinned source revision and checks the catalogue has not changed before saving.

GitHub Actions runs the repair after site content changes. Check [Actions](https://github.com/critchx/brickinstructionsforyou-site/actions) and [the live Latest page](https://www.brickinstructionsforyou.com/latest/) after deployment. The original builder remains on the MSI; future updates must retain the equivalent all-years publication-date selection.

The addon leaves set pages, images, affiliate URLs, sitemaps, robots and Search Console unchanged. It does not submit indexing requests or guarantee Google indexing.
