#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, re

DEFAULTS = {
    "enabled": True,
    "ops_re": r"(^|_)(open|close|show|hide|expand|collapse|menu|popover|popup|dialog|modal|panel|drawer|tab|hover|tooltip|scroll|highlight|toast|picker|dropdown|rail|toolbar)(_|$)",
    "ui_fields_re": r"(selection|^ui_|menu|popover|popup|dialog|modal|panel|drawer|tooltip|toast|focused|scroll|highlight|selected|hover|visible|_open|opened|expanded|active|candidates|picker|dropdown)",
    "distances": ["same_page"],
}
VERSION = "ui_diff/1.0"


def config(app=None, override=None):
    c = dict(DEFAULTS)
    tc = {}
    if app:
        try:
            with open(os.path.join(app, "tier_config.json"), encoding="utf-8") as f: tc = json.load(f) or {}
        except Exception: tc = {}
    extra = dict(((tc.get("deps_cfg") or {}).get("np06") or {}), **(override or {}))
    for k in ("ops_re", "ui_fields_re"):
        if extra.get(k): c[k] = "(?:%s)|(?:%s)" % (c[k], extra[k])
    for k in ("enabled", "distances"):
        if k in extra: c[k] = extra[k]
    c["_ops"] = re.compile(c["ops_re"], re.I); c["_ui"] = re.compile(c["ui_fields_re"], re.I)
    return c


def _empty(v): return v in (None, "", [], {}, False)


def _tokens(steps):
    out = set()
    def walk(v):
        if isinstance(v, str):
            v = re.sub(r"\{[A-Za-z_]+\}", "", v).strip()
            if len(v) >= 4: out.add(v)
        elif isinstance(v, dict): [walk(x) for x in v.values()]
        elif isinstance(v, list): [walk(x) for x in v]
    for st in steps or []: walk((st or {}).get("args"))
    return out


def writer_op(writer):
    cell = str(writer).split("::", 1)[-1]
    return re.split(r"[:=]", cell, 1)[0]


def judge(edge, receipt, cfg):
    """→ (is_np06, why)"""
    if not cfg.get("enabled", True): return False, "disabled"
    if edge.get("distance") not in cfg["distances"]: return False, "distance=%s" % edge.get("distance")
    op = writer_op(edge.get("writer"))
    if not cfg["_ops"].search(op): return False, "op 不是界面开合类:%s" % op
    if not receipt: return False, "无签收回执"
    diff = receipt.get("diff") or []
    if not isinstance(diff, list) or not diff: return False, "无差异字段"
    R0, R1 = receipt.get("R0") or {}, receipt.get("R1") or {}
    ui = cfg["_ui"]
    bad = [f for f in diff if not (ui.search(f) or _empty(R0.get(f)) or _empty(R1.get(f)))]
    if bad: return False, "有业务字段取值变化:%s" % bad[:4]
    toks = _tokens(receipt.get("setup"))
    appeared = " ".join(json.dumps(R1.get(f), ensure_ascii=False) for f in diff if _empty(R0.get(f)) and not _empty(R1.get(f)) and not ui.search(f))
    hit = [t for t in toks if t in appeared]
    if hit: return False, "例外:弹层显示了铺垫写入的值 %s" % hit[:3]
    return True, "NP-06:写操作 %s 只开合界面,差异只在弹层 / 选中 / 可见性字段(%d 个)" % (op, len(diff))


UI_FIELDS_DEFAULT = ["menus", "menu", "modals", "modal", "panels", "panel", "dialogOpen", "dialog", "dialogs", "popover", "popup", "tooltip", "toast",
                     "drawer", "viewSettings", "focus", "focused", "scroll", "selection", "hover", "highlight", "dropdown", "picker"]
NAV_FIELDS_DEFAULT = ["page", "heading", "title", "view", "viewTabs", "location", "url", "route", "path", "breadcrumbs", "breadcrumb", "activeTab", "hash"]
LOCATION_FIELDS_DEFAULT = ["location", "url", "route"]
ACCOUNT_FIELDS_DEFAULT = ["sidebar"]
PERSIST_FIELDS_RE = r"sidebar"
SHARED_ACCOUNT_FORMS = ("saas",)
VALUE_OPS_RE = r"(^|_)(set|select|choose|pick|change|assign|mark|move|apply|switch|status|priority)(_|$)"
MENU_FIELDS_RE = r"(menu|popup|popover|dropdown|picker|modal|dialog|options)"
NOVALUE_ARGS = {"label", "id", "page", "selector", "target", "ident", "index", "ctrl", "role", "nth"}
NAV_WRITER_OPS_RE = r"(^|_)(nav|navigate|goto|go|visit|link|route|open_page|open_view|open_list|switch_view|tab)(_|$)"
SETTINGS_RE = r"\b(collapse|expand|fold|unfold|close all|open all|pin|unpin|favou?rite|star|unstar|bookmark|hide|show|toggle|preference|density|compact|theme|dark mode|sort|filter|group by|layout|zoom|font size|wrap|remember|default)s?\b"
DATA_LABEL_RE = r"\b(rename|edit|set|change|assign|move|add|create|new|delete|remove|duplicate|copy|archive|priority|status|due|tag|label|convert|update|save)\b"
UI_VERSION = "ui_diff/1.0"


def ui_config(app=None, tc=None):
    if tc is None:
        tc = {}
        if app:
            try:
                with open(os.path.join(app, "tier_config.json"), encoding="utf-8") as f: tc = json.load(f) or {}
            except Exception: tc = {}
    o = ((tc.get("deps_cfg") or {}).get("ui_diff") or {})
    sh = tc["heldout_shell_fields"] if isinstance(tc.get("heldout_shell_fields"), list) else (tc.get("shell_paths") or [])
    c = {"enabled": o.get("enabled", True), "version": UI_VERSION,
         "fc": dict(tc.get("field_class") or {}),
         "ui_explicit": set(o.get("ui_fields") or []), "nav_explicit": set(o.get("nav_fields") or []),
         "account": set(o.get("account_fields") if isinstance(o.get("account_fields"), list) else ACCOUNT_FIELDS_DEFAULT),
         "persist_re": re.compile(o.get("persist_fields_re") or PERSIST_FIELDS_RE, re.I),
         "account_state": (o["account_state"] if isinstance(o.get("account_state"), bool) else str(tc.get("form") or "").lower() in SHARED_ACCOUNT_FORMS),
         "location": set(o.get("location_fields") if isinstance(o.get("location_fields"), list) else LOCATION_FIELDS_DEFAULT),
         "ui_default": set(UI_FIELDS_DEFAULT) | {x for x in sh if not str(x).endswith("*")},
         "nav_default": set(NAV_FIELDS_DEFAULT) | {tc.get("page_field") or "page"} | set(tc.get("nav_fields") or []),
         "location_rule": o.get("location_rule", True),
         "location_token_strict": (o["location_token_strict"] if isinstance(o.get("location_token_strict"), bool) else str(tc.get("form") or "").lower() == "tool_hub"),
         "value_ops_re": re.compile(o.get("value_ops_re") or VALUE_OPS_RE, re.I), "menu_re": re.compile(o.get("menu_fields_re") or MENU_FIELDS_RE, re.I),
         "write_check": o.get("write_check", True),
         "nav_writer_re": re.compile(o.get("nav_writer_ops_re") or NAV_WRITER_OPS_RE, re.I),
         "settings_re": re.compile(o.get("settings_re") or SETTINGS_RE, re.I),
         "data_label_re": re.compile(o.get("data_label_re") or DATA_LABEL_RE, re.I),
         "acct_writer_check": o.get("account_writer_check", True),
         "read_fail": ((tc.get("deps_cfg") or {}).get("read_fail") or {}).get("enabled", True),
         "read_fail_overlay": ((tc.get("deps_cfg") or {}).get("read_fail") or {}).get("overlay", True),
         "clear_ops_re": ((tc.get("deps_cfg") or {}).get("read_fail") or {}).get("clear_ops_re")}
    return c


def _value_writer(writer, write_steps, cfg):
    cell = str(writer or "").split("::", 1)[-1]
    if "=" in cell: return True
    if cfg["value_ops_re"].search(writer_op(writer or "")): return True
    return any((st or {}).get("op") == "select" for st in write_steps or [])


def _no_value(write_steps):
    sts = [st for st in write_steps or [] if isinstance(st, dict)]
    return bool(sts) and all(set((st.get("args") or {})) <= NOVALUE_ARGS for st in sts)


def _menu_opened(diff, R0, R1, cfg):
    if R0 is None or R1 is None: return False
    return any(cfg["menu_re"].search(str(f)) and _empty((R0 or {}).get(f)) and not _empty((R1 or {}).get(f)) for f in diff)


def _ctrl_label(writer, write_steps):
    cell = str(writer or "").split("::", 1)[-1]
    parts = [re.split(r"[:=]", cell, 1)[1] if re.search(r"[:=]", cell) else ""]
    for st in write_steps or []:
        a = (st or {}).get("args") or {}
        parts += [str(a.get(k)) for k in ("label", "id", "item") if isinstance(a.get(k), str)]
    return " ".join(p.split("|", 1)[-1] for p in parts if p).lower()


def _written_tokens(write_steps):
    out = set()
    for st in write_steps or []:
        for k, v in ((st or {}).get("args") or {}).items():
            if k in NOVALUE_ARGS or isinstance(v, bool): continue
            if isinstance(v, (str, int, float)) and len(str(v).strip()) >= 2: out.add(str(v).strip().lower())
    return out


def _loc_str(v):
    if v is None: return ""
    return (v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)).strip().lower()


def _replaced_by_token(ov, nv, toks):
    if not ov: return True
    n = min(len(ov), len(nv)); p = 0
    while p < n and ov[p] == nv[p]: p += 1
    s = 0
    while s < n - p and ov[len(ov) - 1 - s] == nv[len(nv) - 1 - s]: s += 1
    if p + s >= len(ov): return True
    mid = nv[p:len(nv) - s]
    for t in toks:
        if t in mid and len(re.sub(r"[\s\W_]+", "", mid.replace(t, "", 1))) <= 3: return True
    return False


def location_moved(d, cfg, write_steps=None, R1=None, R0=None):
    toks = _written_tokens(write_steps)
    strict = cfg.get("location_token_strict", False) and R0 is not None
    out = []
    for f in d:
        if str(f).split("/")[0] not in cfg["location"]: continue
        nv = json.dumps((R1 or {}).get(f), ensure_ascii=False).lower() if R1 is not None else ""
        if toks and any(t in nv for t in toks):
            if not strict or _replaced_by_token(_loc_str((R0 or {}).get(f)), _loc_str((R1 or {}).get(f)), [t for t in toks if t in nv]): continue
        out.append(f)
    return sorted(out)


def writer_kind(writer, write_steps, cfg):
    lab = _ctrl_label(writer, write_steps)
    if cfg["settings_re"].search(lab): return "settings"
    if cfg["data_label_re"].search(lab): return "data"
    ops = [writer_op(writer or "")] + [str((st or {}).get("op") or "") for st in write_steps or []]
    if any(cfg["nav_writer_re"].search(o) for o in ops if o): return "nav"
    if _no_value(write_steps) and not _value_writer(writer, write_steps, cfg): return "nav"
    return "data"


EMPTY_VALS = (None, "", [], {})


CLEAR_OPS_RE = r"(clear|delete|remove|archive|unset|reset|cut|empty|trash|erase|uncheck|unassign|detach|discard|drop|close)"


def read_fail(diff, cfg, R0=None, R1=None, writer=None, write_steps=None):
    if not cfg or not cfg.get("read_fail", True) or R0 is None or R1 is None: return False, "", {}
    d = [f for f in (diff or []) if isinstance(f, str) and not f.startswith("__")]
    biz = [f for f in d if field_kind(f, cfg) == "business"]
    if not biz: return False, "", {}
    clear = bool(writer is not None and re.search(cfg.get("clear_ops_re") or CLEAR_OPS_RE, " ".join(
        [str(writer)] + [str((st or {}).get("op") or "") + " " + json.dumps((st or {}).get("args") or {}, ensure_ascii=False) for st in write_steps or []]), re.I))
    swap, nul, real = [], [], []
    for f in biz:
        a, b = (R0 or {}).get(f), (R1 or {}).get(f)
        if a in EMPTY_VALS and b in EMPTY_VALS and a != b and (a is None or b is None): swap.append(f)
        elif b is None and a not in EMPTY_VALS and not clear: nul.append(f)
        else: real.append(f)
    det = {"swap": swap, "to_null": nul, "real": real}
    if not real:
        return True, "业务差异 %s 只是空值互转(\"\" / [] ↔ null)%s:读取失败,不是写端效果;补读重签" % (swap + nul, "或写趟读到空值" if nul else ""), det
    lost = [f for f in swap if (R1 or {}).get(f) is None]
    if lost and cfg.get("read_fail_overlay", True) and _menu_opened(d, R0, R1, cfg):
        ov = sorted(f for f in d if cfg["menu_re"].search(str(f)) and _empty((R0 or {}).get(f)) and not _empty((R1 or {}).get(f)))
        det["overlay"] = ov
        return True, "写趟弹出了菜单 / 弹层 %s,业务字段 %s 由空变成读不到(null):弹层挡住了读数,整张回执不可信(%s 也不算);先关弹层再读后重签" % (ov, lost, real[:4]), det
    return False, "", det


def field_kind(f, cfg):
    r = str(f).split("/")[0]
    acct = "account" if cfg.get("account_state", True) else "business"
    if r in cfg["account"]: return acct
    if r in cfg["nav_explicit"]: return "nav"
    if r in cfg["ui_explicit"]: return "ui"
    if cfg["persist_re"].search(r): return acct
    fc = cfg["fc"].get(r)
    if fc == "logic": return "business"
    if r in cfg["ui_default"]: return "ui"
    if r in cfg["nav_default"] or r in cfg["location"]: return "nav"
    if fc in ("presentation", "aux"): return "ui"
    return "business"


def ui_judge(diff, cfg, writer=None, write_steps=None, R0=None, R1=None):
    if not cfg or not cfg.get("enabled", True): return None, "disabled", {}
    d = [f for f in (diff or []) if isinstance(f, str) and not f.startswith("__")]
    if not d: return None, "无差异字段", {}
    kinds = {f: field_kind(f, cfg) for f in d}
    biz = sorted(f for f, k in kinds.items() if k == "business")
    det = {"kinds": kinds, "version": cfg.get("version")}
    if not biz:
        if cfg.get("write_check", True) and writer is not None and _value_writer(writer, write_steps, cfg):
            mo = _menu_opened(d, R0, R1, cfg); nv = _no_value(write_steps)
            if mo or nv:
                return "write_incomplete", ("写端 %s 是选值类控件,差异只有界面 / 页面字段 %s,%s:视为铺垫 / 写步骤失败(没选上值),修写步骤后重签,不归 NP"
                                            % (writer, sorted(d), "回执只显示菜单 / 弹层打开" if mo else "写步骤没给值(只有 %s)" % sorted({k for st in write_steps or [] for k in (st.get("args") or {})}))), det
        acc = sorted(f for f, k in kinds.items() if k == "account")
        if acc:
            if cfg.get("acct_writer_check", True) and writer is not None:
                mv = location_moved(d, cfg, write_steps, R1, R0)
                wk = writer_kind(writer, write_steps, cfg); det["writer_kind"] = wk
                if mv: return "NP-nav", "差异只在账号级 / 页面字段 %s,且读端位置变了 %s:导航带出的侧栏变化,按 NP-nav 导航" % (sorted(d), mv), det
                if wk == "nav": return "NP-nav", "写端 %s 是导航按钮 / 入口(只点不给值、不是设置类控件),差异 %s 是导航带出的侧栏高亮 / 展开,按 NP-nav 导航" % (writer, sorted(d)), det
                if wk == "data":
                    return "read_gap", ("写端 %s 是数据写(不是导航、也不是折叠 / 固定 / 偏好类设置),差异却只在账号级字段 %s:读法没读到业务字段,补读数后重签"
                                        "(不能按账号级偏好豁免)" % (writer, acc)), det
            return "account_state", "差异只在账号级持久字段 %s(其余为界面 / 页面字段):不改判,交人工复核按 standards/POLICY.md 处理" % acc, det
        nav = sorted(f for f, k in kinds.items() if k == "nav")
        if nav: return "NP-nav", "差异只在页面 / 导航字段 %s:写操作只是换了页面或入口,不判 dep" % sorted(d), det
        return "NP-06", "差异只在临时界面字段 %s(菜单 / 弹层 / 面板等):不判 dep" % sorted(d), det
    loc = location_moved(d, cfg, write_steps, R1, R0) if write_steps is not None else sorted(f for f in d if str(f).split("/")[0] in cfg["location"])
    if loc and cfg.get("location_rule", True):
        return "NP-nav", "写后读端所在位置变了(%s):读到的是另一页 / 另一视图,业务字段差异 %s 来自换页,不是同一视图上的写入效果" % (loc, biz[:6]), det
    return None, "有业务字段差异 %s" % biz[:6], det
