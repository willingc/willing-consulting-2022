# Plan: moving willingconsulting.com from Quarto to Zola

Status: proof of concept done on the `zola-migration` branch (blog posts
only). Results are at the end of this file.

The proof of concept lives in `_zola/` so Quarto ignores it (Quarto skips
paths starting with `_`). The Quarto build and Netlify Deploy Previews are
unaffected until the switch-over, when the contents of `_zola/` move to the
repository root.

## 0. What changes compared with Hugo

**Easier in Zola**

- One binary, Jinja-style Tera templates, and built-in Sass, image resizing,
  search index, taxonomies, feeds, sitemap and `robots.txt`.
- Heading anchor links are built in (`insert_anchor_links`), so AnchorJS is
  not needed.
- `markdown.lazy_async_image = true` adds `loading="lazy"` and
  `decoding="async"` to every Markdown image.
- Internal links written as `@/blog/posts/foo.md` are checked at build time,
  so a broken internal link fails the build. `zola check` also tests external
  links.
- Netlify supports Zola natively: set `ZOLA_VERSION`, no plugins needed.

**Harder in Zola**

- **No "ugly" URLs.** Pages always publish as `/blog/posts/slug/`, so every
  existing `.html` URL needs a redirect.
- **No Markdown render hooks.** Width/height can't be added to inline
  Markdown images automatically, and mermaid code blocks can't be
  intercepted. Both need shortcodes.
- **Zola 0.23 uses Tera v2: shortcodes and macros are gone.** They're
  replaced by globally registered *components*, called from templates and
  Markdown as `{{ <youtube id="x" /> }}` or
  `{% <callout type="note"> %}…{% </callout> %}`. Filters changed too
  (`default` → `or`, `slice` → `[:3]`, no `min`). See `templates/components.html`.
- **The Sass compiler is `grass`, not Dart Sass.** Bootstrap 5 + Simplex may
  not compile cleanly with it (verify early).
- **Strict front matter.** Unknown top-level keys are errors. Categories go
  under `[taxonomies]`, custom keys under `[extra]`.
- **Date prefixes are stripped from filenames.** `2013-02-05-foo.md` gets the
  slug `foo`. Every post needs an explicit `slug` to keep its URL.

## 1. Decisions to make

1. **CSS.** Try Bootstrap + Simplex + `wilcon.scss` with Zola's `grass`;
   compile Bootstrap once with Dart Sass and commit the CSS; or drop
   Bootstrap and grow `styles.css`/`index.css` into a small custom
   stylesheet. Leaning toward dropping Bootstrap: it removes the riskiest
   dependency, and the only Bootstrap JavaScript in use is probably the
   navbar dropdowns and collapse menu.
2. **Search.** Zola's built-in index (elasticlunr or fuse JSON) or Pagefind
   (better interface; runs after `zola build`; needs `'wasm-unsafe-eval'` in
   the CSP).
3. **The Julia TIL page.** Pre-render it to static output and commit the
   result.
4. **Feed URLs.** Zola names feeds `atom.xml` or `rss.xml`. Keep
   `/index.xml`, `/blog/index.xml` and `/til/index.xml` working with Netlify
   rewrites (status 200).

## 2. Setup

- `config.toml`: `base_url`, `title`, `description`, `generate_feeds`,
  `feed_filenames = ["rss.xml"]`, `build_search_index`, taxonomies
  (`categories` with feed, `tags`), `slugify.paths = "safe"`, Markdown
  options (`lazy_async_image`, class-based highlighting), and `[extra]` for
  menus, social links and Plausible.
- Layout: `content/` (each section needs `_index.md`, plus a root
  `_index.md`), `templates/` and `templates/shortcodes/`, `sass/`, `static/`.
- `static/` is copied to the site root. To keep `/static/images/...` URLs,
  move the existing folder to `static/static/images/` (or co-locate images
  with posts and update paths). Also move `images/`, `2024-design-refresh/`,
  `_headers` and `robots.txt` into `static/`.

## 3. Content conversion (Python script)

- `.qmd` → `.md` under `content/`; `index.qmd` → `_index.md`.
- Front matter to TOML (`+++`): keep `title`, `date`, `description`, `draft`
  at the top level; `authors`; `categories`/`tags` under `[taxonomies]`;
  `image`/`image_alt` under `[extra]`; drop `format`, `toc-expand`,
  `html-math-method`, `execute`, `jupyter`.
- Explicit `slug` equal to the old filename stem.
- `blog/posts/_index.md`: `sort_by = "date"`, `insert_anchor_links`.
- Rewrite `.qmd` links as `@/path.md`.
- Write one redirect line per page into `static/_redirects`
  (`/blog/posts/slug.html /blog/posts/slug/ 301`; Netlify wildcards can't
  match a `.html` suffix), plus the feed rewrites.

| Quarto | Zola (Tera v2 components) |
|---|---|
| `::: {.callout-note}` (incl. indented, titled) | `{% <callout type="note" title="…"> %}…{% </callout> %}` |
| `::: {.hero-*}`, `.feature`, `.grid` | move into the `index.html` template |
| `[text](url){.btn …}` (18) | `{{ <button … /> }}` or raw HTML |
| `![](img){fig-alt= width=}` | `{{ <figure … /> }}` using `resize_image` / `get_image_metadata` |
| `{{< youtube >}}` (5), `{{< gist >}}` (2) | `youtube` / `gist` components |
| `{{< fa >}}`, `{{< kbd >}}` | `icon` (inline SVG) / `kbd` components |
| mermaid code blocks | `{% <mermaid> %}…{% </mermaid> %}` + self-hosted `mermaid.min.js` |
| `{#fig-py}` and `@fig-` references | plain HTML `<figure>`, manual references |

## 4. Templates (Tera)

- `base.html`: navbar with dropdowns and logo (width/height), skip link,
  footer, Plausible, Open Graph/Twitter meta (`og:image` stays the
  full-size original), a block for per-page scripts.
- `index.html`: hero, features grid, latest 3 posts via `get_section` +
  `slice(end=3)`, `<h2>` card titles.
- Blog section: card grid with `resize_image(..., format="webp")` thumbnails
  and placeholder fallback; category cloud via `get_taxonomy`.
- `taxonomy_list.html` / `taxonomy_single.html`: replace the listing category
  filter and the `_category-links.html` workaround.
- TIL: date/title table (optional small script for sort/filter).
- `page.html`: header with image/categories/description, `page.toc`,
  previous/next, `anchor-link.html`.
- `404.html`, feed templates for full content.
- `resize_image` replaces `make_thumbnails.py`, `thumbs/`, the manifest and
  `_post-render-images.ts`. Inline Markdown images don't get width/height:
  use `figure()` where it matters, or keep a small post-build step.
- GLightbox only where `figure()` asks for it, or drop it.

## 5. Deployment and CI

```toml
[build]
publish = "public"
command = "zola build"          # add: && npx pagefind --site public
[build.environment]
ZOLA_VERSION = "0.23.6"
[context.deploy-preview]
command = "zola build --base-url $DEPLOY_PRIME_URL"
```

- Remove the Quarto plugin; keep Lighthouse with updated audit paths.
- `_headers` → `static/_headers`; CSP: add `'wasm-unsafe-eval'` for Pagefind,
  drop the AnchorJS `font-src data:`, check whether `'unsafe-inline'` is
  still needed.
- `links.yml`: install pinned Zola, lychee on `public/`, optionally
  `zola check`.

## 6. Checks before switching

1. URL parity script: every `.html` path in the current `_site/` resolves in
   `public/` directly or through `_redirects` (test with `curl -I` on a
   Deploy Preview).
2. Feeds: `/index.xml`, `/blog/index.xml`, `/til/index.xml` and category
   feeds are valid.
3. `og:image` and Twitter card tags on a sample post.
4. lychee, Lighthouse vs production, accessibility scanner, heading order.
5. Visual spot checks: home, blog, a post, TIL, about, contact (Formspree),
   speaking, PySplashLive.

## 7. Cleanup after merging

Remove `_quarto.yml`, `_publish.yml`, `_freeze/`, `_extensions/`, the `*.ts`
scripts, `listing-grid-a11y.ejs`, the `blog/posts/` partials and
`_metadata.yml`, `make_thumbnails.py` and `thumbs/`, and `_site/`. Rewrite
`CLAUDE.md` and `README.md` (`zola serve`, `zola build`, `zola check`), and
update the footer credit.

## Proof of concept

Tests the three main risks:

1. Does Bootstrap + Simplex compile with `grass`?
2. Does `resize_image` produce good card thumbnails from existing images?
3. Do redirects keep every old URL working?

Scope: base template, one converted post, the blog list page with
thumbnails, the `_redirects` generator and the URL parity script.

## Proof of concept results (2026-12-19, Zola 0.23.6)

How to run it:

```sh
_zola/scripts/sync_images.sh             # copy image folders in (git-ignored)
uv run _zola/scripts/convert_content.py  # .qmd -> _zola/content, writes _redirects
(cd _zola && zola serve)                 # or: zola build
python3 _zola/scripts/check_urls.py      # needs a Quarto _site/ to compare with
```

**Risk 1, Sass: passed.** Bootstrap 5.3 + Simplex + the `wilcon.scss`
variables compile with Zola's built-in `grass` (vendored from Quarto's copies
into `sass/vendor/`). Primary color is the brand blue, system fonts, no Open
Sans import. Keeping Bootstrap is viable.

**Risk 2, thumbnails: passed.** `resize_image` produces the same card
thumbnails as `make_thumbnails.py` (same count, 880x550 at 1.6:1, small
images not upscaled), about 5% heavier in total (375 KB vs 357 KB on
`/blog/`). Tune quality to close the gap. Not reproducible: the header
image's top-anchored crop (Zola crops from the center), so header images
are resized only and CSS crops them.

**Risk 3, URLs: passed for everything converted.** Of 78 old URLs: 4
served directly, 48 via `_redirects` (44 posts, 4 feeds), 0 broken. The
other 26 are pages outside the proof of concept (About, Speaking, Contact,
PySplashLive, TIL, and `SECURITY.html`, which Quarto publishes by accident).

**Other findings**

- Zola won't process images outside its project directory, even through
  symlinks, so the proof of concept copies them (`sync_images.sh`). At
  switch-over: `git mv static static/static` and `git mv images static/images`.
- `resize_image` returns absolute URLs built from `base_url`. Deploy
  Previews need `zola build --base-url $DEPLOY_PRIME_URL`.
- One post had a US-style date (`"2/5/2013"`), which Quarto accepts and
  Zola rejects. The converter normalizes it.
- Two callouts in `2024-11-19-napari-container` sit inside list items and
  have titles. The converter keeps their indentation, and the component
  outputs one line (newlines as `&#10;`) so the list isn't broken.
- Front matter keys Zola doesn't know are errors, so the converter refuses
  unknown keys instead of dropping them.
- Builds take under a second for 44 posts, including image processing
  (cached after the first run).

**Second round: all pages converted**

- All 68 pages convert (blog, About and its 4 pages, Speaking, Contact,
  PySplashLive, TIL). URL check: 77 of 78 old URLs work (5 direct, 72 via
  redirect, 0 broken). The only one left is `/SECURITY.html`, which Quarto
  publishes by accident; decided to drop it (listed in `check_urls.py`).
- Julia TIL page: code cells become plain code blocks plus the frozen SVG
  plots from `_freeze/` (copied to `static/figures/`), with numbered
  `@fig-` links. No Julia needed to build.
- Mermaid: `mermaid` component plus Quarto's bundled `mermaid.min.js`
  (11.12.0), loaded only on pages with diagrams.
- About page: `about.html` template (photo, links, bio, cards for the 4
  About pages). TIL: `til.html` table with its own feed.
- Quarto's Bootstrap layer set a few values the site depends on (inline
  code colors, border radius); those are copied into
  `sass/_quarto-compat.scss`.
- Deploy Previews build the Zola site (`[context.deploy-preview]` in
  `netlify.toml`, `scripts/netlify_build.sh`); production still builds
  Quarto. Checked on the live preview: old URLs 301 to new ones, old feed
  URLs work, CSP header applied, WebP thumbnails served.

**Homepage**

- `index.qmd` converts like any page (Markdown in `content/_index.md`, so
  the homepage stays editable as Markdown). Links with attributes become
  HTML links; `.qmd` links become the new URLs.
- Page content can't list other pages while it renders, so the empty
  `#blog-listings` div becomes a `<!-- latest-posts -->` marker that
  `templates/index.html` replaces with cards.
- Site-wide, to match Quarto: 17px base font and Quarto's heading sizes
  (`_quarto-compat.scss`), underlined `h2`s, and `smart_punctuation`
  (curly quotes, dashes from `--`/`---`).

**Polish**

- Heading anchors: `templates/anchor-link.html`, a `#` shown on hover or
  focus (replaces Zola's 🔗 emoji).
- Icons: Bootstrap Icons as on the Quarto site, subset to the 7 glyphs
  used (`static/fonts/bootstrap-icons-subset.woff2`, 1.3 KB instead of
  180 KB). Footer social links are icon-only with visually hidden labels.
- Syntax highlighting: `[markdown.highlighting] theme = "github-light"`
  (inline color styles; the CSP already allows them). Code blocks keep
  Quarto's gray background.
- Lightbox: GLightbox (as Quarto), loaded only on pages with images; every
  content image opens full size, like Quarto's `lightbox: true`.
- Search: Pagefind 1.6.0. Navbar search box submits to `/search/`. The
  preview build runs Pagefind and adds `'wasm-unsafe-eval'` to the CSP.
  The index works (checked from Node), but headless Chrome couldn't run
  Pagefind's web worker, so the search page needs a check in a real
  browser. Pagefind now recommends its newer Component UI (better
  accessibility); worth switching to.

**Matching Quarto, search, links and switch-over**

- Only blog posts get the title banner and a left table of contents (Quarto's
  `blog/posts/_metadata.yml`); other pages get a plain title and the TOC on
  the right. The TOC shows with a single heading, as in Quarto. Checked
  against `_site/`: the same pages have a TOC in both.
- Search uses Pagefind's Component UI (`pagefind-input`, `-summary`,
  `-results`), themed with the site font and brand color. Heading anchor
  links are left out of the index. Search works on the Deploy Preview.
- `links.yml` installs Zola (checksum-pinned), builds with a `file://` base
  URL so lychee checks internal links and images as files, and runs
  Pagefind. Fixed what it found: the feed links now point at
  `/blog/posts/rss.xml` (the old `/index.xml` still works via a rewrite),
  and one angle-bracket link the converter had mangled.
- Switch-over: `_zola/` moved to the repo root. The old `static/` and
  `images/` folders became `static/static/` and `static/images/`, so image
  URLs are unchanged. `_headers` is now `static/_headers` with
  `'wasm-unsafe-eval'`. `netlify.toml` builds Zola for every context; the
  Quarto plugin is gone. The Quarto sources and the migration scripts were
  removed (last run before removal: content in sync with the converter, URL
  parity 78 old URLs with 0 broken or uncovered). The converter, URL checker
  and image sync script are in git history on the `zola-migration` branch
  (commit a782230, under `_zola/scripts/`).

**After merging**

Watch the first production deploy: spot-check a few old `.html` URLs and
feeds on www.willingconsulting.com, and compare the Lighthouse reports.
