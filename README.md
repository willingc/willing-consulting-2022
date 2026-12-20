# willing-consulting-2022

[![Check Links](https://github.com/willingc/willing-consulting-2022/actions/workflows/links.yml/badge.svg)](https://github.com/willingc/willing-consulting-2022/actions/workflows/links.yml)

## Build

The site is built with [Zola](https://www.getzola.org/) 0.23.6.

- Preview locally: `zola serve`
- Build: `zola build` (output in `public/`)

Styles are Sass in `sass/`, which Zola compiles on every build.
Search (on `/search/`) is indexed after the build with
`npx pagefind@1.6.0 --site public`; `zola serve` doesn't run it.
