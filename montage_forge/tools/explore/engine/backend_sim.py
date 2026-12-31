# -*- coding: utf-8 -*-
"""backend_sim.py — 离线仿真底座(测试引擎/矩阵/reconcile 用)。模拟一个 object 型 app:侧边栏、对象行、右键菜单、hover 按钮、快捷键、快速添加语法、设置页。
包含基础 DOM 扫描易遗漏的交互边:右键菜单项、hover 出现的 '...'、快捷键 Ctrl+D 复制、快速添加 'p1' 解析优先级、P1 前提下才存在的行控件。"""
from .backend_base import Backend
class SimBackend(Backend):
    def __init__(self): self.reset()
    def reset(self): self.items = []; self.view = "Inbox"; self.menu = None; self.hover = None; self.settings = False; self.selected = None; self.seq = 0
    def _add(self, t, pri=4):
        self.seq += 1; self.items.append({"id": self.seq, "t": t, "pri": pri, "done": False}); return self.items[-1]
    def enum(self):
        out = []; k = 0
        def add(role, name, kind="div", extra=None, y=0):
            nonlocal k; c = {"k": k, "role": role, "name": name, "kind": kind, "isInput": kind == "input", "bbox": [10, y, 100, 20], "attrs": extra or {}}; out.append(c); k += 1
        for v in ("Inbox", "Today", "Upcoming", "Labels"): add("nav", v, y=50)
        add("input", "Add task", kind="input", y=90); add("button", "Settings", y=10)
        for it in self.items:
            add("row", it["t"], extra={"pri": it["pri"], "done": it["done"]}, y=120)
            add("checkbox", "done:" + it["t"], extra={"checked": it["done"]}, y=120)
            if self.hover == it["id"]: add("button", "more:" + it["t"], y=120)
        if self.menu: [add("menuitem", m, y=200) for m in ("Duplicate", "Delete", "Set priority", "Move to project")]
        if self.settings: [add("tab", t, y=30) for t in ("General", "Theme", "Shortcuts")]
        return out
    def fine(self):
        m = {"_count": len(self.items), "_view": self.view, "_menu": bool(self.menu), "_settings": self.settings}
        for it in self.items: m["row|%s" % it["t"]] = {"pri": it["pri"], "done": it["done"], "sel": self.selected == it["id"]}
        if self.menu:
            for mi in ("Duplicate", "Delete", "Set priority", "Move to project"): m["menuitem|%s" % mi] = {"for": self.menu}
        if self.hover: m["button|more:%s" % next(i["t"] for i in self.items if i["id"] == self.hover)] = {"v": 1}
        if self.settings:
            for t in ("General", "Theme", "Shortcuts"): m["tab|%s" % t] = {"v": 1}
        return m
    def coarse(self):
        n = len(self.items); b = "0" if n == 0 else ("1-3" if n <= 3 else "4+")
        return "%s|rows:%s|menu:%d|set:%d" % (self.view, b, bool(self.menu), self.settings)
    def _row(self, c): return next((i for i in self.items if c and c.get("role") == "row" and i["t"] == c.get("name")), None)
    def act(self, c, action, arg=None):
        self.menu = None if action != "hover" else self.menu
        if action == "op":
            op = arg.get("op")
            if op == "add": self._add(arg["text"])
            elif op == "complete": self.items[arg.get("n", 0)]["done"] = True
            elif op == "select": self.selected = self.items[arg.get("n", 0)]["id"]
            elif op == "nav": self.view = arg["view"]
            return
        if action == "keydown":
            if arg == "Escape": self.menu = None; self.settings = False
            elif arg == "Ctrl+D" and self.selected: it = next(i for i in self.items if i["id"] == self.selected); self._add(it["t"] + " (copy)", it["pri"])
            elif arg == "Delete" and self.selected: self.items = [i for i in self.items if i["id"] != self.selected]; self.selected = None
            return
        if action == "type":
            tok = str(arg); pri = 4
            if " p1" in " " + tok or tok.endswith("p1"): pri = 1
            self._add(tok.replace("p1", "").strip() or tok, pri); return
        if action == "scroll": return
        if c is None: return
        r = self._row(c)
        if action == "contextmenu" and r: self.menu = r["id"]; return
        if action == "hover" and r: self.hover = r["id"]; return
        if action == "dblclick" and r: self.selected = r["id"]; return
        if action == "click":
            if c["role"] == "nav": self.view = c["name"]
            elif c["role"] == "button" and c["name"] == "Settings": self.settings = True
            elif c["role"] == "checkbox": it = next(i for i in self.items if "done:" + i["t"] == c["name"]); it["done"] = not it["done"]
            elif c["role"] == "menuitem" and self.menu is not None:
                it = next(i for i in self.items if i["id"] == self.menu)
                if c["name"] == "Duplicate": self._add(it["t"] + " (copy)", it["pri"])
                elif c["name"] == "Delete": self.items.remove(it)
                elif c["name"] == "Set priority": it["pri"] = 1
                self.menu = None
            elif c["role"] == "row": self.selected = r["id"] if r else None
