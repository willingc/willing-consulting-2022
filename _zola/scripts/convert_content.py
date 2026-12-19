# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6"]
# ///
"""Convert Quarto .qmd pages into Zola content, and write Netlify redirects.

Proof-of-concept scope: blog posts only (blog/posts/*.qmd). Re-run after
editing a .qmd file; the generated files under _zola/content/blog/posts/ are
overwritten.

    uv run _zola/scripts/convert_content.py

What it does to each page:

* Front matter: YAML -> TOML. Categories/tags go under [taxonomies];
  image, image-alt and subtitle go under [extra]. Unknown keys stop the
  script so nothing is dropped silently (add them to DROP or handle them).
* `slug` is set to the old filename stem. Zola would otherwise strip the
  date prefix (2013-02-05-foo -> foo) and change every URL.
* Relative links/images (../../static/...) become root-absolute
  (/static/...). Zola publishes pages as /blog/posts/slug/ (one level deeper
  than Quarto's slug.html), so relative paths would break.
* Quarto syntax -> Zola (Tera v2) components: images with {attributes} -> figure(),
  youtube, gist, ::: callouts -> callout; other ::: divs -> <div>.

It also writes _zola/static/_redirects: one 301 per page from the old
/blog/posts/<stem>.html URL to the new /blog/posts/<slug>/ URL (Netlify
splats can't match a ".html" suffix), plus 200 rewrites that keep the old
feed URLs working.
"""

from __future__ import annotations

import datetime as dt
import json
import posixpath
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]  # repository root
ZOLA = ROOT / "_zola"
CONTENT = ZOLA / "content"

# Source glob (relative to ROOT) -> Zola section directory (relative to content/)
SOURCES = {
    "blog/posts/*.qmd": "blog/posts",
}

# Quarto-only keys with no Zola equivalent.
DROP = {"format", "toc-expand", "html-math-method", "execute", "jupyter", "editor"}

# Old feed URL -> new feed URL (served with status 200, so the URL stays the same)
FEED_REWRITES = {
    "/index.xml": "/blog/posts/rss.xml",
    "/blog/index.xml": "/blog/posts/rss.xml",
    "/blog/index-posts.xml": "/blog/posts/rss.xml",
    "/blog/index-python.xml": "/categories/python/rss.xml",
}


# ---------------------------------------------------------------- TOML output

def toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(toml_value(x) for x in v) + "]"
    # JSON string escaping is valid in TOML basic strings.
    return json.dumps(str(v), ensure_ascii=False)


def toml_front_matter(top: dict, tables: dict[str, dict]) -> str:
    lines = ["+++"]
    lines += [f"{k} = {toml_value(v)}" for k, v in top.items()]
    for name, table in tables.items():
        if table:
            lines += ["", f"[{name}]"]
            lines += [f"{k} = {toml_value(v)}" for k, v in table.items()]
    lines.append("+++")
    return "\n".join(lines) + "\n"


def parse_date(v, rel) -> dt.date | dt.datetime:
    """YAML dates pass through. Quarto also accepts US-style "M/D/YYYY"
    strings, which Zola rejects; convert those to real dates."""
    if isinstance(v, (dt.date, dt.datetime)):
        return v
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(v).strip())
    if m:
        month, day, year = map(int, m.groups())
        return dt.date(year, month, day)
    sys.exit(f"{rel}: unrecognized date {v!r}")


def as_list(v) -> list:
    if v is None:
        return []
    return [str(x) for x in (v if isinstance(v, list) else [v])]


# ----------------------------------------------------------------- body text

def site_path(url: str, src_dir: str) -> str:
    """Make a relative URL root-absolute, resolved from the source page's dir."""
    if re.match(r"^([a-z]+:|/|#|mailto:)", url):
        return url
    return "/" + posixpath.normpath(posixpath.join(src_dir, url))


def parse_attrs(s: str) -> dict:
    """Parse a Pandoc attribute block body: #id .class key="value" key=value"""
    attrs: dict = {"classes": []}
    for m in re.finditer(r'#([\w-]+)|\.([\w-]+)|([\w-]+)=("([^"]*)"|\S+)', s):
        if m.group(1):
            attrs["id"] = m.group(1)
        elif m.group(2):
            attrs["classes"].append(m.group(2))
        else:
            attrs[m.group(3)] = m.group(5) if m.group(5) is not None else m.group(4)
    return attrs


def component_args(**kw) -> str:
    """Tera v2 component arguments: name="text". Text containing a double
    quote uses an expression with another string delimiter: name={'text'}."""
    out = []
    for k, v in kw.items():
        if not v:
            continue
        v = str(v)
        if '"' not in v:
            out.append(f'{k}="{v}"')
        else:
            q = next(q for q in ("'", "`") if q not in v)
            out.append(f"{k}={{{q}{v}{q}}}")
    return " ".join(out)


FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
CODE_BLOCK = re.compile(r"^([ \t]*)(`{3,}|~{3,}).*?\n.*?^\1\2[ \t]*$", re.M | re.S)


def convert_body(body: str, src_dir: str, warn) -> str:
    """Convert Quarto syntax in prose, leaving fenced code blocks untouched."""
    parts, pos = [], 0
    for m in CODE_BLOCK.finditer(body):
        parts += [convert_prose(body[pos:m.start()], src_dir, warn), m.group(0)]
        pos = m.end()
    parts.append(convert_prose(body[pos:], src_dir, warn))
    return convert_divs("".join(parts), warn)


def convert_prose(body: str, src_dir: str, warn) -> str:
    # Images with attributes -> figure shortcode.
    def figure(m):
        caption, src, attrs = m.group(1), m.group(2), parse_attrs(m.group(3))
        return "{{ <figure %s /> }}" % component_args(
            src=site_path(src, src_dir),
            alt=attrs.get("fig-alt") or caption,
            caption=caption,
            id=attrs.get("id"),
            align=attrs.get("fig-align"),
            gallery=attrs.get("data-gallery"),
        )

    body = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)\{([^}]*)\}", figure, body)

    # Remaining relative links and images (Markdown and raw HTML).
    body = re.sub(r"(\]\()([^)\s]+)",
                  lambda m: m.group(1) + site_path(m.group(2), src_dir), body)
    body = re.sub(r'((?:src|href)=")([^"]+)',
                  lambda m: m.group(1) + site_path(m.group(2), src_dir), body)

    # Quarto/extension shortcodes.
    body = re.sub(r"\{\{<\s*youtube\s+(\S+)\s*>\}\}",
                  lambda m: '{{ <youtube id="%s" /> }}' % m.group(1), body)
    body = re.sub(r"\{\{<\s*gist\s+(\S+)\s+(\S+)\s*>\}\}",
                  lambda m: '{{ <gist user="%s" id="%s" /> }}' % m.groups(), body)
    for left in re.findall(r"\{\{<[^>]*>\}\}", body):
        warn(f"unconverted shortcode {left}")
    return body


def convert_divs(body: str, warn) -> str:
    """Pandoc fenced divs -> callout shortcode or <div>, skipping code blocks.

    A stack tracks what each closing ::: should become (divs can nest).
    """
    out, stack, fence = [], [], None
    lines = body.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        f = FENCE.match(line)
        if fence is None and f:
            fence = f.group(1)
        elif fence is not None and f and line.strip() == fence:
            fence = None
        if fence is not None or f:
            out.append(line)
            continue
        # Divs may be indented (e.g. a callout inside a list item); keep the
        # indent on everything emitted so the list item stays intact.
        m = (re.match(r"^([ \t]*)(:{3,})\s*\{([^}]*)\}\s*$", line)
             or re.match(r"^([ \t]*)(:{3,})\s*([\w-]+)\s*$", line))
        if m:
            ind = m.group(1)
            attrs = parse_attrs(m.group(3)) if "{" in line else {"classes": [m.group(3)]}
            callout = next((c[8:] for c in attrs["classes"] if c.startswith("callout-")), None)
            if callout:
                # Quarto uses a heading on the callout's first line as its title.
                title = ""
                h = re.match(r"^[ \t]*#{1,6}\s+(.+?)\s*$", lines[i]) if i < len(lines) else None
                if h:
                    title, i = h.group(1), i + 1
                out.append(ind + "{%% <callout %s> %%}" % component_args(type=callout, title=title))
                stack.append(ind + "{% </callout> %}")
            else:
                cls = " ".join(attrs["classes"])
                idattr = f' id="{attrs["id"]}"' if "id" in attrs else ""
                clsattr = f' class="{cls}"' if cls else ""
                out += [f"{ind}<div{idattr}{clsattr}>", ""]
                stack.append(ind + "</div>")
            continue
        if re.match(r"^[ \t]*:{3,}\s*$", line):
            if stack:
                closing = stack.pop()
                out += ([""] if closing.strip() == "</div>" else []) + [closing]
            else:
                warn("unmatched ::: line")
            continue
        out.append(line)
    if stack:
        warn("unclosed ::: div")
    return "\n".join(out)


# ------------------------------------------------------------------ pages

def convert(src: Path, section: str) -> tuple[str, str, bool]:
    """Convert one page. Returns (old URL, new URL, draft)."""
    rel = src.relative_to(ROOT)
    warn = lambda msg: print(f"  warning: {rel}: {msg}", file=sys.stderr)

    text = src.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        sys.exit(f"{rel}: no YAML front matter")
    fm, body = yaml.safe_load(m.group(1)) or {}, m.group(2)

    unknown = set(fm) - DROP - {
        "title", "subtitle", "description", "date", "draft", "author",
        "categories", "tags", "image", "image-alt",
    }
    if unknown:
        sys.exit(f"{rel}: unhandled front matter keys {sorted(unknown)}")

    slug = src.stem
    top = {"title": fm.get("title") or slug}
    if fm.get("description"):
        top["description"] = fm["description"]
    if fm.get("date"):
        top["date"] = parse_date(fm["date"], rel)
    if fm.get("draft"):
        top["draft"] = True
    top["slug"] = slug
    if fm.get("author"):
        top["authors"] = as_list(fm["author"])

    taxonomies = {k: as_list(fm.get(k)) for k in ("categories", "tags") if as_list(fm.get(k))}
    extra = {}
    if fm.get("subtitle"):
        extra["subtitle"] = fm["subtitle"]
    if fm.get("image"):
        extra["image"] = site_path(fm["image"], str(rel.parent))
    if fm.get("image-alt"):
        extra["image_alt"] = fm["image-alt"]

    out = CONTENT / section / f"{src.stem}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        toml_front_matter(top, {"taxonomies": taxonomies, "extra": extra})
        + convert_body(body, str(rel.parent), warn),
        encoding="utf-8",
    )
    old_url = "/" + str(rel.with_suffix(".html"))
    return old_url, f"/{section}/{slug}/", bool(fm.get("draft"))


def main() -> None:
    redirects = []
    count = 0
    for pattern, section in SOURCES.items():
        for src in sorted(ROOT.glob(pattern)):
            old, new, draft = convert(src, section)
            count += 1
            if not draft:
                redirects.append(f"{old}  {new}  301")

    lines = [
        "# Generated by _zola/scripts/convert_content.py. Do not edit by hand.",
        "",
        "# Old feed URLs (Quarto) -> Zola feeds. Status 200 keeps the URL unchanged.",
        *[f"{old}  {new}  200" for old, new in FEED_REWRITES.items()],
        "",
        "# Old page URLs (Quarto, .html) -> Zola pretty URLs.",
        *redirects,
    ]
    (ZOLA / "static" / "_redirects").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Converted {count} pages; wrote {len(redirects)} page redirects.")


if __name__ == "__main__":
    main()
