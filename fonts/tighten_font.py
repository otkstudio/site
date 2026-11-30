#!/usr/bin/env python3
# ╔══════════════════════════════════════════════════════════════════════════════╗
# ║  tighten_font.py — Build a tightly spaced cut of a font                      ║
# ║                                                                              ║
# ║  Usage:                                                                      ║
# ║    python3 fonts/tighten_font.py <input.otf> <glyphs.txt> [options]          ║
# ║                                                                              ║
# ║    --gap 0.09      space between letters, as a fraction of the x-height      ║
# ║    --reach 0.25    how far, vertically, shapes "see" each other (× x-height) ║
# ║    --word 0.42     space between words (× x-height)                          ║
# ║    --punct 0.09    space around punctuation (× x-height)                     ║
# ║    --quantum 4     kerning is rounded to this many font units                ║
# ║    --pairs <file>  hand corrections, one per line: two characters, then      ║
# ║                    font units to add (+ opens, - closes). "# …" is a comment. ║
# ║    --name "…"      family name of the result (default: "<family> Tight")     ║
# ║    --out <file>    output .woff2 (default: <input>-Tight.woff2)              ║
# ║    --inline <page> also replace the base64 in that page's @font-face for     ║
# ║                    this family, so the page and the font never drift apart   ║
# ║                                                                              ║
# ║  Why: very tight setting only works when every pair of letters ends up the   ║
# ║  same distance apart. A font's own spacing and kerning are tuned for normal  ║
# ║  tracking, so pulling it in with letter-spacing makes some pairs collide     ║
# ║  while others stay loose. This puts the tight spacing in the font itself,    ║
# ║  so the page stays plain text: no spans, no JS, no letter-spacing.           ║
# ║                                                                              ║
# ║  How:                                                                        ║
# ║    1. Subset to the characters in <glyphs.txt>; drop hinting and the         ║
# ║       foundry's kerning (it is for normal tracking).                         ║
# ║    2. Trace each glyph's left and right edge at every height.                ║
# ║    3. For each pair, find how close the two can sit before their edges are   ║
# ║       --gap apart. Edges are compared across a vertical --reach, so an "o"   ║
# ║       does not slide under the arm of a "T". Punctuation is treated as a     ║
# ║       solid box with a wider gap: a full stop that tucks reads as a mistake.  ║
# ║    4. Give each glyph new side bearings that satisfy as many pairs as        ║
# ║       possible with no kerning at all. This is the tracking, baked in.       ║
# ║    5. Whatever is left over per pair becomes class kerning.                  ║
# ║    6. Corrections from --pairs are added on top. The trace measures          ║
# ║       distance, not how a pair reads; the eye has the last word.             ║
# ║                                                                              ║
# ║  The numbers are a measured starting point. Tune --gap / --reach by eye.     ║
# ║  Requires fontTools (and brotli for .woff2), like prepare_font.py.           ║
# ║  Check the font's licence allows modification before shipping the result.    ║
# ╚══════════════════════════════════════════════════════════════════════════════╝

import argparse
import os
import statistics
import sys

from fontTools import subset
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.basePen import BasePen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

STEP = 4          # vertical resolution of the edge trace, in font units
CURVE_STEPS = 16  # straight segments per curve


# ── Tracing a glyph's edges ─────────────────────────────────────────────────────

class SegmentPen(BasePen):
    """Flattens an outline into straight segments."""

    def __init__(self, glyphSet):
        super().__init__(glyphSet)
        self.segments = []
        self._start = self._last = None

    def _moveTo(self, pt):
        self._start = self._last = pt

    def _lineTo(self, pt):
        self.segments.append((self._last, pt))
        self._last = pt

    def _curveToOne(self, p1, p2, p3):
        p0 = self._last
        for i in range(1, CURVE_STEPS + 1):
            t = i / CURVE_STEPS
            u = 1 - t
            self._lineTo((u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                          u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]))

    def _closePath(self):
        if self._last != self._start:
            self._lineTo(self._start)


def trace(glyphSet, name, rows):
    """Leftmost and rightmost ink at each row. None where the row is empty."""
    pen = SegmentPen(glyphSet)
    glyphSet[name].draw(pen)
    left, right = [None] * len(rows), [None] * len(rows)
    for (x0, y0), (x1, y1) in pen.segments:
        if y0 == y1:
            continue
        lo, hi = (y0, y1) if y0 < y1 else (y1, y0)
        for i, y in enumerate(rows):
            if lo <= y < hi:
                x = x0 + (x1 - x0) * (y - y0) / (y1 - y0)
                if left[i] is None or x < left[i]:
                    left[i] = x
                if right[i] is None or x > right[i]:
                    right[i] = x
    return left, right


def spread(values, k, pick):
    """Each row takes the extreme of its neighbours within k rows: the vertical reach."""
    out = [None] * len(values)
    for i in range(len(values)):
        near = [v for v in values[max(0, i - k):i + k + 1] if v is not None]
        if near:
            out[i] = pick(near)
    return out


# ── Main ────────────────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(description="Build a tightly spaced cut of a font.")
    p.add_argument("input")
    p.add_argument("glyphs")
    p.add_argument("--gap", type=float, default=0.09)
    p.add_argument("--reach", type=float, default=0.25)
    p.add_argument("--word", type=float, default=0.42)
    p.add_argument("--punct", type=float, default=0.09)
    p.add_argument("--quantum", type=int, default=4)
    p.add_argument("--pairs")
    p.add_argument("--name")
    p.add_argument("--out")
    p.add_argument("--inline")
    args = p.parse_args()

    # 1. Subset ───────────────────────────────────────────────────────────────
    with open(args.glyphs, encoding="utf-8") as f:
        text = "".join(f.read().split()) + " "
    font = TTFont(args.input)
    opts = subset.Options()
    opts.hinting = False
    opts.desubroutinize = True
    opts.layout_features = []          # the foundry's kerning is for normal tracking
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    sub.populate(text=text)
    sub.subset(font)

    if "CFF " not in font:
        sys.exit("✗ only CFF (.otf) fonts are supported")
    glyphSet = font.getGlyphSet()
    cmap = font.getBestCmap()
    xh = getattr(font["OS/2"], "sxHeight", 0) or 500
    gap, word, punct_gap = args.gap * xh, args.word * xh, args.punct * xh
    letters = {n for c, n in cmap.items() if chr(c).isalnum()}
    rows = list(range(font["head"].yMin - STEP, font["head"].yMax + STEP, STEP))
    k = max(1, round(args.reach * xh / 2 / STEP))      # half the reach on each side
    cap = 0.30 * xh                                    # most a pair with no shared rows may tuck

    # 2. Trace ────────────────────────────────────────────────────────────────
    # For each inked glyph: its bounding width, and at every row how far the
    # (spread) edge sits inside the bounding box on the left and on the right.
    shapes = {}
    for name in font.getGlyphOrder():
        left, right = trace(glyphSet, name, rows)
        xs = [v for v in left if v is not None]
        if not xs or name == ".notdef":
            continue
        x0, x1 = min(xs), max(v for v in right if v is not None)
        if name in letters:
            inset_l = [None if v is None else v - x0 for v in spread(left, k, min)]
            inset_r = [None if v is None else x1 - v for v in spread(right, k, max)]
        else:
            inset_l = inset_r = [0] * len(rows)        # punctuation: a box, full height
        shapes[name] = (x0, x1, inset_l, inset_r)
    names = list(shapes)

    # 3. Pairs ────────────────────────────────────────────────────────────────
    # need[L][R]: the distance between the two bounding boxes that puts the
    # closest pair of edges exactly `gap` apart. Negative means they overlap.
    def closest(L, R):
        a, b = shapes[L][3], shapes[R][2]
        d = [x + y for x, y in zip(a, b) if x is not None and y is not None]
        return min(min(d), cap) if d else cap
    space = lambda L, R: gap if L in letters and R in letters else punct_gap
    need = {L: {R: space(L, R) - closest(L, R) for R in names} for L in names}

    # 4. Side bearings ────────────────────────────────────────────────────────
    # Find a right bearing per glyph and a left bearing per glyph whose sums
    # match `need` for as many pairs as possible. Fitted against the lowercase,
    # which is what running text is made of.
    ref = [n for c, n in cmap.items() if chr(c).islower() and n in shapes] or names
    lsb = {n: gap / 2 for n in names}
    rsb = {n: gap / 2 for n in names}
    for _ in range(30):
        for L in names:
            rsb[L] = statistics.median(need[L][R] - lsb[R] for R in ref)
        for R in names:
            lsb[R] = statistics.median(need[L][R] - rsb[L] for L in ref)
    shift = (statistics.mean(rsb[n] for n in ref) - statistics.mean(lsb[n] for n in ref)) / 2
    # Never negative on the left: a letter that overhangs its origin sticks out of
    # the left edge of a paragraph. Kerning picks up what this gives away.
    lsb = {n: max(0, round(v + shift)) for n, v in lsb.items()}
    rsb = {n: round(v - shift) for n, v in rsb.items()}

    # 5. Kerning: what the bearings could not satisfy ───────────────────────────
    q = args.quantum
    kern = {L: {R: q * round((need[L][R] - rsb[L] - lsb[R]) / q) for R in names} for L in names}

    # 6. Hand corrections ───────────────────────────────────────────────────────
    corrections = 0
    if args.pairs:
        with open(args.pairs, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                line = line.split("#")[0].strip()
                if not line:
                    continue
                pair, _, value = line.partition(" ")
                L, R = (cmap.get(ord(c)) for c in pair) if len(pair) == 2 else (None, None)
                if L not in shapes or R not in shapes:
                    sys.exit(f"✗ {args.pairs}:{n}: '{pair}' is not two letters in the glyph set")
                kern[L][R] += int(value)
                corrections += 1

    # ── Write the new metrics and outlines ─────────────────────────────────────
    top = font["CFF "].cff.topDictIndex[0]
    if hasattr(top, "FDArray"):
        sys.exit("✗ CID-keyed CFF fonts are not supported")
    private = top.Private
    private.nominalWidthX = private.defaultWidthX = 0
    space_adv = round(word - gap)
    for name in font.getGlyphOrder():
        if name in shapes:
            x0, x1 = shapes[name][0], shapes[name][1]
            dx = lsb[name] - x0
            adv = round(lsb[name] + (x1 - x0) + rsb[name])
        else:
            dx = 0
            adv = space_adv if name != ".notdef" else font["hmtx"][name][0]
        pen = T2CharStringPen(adv, glyphSet)
        glyphSet[name].draw(TransformPen(pen, (1, 0, 0, 1, dx, 0)))
        cs = pen.getCharString(private=private, globalSubrs=top.GlobalSubrs)
        top.CharStrings[name] = cs
        font["hmtx"][name] = (adv, round(lsb[name]) if name in shapes else 0)

    # Glyphs whose kerning rows match share a class; likewise columns. That is
    # what keeps the table small.
    def classes(key):
        groups = {}
        for n in names:
            groups.setdefault(key(n), []).append(n)
        return [g for kk, g in groups.items() if any(kk)]
    left_classes = classes(lambda L: tuple(kern[L][R] for R in names))
    right_classes = classes(lambda R: tuple(kern[L][R] for L in names))
    fea = ["languagesystem DFLT dflt;", "languagesystem latn dflt;"]
    for i, g in enumerate(left_classes):
        fea.append(f"@L{i} = [{' '.join(g)}];")
    for i, g in enumerate(right_classes):
        fea.append(f"@R{i} = [{' '.join(g)}];")
    fea.append("feature kern {")
    pairs = 0
    for i, lg in enumerate(left_classes):
        for j, rg in enumerate(right_classes):
            v = kern[lg[0]][rg[0]]
            if v:
                fea.append(f"  pos @L{i} @R{j} {v};")
                pairs += len(lg) * len(rg)
    fea.append("} kern;")
    for tag in ("GPOS", "GSUB", "GDEF"):
        if tag in font:
            del font[tag]
    addOpenTypeFeaturesFromString(font, "\n".join(fea))

    # ── Name and save ──────────────────────────────────────────────────────────
    family = font["name"].getDebugName(16) or font["name"].getDebugName(1)
    new_family = args.name or f"{family} Tight"
    style = font["name"].getDebugName(17) or font["name"].getDebugName(2) or "Regular"
    for rec in font["name"].names:
        if rec.nameID in (1, 16):
            rec.string = new_family
        elif rec.nameID == 4:
            rec.string = f"{new_family} {style}"
        elif rec.nameID == 6:
            rec.string = f"{new_family} {style}".replace(" ", "")
    out = args.out or os.path.splitext(args.input)[0] + "-Tight.woff2"
    font.flavor = "woff2"
    font.save(out)

    if args.inline:
        import base64
        with open(args.inline, encoding="utf-8") as f:
            page = f.read()
        face = page.find(f'font-family: "{new_family}";')
        start = page.find("base64,", face) + len("base64,")
        if face < 0 or start < len("base64,"):
            sys.exit(f'✗ no inline @font-face for "{new_family}" in {args.inline}')
        with open(out, "rb") as f:
            data = base64.b64encode(f.read()).decode()
        with open(args.inline, "w", encoding="utf-8") as f:
            f.write(page[:start] + data + page[page.index(")", start):])

    # ── Report ─────────────────────────────────────────────────────────────────
    exact = sum(1 for L in ref for R in ref if kern[L][R] == 0)
    print(f"\n  {new_family} {style}  →  {out}  ({os.path.getsize(out)} bytes)")
    print(f"  x-height {xh}   gap {gap:.0f}   reach {args.reach * xh:.0f}   word space {word:.0f}  (font units)")
    print(f"  lowercase pairs needing no kerning: {exact} of {len(ref) ** 2}")
    print(f"  kerning: {pairs} pairs in {len(left_classes)} × {len(right_classes)} classes"
          f"{f', {corrections} hand corrections' if corrections else ''}\n")


if __name__ == "__main__":
    main()
