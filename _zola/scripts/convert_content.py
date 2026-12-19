# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6"]
# ///
"""Convert the Quarto site's pages into Zola content, and write Netlify redirects.

Re-run after editing a .qmd file; generated files under _zola/content/ are
overwritten (the hand-written content/_index.md and content/blog/ section
files are not touched).

    uv run _zola/scripts/convert_content.py

What it does to each page:

* Front matter: YAML -> TOML. Categories/tags go under [taxonomies];
  image, image-alt and subtitle go under [extra]. Unknown keys stop the
  script so nothing is dropped silently (add them to DROP or handle them).
* Pages get `slug` = the old filename stem. Zola would otherwise strip a
  date prefix (2013-02-05-foo -> foo) and change the URL.
* Relative links/images (../../static/...) become root-absolute
  (/static/...). Zola publishes pages one level deeper than Quarto
  (/blog/posts/slug/ vs slug.html), so relative paths would break.
* Quarto syntax -> Zola (Tera v2) components: images with {attributes} ->
  figure, youtube, gist, kbd, ::: callouts -> callout, ```{mermaid} ->
  mermaid, ```{=html} -> raw HTML, other ::: divs -> <div> (or <figure>
  for #fig- ids).
* Executable cells (```{julia} etc.) become plain code blocks. Figures they
  produced are taken from Quarto's _freeze/ outputs (copied to
  _zola/static/figures/), so the language isn't needed at build time.
  @fig-... references become numbered links.

It also writes _zola/static/_redirects: one 301 per page from the old
Quarto URL (/x/y.html) to the new one (/x/y/), since Netlify splats can't
match a ".html" suffix, plus 200 rewrites that keep the old feed URLs.
"""

from __future__ import annotations

import datetime as dt
import json
import posixpath
import re
import shutil
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]  # repository root
ZOLA = ROOT / "_zola"
CONTENT = ZOLA / "content"
FIGURES = ZOLA / "static" / "figures"  # frozen outputs of executable cells

# Source glob (relative to ROOT) -> Zola content path, given the file stem.
# Files that become section index pages (_index.md) get SECTIONS settings.
SOURCES = [
    ("index.qmd", lambda s: "_index.md"),
    ("blog/posts/*.qmd", lambda s: f"blog/posts/{s}.md"),
    ("about.qmd", lambda s: "about/_index.md"),
    ("about/*.qmd", lambda s: f"about/{s}.md"),
    ("speaking.qmd", lambda s: "speaking/_index.md"),
    ("speaking/*.md", lambda s: f"speaking/{s}.md"),
    ("contact.qmd", lambda s: "contact.md"),
    ("pysplashlive.qmd", lambda s: "pysplashlive.md"),
    ("til/index.qmd", lambda s: "til/_index.md"),
    ("til/*.qmd", lambda s: f"til/{s}.md"),
    ("til/*.md", lambda s: f"til/{s}.md"),
]
SKIP = {"til/index.qmd"}  # matched by til/*.qmd too; converted once, as a section

# Settings for generated section index pages (Zola section front matter).
SECTIONS = {
    "_index.md": {"template": "index.html"},
    "about/_index.md": {"template": "about.html", "sort_by": "title"},
    "speaking/_index.md": {"template": "section.html", "insert_anchor_links": "right"},
    "til/_index.md": {"template": "til.html", "sort_by": "date", "generate_feeds": True,
                      "insert_anchor_links": "right"},
}

# Quarto-only keys with no Zola equivalent (layout is decided by templates).
DROP = {"format", "toc-expand", "html-math-method", "execute", "jupyter", "editor",
        "sidebar", "page-layout", "section-divs", "css"}
KNOWN = {"title", "subtitle", "description", "date", "draft", "author",
         "categories", "tags", "image", "image-alt", "toc", "about", "listing", "pagetitle", "hide-description"}

# Old feed URL -> new feed URL (served with status 200, so the URL stays the same)
FEED_REWRITES = {
    "/index.xml": "/blog/posts/rss.xml",
    "/blog/index.xml": "/blog/posts/rss.xml",
    "/blog/index-posts.xml": "/blog/posts/rss.xml",
    "/blog/index-python.xml": "/categories/python/rss.xml",
    "/til/index.xml": "/til/rss.xml",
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
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {toml_value(x)}" for k, x in v.items()) + " }"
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


def as_list(v) -> list:
    if v is None:
        return []
    return [str(x) for x in (v if isinstance(v, list) else [v])]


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


# ----------------------------------------------------------------- body text

def site_path(url: str, src_dir: str) -> str:
    """Make a relative URL root-absolute, resolved from the source page's dir."""
    if re.match(r"^([a-z]+:|/|#|mailto:)", url):
        return url
    return "/" + posixpath.normpath(posixpath.join(src_dir, url)).lstrip("./")


def page_url(url: str, src_dir: str) -> str:
    """Like site_path, but links to another .qmd/.md page become its new URL
    (contact.qmd -> /contact/)."""
    path = site_path(url, src_dir)
    m = re.fullmatch(r"/(.+)\.(?:qmd|md)(#.*)?", path)
    if not m:
        return path
    rel, frag = m.group(1), m.group(2) or ""
    for g, t in SOURCES:
        if Path(rel + ".qmd").match(g) or Path(rel + ".md").match(g):
            target = t(Path(rel).stem)
            new = posixpath.dirname(target) + "/" if target.endswith("_index.md") else target[:-3] + "/"
            return "/" + new.lstrip("/") + frag
    return path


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


# Empty divs that Quarto fills with a listing -> a marker the page template
# replaces (content can't list other pages while it's being rendered).
LISTING_DIVS = {"blog-listings": "<!-- latest-posts -->"}

FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
CODE_BLOCK = re.compile(r"^([ \t]*)(`{3,}|~{3,}).*?\n.*?^\1\2[ \t]*$", re.M | re.S)
CELL = re.compile(r"^```\{([=\w][\w-]*)\}[ \t]*\n(.*?)^```[ \t]*$", re.M | re.S)


class Page:
    """Per-page state collected while converting the body."""

    def __init__(self, rel: Path, warn):
        self.rel, self.warn = rel, warn
        self.src_dir = str(rel.parent) if str(rel.parent) != "." else ""
        self.figures: dict[str, int] = {}  # figure label -> number
        self.mermaid = False

    def figure_id(self, label: str) -> str:
        """Number a figure; make duplicate labels unique (Quarto warns on them)."""
        lab, n = label, 2
        while lab in self.figures:
            lab, n = f"{label}-{n}", n + 1
        self.figures[lab] = len(self.figures) + 1
        return lab


def cell_options(code: str, prefix: str) -> tuple[dict, str]:
    """Split Quarto cell options (#| or %%| lines, YAML) from the code."""
    opts, rest = [], []
    for line in code.split("\n"):
        if line.startswith(prefix):
            opts.append(line[len(prefix):].removeprefix(" "))
        else:
            rest.append(line)
    return (yaml.safe_load("\n".join(opts)) or {}), "\n".join(rest).strip("\n")


def convert_cells(body: str, page: Page) -> str:
    """```{lang} cells: raw HTML, mermaid, and executable code."""
    def cell(m):
        lang, code = m.group(1), m.group(2)
        if lang == "=html":
            return code.rstrip("\n")
        if lang == "mermaid":
            opts, code = cell_options(code, "%%|")
            page.mermaid = True
            fid = page.figure_id(opts["label"]) if opts.get("label") else ""
            args = component_args(id=fid, caption=str(opts.get("fig-cap", "")).strip())
            return "{%% <mermaid %s> %%}\n%s\n{%% </mermaid> %%}" % (args, code)
        # Executable code: show the code; take any figure from _freeze/.
        opts, code = cell_options(code, "#|")
        out = f"```{lang}\n{code}\n```"
        label = opts.get("label")
        if label:
            stem = page.rel.with_suffix("")
            frozen = sorted((ROOT / "_freeze" / stem / "figure-html").glob(f"{label}-output-*"))
            if frozen:
                fid = page.figure_id(label)
                dest = FIGURES / stem / frozen[0].name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(frozen[0], dest)
                cap = f"Figure {page.figures[fid]}: {opts.get('fig-cap', '')}".rstrip(": ")
                out += "\n\n{{ <figure %s /> }}" % component_args(
                    src=f"/figures/{stem.as_posix()}/{frozen[0].name}",
                    alt=opts.get("fig-alt") or opts.get("fig-cap") or label,
                    caption=cap, id=fid)
            else:
                page.warn(f"no frozen output for cell {label}")
        return out

    body = CELL.sub(cell, body)
    # @fig-x cross-references -> numbered links
    def ref(m):
        n = page.figures.get(m.group(1))
        if n is None:
            page.warn(f"unresolved reference @{m.group(1)}")
            return m.group(0)
        return f"[Figure {n}](#{m.group(1)})"
    return re.sub(r"@(fig-[\w-]+)", ref, body)


def convert_body(body: str, page: Page) -> str:
    """Convert Quarto syntax in prose, leaving fenced code blocks untouched."""
    body = convert_cells(body, page)
    parts, pos = [], 0
    for m in CODE_BLOCK.finditer(body):
        parts += [convert_prose(body[pos:m.start()], page), m.group(0)]
        pos = m.end()
    parts.append(convert_prose(body[pos:], page))
    return convert_divs("".join(parts), page.warn)


def convert_prose(body: str, page: Page) -> str:
    src_dir = page.src_dir

    # A blank line ends a raw HTML block in CommonMark (Pandoc keeps these
    # together), so remove blank lines inside <style> and <script> elements.
    body = re.sub(r"<(style|script)\b.*?</\1>",
                  lambda m: re.sub(r"\n[ \t]*\n", "\n", m.group(0)), body, flags=re.S)

    # Images with attributes -> figure component.
    def figure(m):
        caption, src, attrs = m.group(1), m.group(2), parse_attrs(m.group(3))
        return "{{ <figure %s /> }}" % component_args(
            src=site_path(src, src_dir),
            # Alt text is plain text: drop Markdown emphasis from the caption.
            alt=attrs.get("fig-alt") or re.sub(r"[*_`]+", "", caption).strip(),
            caption=caption,
            id=attrs.get("id"),
            align=attrs.get("fig-align"),
            gallery=attrs.get("data-gallery"),
        )

    body = re.sub(r'!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)\{([^}]*)\}', figure, body)

    # Links with attributes ([text](url){.btn role="button"}) -> HTML links.
    def attr_link(m):
        text, url, attrs = m.group(1), page_url(m.group(2), src_dir), parse_attrs(m.group(3))
        html = f'<a href="{url}"'
        if attrs.get("id"):
            html += f' id="{attrs["id"]}"'
        if attrs["classes"]:
            html += f' class="{" ".join(attrs["classes"])}"'
        for k, v in attrs.items():
            if k not in ("id", "classes"):
                html += f' {k}="{v}"'
        return html + f">{text}</a>"

    body = re.sub(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)\)\{([^}]*)\}", attr_link, body)

    # Remaining relative links and images (Markdown and raw HTML).
    body = re.sub(r"(\]\()([^)\s]+)",
                  lambda m: m.group(1) + page_url(m.group(2), src_dir), body)
    body = re.sub(r'((?:src|href)=")([^"]+)',
                  lambda m: m.group(1) + site_path(m.group(2), src_dir), body)

    # Quarto/extension shortcodes.
    body = re.sub(r"\{\{<\s*youtube\s+(\S+)\s*>\}\}",
                  lambda m: '{{ <youtube id="%s" /> }}' % m.group(1), body)
    body = re.sub(r"\{\{<\s*gist\s+(\S+)\s+(\S+)\s*>\}\}",
                  lambda m: '{{ <gist user="%s" id="%s" /> }}' % m.groups(), body)
    # {{< kbd Ctrl-C >}} or {{< kbd mac=Option-Y win=Alt-Y >}}: show the first keys given.
    body = re.sub(r"\{\{<\s*kbd\s+(?:\w+=)?(\S+?)(?:\s+[^>]*)?\s*>\}\}",
                  lambda m: '{{ <kbd keys="%s" /> }}' % m.group(1), body)
    for left in re.findall(r"\{\{<[^>]*>\}\}", body):
        page.warn(f"unconverted shortcode {left}")
    return body


def convert_divs(body: str, warn) -> str:
    """Pandoc fenced divs -> callout component, <figure> or <div>, skipping
    code blocks. A stack tracks what each closing ::: becomes (divs nest)."""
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
                if attrs.get("id") in LISTING_DIVS:
                    out.append(ind + LISTING_DIVS[attrs["id"]])
                    stack.append("")
                    continue
                tag = "figure" if attrs.get("id", "").startswith("fig-") else "div"
                cls = " ".join(attrs["classes"])
                idattr = f' id="{attrs["id"]}"' if "id" in attrs else ""
                clsattr = f' class="{cls}"' if cls else ""
                out += [f"{ind}<{tag}{idattr}{clsattr}>", ""]
                stack.append(f"{ind}</{tag}>")
            continue
        if re.match(r"^[ \t]*:{3,}\s*$", line):
            if stack:
                closing = stack.pop()
                if closing:
                    out += ([""] if not closing.strip().startswith("{%") else []) + [closing]
            else:
                warn("unmatched ::: line")
            continue
        out.append(line)
    if stack:
        warn("unclosed ::: div")
    return "\n".join(out)


# ------------------------------------------------------------------ pages

def convert(src: Path, target: str) -> tuple[str, str, bool]:
    """Convert one page. Returns (old URL, new URL, draft)."""
    rel = src.relative_to(ROOT)
    warn = lambda msg: print(f"  warning: {rel}: {msg}", file=sys.stderr)
    page = Page(rel, warn)
    is_section = target.endswith("_index.md")

    text = src.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        sys.exit(f"{rel}: no YAML front matter")
    fm, body = yaml.safe_load(m.group(1)) or {}, m.group(2)

    unknown = set(fm) - DROP - KNOWN
    if unknown:
        sys.exit(f"{rel}: unhandled front matter keys {sorted(unknown)}")

    top = {"title": fm.get("title") or fm.get("pagetitle") or src.stem}
    if fm.get("description"):
        top["description"] = str(fm["description"]).strip()
    if fm.get("draft"):
        top["draft"] = True
    extra, taxonomies = {}, {}
    if is_section:
        top.update(SECTIONS.get(target, {}))
    else:
        if fm.get("date"):
            top["date"] = parse_date(fm["date"], rel)
        top["slug"] = src.stem
        if fm.get("author"):
            top["authors"] = as_list(fm["author"])
        taxonomies = {k: as_list(fm.get(k)) for k in ("categories", "tags") if as_list(fm.get(k))}
    if is_section and (fm.get("categories") or fm.get("tags") or fm.get("date")):
        warn("sections can't have categories, tags or a date; dropped")

    if fm.get("subtitle"):
        extra["subtitle"] = fm["subtitle"]
    if fm.get("image"):
        extra["image"] = site_path(fm["image"], page.src_dir)
    if fm.get("image-alt"):
        extra["image_alt"] = fm["image-alt"]
    if fm.get("toc") is False:
        extra["toc"] = False
    if fm.get("hide-description"):
        extra["hide_description"] = True
    if about := fm.get("about"):  # Quarto "about" page template
        if about.get("image"):
            extra["about_image"] = site_path(about["image"], page.src_dir)
        if about.get("links"):
            extra["links"] = [{k: v for k, v in link.items() if k in ("icon", "text", "href")}
                              for link in about["links"]]
    listing = fm.get("listing")
    if isinstance(listing, dict) and isinstance(listing.get("contents"), list):
        # An explicit list of pages -> Zola content paths, for the template.
        extra["listing"] = [
            next(t(Path(c).stem) for g, t in SOURCES if Path(c).match(g))
            for c in listing["contents"]
        ]
        if listing.get("image-placeholder"):
            extra["listing_placeholder"] = site_path(listing["image-placeholder"], page.src_dir)

    # The homepage wraps everything in <div role="main">; templates provide <main>.
    body = re.sub(r'\A(\s*)<div role="main">\n(.*)\n</div>\s*\Z', r"\1\2\n", body, flags=re.S)
    converted = convert_body(body, page)
    if page.mermaid:
        extra["mermaid"] = True

    out = CONTENT / target
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        toml_front_matter(top, {"taxonomies": taxonomies, "extra": extra}) + converted,
        encoding="utf-8",
    )
    old_url = "/" + rel.with_suffix(".html").as_posix()
    new_url = "/" + (posixpath.dirname(target) + "/" if is_section
                     else target.removesuffix(".md") + "/").lstrip("/")
    return old_url, new_url, bool(fm.get("draft"))


def main() -> None:
    redirects, count, seen = [], 0, set()
    for pattern, target in SOURCES:
        for src in sorted(ROOT.glob(pattern)):
            rel = src.relative_to(ROOT).as_posix()
            if rel in seen or (rel in SKIP and pattern != rel):
                continue
            seen.add(rel)
            old, new, draft = convert(src, target(src.stem))
            count += 1
            # /til/index.html is still served directly by /til/; no redirect.
            if not draft and old != new + "index.html":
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
