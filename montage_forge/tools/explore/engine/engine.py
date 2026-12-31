# -*- coding: utf-8 -*-
import json, os, random, sys, time, hashlib
from .backend_base import fine_delta as _fine_delta, META_KEYS
_LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "lib")
if _LIB not in sys.path: sys.path.insert(0, _LIB)

NAV_KINDS = {"select", "option", "a", "link", "combobox", "listbox", "menuitem", "menu item", "tab"}
QUICKADD_MAX_DEFAULT = 20
from . import matrix as M

def _ck(c):
    if not isinstance(c, dict): return "?|%s|?" % str(c)[:40]
    return "%s|%s|%s" % (c.get("role", ""), (c.get("name") or "")[:40], c.get("kind", ""))

import re as _re2
def _struct_sig(c):
    cls = _re2.sub(r"[0-9a-f]{6,}|\d+", "#", (c.get("attrs") or {}).get("cls") or "")[:60]
    b = c.get("bbox") or [0, 0, 0, 0]
    return "%s|%s|%s|%dx%d" % (c.get("role", ""), c.get("kind", ""), cls, int(b[2]) // 40, int(b[3]) // 12)

def dedupe_instances(ctrls, profile):
    inst = set((profile.get("roles") or {}).get("instance_roles") or ["row", "rowwrap", "bullet", "rowmenu", "nav", "treeitem", "listitem", "list item"])
    keep = []; groups = {}
    for c in ctrls:
        name = c.get("name") or ""
        is_inst = c.get("role") in inst or bool(_re2.fullmatch(r"[\d\s.,:/-]+", name))
        if c.get("role") == "nav" and name in set((profile.get("roles") or {}).get("nav_fixed") or ["Home"]): is_inst = False
        if not is_inst: keep.append(c); continue
        groups.setdefault(_struct_sig(c), []).append(c)
    stats = {}
    for sig, g in groups.items():
        stats[sig] = len(g)
        keep.append(g[0])
        if len(g) > 2: keep.append(g[-1])
        elif len(g) == 2: keep.append(g[1])
    return keep, stats

DANGER_LABELS_DEFAULT = ["log out", "logout", "sign out", "delete account", "close account", "export", "print", "share", "upgrade", "subscribe", "billing",
                         "integrations", "upload", "import", "restart", "update", "quit", "exit", "reset all", "clear all data", "uninstall"]
def _is_danger(c, vocab):
    n = (c.get("name") or "").lower()
    return any(d in n for d in (vocab.get("danger_labels") or DANGER_LABELS_DEFAULT))

def select_targets(E, ctrls, profile, vocab, skipped=None):
    ctrls, _ = dedupe_instances(ctrls, profile)
    ctrls = [c for c in ctrls if not _is_danger(c, vocab)]
    roles = profile.get("roles") or {}
    def match(c, pat):
        if not pat: return False
        r, n = (c.get("role") or "").lower(), (c.get("name") or "").lower()
        for p in (pat if isinstance(pat, list) else [pat]):
            rr, _, nn = p.partition("|")
            if (not rr or rr.lower() == r) and (not nn or nn.lower() in n): return True
        return False
    rows = [c for c in ctrls if match(c, roles.get("object_row"))]
    nav = [c for c in ctrls if match(c, roles.get("nav_item"))]
    T = []
    if E == "E1": T += [(c, "click", None) for c in nav]
    elif E == "E2": T += [(c, "click", None) for c in ctrls if (c.get("role") or "") in ("menu", "menuitem", "menu item", "menubar")]
    elif E == "E3": T += [(c, "click", None) for c in ctrls if match(c, roles.get("toolbar_btn")) or (c.get("role") == "button" and c.get("bbox", [0, 999])[1] < 80)]
    elif E == "E4":
        if profile.get("rightclick") is not False: T += [(c, "contextmenu", None) for c in rows]
    elif E == "E5": T += [(c, "hover", None) for c in rows]
    elif E == "E6":
        anchor = rows[0] if rows else None
        danger = {k.lower() for k in (vocab.get("danger_keys") or [])} | {"ctrl+p", "ctrl+o", "ctrl+s", "alt+f4", "ctrl+w", "ctrl+q", "f11", "f12", "ctrl+shift+i"}
        T += [(anchor, "keydown", k) for k in (vocab.get("shortcuts") or M.KEYS) if str(k).lower() not in danger]
    elif E == "E7":
        qa = [c for c in ctrls if match(c, roles.get("quick_add"))] or [c for c in ctrls if c.get("isInput") and c.get("role") not in ("row", "nav")]
        mx = int(profile.get("quick_add_max") or QUICKADD_MAX_DEFAULT)
        if skipped is not None: skipped.extend(_ck(c) for c in qa[mx:])
        T += [(c, "type", tok) for c in qa[:mx] for tok in (vocab.get("quickadd_tokens") or ["Zx1"])]
    elif E == "E8": T += [(c, "click", None) for c in ctrls if match(c, roles.get("settings_tab")) or (c.get("role") in ("tab", "tabitem"))]
    elif E == "E9":
        handles = [c for c in ctrls if match(c, roles.get("drag_handle"))] if roles.get("drag_handle") else rows
        by_name = {(c.get("name") or ""): c for c in handles}
        srcs = [by_name.get(r.get("name") or "") or r for r in rows]
        T += [(s_, "drag", d) for s_ in srcs for d in ctrls if match(d, roles.get("drop_zone")) and (d.get("name") or "") != (s_.get("name") or "")]
    elif E == "E10": T += [(None, "external", x) for x in (vocab.get("external_entries") or [])]
    elif E == "E11": T += [(c, "dblclick", None) for c in rows]
    elif E == "E12": T += [(None, "scroll", "bottom")]
    return T

class Engine:
    def __init__(self, backend, profile, out_dir, budget=400, settle_ms=350, error_cfg=None):
        self.error_cfg = error_cfg; self.b = backend; self.p = profile; self.out = out_dir; self.budget = budget; self.settle_ms = settle_ms
        os.makedirs(os.path.join(out_dir, "runs"), exist_ok=True); os.makedirs(os.path.join(out_dir, "shots"), exist_ok=True)
        self.vocab = profile.get("vocab") or {}
        self.meta_keys = META_KEYS | frozenset(getattr(backend, "META_KEYS", ()) or ())
        self.e7_skipped = set()

    def fine_delta(self, before, after):
        return _fine_delta(before, after, self.meta_keys)

    def _wait_nav(self, before_f, c, a):
        kind = str((c or {}).get("kind") or "").lower(); role = str((c or {}).get("role") or "").lower()
        if a not in ("click", "type", "dblclick") or not isinstance(before_f, dict) or "_url" not in before_f: return None, None
        if not (self.p.get("nav_wait_all") or kind in NAV_KINDS or role in NAV_KINDS): return None, None
        obs = float(self.p.get("nav_observe_ms", 1200)) / 1000.0; cap = float(self.p.get("nav_cap_ms", 6000)) / 1000.0
        t0 = time.monotonic(); f = None
        while True:
            f = self.b.fine()
            if isinstance(f, dict) and f.get("_url") != before_f.get("_url"): break
            if time.monotonic() - t0 >= obs: return f, {"nav": False, "waited_s": round(time.monotonic() - t0, 3)}
            time.sleep(0.15)
        import readkit as RK
        left = max(0.5, cap - (time.monotonic() - t0))
        v, tele = RK.wait_stable(self.b.fine, cfg={"cap_s": left, "same_reads": 2, "min_span_s": 0.3}, first=f, ignore=tuple(self.meta_keys))
        tele = dict(tele or {}); tele.update(nav=True, url_from=before_f.get("_url"), url_to=(v or {}).get("_url"), waited_s=round(time.monotonic() - t0, 3))
        return v, tele

    def _precond(self, P, surface):
        rec = ((self.p.get("precond_recipes") or {}).get(P)) or []
        for step in rec:
            if isinstance(step, str): self._precond(step, surface); continue
            self.b.act(None, "op", step); self.b.settle(self.settle_ms)

    def _open_entry(self, E):
        op = ((self.p.get("roles") or {}).get("opener") or {}).get(E)
        if not op: return False
        steps = op if isinstance(op, list) else [op]
        self._opener_seen = []
        for st in steps:
            rr, _, nn = st.partition("|"); hit = False
            for c in self.b.enum():
                if (not rr or (c.get("role") or "").lower() == rr.lower()) and (not nn or nn.lower() in (c.get("name") or "").lower()):
                    self.b.act(c, "click"); self.b.settle(self.settle_ms); hit = True; break
            if not hit: return False
            try: self._opener_seen += [(st, cc) for cc in self.b.enum()]
            except Exception: pass
        return True

    def error_page(self, surface):
        import error_page as EP
        try: info = dict(self.b.page_info() or {})
        except Exception: info = {}
        f = None
        if not info.get("title"):
            try: f = self.b.fine(); info["title"] = (f or {}).get("_title")
            except Exception: pass
        d = EP.detect(info, self.error_cfg or EP.DEFAULTS, page=surface)
        if d:
            try: d["url"] = info.get("url") or ((f if f is not None else self.b.fine()) or {}).get("_url")
            except Exception: pass
        return d

    def _error_meta(self, cell, surface, E, P, seed, ep):
        meta_p = os.path.join(self.out, "runs", cell + ".meta.json")
        meta = json.load(open(meta_p)) if os.path.exists(meta_p) else {"cell": cell, "surface": surface, "E": E, "P": P, "rounds": []}
        meta["rounds"].append({"seed": seed, "error_page": ep, "n_actions": 0, "inv_size": 0, "inv_norm_keys": [], "budget_exhausted": False, "ts": time.time()})
        meta.update(inventory={}, converged=True, budget_exhausted=False, error_page=ep)
        json.dump(meta, open(meta_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return meta

    def run_cell(self, surface, E, P, seed=0, prev_inventory=None, rw=None, thr=0.02):
        cell = M.cell_id(surface, E, P); rnd = random.Random(seed)
        path = os.path.join(self.out, "runs", cell + ".jsonl"); fh = open(path, "a", encoding="utf-8")
        self.b.reset(); self.b.settle(self.settle_ms)
        if hasattr(self.b, "alive") and not self.b.alive():
            raise RuntimeError("APP NOT IN WORKING STATE (logged out / crashed) — refusing to crawl %s; fix session first" % cell)
        if surface != "main": self.b.goto(surface)
        self._precond(P, surface)
        ep = self.error_page(surface)
        if ep: fh.close(); return self._error_meta(cell, surface, E, P, seed, ep)
        opened = self._open_entry(E)
        inventory = {}; tried = set(); n_actions = 0; budget_exhausted = False; i = 0
        for st, cc in (getattr(self, "_opener_seen", None) or []):
            inventory.setdefault(_ck(cc), {"role": cc.get("role"), "name": cc.get("name"), "kind": cc.get("kind"), "first_seen": cell, "via": ("opener", st)})
        frontier_states = [self.b.coarse()]; seen_states = set(frontier_states)
        consecutive_err = 0
        budget = self.budget
        if E == "E6": budget = max(budget, len(self.vocab.get("shortcuts") or M.KEYS) + 5)
        if E == "E7": budget = max(budget, 2 * len(self.vocab.get("quickadd_tokens") or ["Zx1"]) + 5)
        while frontier_states and n_actions < budget:
            try:
                ctrls = self.b.enum(); sk = []; targets = select_targets(E, ctrls, self.p, self.vocab, sk); self.e7_skipped |= set(sk)
            except Exception as e:
                consecutive_err += 1
                if consecutive_err > 3: break
                self.b.settle(800); continue
            consecutive_err = 0
            for c in ctrls: inventory.setdefault(_ck(c), {"role": c.get("role"), "name": c.get("name"), "kind": c.get("kind"), "first_seen": cell})
            def tkey(c, a, g): return ("-" if (a == "keydown" or c is None) else _ck(c), a, str(g))
            todo = [(c, a, g) for (c, a, g) in targets if tkey(c, a, g) not in tried]
            if not todo: frontier_states.pop(0); continue
            if seed % 2 == 1: rnd.shuffle(todo)
            c, a, g = todo[0]; tried.add(tkey(c, a, g))
            if a == "keydown" and c is not None:
                try: self.b.act(c, "click"); self.b.settle(200)
                except Exception: pass
            before_c = self.b.coarse(); before_f = self.b.fine()
            if hasattr(self.b, "alive") and not self.b.alive():
                fh.close(); raise RuntimeError("APP LOST WORKING STATE mid-cell %s after %d actions (last: %s %s)" % (cell, n_actions, a, g))
            if rw is not None:
                try: rw.mark("%s|%s|%s|%s" % (cell, _ck(c) if c else "-", a, g))
                except Exception: pass
            try: self.b.act(None if a == "keydown" else c, a, g)
            except Exception as e: err = repr(e)[:120]
            else: err = None
            self.b.settle(self.settle_ms)
            rwrec = None
            if rw is not None:
                try: rwrec = rw.collect()
                except Exception as e: rwrec = {"err": repr(e)[:120]}
            if hasattr(self.b, "kill_dialogs"):
                try: self.b.kill_dialogs()
                except Exception: pass
            nav_f, nav_tele = self._wait_nav(before_f, c, a)
            after_c = self.b.coarse(); after_f = nav_f if nav_f is not None else self.b.fine(); d = self.fine_delta(before_f, after_f)
            new_el = []
            if d["added"]:
                for cc in self.b.enum():
                    k = _ck(cc)
                    if k not in inventory: inventory[k] = {"role": cc.get("role"), "name": cc.get("name"), "kind": cc.get("kind"), "first_seen": cell, "via": (a, _ck(c) if c else None)}; new_el.append(k)
            shot = None
            if d["added"] or d["changed"]:
                shot = os.path.join("shots", "%s_%03d.png" % (cell, i)); self.b.screenshot(os.path.join(self.out, shot))
            rec = {"i": i, "before_coarse": before_c, "ctrl": (_ck(c) if c else None), "action": a, "arg": g, "after_coarse": after_c,
                   "fine_delta": d, "new_elements": new_el, "err": err, "shot": shot, "ts": time.time()}
            if nav_tele: rec["nav_wait"] = nav_tele
            if rwrec is not None: rec["rw"] = rwrec
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n"); fh.flush(); i += 1; n_actions += 1
            if after_c != before_c and after_c not in seen_states: seen_states.add(after_c); frontier_states.append(after_c)
            if a == "hover" and new_el:
                for k in new_el:
                    cc = next((x for x in self.b.enum() if _ck(x) == k), None)
                    if not cc or (cc.get("role") in ("row", "nav")) or _is_danger(cc, self.vocab): continue
                    bf = self.b.fine(); 
                    try: self.b.act(cc, "click")
                    except Exception: continue
                    self.b.settle(self.settle_ms); af = self.b.fine(); dd = self.fine_delta(bf, af); nn = []
                    if dd["added"]:
                        for c2 in self.b.enum():
                            k2 = _ck(c2)
                            if k2 not in inventory: inventory[k2] = {"role": c2.get("role"), "name": c2.get("name"), "kind": c2.get("kind"), "first_seen": cell, "via": ("hover>click", k)}; nn.append(k2)
                    fh.write(json.dumps({"i": i, "before_coarse": None, "ctrl": k, "action": "click(after hover)", "arg": None, "after_coarse": self.b.coarse(), "fine_delta": dd, "new_elements": nn, "err": None, "shot": None, "ts": time.time()}, ensure_ascii=False) + "\n"); i += 1; n_actions += 1
                    sub_pat = (self.p.get("roles") or {}).get("submenu_opener") or []
                    for k2 in list(nn):
                        c3 = next((x for x in self.b.enum() if _ck(x) == k2), None)
                        if not c3 or _is_danger(c3, self.vocab): continue
                        nm3 = (c3.get("name") or "").strip()
                        is_sub = nm3.endswith("…") or nm3.endswith("...") or any(nm3.lower() == str(sp).split("|")[-1].lower() for sp in sub_pat)
                        if not is_sub or (c3.get("role") not in ("menuitem", "menu item", "tab", "tabitem")): continue
                        bf2 = self.b.fine()
                        try: self.b.act(c3, "click")
                        except Exception: continue
                        self.b.settle(self.settle_ms); af2 = self.b.fine(); dd2 = self.fine_delta(bf2, af2); nn2 = []
                        if dd2["added"]:
                            for c4 in self.b.enum():
                                k4 = _ck(c4)
                                if k4 not in inventory: inventory[k4] = {"role": c4.get("role"), "name": c4.get("name"), "kind": c4.get("kind"), "first_seen": cell, "via": ("hover>click>submenu", k2)}; nn2.append(k4)
                        fh.write(json.dumps({"i": i, "before_coarse": None, "ctrl": k2, "action": "click(submenu)", "arg": None, "after_coarse": self.b.coarse(), "fine_delta": dd2, "new_elements": nn2, "err": None, "shot": None, "ts": time.time()}, ensure_ascii=False) + "\n"); i += 1; n_actions += 1
                        try: self.b.act(None, "keydown", "Escape")
                        except Exception: pass
                        self.b.settle(200)
                        try:
                            if not any(_ck(x) == k2 for x in self.b.enum()):
                                cc2 = next((x for x in self.b.enum() if _ck(x) == k), None)
                                if cc2: self.b.act(cc2, "click"); self.b.settle(self.settle_ms)
                        except Exception: pass
                    try: self.b.act(None, "keydown", "Escape")
                    except Exception: pass
                    self.b.settle(200)
            if a in ("contextmenu", "click", "dblclick", "hover") and d["added"]:
                try: self.b.act(None, "keydown", "Escape")
                except Exception: pass
                self.b.settle(200)
                if opened: self._open_entry(E)
        if n_actions >= budget:
            try:
                ctrls = self.b.enum(); targets = select_targets(E, ctrls, self.p, self.vocab)
                left = [(c, a, g) for (c, a, g) in targets if ("-" if (a == "keydown" or c is None) else _ck(c), a, str(g)) not in tried]
                budget_exhausted = bool(left)
            except Exception: budget_exhausted = True
        fh.close()
        meta_p = os.path.join(self.out, "runs", cell + ".meta.json")
        meta = json.load(open(meta_p)) if os.path.exists(meta_p) else {"cell": cell, "surface": surface, "E": E, "P": P, "rounds": []}
        inv_keys = set(inventory)
        conv = None; new_vs_union = None
        if prev_inventory is not None:
            DATA_ROLES = set((self.p.get("roles") or {}).get("data_roles") or ["row", "rowwrap", "bullet", "rowmenu", "nav", "treeitem", "listitem", "list item"])
            import re as _re
            def norm(k):
                parts = k.split("|")
                if len(parts) != 3: return k
                if parts[0] in DATA_ROLES or _re.fullmatch(r"[\d\s.,:/-]+", parts[1] or ""): return "|".join([parts[0], "*", parts[2]])
                return k
            cur_n = {norm(k) for k in inv_keys}; prev_n = {norm(k) for k in prev_inventory}
            denom = max(1, len(prev_n)); dsym = len(cur_n ^ prev_n)
            new_vs_union = len(cur_n - prev_n)
            conv = (new_vs_union / denom) < thr
        DATA_ROLES_ = set((self.p.get("roles") or {}).get("data_roles") or ["row", "rowwrap", "bullet", "rowmenu", "nav", "treeitem", "listitem", "list item"])
        import re as _re3
        def _norm(k):
            parts = k.split("|")
            if len(parts) != 3: return k
            if parts[0] in DATA_ROLES_ or _re3.fullmatch(r"[\d\s.,:/-]+", parts[1] or ""): return "|".join([parts[0], "*", parts[2]])
            return k
        meta["rounds"].append({"seed": seed, "new_vs_union": (new_vs_union if prev_inventory is not None else None), "n_actions": n_actions, "inv_size": len(inv_keys), "inv_norm_keys": sorted({_norm(k) for k in inv_keys}), "budget_exhausted": budget_exhausted, "ts": time.time()})
        merged = dict(meta.get("inventory") or {}); merged.update(inventory); meta["inventory"] = merged
        meta["converged"] = bool(conv) and not budget_exhausted
        meta.pop("error_page", None)
        meta["budget_exhausted"] = budget_exhausted
        if self.e7_skipped: meta["e7_skipped"] = sorted(set(meta.get("e7_skipped") or []) | self.e7_skipped)
        json.dump(meta, open(meta_p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return meta

    def run_matrix(self, cells=None, min_rounds=2, max_rounds=3, thr=0.02, rw=None):
        cells = cells or M.expand(self.p); results = {}
        for (surface, E, P) in cells:
            m = None
            for seed in range(max_rounds):
                m = self.run_cell(surface, E, P, seed=seed, prev_inventory=(m["inventory"] if m else None), rw=rw, thr=thr)
                if seed + 1 >= min_rounds and m.get("converged"): break
            results[M.cell_id(surface, E, P)] = m
        return results
