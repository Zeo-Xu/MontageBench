#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
from mech_base import CDPMechanic
import readkit as RK
from readkit_js import RK_JS

VIS_MAP = {}
ENTITY_ATTR_FIELDS = ()
PASTE_OPS = ()

SNAP_JS = RK_JS + r"""
(function(){
  var out = {}, vis = {};
  var res = RK.resultScope(document.body, {markers: '.result'});          // ← 本 app 的结果标记;找不到返回 null,不回退整页
  out.result = res ? res.lines : null; out._res_stop = res ? res.stopped_at : null;
  var t = document.querySelector('#title'); out.title = RK.text(t);       // 只在 aria / title 里有字 → null
  var ed = document.querySelector('.editor'); out.code = RK.editorValue(ed);   // 编辑器读模型值
  var faq = document.querySelector('.faq [aria-expanded=true]'); vis.faqOpen = faq ? RK.vis(faq).inView : true;
  out.faqOpen = !!faq;
  out._step_visible = vis;
  out._env = {screen: [screen.width, screen.height], inner: [innerWidth, innerHeight], dpr: devicePixelRatio, browser_ver: navigator.userAgent};
  return out;
})()"""


class Mechanic(CDPMechanic, RK.ReadKitMixin):
    RK_TAB = "literal"
    RK_AUTOFORMAT_OK = False

    def __init__(self, endpoint=None):
        super().__init__(endpoint)
        self._step = 0

    def reset(self):
        raise NotImplementedError("implement reset() for this app")

    def do(self, op, args):
        args, plan = RK.resolve_clip(op, args, self._clipboard() if "$CLIP" in repr(args) else None, paste_ops=PASTE_OPS)
        self.rk_note_clip(plan)
        if op in ("type_text", "set_text", "append_text"):
            mode = "append" if op.startswith("append") else "replace"
            if plan and plan[0][0] in ("paste", "chars") and ("paste",) in plan:
                for st in plan:
                    if st[0] == "chars": self._rk_type("editor", st[1], RK.type_plan(st[1], tab=self.RK_TAB))
                    else: self._input("hotkey ctrl v")
                return
            self.type_and_verify("editor", args.get("text", ""), mode=mode, field="text")
            return
        raise NotImplementedError("implement do() for this app")

    def snapshot(self):
        snap = self._eval(SNAP_JS) or {}
        step_visible = snap.pop("_step_visible", None) or {}
        env = snap.pop("_env", None)
        rows = snap.get("rows") or []
        _, dups = RK.index_unique(rows, "title", "id") if rows else ({}, set())
        self.rk_flush(snap)                                            # _api_fallback / _typed_mismatch / _clip_inline
        RK.finalize_snapshot(snap, VIS_MAP, step_visible, dups=dups, current_key=snap.get("current"),
                             entity_attr_fields=ENTITY_ATTR_FIELDS, env=env if self._step == 0 else None)
        self._step += 1
        return snap

    def _rk_clear(self, target): self._input("hotkey ctrl a"); self._input("key delete")
    def _rk_type(self, target, text, plan):
        for st in plan:
            if st[0] == "chars": self._input("type " + st[1])
            elif st[0] == "tab_literal": self._eval("document.execCommand('insertText', false, '\\t')")
            elif st[0] == "enter": self._input("key enter")
            elif st[0] == "key": self._input("key " + st[1])
    def _rk_set(self, target, text, how):
        raise NotImplementedError("implement one-shot write for this app's editor")
    def read_back(self, target): return self._eval("RK.editorValue(document.querySelector('.editor'))")
    def _clipboard(self): raise NotImplementedError("read clipboard text via a Unicode-safe channel (CDP / UTF-8 file)")

    def _eval(self, js): raise NotImplementedError("wire to CDP Runtime.evaluate")
    def _input(self, cmd): raise NotImplementedError("wire to real OS input dispatcher")
