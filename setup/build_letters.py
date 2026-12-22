"""Measures letters of openly licensed typefaces for the scan reader and writes backend/app/data/letters.npz.

Only points along the outlines are kept, at a step of 0.045 of the height of a capital, with the start and the advance of each
letter. No font file, no curve and no hint goes into the result. Run it with the typefaces listed in FACES installed:

    backend/venv/bin/python setup/build_letters.py <folder with the font files>
"""

import os
import sys

import numpy as np
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HERE, "backend"))
from app.review.linetext import CHARS, LOW, SCALE, STEP, TOUCHING, _sample  # noqa: E402

FACES = [
    ("sans", "LiberationSans-Regular.ttf", None, "OFL-1.1"),
    ("sans-bold", "LiberationSans-Bold.ttf", None, "OFL-1.1"),
    ("serif", "LiberationSerif-Regular.ttf", None, "OFL-1.1"),
    ("serif-bold", "LiberationSerif-Bold.ttf", None, "OFL-1.1"),
    ("serif-wide", "Gelasio[wght].ttf", 400, "OFL-1.1"),
    ("typewriter", "texgyrecursor-regular.otf", None, "GUST Font License 1.0"),
    ("typewriter-bold", "texgyrecursor-bold.otf", None, "GUST Font License 1.0"),
    ("geometric-bold", "Montserrat[wght].ttf", 700, "OFL-1.1"),
    ("geometric-bold-b", "Poppins-Bold.ttf", None, "OFL-1.1"),
    ("geometric-bold-c", "texgyreadventor-bold.otf", None, "GUST Font License 1.0"),
]


def curve(points, last):
    """A quadratic or cubic piece as short straight ones."""
    t = np.linspace(0.0, 1.0, 9)[1:, None, None]
    P = np.repeat(np.array([last] + list(points), float)[None], len(t), axis=0)
    while P.shape[1] > 1:
        P = P[:, :-1] * (1 - t) + P[:, 1:] * t
    return P[:, 0]


def rings(glyphs, name):
    pen = DecomposingRecordingPen(glyphs)
    glyphs[name].draw(pen)
    out, now = [], []
    for op, args in pen.value:
        if op == "moveTo":
            now = [np.array(args[0], float)]
        elif op == "lineTo":
            now.append(np.array(args[0], float))
        elif op == "curveTo":
            now.extend(curve(args, now[-1]))
        elif op == "qCurveTo":
            pts = [np.array(a, float) for a in args if a is not None]
            if args[-1] is None:
                start = (pts[0] + pts[-1]) / 2
                now, pts = [start], pts + [start]
            for i in range(len(pts) - 1):
                end = pts[-1] if i == len(pts) - 2 else (pts[i] + pts[i + 1]) / 2
                now.extend(curve((pts[i], end), now[-1]))
        elif op in ("closePath", "endPath") and len(now) > 1:
            out.append(np.vstack(now + [now[0]]))
            now = []
    return out


def main(folder):
    found = {f: os.path.join(d, f) for d, _, files in os.walk(folder) for f in files}
    names, chars, counts, starts, points = [], [], [], [], []
    for n, (name, file, weight, _licence) in enumerate(FACES):
        font = TTFont(found[file])
        if weight:
            font = instancer.instantiateVariableFont(font, {"wght": weight})
        glyphs, codes = font.getGlyphSet(), font.getBestCmap()
        cap = max(r[:, 1].max() for r in rings(glyphs, codes[ord("H")]))
        names.append(name)
        for i, ch in enumerate((*CHARS, *TOUCHING)):
            if any(ord(c) not in codes for c in ch):
                continue
            r, pen = [], 0.0
            for c in ch:
                g = codes[ord(c)]
                r += [p + [pen, 0.0] for p in rings(glyphs, g)]
                pen += glyphs[g].width
            if not r:
                continue
            q = np.vstack([_sample(p / cap, STEP) for p in r])
            x0 = q[:, 0].min()
            q = q - [x0, 0.0]
            chars.append((n, i))
            counts.append(len(q))
            starts.append((x0, pen / cap))
            points.append(np.clip(np.round((q - LOW) / SCALE), 0, 255).astype(np.uint8))
    out = os.path.join(HERE, "backend", "app", "data", "letters.npz")
    np.savez_compressed(out, names=np.array(names), chars=np.array(chars, np.uint8), counts=np.array(counts, np.uint16), starts=np.array(starts, np.float32), points=np.vstack(points),
                        about=np.array("Points measured along letters of: %s. Not a font. The typefaces keep their licences." % ", ".join("%s (%s)" % (f, lic) for _, f, _, lic in FACES)))
    print(out, os.path.getsize(out), "bytes,", len(chars), "letters")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/usr/share")
