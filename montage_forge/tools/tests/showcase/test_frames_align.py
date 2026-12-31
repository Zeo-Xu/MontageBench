#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_frames_align.py — Pure-video alignment, blank-frame, pixel-diff, and resolution checks for frames_check."""
import os, shutil, sys, tempfile
T = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(T)), "gates"))
sys.dont_write_bytecode = True
import frames_check as FC
from PIL import Image, ImageDraw

R = []
def ck(n, got, want): R.append((n, got == want, got, want))

SCENE = {}
def scene_at(t):
    for (a, b), spec in sorted(SCENE.items()):
        if a <= t < b:
            return spec
    return ("blank", 40, False)

def fake_grab(mp4, t, png):
    label, color, solid = scene_at(t)
    im = Image.new("L", (320, 180), color if solid else 30)
    if not solid:
        d = ImageDraw.Draw(im)
        d.rectangle([10, 10, 10 + color, 60], fill=220)
        d.text((10, 75), label[:30], fill=255)
    im.save(png)
    return True

FC.grab = fake_grab
FC.duration = lambda mp4: 30.0
FC._video_wh = lambda mp4: [1280, 800]

d = tempfile.mkdtemp(prefix="fcalign_")
mp4 = os.path.join(d, "sample.mp4")
open(mp4, "wb").write(b"\0" * 4000)

def run(states, t0, scene, **kw):
    SCENE.clear(); SCENE.update(scene)
    kd = tempfile.mkdtemp(dir=d)
    return FC.check(
        mp4, states, t0, keep_dir=kd,
        steps=[{"op": "click"}] * (len(states) - 1),
        dead_gap=20, preamble=30, **kw,
    )

try:
    T0 = 1000.0
    names = [["Inbox"], ["Inbox", "Alpha task"], ["Inbox", "Alpha task", "Bravo task"]]
    st = [{"_t": T0 + 2 + 5 * i, "current": "Board", "names": n, "_nv": []} for i, n in enumerate(names)]
    good = {
        (0, 4.5): ("step0", 50, False),
        (4.5, 9.5): ("step1", 110, False),
        (9.5, 99): ("step2", 180, False),
    }

    r = run(st, T0, good)
    ck("normal aligned video passes", (r["ok"], r["why"]), (True, []))

    st_not = [{k: v for k, v in s.items() if k != "_t"} for s in st]
    r = run(st_not, None, good)
    ck("missing _t triggers alignment failure", (r["ok"], any("对齐" in w for w in r["why"])), (False, True))

    st_out = [dict(s, _t=s["_t"] + 60) for s in st]
    r = run(st_out, T0, good)
    ck("timestamp outside video duration fails", (r["ok"], any("落在录像外" in w for w in r["why"])), (False, True))

    st_back = [dict(st[0]), dict(st[1], _t=T0 + 12), dict(st[2], _t=T0 + 8)]
    r = run(st_back, T0, good)
    ck("backwards _t fails", (r["ok"], any("倒退" in w for w in r["why"])), (False, True))

    static_scene = {(0, 99): ("same", 80, False)}
    r = run(st, T0, static_scene)
    ck("snapshot changed with static pixels fails", (r["ok"], any("像素几乎没变" in w for w in r["why"])), (False, True))

    blank_scene = dict(good); blank_scene[(4.5, 9.5)] = ("blank", 15, True)
    r = run(st, T0, blank_scene)
    ck("blank/solid frame fails", (r["ok"], any("黑帧" in w for w in r["why"])), (False, True))

    r = run(st, T0, good, record_screen=[1920, 1080])
    ck("record_screen mismatch fails", (r["ok"], any("录像尺寸" in w for w in r["why"])), (False, True))
finally:
    shutil.rmtree(d, ignore_errors=True)

bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_frames_align: %d/%d ok" % (len(R) - bad, len(R)))
sys.exit(1 if bad else 0)
