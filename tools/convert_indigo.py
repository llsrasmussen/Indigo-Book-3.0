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
    # The 2023 update wraps many rules in plain <div>s. Leftover raw <div> lines would make
    # MkDocs skip the Markdown inside them (callouts, links, italics), so drop them.
    return re.sub(r"(?m)^[ \t]*</?div>[ \t]*\n?", "", r.stdout)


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


INK_START, EX_START, BOX_END = "\u27e6INKLING\u27e7", "\u27e6EX:", "\u27e6/BOX\u27e7"
LABEL_RE = re.compile(r"^(Examples?|Correct|Incorrect|Full citation|Short citation)\b[^:]{0,70}:?$", re.I)


def marker(soup, text):
    p = soup.new_tag("p")
    p.string = text
    return p


def is_label(el):
    """A short 'Example:' / 'Correct:' line that introduces sample citations."""
    if el is None or el.name not in ("p", "blockquote"):
        return False
    t = el.get_text(" ", strip=True)
    if len(t) > 100:
        return False
    flagged = "no-break-after" in (el.get("class") or []) and (t.endswith(":") or LABEL_RE.match(t))
    return bool(flagged or LABEL_RE.match(t))


def bold_label(soup, el):
    text = el.get_text(" ", strip=True)
    el.clear()
    el.attrs = {}
    el.name = "p"
    s = soup.new_tag("strong")
    s.string = text
    el.append(s)


def mark_inklings(soup):
    for box in soup.find_all("div", class_="inkling-box"):
        for t in box.find_all(class_="inkling-title"):
            t.decompose()
        box.insert_before(marker(soup, INK_START))
        box.insert_after(marker(soup, BOX_END))
        box.unwrap()


def mark_example_boxes(soup):
    """2023 update (2.3) marks examples as <div class="example-box"> with an
    <p class="example-title"> and one or more <p class="example">."""
    for box in list(soup.find_all("div", class_="example-box")):
        title_el = box.find("p", class_="example-title")
        body = box.find_all("p", class_="example")
        title = re.sub(r"\s+", " ", title_el.get_text(" ", strip=True)).strip() if title_el else "Example"
        title = re.sub(r"\s*:\s*$", "", title) or "Example"
        if not body:                       # label only; a table or list follows
            if title_el is not None:
                bold_label(soup, title_el)
                box.unwrap()
            continue
        if title_el is not None:
            title_el.decompose()
        for x in body:
            x.attrs = {}
        body[0].insert_before(marker(soup, EX_START + title.replace('"', "'") + "\u27e7"))
        body[-1].insert_after(marker(soup, BOX_END))
        box.unwrap()


def mark_examples(soup):
    """Wrap runs of example blockquotes (introduced by a label) in markers."""
    mark_example_boxes(soup)
    done = set()
    for el in list(soup.find_all(["p", "blockquote"])):
        if id(el) in done or el.parent is None or not is_label(el):
            continue
        if el.find_parent(["td", "th", "table"]):
            continue
        seq, n, has_quote = [el], el.find_next_sibling(), False
        while n is not None:
            if n.name == "blockquote" and not is_label(n):
                has_quote = True
            elif not is_label(n):
                break
            seq.append(n)
            n = n.find_next_sibling()
        while is_label(seq[-1]) and len(seq) > 1:
            seq.pop()
        first_next = seq[1] if len(seq) > 1 else None
        if not has_quote or first_next is None:
            bold_label(soup, el)  # plain paragraphs follow: leave them, bold the label
            done.add(id(el))
            continue
        label_text = el.get_text(" ", strip=True)
        if re.match(r"^Examples?\b", label_text, re.I):
            title = re.sub(r"\s*:\s*$", "", label_text)
            el.decompose()
            body = seq[1:]
        else:
            title, body = "Example", seq
        seq[-1].insert_after(marker(soup, BOX_END))
        body[0].insert_before(marker(soup, EX_START + title.replace('"', "'") + "\u27e7"))
        for x in body:
            done.add(id(x))
            if is_label(x):
                bold_label(soup, x)
            else:
                x.attrs = {}
                x.name = "p"


def callouts(md, counts):
    out, inside = [], False
    for ln in md.split("\n"):
        s = ln.strip()
        if s == INK_START:
            counts["inklings"] += 1
            out += ['!!! quote "Indigo Inkling"', ""]
            inside = True
        elif s.startswith(EX_START):
            counts["examples"] += 1
            title = s[len(EX_START):-1]
            out += [f'!!! example "{title}"', ""]
            inside = True
        elif s == BOX_END:
            inside = False
            out.append("")
        elif inside:
            out.append(("    " + ln) if s else "")
        else:
            out.append(ln)
    return "\n".join(out)


NAV_LABELS = {
    "A": "A. Background Rules",
    "B": "B. Cases",
    "C": "C. Statutes, Rules & Regulations",
    "D": "D. Court & Litigation Documents",
    "E": "E. Books & Non-Periodicals",
    "F": "F. Journals, Magazines & Newspapers",
    "G": "G. Internet Sources",
    "I": "I. Codicil",
    "J": "J. Acknowledgments",
}


def nav_label(title):
    clean = re.sub(r"<[^>]+>", "", title)
    clean = re.sub(r"\s+", " ", clean).strip().replace('"', "'")
    m = re.match(r"^([A-J])\.\s", clean)
    return NAV_LABELS.get(m.group(1), clean) if m else clean


def title_of(md):
    m = re.search(r"^#\s+(.*?)(?:\s*\{ #[^}]+\})?\s*$", md, re.M)
    return m.group(1).strip() if m else "Untitled"


# ---------------------------------------------------------------------------
# Corrections to the published 2.0 (see tools/changes.md and the site's
# "Corrections to the published 2.0" page).  Applied to the parsed HTML before
# anchors are generated, so headings, anchors, nav and links all follow.
# ---------------------------------------------------------------------------
def id_to_num(i):
    return "R" + i[1:].replace("-", ".")


def set_heading_number(h, old_id, new_id):
    old, new = id_to_num(old_id), id_to_num(new_id)
    for t in h.find_all(string=True):
        if re.match(r"^\s*" + re.escape(old) + r"(?=\s|$)", t):
            t.replace_with(NavigableString(re.sub(re.escape(old), new, t, count=1)))
            return True
    return False


def renumber_headings(soup, log):
    """Corrections still needed in the 2023 update (2.3).

    R12: the source has two rules numbered R12.3 and the first sits one level too deep.
    R33: R33.1.2 and R33.3.1 are one heading level too high.
    (R11.5, R23 and R30 were fixed upstream in 2.3, so nothing is done for them.)
    """
    rule = None
    seen_r12_3 = 0
    r12_mode = None
    changes = []
    for h in soup.find_all(["h3", "h4", "h5"]):
        oid = h.get("id")
        if not oid:
            continue
        if h.name == "h3":
            rule = oid
            continue
        new = oid
        if rule == "r33" and oid in ("r33-1-2", "r33-3-1") and h.name == "h4":
            h.name = "h5"                   # sub-rule of R33.1 / R33.3, not a peer
            log["levels"] += 1
        elif rule == "r12":
            if oid == "r12-3":
                seen_r12_3 += 1
                if seen_r12_3 == 1:
                    r12_mode = "intermediate"
                    h.name = "h4"           # sits beside R12.2, not under it
                    log["promoted"] += 1
                else:
                    r12_mode = "duplicative"
                    new = "r12-4"
            elif oid in ("r12-3-1", "r12-3-2"):
                new = oid if r12_mode == "intermediate" else oid.replace("r12-3", "r12-4", 1)
            elif oid.startswith("r12-4"):
                new = oid.replace("r12-4", "r12-5", 1)
        if new != oid:
            h["id"] = new
            if not set_heading_number(h, oid, new):
                log["warnings"].append(f"could not renumber text of heading {oid}")
            changes.append((oid, new))
    log["renumbered"] = len(changes)
    return changes


LINK_FIXES = {  # old target in the source -> new target
    "r11-3-4": "r12-4",     # R19.3.3 pointed at a rule that does not exist
    "r12-1-2": "r12-2",     # T3 Florida note pointed at a rule that does not exist
    "r12-4": "r12-5",       # old "Special Note" is now R12.5
    "r12-4-1": "r12-5-1",
    "r12-4-2": "r12-5-2",
}

TYPO_FIXES = [
    ("the the first word", "the first word"),
    ("Ind. Admin. Code Code x-x-x", "Ind. Admin. Code x-x-x"),
]


def fix_links_and_typos(soup, log):
    for a in soup.find_all("a", href=True):
        if not a["href"].startswith("#"):
            continue
        old = a["href"][1:]
        new = LINK_FIXES.get(old)
        if not new:
            continue
        a["href"] = "#" + new
        for t in a.find_all(string=True):
            fixed = re.sub(re.escape(id_to_num(old)) + r"(?![\d.]*\d)", id_to_num(new), t)
            if fixed != t:
                t.replace_with(NavigableString(fixed))
        log["links"] += 1
        nxt = a.next_sibling
        if old == "r12-4-1" and isinstance(nxt, NavigableString) and re.match(r"\s+Thus\b", nxt):
            nxt.replace_with(NavigableString(re.sub(r"^\s+Thus", ". Thus", nxt, count=1)))
            log["typos"].add("missing period before Thus")

    # plain-text reference in the tribal-court paragraph: make it a link
    for t in list(soup.find_all(string=re.compile(r"\(R12\.4\.2\)"))):
        before, after = str(t).split("(R12.4.2)", 1)
        link = soup.new_tag("a", href="#r12-5-2")
        link.string = "R12.5.2"
        first = NavigableString(before + "(")
        t.replace_with(first)
        first.insert_after(link)
        link.insert_after(NavigableString(")" + after))
        log["links"] += 1

    for t in list(soup.find_all(string=True)):
        if t.parent and t.parent.name in ("script", "style"):
            continue
        fixed = str(t)
        for old, new in TYPO_FIXES:
            if old in fixed:
                fixed = fixed.replace(old, new)
                log["typos"].add(old)
        if fixed != str(t):
            t.replace_with(NavigableString(fixed))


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
    # The saved page can wrap front matter and the numbered Parts in different
    # containers, so handle every distinct parent of an <h2>, in document order.
    parents = []
    for h in h2s:
        if not any(h.parent is p for p in parents):
            parents.append(h.parent)

    warnings, seen_ids = [], set()
    SELF = re.compile(r"^https?://indigobook\.github\.io/versions/indigobook-[^#]*\.html#")
    for a in soup.find_all("a", href=True):
        m = SELF.match(a["href"])
        if m:
            a["href"] = "#" + a["href"][m.end():]
    for sp in soup.find_all("span", class_="wide-space"):
        sp.replace_with(NavigableString(" "))
    fixlog = {"levels": 0, "promoted": 0, "renumbered": 0, "links": 0, "typos": set(), "warnings": warnings}
    renumber_headings(soup, fixlog)
    fix_links_and_typos(soup, fixlog)
    # trailing <br>/spaces inside italics (e.g. the last R11.2 example) break Markdown emphasis
    for e in soup.find_all(["em", "i"]):
        while e.contents and (
            getattr(e.contents[-1], "name", None) == "br"
            or (isinstance(e.contents[-1], NavigableString) and not str(e.contents[-1]).strip())
        ):
            e.contents[-1].extract()
    # a heading that is italic from end to end (R11.5.7 in 2.3) is a source formatting slip
    for h in soup.find_all(re.compile(r"^h[1-6]$")):
        outer = [e for e in h.find_all(["em", "i"]) if e.find_parent(["em", "i"]) is None]
        if outer and sum(len(e.get_text()) for e in outer) >= len(h.get_text().strip()) - 2:
            for e in h.find_all(["em", "i"]):
                e.unwrap()
            fixlog["italic_headings"] = fixlog.get("italic_headings", 0) + 1
    mark_inklings(soup)
    mark_examples(soup)
    prepare_headings(soup, seen_ids, warnings)

    for img in soup.find_all("img"):
        src = img.get("src", "")
        if not src.startswith("http"):
            warnings.append(f"dropped image with local source: {src[:60]}")
            img.decompose()

    # group each container's children into sections at each <h2>
    sections = []
    for container in parents:
        cur = None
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
            if re.sub(r"(?m)^#.*$|^---\s*$", "", intro).strip():     # skip an overview that is only a heading
                files.append(("tables-index", docs / "tables" / "index.md", "Overview", intro))
            for ch in chunks[1:]:
                num = re.match(r"##\s+T(\d+)", ch).group(1)
                body = shift_headings(ch, -1)
                files.append(("table", docs / "tables" / f"t{num}.md", title_of(body), body))
        else:
            files.append(("part", docs / f"{slug(nav_label(title), 40)}.md", title_of(md), md))

    cover_file = Path(__file__).resolve().parent / "cover.html"
    cover = cover_file.read_text(encoding="utf-8").strip() + "\n\n" if cover_file.exists() else ""
    changes_file = Path(__file__).resolve().parent / "changes.md"
    note = (
        "!!! note \"Numbering differs from the published 2.0\"\n\n"
        "    A few rule numbers and cross-references were corrected in this edition. "
        "See [Corrections to the published 2.0](changes.md).\n\n"
        if changes_file.exists() else ""
    )
    home = (
        "# Indigo Book 3.0\n\n"
        "This Indigo Book (3.0) is a searchable, navigable edition of *The Indigo Book: A Manual of Legal Citation*. "
        "Use the search box above, or browse by Part in the sidebar. "
        "Created by Tanya Thomas, Librarian, Rasmussen University\n\n"
        + note
        + cover                      # cover art follows the explanatory text
        + re.sub(r"(?m)^## Manifest[ \t]*$", "## Manifest for Indigo Book 2.0 (with 2023 updates)", "\n\n".join(front), count=1) + "\n"
    )
    files.insert(0, ("home", docs / "index.md", "Home", home))
    if changes_file.exists():
        files.append(("extra", docs / "changes.md", "Corrections to the published 2.0", changes_file.read_text(encoding="utf-8")))

    # map every anchor to its file so cross-references can be rewritten
    id_file = {}
    for _, path, _, md in files:
        for m in re.finditer(r"\{ #([^}\s]+) \}", md):
            id_file[m.group(1)] = path

    bad_links = set()

    def resolve(target):
        """Source has a few links to rules that don't exist: fall back to the parent rule."""
        t = target
        while t not in id_file and re.search(r"-\d+$", t):
            t = re.sub(r"-\d+$", "", t)
        if t != target and t in id_file:
            warnings.append(f"link #{target} is missing in the source manual; pointed to #{t}")
            return t
        return target

    def rewrite(path, md):
        def sub(m):
            target = resolve(m.group(1))
            if target not in id_file:
                bad_links.add(f"{path.name}: #{target}")
                return m.group(0)
            dest = id_file[target]
            if dest == path:
                return m.group(0)
            rel = os.path.relpath(dest, path.parent).replace(os.sep, "/")
            return f"]({rel}#{target})"
        md = re.sub(r"\]\(#([^)\s]+)\)", sub, md)

        def sub_href(m):
            target = resolve(m.group(1))
            if target not in id_file:
                bad_links.add(f"{path.name}: #{target}")
                return m.group(0)
            dest = id_file[target]
            if dest == path:
                return m.group(0)
            rel = os.path.relpath(dest, path.parent).replace(os.sep, "/")
            return f'href="{rel}#{target}"'
        return re.sub(r'href="#([^"]+)"', sub_href, md)

    for _, path, _, md in files:
        path.write_text(rewrite(path, md).replace("\r\n", "\n"), encoding="utf-8")

    # nav
    tables_nav = []
    nav = ["nav:", "  - Home: index.md"]
    tables = []
    for kind, path, title, _ in files:
        rel = path.relative_to(docs).as_posix()
        if kind == "part":
            label = nav_label(title)
            if tables_nav and label.startswith("I. "):
                nav += tables_nav          # "H. Tables" sits between G and I
                tables_nav = []
            nav.append(f'  - "{label}": {rel}')
        elif kind in ("tables-index", "table"):
            tables.append((kind, rel, title))
            if not tables_nav:
                tables_nav = ['  - "H. Tables":']
            tables_nav.append(f'      - "{nav_label(title)}": {rel}')
    nav += tables_nav                      # only if there was no Part I
    for kind, path, title, _ in files:
        if kind == "extra":
            nav.append(f'  - "{nav_label(title)}": {path.relative_to(docs).as_posix()}')
    cfg = root / "mkdocs.yml"
    text = cfg.read_text(encoding="utf-8")
    text = re.sub(r"(?ms)^nav:.*?(?=^(?:extra_css|markdown_extensions):)", "\n".join(nav) + "\n\n", text)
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
    print(f"Corrections applied: {fixlog['renumbered']} headings renumbered, {fixlog['promoted'] + fixlog['levels']} heading levels fixed, "
          f"{fixlog['links']} cross-references updated, {len(fixlog['typos'])} typo fixes")
    if bad_links:
        print(f"\n{len(bad_links)} cross-references point to an anchor that was not found:")
        for b in sorted(bad_links)[:40]:
            print("  ", b)
    for w in warnings[:40]:
        print("note:", w)
    print("\nNext: mkdocs serve   (then spot-check a few rules against the original)")


if __name__ == "__main__":
    main()
