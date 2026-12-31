# -*- coding: utf-8 -*-
class Backend:
    def enum(self): raise NotImplementedError
    def fine(self): raise NotImplementedError
    def coarse(self): raise NotImplementedError
    def act(self, ctrl, action, arg=None): raise NotImplementedError
    def reset(self): raise NotImplementedError
    def goto(self, view): pass
    def screenshot(self, path): return None
    def page_info(self): return {}
    def settle(self, ms=350):
        import time; time.sleep(ms / 1000.0)

META_KEYS = frozenset({"_count", "_url", "_title", "_view", "_menu", "_settings", "_nv", "_ws_timeout", "_ws", "_env", "_t", "_err"})


def fine_delta(before, after, meta=META_KEYS):
    b, a = before or {}, after or {}
    added = sorted(k for k in a if k not in b and k not in meta)
    removed = sorted(k for k in b if k not in a and k not in meta)
    changed = [{"k": k, "from": b[k], "to": a[k]} for k in sorted(set(a) & set(b)) if a[k] != b[k]]
    return {"added": added, "removed": removed, "changed": changed, "nav": ("_url" in a or "_url" in b) and a.get("_url") != b.get("_url")}
