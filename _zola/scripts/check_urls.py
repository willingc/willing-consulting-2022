"""Check that every URL of the Quarto site still works in the Zola build.

    quarto render                      # makes _site/ (the old site)
    (cd _zola && zola build)           # makes _zola/public/ (the new site)
    python3 _zola/scripts/check_urls.py

For each .html and .xml file in _site/, the URL counts as working if
_zola/public/ has the same file, or if _zola/public/_redirects sends it
somewhere that exists. Exits with status 1 if any URL is not covered.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD = ROOT / "_site"
NEW = ROOT / "_zola" / "public"

# Not pages: Quarto's own assets, Lighthouse reports made during Netlify builds.
SKIP_PREFIXES = ("site_libs/", "reports/")

# Old URLs deliberately not carried over to the Zola site.
DROPPED = {
    "/SECURITY.html",  # SECURITY.md rendered by Quarto by accident; not a site page
}


def served(path: str) -> bool:
    """Would Netlify serve something at this URL path from public/?"""
    p = NEW / path.lstrip("/")
    return p.is_file() or (p / "index.html").is_file()


def load_redirects() -> dict[str, tuple[str, str]]:
    rules = {}
    f = NEW / "_redirects"
    if f.exists():
        for line in f.read_text().splitlines():
            parts = line.split()
            if len(parts) >= 3 and not line.startswith("#"):
                rules[parts[0]] = (parts[1], parts[2])
    return rules


def main() -> int:
    if not OLD.is_dir() or not NEW.is_dir():
        sys.exit("Build both sites first: `quarto render` and `zola build` in _zola/.")
    redirects = load_redirects()
    direct, redirected, broken, dropped, missing = [], [], [], [], defaultdict(list)

    for f in sorted(OLD.rglob("*")):
        rel = f.relative_to(OLD).as_posix()
        if f.suffix not in (".html", ".xml") or rel.startswith(SKIP_PREFIXES):
            continue
        url = "/" + rel
        if url in DROPPED:
            dropped.append(url)
        elif served(url):
            direct.append(url)
        elif url in redirects:
            target, status = redirects[url]
            (redirected if served(target) else broken).append(f"{url} -> {target} ({status})")
        else:
            missing[rel.split("/")[0] if "/" in rel else "(root)"].append(url)

    total = len(direct) + len(redirected) + len(broken) + len(dropped) + sum(map(len, missing.values()))
    print(f"Old site URLs checked: {total}")
    print(f"  served directly:     {len(direct)}")
    print(f"  via redirect:        {len(redirected)}")
    print(f"  BROKEN redirect:     {len(broken)}")
    print(f"  dropped on purpose:  {len(dropped)}")
    print(f"  not covered:         {sum(map(len, missing.values()))}")
    for line in broken:
        print("    broken:", line)
    for section, urls in sorted(missing.items()):
        print(f"\n  Not covered in {section} ({len(urls)}):")
        for u in urls:
            print("    ", u)
    return 1 if broken or missing else 0


if __name__ == "__main__":
    sys.exit(main())
