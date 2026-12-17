#!/usr/bin/env python3
"""
Convert a saved copy of The Indigo Book (single-page HTML) into the MkDocs
files for this site.

Usage (from the project root, with the .venv active or Python on PATH):

    python tools/convert_indigo.py path/to/indigobook-2.0.html

What it does
  * Splits the manual by Part (A, B, C ...) into one Markdown file per Part
  * Splits the Tables part into one file per table (T1, T2 ...)
  * Puts Manifest + Introduction on the home page
  * Keeps the original anchors (e.g. #r11-5-9) so deep links keep working
  * Rewrites in-text cross-references (Rule R4, Table T3) to the right file
  * Turns "Indigo Inkling" boxes and "Example" blockquotes into callouts
  * Regenerates the nav: block in mkdocs.yml
  * Prints a completeness report (rules R1-R34, tables T1-T20, bad links)

Requires: pandoc on PATH, and `pip install beautifulsoup4`.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    from bs4 import BeautifulSoup, NavigableString
except ImportError:
    sys.exit("Missing dependency: run  pip install beautifulsoup4")

ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍﻿"), None)
HEADING_TAGS = ["h1", "h2", "h3", "h4", "h5", "h6"]
FRONT_MATTER = {"manifest", "introduction"}
DROP = {"table of contents", "contents"}


def slug(text, limit=60):
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:limit].strip("-") or "section"


def heading_text(h):
    text = re.sub(r"\s*⟦ID:[^⟧]+⟧", "", h.get_text(" ", strip=True))
    return re.sub(r"\s+", " ", text).strip()


def pandoc_md(html):
    r = subprocess.run(
        ["pandoc", "-f", "html", "-t", "gfm", "--wrap=none"],
        input=html, capture_output=True, text=True,
    )
    if r.returncode != 0:
        sys.exit("pandoc failed: " + r.stderr)
    return r.stdout


def prepare_headings(container, seen_ids, warnings):
    """Tag each heading with a marker holding its original id, unwrap links."""
    for h in container.find_all(HEADING_TAGS):
        hid = h.get("id")
        if not hid:
            inner = h.find(attrs={"id": True})
            hid = inner.get("id") if inner else None
        for a in h.find_all("a"):
            a.unwrap()
        for t in h.find_all(["strong", "b"]):
            t.unwrap()
        if hid:
            base, n = hid, 2
            while hid in seen_ids:
                hid = f"{base}-{n}"
                n += 1
            if hid != base:
                warnings.append(f"duplicate anchor '{base}' renamed '{hid}' ({heading_text(h)})")
            seen_ids.add(hid)
            h.append(NavigableString(f" ⟦ID:{hid}⟧"))


def shift_headings(md, delta):
    out = []
    for ln in md.split("\n"):
        m = re.match(r"^(#{1,6})(\s.*)$", ln)
        if m:
            level = max(1, min(6, len(m.group(1)) + delta))
            ln = "#" * level + m.group(2)
        out.append(ln)
    return "\n".join(out)


def markers_to_attrs(md):
    def fix(ln):
        if not re.match(r"^#{1,6}\s", ln):
            return ln
        m = re.search(r"\s*⟦ID:([^⟧]+)⟧", ln)
        if not m:
            return ln
        base = (ln[:m.start()] + ln[m.end():]).rstrip()
        return f"{base} {{ #{m.group(1)} }}"
    return "\n".join(fix(l) for l in md.split("\n"))


def callouts(md, counts):
    lines = md.split("\n")
    out, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if re.match(r"^\**Indigo Inkling\**\s*$", ln.strip()):
            counts["inklings"] += 1
            out += ['!!! quote "Indigo Inkling"', ""]
            i += 1
            while i < len(lines) and not re.match(r"^#{1,6}\s", lines[i]):
                out.append(("    " + lines[i]) if lines[i].strip() else "")
                i += 1
            out.append("")
            continue
        if ln.startswith(">"):
            j = i
            while j < len(lines) and lines[j].startswith(">"):
                j += 1
            block = [re.sub(r"^>\s?", "", l) for l in lines[i:j]]
            m = re.match(r"^\*\*(Examples?[^*]*?):?\*\*\s*(.*)$", block[0].strip())
            if m:
                counts["examples"] += 1
                title = m.group(1).strip(" :")
                body = ([m.group(2)] if m.group(2) else []) + block[1:]
                out += [f'!!! example "{title}"', ""]
                out += [("    " + b) if b.strip() else "" for b in body]
                out.append("")
            else:
                out += lines[i:j]
            i = j
            continue
        out.append(ln)
        i += 1
    return "\n".join(out)


def title_of(md):
    m = re.search(r"^#\s+(.*?)(?:\s*\{ #[^}]+\})?\s*$", md, re.M)
    return m.group(1).strip() if m else "Untitled"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("html")
    ap.add_argument("--project", default=".", help="project root (default: current folder)")
    args = ap.parse_args()

    root = Path(args.project).resolve()
    docs = root / "docs"
    if not docs.is_dir():
        sys.exit(f"No docs/ folder in {root}. Run from the project root.")
    if not shutil.which("pandoc"):
        sys.exit("pandoc not found. Install it from https://pandoc.org/installing.html")

    raw = Path(args.html).read_text(encoding="utf-8", errors="replace").translate(ZERO_WIDTH)
    soup = BeautifulSoup(raw, "html.parser")
    h2s = soup.find_all("h2")
    if not h2s:
        sys.exit("No <h2> headings found; this does not look like the Indigo Book page.")
    container = h2s[0].parent

    warnings, seen_ids = [], set()
    prepare_headings(container, seen_ids, warnings)

    for img in container.find_all("img"):
        src = img.get("src", "")
        if not src.startswith("http"):
            warnings.append(f"dropped image with local source: {src[:60]}")
            img.decompose()

    # group the container's children into sections at each <h2>
    sections, cur = [], None
    for node in list(container.children):
        if getattr(node, "name", None) == "h2":
            cur = (heading_text(node), [node])
            sections.append(cur)
        elif cur is not None:
            cur[1].append(node)

    # wipe old generated content (starter files and previous runs)
    for p in list(docs.glob("*.md")) + list((docs / "tables").glob("*.md") if (docs / "tables").exists() else []):
        p.unlink()
    (docs / "tables").mkdir(exist_ok=True)

    counts = {"inklings": 0, "examples": 0}
    files = []  # (kind, path, title)
    front = []

    for title, nodes in sections:
        low = re.sub(r"[^a-z ]", "", title.lower()).strip()
        if low in DROP:
            continue
        html = "".join(str(n) for n in nodes)
        md = shift_headings(pandoc_md(html), -1)  # part becomes H1
        md = markers_to_attrs(md)
        md = callouts(md, counts)
        if low in FRONT_MATTER:
            front.append(shift_headings(md, 1))  # back under the home page H1
            continue
        if "tables" in low and re.search(r"^##\s+T\d+", md, re.M):
            chunks = re.split(r"(?m)^(?=##\s+T\d+)", md)
            intro = chunks[0]
            files.append(("tables-index", docs / "tables" / "index.md", "Overview", intro))
            for ch in chunks[1:]:
                num = re.match(r"##\s+T(\d+)", ch).group(1)
                body = shift_headings(ch, -1)
                files.append(("table", docs / "tables" / f"t{num}.md", title_of(body), body))
        else:
            files.append(("part", docs / f"{slug(title)}.md", title_of(md), md))

    home = (
        "# The Indigo Book\n\n"
        "A searchable, navigable edition of *The Indigo Book: A Manual of Legal Citation*. "
        "Use the search box above, or browse by Part in the sidebar.\n\n"
        + "\n\n".join(front) + "\n"
    )
    files.insert(0, ("home", docs / "index.md", "Home", home))

    # map every anchor to its file so cross-references can be rewritten
    id_file = {}
    for _, path, _, md in files:
        for m in re.finditer(r"\{ #([^}\s]+) \}", md):
            id_file[m.group(1)] = path

    bad_links = set()

    def rewrite(path, md):
        def sub(m):
            target = m.group(1)
            if target not in id_file:
                bad_links.add(f"{path.name}: #{target}")
                return m.group(0)
            dest = id_file[target]
            if dest == path:
                return m.group(0)
            rel = os.path.relpath(dest, path.parent).replace(os.sep, "/")
            return f"]({rel}#{target})"
        return re.sub(r"\]\(#([^)\s]+)\)", sub, md)

    for _, path, _, md in files:
        path.write_text(rewrite(path, md).replace("\r\n", "\n"), encoding="utf-8")

    # nav
    nav = ["nav:", "  - Home: index.md"]
    tables = []
    for kind, path, title, _ in files:
        rel = path.relative_to(docs).as_posix()
        if kind == "part":
            nav.append(f'  - "{title}": {rel}')
        elif kind in ("tables-index", "table"):
            tables.append((kind, rel, title))
    if tables:
        nav.append('  - "Tables":')
        for kind, rel, title in tables:
            nav.append(f'      - "{title}": {rel}')
    cfg = root / "mkdocs.yml"
    text = cfg.read_text(encoding="utf-8")
    text = re.sub(r"(?ms)^nav:.*?(?=^markdown_extensions:)", "\n".join(nav) + "\n\n", text)
    text = re.sub(r"(?m)^\s*- navigation\.tabs.*\n", "", text)  # too many Parts for a tab bar
    cfg.write_text(text, encoding="utf-8")

    # completeness report
    all_md = "\n".join(md for _, _, _, md in files)
    rules = {int(n) for n in re.findall(r"(?m)^##\s+R(\d+)\b", all_md)}
    tabs = {int(n) for n in re.findall(r"(?m)^#\s+T(\d+)\b", all_md)}
    print(f"\nWrote {len(files)} files to {docs}")
    print(f"Rules found: {len(rules)} of 34", "(missing: %s)" % sorted(set(range(1, 35)) - rules) if rules != set(range(1, 35)) else "")
    print(f"Tables found: {len(tabs)} of 20", "(missing: %s)" % sorted(set(range(1, 21)) - tabs) if tabs != set(range(1, 21)) else "")
    print(f"Indigo Inkling boxes converted: {counts['inklings']}")
    print(f"Example blocks converted: {counts['examples']}")
    if bad_links:
        print(f"\n{len(bad_links)} cross-references point to an anchor that was not found:")
        for b in sorted(bad_links)[:40]:
            print("  ", b)
    for w in warnings[:40]:
        print("note:", w)
    print("\nNext: mkdocs serve   (then spot-check a few rules against the original)")


if __name__ == "__main__":
    main()
