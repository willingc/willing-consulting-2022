# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in
this repository.

## Project Overview

Personal/consulting website for Carol Willing (willingconsulting.com), built with
[Zola](https://www.getzola.org/) 0.23 and deployed to Netlify. It was migrated from
Quarto in December 2026; `ZOLA_MIGRATION.md` records how and why.

## Commands

- **Preview locally:** `zola serve`
- **Build site:** `zola build` (outputs to `public/`)
- **Search index:** `npx --yes pagefind@1.6.0 --site public` after `zola build` (`zola
  serve` doesn't build it, so `/search/` only works on a full build)
- **Check links like CI:** `zola build --base-url "file://$PWD/public"`, then the
  Pagefind command, then `lychee --root-dir "$PWD/public" 'public/**/*.html'`

Sass in `sass/` is compiled by Zola on every build; there is no separate CSS step. There
are no tests.

## Zola 0.23 / Tera v2 notes

Zola 0.23 uses Tera v2, which differs from most Zola docs and themes online:

- No macros or shortcodes. Reusable pieces are **components**, defined in any template
  (here `templates/components.html`) with `{% component name(arg: string = "x") %}…{%
  endcomponent name %}` and called from templates *and* Markdown as `{{ <name arg="text"
  other={expr} /> }}`, or with a body: `{% <name arg="x"> %}…{% </name> %}`.
- Variables are passed in braces (`other={page.title}`). `default` is `or`. Undefined
  variables are errors, so guard with `is defined`.
- Front matter is strict: unknown keys are errors. Put custom keys under `[extra]`.
- Content can't call `get_section` while it renders; the homepage swaps a `<!--
  latest-posts -->` marker for cards in `templates/index.html` instead.
- In Markdown, a blank line ends a raw HTML block, so keep `<style>`, `<script>` and
  multi-line HTML free of blank lines.

## Deployment

- Deployed by **Netlify's Git integration**: pushes to `main` build production; pull
  requests get Deploy Previews. There is no GitHub Actions deploy workflow.
- `netlify.toml` runs `scripts/netlify_build.sh` (`zola build` with the deploy's base
  URL, then Pagefind) and publishes `public/`. Netlify installs Zola from `ZOLA_VERSION`
  in `netlify.toml`.
- Response headers (CSP, security, caching) live in `static/_headers`, which Zola copies
  into `public/`. Do not put headers in `netlify.toml`.
- When adding a new third-party embed, script, font, or API, update the
  Content-Security-Policy in `static/_headers` or it will be blocked.
  `'wasm-unsafe-eval'` is there for Pagefind search.
- `static/_redirects` maps every old Quarto URL (`/about.html`, `/blog/posts/x.html`,
  old feed URLs) to the new one. Keep it when renaming pages.
- Lighthouse plugin runs during the build (`onPostBuild`, via
  `fail_deploy_on_score_thresholds = "true"` with no thresholds, so it never fails the
  build) and publishes HTML reports: `/reports/lighthouse.html` (home),
  `/reports/blog.html`, `/reports/blog-post.html`, `/reports/contact.html`. Audits run
  against `public/` served locally, so `_headers` and CDN caching are not reflected in
  the scores.
- `.github/workflows/links.yml` (weekly) builds the site and checks links with lychee
  (`lychee.toml`), reporting to a "Link Checker Report" issue.

## Architecture

### Content Structure (`content/`)

- `_index.md` — Homepage (`templates/index.html`): hero banner, features, latest three
  posts
- `blog/posts/` — Blog posts (one `.md` each; section has `render = false` and the
  feed). `blog/_index.md` is the listing page (`templates/blog.html`)
- `til/` — "Today I Learned" (`templates/til.html`)
- `about/` — About pages (`templates/about.html` for the index; bios, awards, podcasts,
  press)
- `speaking/`, `contact.md`, `pysplashlive.md`, `search.md`
- Taxonomies: `categories` (with per-category feeds) and `tags`

Images live under `static/`: `static/static/images/…` is served at `/static/images/…`
and `static/images/…` at `/images/…` (URLs kept from the Quarto site). Front matter
`image` holds the public URL.

### Templates (`templates/`)

- `base.html` — head (Open Graph, feed, CSS, Plausible), navbar (from `extra.nav` in
  `config.toml`), search box, footer (from `extra.social`). Loads the lightbox only on
  pages with images.
- `page.html` / `section.html` — Blog posts get the title banner, header image, a left
  table of contents and previous/next links; other pages get a plain title and a right
  TOC (as Quarto did).
- `components.html` — `post_card`, `card_image`/`header_image` (Zola `resize_image`
  makes the small WebP versions at build time, cached in `static/processed_images/`),
  `figure`, `callout`, `youtube`, `gist`, `mermaid`, `kbd`.
- `search.html` — Pagefind Component UI; `static/js/search-init.js` runs the `?q=` query
  from the navbar box.

### Styling (`sass/`)

- `site.scss` imports vendored Bootstrap 5.3 and the Bootswatch Simplex theme
  (`sass/vendor/`, see its README), then the site's own partials.
- **Brand colors:** Deep Cove (`#040A2B`), Bay of Many (`#244A7B`), Calypso (`#326494`),
  Malibu (`#5BB2F9`), Lightest Blue (`#bde0fe`) — in `_wilcon-defaults.scss`
- **Fonts:** System font stacks (SF Pro on Apple, Segoe UI on Windows, Roboto on
  Android). No web fonts; the Simplex Open Sans import is disabled with `$web-font-path:
  false`. Icons come from a 7-glyph Bootstrap Icons subset (`static/fonts/`, glyph map
  `$bi-glyphs` in `_layout.scss`).
- `_layout.scss` — page layout, cards, TOC, code blocks, search; `_home.scss` —
  homepage.

### Self-hosted JavaScript (`static/js/`)

Bootstrap (navbar dropdowns), GLightbox, Mermaid (only on pages with `extra.mermaid`).
Nothing loads from a CDN.
