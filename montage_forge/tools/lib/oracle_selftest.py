#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "heldout", "gates")) if _p not in _mf_sys.path]
import collections, json, random, re

MASK_RX = re.compile("[•●∗·*]{3,}")
SECRET_MIN = 4
HIDDEN_KINDS = ("nonvisible_field", "nv_step", "hidden_element", "masked_secret")
PSEUDO_KINDS = ("pseudo_element",)
WARN_KINDS = ("storage_only",)


def strings(v):
    if isinstance(v, str): yield v
    elif isinstance(v, dict):
        for k, x in v.items():
            yield str(k)
            yield from strings(x)
    elif isinstance(v, list):
        for x in v: yield from strings(x)


def get_path(st, path):
    cur = st
    for k in str(path).split("/"):
        if isinstance(cur, list):
            try: cur = cur[int(k)]
            except Exception: return None
        elif isinstance(cur, dict): cur = cur.get(k)
        else: return None
    return cur


def valid_asserts(t):
    for tt in t.get("tests") or []:
        if tt.get("rt") in ("setup", "void"): continue
        for i, x in enumerate(tt.get("logic") or []):
            if x.get("kind") in (None, "value") and x.get("path"): yield tt, i, x


def _set(tc, *keys):
    out = set()
    for k in keys: out |= set(tc.get(k) or [])
    return out


def visible_roots(tc, state_keys):
    hid = _set(tc, "nonvisible_fields", "heldout_storage_fields", "heldout_aux_fields", "heldout_side_effect_fields", "unreadable_ok_fields", "volatile_fields")
    return {k for k in state_keys if not k.startswith("_") and k not in hid}


def side_channel(tc, path):
    tc = tc or {}; p = str(path or ""); r = p.split("/")[0]
    fd = tc.get("field_decl") or {}
    for k in (p, r):
        ch = (fd.get(k) or {}).get("channel") if isinstance(fd.get(k), dict) else None
        if ch: return ch if ch in ("C", "D") else None
    if r in set(tc.get("heldout_side_effect_fields") or []) or r in set(tc.get("os_channel_fields") or []):
        return "D" if r.lower().startswith("download") else "C"
    rl = r.lower()
    if "clipboard" in rl: return "C"
    if rl.startswith("download"): return "D"
    return None


def _labeled(v, label=None):
    if isinstance(v, str): yield v, label
    elif isinstance(v, dict):
        for k, x in v.items(): yield from _labeled(x, str(k))
    elif isinstance(v, list):
        for x in v: yield from _labeled(x, label)


def gt_visibility(H, shown_tasks, runs_of, tc, gf=lambda t: False):
    nonvis = set(tc.get("nonvisible_fields") or []); storage = set(tc.get("heldout_storage_fields") or []) | set(tc.get("unreadable_ok_fields") or [])
    vis_blob, seed_strs, masked = [], collections.defaultdict(set), set()
    side_fx = set(tc.get("heldout_side_effect_fields") or [])
    keys = set()
    for t in list(shown_tasks) + list(H):
        for S in (runs_of(t["id"]) or [])[:1]:
            for st in S:
                if isinstance(st, dict): keys |= set(st)
    vroots = visible_roots(tc, keys)
    for t in shown_tasks:
        for S in (runs_of(t["id"]) or [])[:1]:
            for st in S:
                if not isinstance(st, dict): continue
                for f, v in st.items():
                    if f not in vroots: continue
                    for s_, lab in _labeled(v):
                        vis_blob.append(s_)
                        if lab is not None and MASK_RX.search(s_): masked.add(lab)
                    if isinstance(v, dict): vis_blob.extend(str(k) for k in v)
    for t in list(shown_tasks) + list(H):
        for S in (runs_of(t["id"]) or [])[:1]:
            st = S[0] if S and isinstance(S[0], dict) else {}
            for f in storage:
                for s_, lab in _labeled(st.get(f)):
                    if isinstance(s_, str) and len(s_.strip()) >= SECRET_MIN: seed_strs[s_].add(lab)
    blob = "\n".join(vis_blob)
    secrets = {s_: labs for s_, labs in seed_strs.items() if s_ not in blob}
    items = []
    for t in H:
        runs = runs_of(t["id"]) or []
        S = runs[0] if runs else []
        typed = "\n".join(strings([s.get("args") for s in t.get("clean_steps") or []]))
        g = bool(gf(t))
        for tt, i, x in valid_asserts(t):
            p = x["path"]; root = p.split("/")[0]; at = int(x.get("at") or 1)
            st = S[at] if at < len(S) and isinstance(S[at], dict) else {}
            exp = [s for s in strings(x.get("value")) if isinstance(s, str) and s.strip()]
            hits = []
            side = root in side_fx or side_channel(tc, p) is not None
            if root in nonvis and not side: hits.append(("nonvisible_field", root))
            if not side and (root in (st.get("_nv") or []) or p in (st.get("_nv") or [])): hits.append(("nv_step", "第 %d 步 _nv" % at))
            hs = (st.get("_hidden_src") or {}).get(p) or (st.get("_hidden_src") or {}).get(root) or []
            hh = [h for h in hs for e in exp if h and (h in e or e in h)]
            if hh: hits.append(("hidden_element", hh[:2]))
            ps = (st.get("_pseudo_src") or {}).get(p) or (st.get("_pseudo_src") or {}).get(root)
            if ps: hits.append(("pseudo_element", ps[:2] if isinstance(ps, list) else ps))
            if x.get("op") not in ("ne", "not_contains"):
                sec = sorted({s_ for s_ in secrets for e in exp if s_ in e and s_ not in typed})
                ms = [s_ for s_ in sec if secrets[s_] & masked]
                if ms: hits.append(("masked_secret", ms[:3]))
                elif sec: hits.append(("storage_only", sec[:3]))
            for kind, ev in hits:
                items.append({"task": t["id"], "test": tt.get("id"), "idx": i, "path": p, "op": x.get("op"), "at": at, "kind": kind, "evidence": ev,
                              "expected": x.get("value") if len(json.dumps(x.get("value"), ensure_ascii=False, default=str)) <= 160 else "…"})
    return {"items": items, "by_kind": dict(collections.Counter(i["kind"] for i in items)), "secrets": len(secrets), "masking": sorted(masked),
            "visible_roots": sorted(vroots)}


def _map_first(v, pred, fn):
    done = [False]
    def rec(x):
        if done[0]: return x
        if isinstance(x, str):
            if pred(x):
                y = fn(x)
                if y != x: done[0] = True; return y
            return x
        if isinstance(x, list): return [rec(y) for y in x]
        if isinstance(x, dict): return {k: rec(y) for k, y in x.items()}
        return x
    out = rec(v)
    return out, done[0]


def _digit_bump(s):
    m = re.search(r"\d", s)
    return s[:m.start()] + str((int(m.group()) + 1) % 10) + s[m.end():] if m else s


def _drop_alnum(s):
    m = re.search(r"[A-Za-z]", s) or re.search(r"[1-9]", s)
    return s[:m.start()] + s[m.end():] if m else s


def _swapcase_first(s):
    m = re.search(r"[A-Za-z]", s)
    return s[:m.start()] + m.group().swapcase() + s[m.end():] if m else s


def _join_words(s):
    m = re.search(r"(?<=\w) (?=\w)", s)
    return s[:m.start()] + s[m.end():] if m else s


def _trail_ws(s):
    ls = s.split("\n"); i = next((k for k, l in enumerate(ls) if l.strip()), 0)
    ls[i] = ls[i][:-1] + " \r" if ls[i].endswith("\r") else ls[i] + " "
    return "\n".join(ls)


def _crlf(s):
    return s.replace("\r\n", "\n") if "\r\n" in s else s.replace("\n", "\r\n")


def _zw(s):
    m = re.search(r"\w", s)
    return s[:m.end()] + "​" + s[m.end():] if m else s


def _indent_tab(s):
    return re.sub(r"(?m)^    (?=\S)", "\t", s, count=1)


def _color_shift(s, color):
    c = color(s) if color else None
    if c is None: return s
    r, g, b, a = c
    if a <= 0.01: return "rgba(%d, %d, %d, 1)" % (r, g, b)
    return "rgba(%d, %d, %d, %s)" % ((r + 128) % 256 if r < 128 else r - 128, g, b, ("%g" % a))


def _color_parser():
    try:
        import comparators as _CM
        return _CM.w4_color
    except Exception:
        return None


HEX_RX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_INLINE2 = re.compile(r"(\S+)[ \t]+(\S+)")


def _inline_swap(s):
    return _INLINE2.sub(lambda m: m.group(2) + " " + m.group(1), s, count=1)


def _line_swap(s):
    ls = s.split("\n"); idx = [i for i, l in enumerate(ls) if l.strip()]
    if len(idx) < 2: return s
    i, j = idx[0], idx[1]; ls[i], ls[j] = ls[j], ls[i]
    return "\n".join(ls)


def _cross_line(s):
    ls = s.split("\n")
    for i in range(len(ls) - 1):
        parts = ls[i].split()
        if len(parts) >= 2:
            ls[i] = " ".join(parts[:-1]); ls[i + 1] = (parts[-1] + " " + ls[i + 1]).strip()
            return "\n".join(ls)
    return s
EQ_OPS = ("eq",)
SET_OPS = ("set_eq", "multiset", "set")


def transforms(v, decl, op, color=None):
    cmp = decl.get("cmp") or "text"; ch = decl.get("channel") or "V"; out = []
    if cmp == "css_color" and color is None: color = _color_parser()
    is_color = (lambda s: color is not None and color(s) is not None) if cmp == "css_color" else (lambda s: False)
    if cmp in ("json", "prefix"): return out
    textish = cmp in ("text", "ws")
    S = lambda pred, fn: _map_first(v, pred, fn)
    def add(name, pair, want, why):
        nv, ok = pair
        if ok: out.append((name, nv, want, why))
    if textish:
        add("crlf", S(lambda s: "\n" in s, _crlf), True, "W1 换行符 CRLF↔LF")
        if ch == "V":
            add("nbsp", S(lambda s: " " in s.strip(), lambda s: s.replace(" ", "\xa0", 1)), True, "W3 不换行空格")
            if not decl.get("zero_width_semantic"): add("zero_width", S(lambda s: bool(re.search(r"\w", s)), _zw), True, "W3 零宽字符")
            if not decl.get("keep_trailing_ws"): add("trail_ws", S(lambda s: bool(s.strip()), _trail_ws), True, "W2 行尾空白")
            add("edge_newline", S(lambda s: bool(s.strip()), lambda s: s + ("\r\n" if "\r\n" in s else "\n")), True, "W2 首尾空行")
            add("indent_tab", S(lambda s: bool(re.search(r"(?m)^    \S", s)), _indent_tab), True if decl.get("indent_tab_width") else None,
                "TAB↔4 空格缩进(代码编辑器里看起来一样)" + ("" if decl.get("indent_tab_width") else ";没登 indent_tab_width"))
    if cmp in ("text", "ws", "exact") and ch == "V":
        add("hex_case", S(lambda s: bool(HEX_RX.match(s.strip())) and s.strip().swapcase() != s.strip(), lambda s: s.swapcase()), None,
            "hex 颜色大小写(色块 / 颜色值大小写不敏感时看起来一样);字段比较器是 %s,不是 css_color" % cmp)
    if cmp == "css_color":
        add("hex_case", S(lambda s: bool(HEX_RX.match(s.strip())), lambda s: s.swapcase()), True, "W4 颜色写法")
    if cmp == "casefold_eq":
        add("case", S(lambda s: bool(re.search(r"[A-Za-z]", s)) and s.swapcase() != s, _swapcase_first), True,
            "字段登记了 casefold_eq:只有大小写不同必须判相等(规则要求:该比较器的本意就是忽略大小写,期望判不等是自相矛盾)")
    if cmp == "inline_reorder":
        add("inline_swap", S(lambda s: bool(_INLINE2.search(s)), _inline_swap), True, "同一行内两个元素换位(登记了 inline_reorder:行内重排是呈现)")
        add("inline_space", S(lambda s: bool(_INLINE2.search(s)), lambda s: _INLINE2.sub(lambda m: m.group(1) + "   " + m.group(2), s, count=1)), True,
            "同一行内空格变多(行内呈现)")
        add("line_swap", S(lambda s: len([l for l in s.split("\n") if l.strip()]) >= 2, _line_swap), False,
            "**行序互换**(规则要求:行间 = 语义位置关系,必须 genuine)")
        add("cross_line", S(lambda s: bool(re.search(r"(?m)^\S+ \S+$", s)) and "\n" in s, _cross_line), False,
            "元素跨行移动(行内元素挪到下一行,行间关系变了)")
    add("digit", S(lambda s: bool(re.search(r"\d", s)) and not is_color(s), _digit_bump), False, "改一位数字")
    if cmp == "css_color": add("color_shift", S(is_color, lambda s: _color_shift(s, color)), False, "颜色明显不同(超出 ±2 / alpha ±0.01 容差;透明色改 alpha)")
    if cmp != "num":
        add("drop_char", S(lambda s: bool(re.search(r"[A-Za-z1-9]", s)) and len(s.strip()) >= 2, _drop_alnum), False, "删一个字母 / 数字")
        if cmp not in ("css_color", "casefold_eq"): add("case", S(lambda s: bool(re.search(r"[A-Za-z]", s)), _swapcase_first), False, "一个字母改大小写")
        add("add_word", S(lambda s: bool(s.strip()), lambda s: s + " zq"), False, "末尾多一个词")
        if textish: add("join_words", S(lambda s: bool(re.search(r"\w \w", s)), _join_words), False, "两个词之间的空格删掉")
        if cmp == "text" and not decl.get("layout_fold"): add("newline_to_space", S(lambda s: bool(re.search(r"\S\n\S", s)), lambda s: re.sub(r"(?<=\S)\n(?=\S)", " ", s, count=1)), False, "换行变空格(多行变一行)")
    if isinstance(v, list) and len(v) >= 2:
        keys = [json.dumps(x, sort_keys=True, ensure_ascii=False) for x in v]
        j = next((k for k in range(1, len(v)) if keys[k] != keys[0]), None)
        if j is not None and (op in EQ_OPS or (op in SET_OPS and decl.get("list_ordered"))):
            w = list(v); w[0], w[j] = w[j], w[0]; out.append(("swap_items", w, False, "列表两项换位(有序列表)"))
        out.append(("drop_item", list(v[:-1]), False, "列表少一项"))
        if op != "set": out.append(("dup_item", list(v) + [v[0]], False, "列表多一项(重复)"))
    return out


REG_GATED = {"casefold_eq": ("casefold_why", "大小写不敏感的全等"),
             "inline_reorder": ("inline_reorder_why", "行内重排")}


def transform_selftest(H, decls, CM, per_key=6, gf=lambda t: False):
    samples = collections.OrderedDict()
    for t in H:
        for tt, i, x in valid_asserts(t):
            op = x.get("op") or "eq"
            if op not in EQ_OPS + SET_OPS: continue
            v = x.get("value")
            if v in (None, "", [], {}): continue
            k = (x["path"].split("/")[0], op)
            lst = samples.setdefault(k, [])
            sig = json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)
            if len(lst) < per_key and all(s[0] != sig for s in lst): lst.append((sig, v, x["path"], t["id"], bool(gf(t))))
    viol, hints, n = collections.OrderedDict(), collections.OrderedDict(), 0
    gated = collections.OrderedDict()
    for (root, op), lst in samples.items():
        for _, v, path, tid, g in lst:
            d = decls.lookup(path)
            gname = REG_GATED.get(d.get("cmp"))
            if gname:
                gi = gated.setdefault((root, op), {"field": root, "op": op, "cmp": d.get("cmp"), "why_key": gname[0],
                                                   "evidence": None, "counterexample": None, "tasks": set(), "new_tasks": set()})
                ev = d.get(gname[0])
                gi["evidence"] = (str(ev).strip() or None) if isinstance(ev, str) else None
                gi["tasks"].add(tid)
                if not g: gi["new_tasks"].add(tid)
            for name, nv, want, why in transforms(v, d, op, getattr(CM, "w4_color", None)):
                n += 1
                try:
                    r = CM.compare5(nv, op, v, d)
                    r2 = CM.compare5(v, op, nv, d) if op == "eq" else r
                except Exception as e:
                    r, r2 = "ERROR", "ERROR:%s" % type(e).__name__
                got = (r is True) if r in (True, False) else r
                asym = op == "eq" and r in (True, False) and r2 in (True, False) and r != r2
                key = (root, op, name)
                if gname and want is False and got is False and not asym:
                    gated[(root, op)]["counterexample"] = gated[(root, op)]["counterexample"] or {"transform": name, "why": why, "task": tid, "transformed": _short(nv)}
                if want is None:
                    if got is True: continue
                    rec = hints.setdefault(key, {"field": root, "op": op, "transform": name, "why": why, "cmp": d.get("cmp"), "n": 0, "tasks": set(), "new_tasks": set(), "example": None})
                elif got != want or asym:
                    rec = viol.setdefault(key, {"field": root, "op": op, "transform": name, "why": why, "cmp": d.get("cmp"), "want": "判等" if want else "判不等",
                                                "got": ("不对称" if asym else ("判等" if got is True else ("判不等" if got is False else str(got)))), "n": 0, "tasks": set(), "new_tasks": set(), "example": None})
                else:
                    continue
                rec["n"] += 1; rec["tasks"].add(tid)
                if not g: rec["new_tasks"].add(tid)
                if rec["example"] is None: rec["example"] = {"task": tid, "path": path, "gt": _short(v), "transformed": _short(nv)}
    for (root, op), gi in gated.items():
        miss = ([] if gi["evidence"] else ["闸①:field_decl 缺依据(%s:为什么该字段可以忽略这类差异 —— 两趟真机证据 / 站点本身不区分)" % gi["why_key"]]) \
            + ([] if gi["counterexample"] else ["闸②:该字段没有一条跑通的红队反例(该比较器放宽的那类差异**以外**的差异必须判不等);样本太少或值里没有可改的字母 / 数字 → 补一条断言或别用这个比较器"])
        if not miss: continue
        viol[(root, op, "registered_cmp_gate")] = {"field": root, "op": op, "transform": "registered_cmp_gate", "cmp": gi["cmp"],
                                                   "why": "登记制比较器 %s 的两道闸(规则要求):%s" % (gi["cmp"], ";".join(miss)),
                                                   "want": "两道闸都过", "got": "缺 %d 道" % len(miss), "n": 1,
                                                   "tasks": set(gi["tasks"]), "new_tasks": set(gi["new_tasks"]), "example": None}
    fin = lambda D: [dict(r, tasks=len(r["tasks"]), new_tasks=len(r["new_tasks"])) for r in D.values()]
    return {"violations": fin(viol), "hints": fin(hints), "checked": n, "keys": len(samples),
            "gated": [dict(g, tasks=len(g["tasks"]), new_tasks=len(g["new_tasks"])) for g in gated.values()]}


def _short(v, n=100):
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, default=str)
    return s if len(s) <= n else s[:n] + "…"


def select_by_field_coverage(H, n=None, seed=42, prefer=lambda t: False):
    rng = random.Random(seed)
    F = {t["id"]: {x["path"].split("/")[0] for _, _, x in valid_asserts(t)} for t in H}
    allf = set().union(*F.values()) if F else set()
    if n is None: n = 30 if len(allf) <= 30 else 50
    order = [t["id"] for t in H]; rng.shuffle(order)
    pref = {t["id"]: bool(prefer(t)) for t in H}
    left, pick = set(allf), []
    while left:
        best = max(order, key=lambda tid: (len(F[tid] & left), pref[tid]) if tid not in pick else (-1, False))
        if tid_gain(F, best, left) == 0: break
        pick.append(best); left -= F[best]
    greedy = len(pick)
    rest = [tid for tid in order if tid not in pick and F[tid]]
    rest.sort(key=lambda tid: not pref[tid])
    pick += rest[:max(0, n - len(pick))]
    return pick, {"fields": len(allf), "n_target": n, "greedy": greedy, "uncoverable": sorted(left)}


def tid_gain(F, tid, left): return len(F[tid] & left)


def reads_of(rec):
    R = [rec.get("snap0")]; E = [True]
    for ps in rec.get("per_step") or []:
        R.append(ps.get("snap")); E.append(bool(ps.get("E")))
    return R, E


def judge_reads(t, rec, decls, CM, tc=None, gt_runs=None, J=None):
    R, E = reads_of(rec or {})
    rows = []
    for tt, i, x in valid_asserts(t):
        at = int(x.get("at") or 1); row = {"task": t["id"], "test": tt.get("id"), "idx": i, "path": x["path"], "op": x.get("op") or "eq", "at": at, "expected": x.get("value")}
        if rec is None: row.update(verdict="ERROR", observed=None, why="复刻件没有这道题的读值"); rows.append(row); continue
        if at >= len(R) or not all(E[1:at + 1]):
            row.update(verdict="NOT_EXEC", observed=None, why="第 %d 步前有步骤没执行(复刻件行为)" % at); rows.append(row); continue
        after = {"snap": R[at]}; before = {"snap": R[at - 1] if at - 1 < len(R) else None}
        if J is not None and isinstance(x.get("value"), dict) and (x.get("op") or "eq") == "eq" and J.is_setting_field(x["path"], tc, decls=decls):
            tg, _ = J.h3_targets(t, tt, x, gt_runs or [], tc)
            v, o, why = J.eval_h3(x, tg, after, decls) if tg else CM.eval_assert5(x, before, after, decls)
        else:
            v, o, why = CM.eval_assert5(x, before, after, decls)
        row.update(verdict="PASS" if v is True else ("FAIL" if v is False else "ERROR"), observed=CM.jsonable(o) if CM.is_state(o) else o, why=why)
        rows.append(row)
    return rows


def _ws(s): return re.sub(r"\s+", "", s)


def diff_signal(row, decls=None, CM=None):
    e, o, v = row.get("expected"), row.get("observed"), row.get("verdict")
    if v == "NOT_EXEC": return "not_executed", None
    if v == "ERROR": return "error", row.get("why")
    if isinstance(o, dict) and "__state__" in o: return "absent" if o["__state__"] == "ABSENT" else "unread", None
    if isinstance(e, str) and isinstance(o, str):
        if _ws(e) == _ws(o): return "whitespace", None
        if e.lower() == o.lower(): return "case", None
        q = lambda s: re.sub(r"[\"'“”‘’«»「」()\[\]{}:;,.]", "", s)
        if q(e) == q(o) or _ws(q(e)) == _ws(q(o)): return "quote_punct", None
        if CM is not None:
            pe, po = CM.w7_parse(e), CM.w7_parse(o)
            if pe and po and pe[0] == po[0]: return "num_format", None
        return "value", None
    if isinstance(e, list) and isinstance(o, list):
        ke = [json.dumps(x, sort_keys=True, ensure_ascii=False) for x in e]; ko = [json.dumps(x, sort_keys=True, ensure_ascii=False) for x in o]
        if collections.Counter(ke) == collections.Counter(ko): return "order", None
        ce, co = collections.Counter(ke), collections.Counter(ko)
        only_e, only_o = list((ce - co).elements()), list((co - ce).elements())
        if only_e and not only_o: return "gt_extra", sorted({json.loads(x) if not x.startswith(("{", "[")) else x for x in only_e}, key=str)[:3]
        if only_o and not only_e: return "replica_extra", sorted({json.loads(x) if not x.startswith(("{", "[")) else x for x in only_o}, key=str)[:3]
        return "list_value", None
    if isinstance(e, dict) and isinstance(o, dict):
        diff = sorted(k for k in set(e) | set(o) if json.dumps(e.get(k), sort_keys=True) != json.dumps(o.get(k), sort_keys=True))
        if set(o) > set(e) and all(k not in e for k in diff): return "dict_extra_keys", diff[:4]
        return "dict_value", diff[:4]
    return "value", None


JUDGING_SUSPECT = {"whitespace", "case", "quote_punct", "num_format", "order", "dict_extra_keys", "error", "unread"}


def cluster_rows(rows, vis_items=(), min_repeat=3):
    vis = {(i["task"], i["test"], i["idx"]): i["kind"] for i in vis_items or ()}
    C = collections.OrderedDict()
    for r in rows:
        if r["verdict"] == "PASS": continue
        sig, det = r.get("signal") or ("value", None)
        vk = vis.get((r["task"], r["test"], r["idx"]))
        key = "%s|%s" % (r["path"].split("/")[0], ("gt_" + vk) if vk else sig)
        if sig in ("gt_extra", "replica_extra") and det and not vk: key += "|" + json.dumps(det, ensure_ascii=False)
        c = C.setdefault(key, {"cluster": key, "field": r["path"].split("/")[0], "signal": ("gt_" + vk) if vk else sig, "detail": det, "rows": 0, "tasks": set(), "examples": []})
        c["rows"] += 1; c["tasks"].add(r["task"])
        if len(c["examples"]) < 3: c["examples"].append({k: r.get(k) for k in ("task", "test", "idx", "path", "op", "at")} | {"expected": _short(r.get("expected")), "observed": _short(r.get("observed"))})
    out = []
    for c in C.values():
        s = c["signal"]
        if s.startswith("gt_") and s[3:] in HIDDEN_KINDS + PSEUDO_KINDS + WARN_KINDS: sug, why = "judging", "② GT 可见性命中(%s)" % s[3:]
        elif s in JUDGING_SUSPECT: sug, why = "judging", "差异只在 %s(看起来一样 / 读取层问题)" % s
        elif s == "gt_extra" and len(c["tasks"]) >= min_repeat: sug, why = "judging", "同一元素在 %d 道题的 GT 里多出(疑似读取层幻影)" % len(c["tasks"])
        elif s in ("not_executed", "absent", "value", "list_value", "dict_value", "replica_extra", "gt_extra"): sug, why = "capability", "复刻件行为差异(待确认)"
        else: sug, why = "capability", "待确认"
        out.append(dict(c, tasks=sorted(c["tasks"]), n_tasks=len(c["tasks"]), suggest=sug, suggest_why=why))
    out.sort(key=lambda c: (c["suggest"] != "judging", -c["n_tasks"]))
    return out
