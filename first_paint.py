#!/usr/bin/env python3
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  first_paint.py — Inline what the first slide needs, and check the budget    ║
# ║                                                                              ║
# ║  Usage:                                                                      ║
# ║    ./first_paint.py                    Inline the first slide of index.html  ║
# ║    ./first_paint.py --check            Report only, change nothing           ║
# ║    ./first_paint.py --poster <file>    Use this image as the video poster    ║
# ║    ./first_paint.py --force            Write even if over budget             ║
# ║    ./first_paint.py references.html    Work on another page                  ║
# ║                                                                              ║
# ║  Why: the first slide is the first paint. If its image is in the HTML, the   ║
# ║  page is complete when the document arrives — no second request.             ║
# ║                                                                              ║
# ║  What it does to the first <label> in #carousel:                             ║
# ║    SVG still   → each <source srcset> becomes a URL-encoded data URI.        ║
# ║                  Not base64: base64 hides the SVG's repetition from gzip.    ║
# ║    Video       → the poster is inlined as data-poster (base64: it is binary  ║
# ║                  and already compressed, so base64 is the smallest form).    ║
# ║                  If the video holds a <picture> of SVG posters instead, they ║
# ║                  are inlined like a still's and nothing else is done.        ║
# ║    Raster still→ left alone. Lossless rasters are too big to inline.         ║
# ║                                                                              ║
# ║  Then it measures the page against the two budgets that decide how many      ║
# ║  round trips a first visit costs (see "From first byte to pixels" in         ║
# ║  CLAUDE.md), and refuses to write a page that goes over.                     ║
# ║                                                                              ║
# ║  Run by hand after changing which slide is first. The result is committed;   ║
# ║  this is an authoring tool, not a build step. Python standard library only.  ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

import argparse
import base64
import gzip
import os
import re
import sys
import xml.etree.ElementTree as ET
from urllib.parse import quote, unquote

# ── Budgets (bytes, gzip -9) ────────────────────────────────────────────────────

# A new TCP connection sends ~10 packets before waiting for an acknowledgement,
# then doubles. Everything under FIRST_FLIGHT arrives in round trip one;
# everything under SECOND_FLIGHT by the end of round trip two.
FIRST_FLIGHT = 14_000    # <head> + CSS must fit here
SECOND_FLIGHT = 43_000   # the whole document must fit here

# ── Data URIs ───────────────────────────────────────────────────────────────────

SVG_BASE64 = "data:image/svg+xml;base64,"
SVG_URL = "data:image/svg+xml,"

# Characters left as-is in a URL-encoded SVG. Everything else becomes %XX.
# Spaces must be encoded: srcset splits on whitespace. Double quotes are swapped
# for single quotes first, so the URI can sit inside a double-quoted attribute.
SVG_SAFE = "'=:/;,()!*@$+-._~?"

MIME = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg", ".avif": "image/avif"}


def gz(text):
    return len(gzip.compress(text.encode("utf-8"), 9))


def kb(n):
    return f"{n / 1000:.1f} KB"


def svg_to_data_uri(svg):
    svg = re.sub(r"<\?xml.*?\?>", "", svg, flags=re.S)   # prolog: not needed
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S)     # comments ship
    if "<text" not in svg and "font-family=" not in svg:  # embedded font, no text: dead weight
        svg = re.sub(r"@font-face\s*\{[^}]*\}", "", svg)
        svg = re.sub(r"<style>\s*</style>", "", svg)
        svg = re.sub(r"<defs>\s*</defs>", "", svg)
    svg = re.sub(r">\s*\n\s*<", "><", svg.strip())       # indentation between tags
    svg = re.sub(r"\s+", " ", svg)
    if "'" not in svg:
        svg = svg.replace('"', "'")
    uri = SVG_URL + quote(svg, safe=SVG_SAFE)
    ET.fromstring(unquote(uri[len(SVG_URL):]))           # must still be valid XML
    return uri


def binary_to_data_uri(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".svg":
        with open(path, encoding="utf-8") as f:
            return svg_to_data_uri(f.read())
    if ext not in MIME:
        sys.exit(f"  ✗ unsupported poster type: {path}")
    with open(path, "rb") as f:
        return f"data:{MIME[ext]};base64," + base64.b64encode(f.read()).decode()


# ── Finding the first slide ─────────────────────────────────────────────────────

def comment_spans(html):
    return [m.span() for m in re.finditer(r"<!--.*?-->", html, re.S)]


def in_comment(pos, spans):
    return any(a <= pos < b for a, b in spans)


def first_slide(html):
    """Span of the first <label>…</label> in #carousel that isn't commented out."""
    carousel = html.find('id="carousel"')
    if carousel < 0:
        sys.exit('  ✗ no id="carousel" found')
    spans = comment_spans(html)
    for m in re.compile(r"<label\b").finditer(html, carousel):
        if not in_comment(m.start(), spans):
            return m.start(), html.index("</label>", m.start()) + len("</label>")
    sys.exit("  ✗ no slide found in #carousel")


def line_of(html, pos):
    return html.count("\n", 0, pos) + 1


# ── Transforms ──────────────────────────────────────────────────────────────────

def inline_sources(slide, root, log):
    """SVG <source srcset> → URL-encoded data URI."""
    def replace(m):
        before, value, after = m.groups()
        v = value.strip()
        label = "mobile source " if "media=" in before else "desktop source"

        if v.startswith(SVG_BASE64):
            svg, was = base64.b64decode(v[len(SVG_BASE64):]).decode("utf-8"), "base64"
        elif v.startswith(SVG_URL):
            svg, was = unquote(v[len(SVG_URL):]), "url-encoded"
        elif re.fullmatch(r"\S+\.svg", v):
            with open(os.path.join(root, v), encoding="utf-8") as f:
                svg, was = f.read(), "file"
        else:
            log(f"  · {label}  raster ladder, left as requests")
            return m.group(0)

        uri = svg_to_data_uri(svg)
        if uri == v:
            log(f"  ✓ {label}  already url-encoded        {kb(gz(uri))} gz")
        else:
            log(f"  ✓ {label}  {was} → url-encoded        {kb(gz(v))} → {kb(gz(uri))} gz")
        return before + uri + after

    return re.sub(r'(<source\b[^>]*?\bsrcset=")([^"]*)(")', replace, slide)


def inline_poster(slide, root, poster, log):
    """Video → data-poster. The poster is binary, so base64 is the right form."""
    m = re.search(r'<div class="video[^"]*"[^>]*>', slide)
    if not m:
        return slide
    tag = m.group(0)
    if "<source" in slide and not poster:
        log("  ✓ video poster    is the <picture>, inlined above")
        return slide
    if "data-poster=" in tag and not poster:
        size = gz(re.search(r'data-poster="([^"]*)"', tag).group(1))
        log(f"  ✓ video poster    already inline             {kb(size)} gz")
        return slide

    slug = re.search(r'data-src="([^"]*)"', tag).group(1)
    source_w = re.search(r'data-source-w="([^"]*)"', tag)
    if not poster:
        folder, width = ("device", source_w.group(1)) if source_w else ("desktop", "1920")
        poster = os.path.join(root, "content", slug, folder, f"{slug}-{width}w-poster.webp")
    if not os.path.exists(poster):
        sys.exit(f"  ✗ poster not found: {poster}")

    uri = binary_to_data_uri(poster)
    log(f"  ✓ video poster    {os.path.relpath(poster, root)} → inline   {kb(gz(uri))} gz")
    tag = re.sub(r'\s*data-poster="[^"]*"', "", tag)
    tag = tag.replace(f'data-src="{slug}"', f'data-src="{slug}" data-poster="{uri}"', 1)
    return slide[:m.start()] + tag + slide[m.end():]


# ── Report ──────────────────────────────────────────────────────────────────────

def report(html, slide_end, log):
    head = gz(html[:html.index("</style>")])
    slide = gz(html[:slide_end])
    total = gz(html)
    mark = lambda n, limit: "ok" if n <= limit else "OVER"
    log("")
    log("  Budget (gzip -9)")
    log(f"    <head> + CSS          {kb(head):>8} / {kb(FIRST_FLIGHT)}   {mark(head, FIRST_FLIGHT)}")
    log(f"    through first slide   {kb(slide):>8}")
    log(f"    whole document        {kb(total):>8} / {kb(SECOND_FLIGHT)}   {mark(total, SECOND_FLIGHT)}")

    # Inline data anywhere else is paid for by every visitor and helps none of
    # them paint sooner. Comments count: they ship too.
    strays = [line_of(html, m.start()) for m in re.finditer(r'(?:srcset|data-poster)="data:', html)
              if m.start() >= slide_end]
    if strays:
        log(f"    inline media outside the first slide, lines: {', '.join(map(str, strays))}")
    return head <= FIRST_FLIGHT and total <= SECOND_FLIGHT


# ── Main ────────────────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(add_help=True, description="Inline the first slide; check the first-flight budget.")
    p.add_argument("page", nargs="?", default="index.html")
    p.add_argument("--check", action="store_true")
    p.add_argument("--poster")
    p.add_argument("--force", action="store_true")
    args = p.parse_args()

    root = os.path.dirname(os.path.abspath(args.page))
    with open(args.page, encoding="utf-8") as f:
        html = f.read()

    log = print
    start, end = first_slide(html)
    log(f"\n  {args.page} — first slide at line {line_of(html, start)}")

    if args.check:
        ok = report(html, end, log)
        log("")
        sys.exit(0 if ok else 1)

    slide = html[start:end]
    slide = inline_sources(slide, root, log)
    slide = inline_poster(slide, root, args.poster, log)
    new = html[:start] + slide + html[end:]

    ok = report(new, start + len(slide), log)
    if new == html:
        log("\n  Nothing to change.\n")
    elif ok or args.force:
        with open(args.page, "w", encoding="utf-8") as f:
            f.write(new)
        log(f"\n  Wrote {args.page}  ({kb(gz(html))} → {kb(gz(new))} gz)\n")
    else:
        log("\n  ✗ Over budget — nothing written. A video should only lead if its first frame is\n    minimal enough to inline. Art-direct the opening frame, or lead with another slide.\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
