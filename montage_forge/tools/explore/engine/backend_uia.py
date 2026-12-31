# -*- coding: utf-8 -*-
from .backend_base import Backend

class UIABackend(Backend):
    def __init__(self, get_state, input_fn, do_action=None, reset_fn=None, goto_fn=None, shot_fn=None, op_fn=None):
        self.gs = get_state; self._input = input_fn; self.da = do_action; self._reset = reset_fn; self._goto = goto_fn; self._shot = shot_fn; self._op = op_fn
    def _els(self):
        st = self.gs() or {}; out = []
        for e in st.get("elements") or []:
            r = e.get("bbox") or e.get("rect") or [0, 0, 0, 0]
            if isinstance(r, dict): r = [r.get("x", r.get("left", 0)), r.get("y", r.get("top", 0)), r.get("w", r.get("width", 0)), r.get("h", r.get("height", 0))]
            name = (e.get("name") or "").strip()[:60]
            if not name and e.get("role") not in ("edit", "text", "document"): continue
            out.append({"k": e.get("index", len(out)), "role": (e.get("role") or "").lower(), "name": name, "kind": "uia", "value": e.get("value"),
                        "checked": ("checked" in [s.lower() for s in (e.get("states") or [])]) or None, "isInput": (e.get("role") or "").lower() in ("edit", "document", "text box", "textbox"),
                        "bbox": [int(x) for x in r], "attrs": {"states": e.get("states") or []}})
        return out
    def enum(self): return self._els()
    def fine(self):
        m = {}; idx = {}
        for c in self._els():
            base = "%s|%s" % (c["role"], c["name"]); idx[base] = idx.get(base, 0) + 1
            m["%s#%d" % (base, idx[base])] = {"v": c.get("value"), "s": sorted(c["attrs"]["states"]), "b": [c["bbox"][0] // 50, c["bbox"][1] // 50]}
        m["_count"] = len(m); return m
    def coarse(self):
        cnt = {}
        for c in self._els(): k = "%s|%s" % (c["role"], c["name"].lower()[:24]); cnt[k] = cnt.get(k, 0) + 1
        return ";;".join("%s#%s" % (k, "1" if v == 1 else ("2-3" if v <= 3 else "4+")) for k, v in sorted(cnt.items()))
    def reset(self):
        if self._reset: self._reset()
    def goto(self, view):
        if self._goto: self._goto(view)
    def screenshot(self, path):
        if self._shot: self._shot(path)
    def _xy(self, c): x, y, w, h = c["bbox"]; return int(x + w / 2), int(y + h / 2)
    def act(self, c, action, arg=None):
        if action == "op":
            if self._op: return self._op(arg)
            raise RuntimeError("no op_fn")
        if action == "keydown":
            k = str(arg).lower().replace("cmd", "ctrl").replace("esc", "escape"); return self._input(("hotkey %s" if "+" in k else "key %s") % k)
        if action == "scroll": return self._input("scroll 0 -2000")
        if action == "external": return self._input(str(arg))
        if c is None: raise RuntimeError("action %s needs a control" % action)
        if self.da and action == "click" and c["role"] in ("button", "menu item", "menuitem", "check box", "checkbox", "radio button", "tab item", "list item", "tree item", "hyperlink"):
            try: return self.da(c["k"], "invoke")
            except Exception: pass
        x, y = self._xy(c)
        if action == "click": return self._input("click %d %d" % (x, y))
        if action == "dblclick": return self._input("dblclick %d %d" % (x, y))
        if action == "contextmenu": return self._input("rclick %d %d" % (x, y))
        if action == "hover": return self._input("glideto %d %d sleep 400" % (x, y))
        if action == "type": return self._input('click %d %d sleep 200 text "%s" key enter' % (x, y, str(arg).replace('"', '\\"')))
        if action == "drag": x2, y2 = self._xy(arg); return self._input("drag %d %d %d %d" % (x, y, x2, y2))
        raise RuntimeError("unknown action " + action)
