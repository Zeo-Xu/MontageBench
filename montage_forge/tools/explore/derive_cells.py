#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import collections, glob, json, os, re, sys
import os as _mf_os, sys as _mf_sys
_mf_T = _mf_os.path.dirname(_mf_os.path.dirname(_mf_os.path.abspath(__file__)))
_mf_sys.path[:0] = [_p for _p in (_mf_os.path.join(_mf_T, _d) for _d in ("lib", "explore", "gates")) if _p not in _mf_sys.path]  # tools/{lib,explore,gates}
import units as UK
VERSION = "derive_cells/1.0"

PATCH = {"content_table": True, "typed_words_content_only": True, "content_link": True,
         "drv_mech": True,
         "icon_name": True,
         "nav_action": True,
         "menu_each_item": True,
         "user_data_value": True,
         "saas_state": True,
         "page_path": True,
         "uia_adapt": True}
UIA_ROLE = {"pagetext": "row", "content": "row", "doc": "row", "objrow": "row", "propval": "input", "sysmenu": "titlebar",
            "titlebar": "titlebar", "statusbar": "status", "scrollbar": "scrollbar", "thumb": "thumb", "uiwindow": "window"}
UIA_CHROME = re.compile(r"^(minimi[sz]e|maximi[sz]e|restore( down)?|close|system|system menu|application)$", re.I)
UIA_SURFACE_PARENT = [(re.compile(r"^mn_([A-Za-z]+)_.+$"), r"rb_\1")]
SAAS_STATE_TIER = {"P0": "", "P1": "", "P2": "", "P3": "selected", "P4": "view", "P5": "opened"}
SAAS_STATE_ORDER = ["", "selected", "view", "opened"]
GENERIC_NAMES = {"", "svg", "icon", "button", "btn", "image", "img", "link", "a", "div", "span", "graphic", "unnamed", "null", "none", "undefined"}
NAME_ATTRS = ("aria-label", "aria_label", "ariaLabel", "arialabel", "aria", "title", "tooltip", "data-tooltip", "label", "alt", "testid",
              "data-testid", "test", "placeholder", "identity_name", "key_name")
DRV_MECH_RE = re.compile(r"(^|_)(copy|cut|paste|clear|clean|reset|swap|download|upload|export|import|print|share|fav|favou?rite|bookmark|sample|"
                         r"example|theme|dark|light|randomi[sz]e|random|shuffle|select_all|selectall|save|load_saved|fullscreen|wrap|"
                         r"line_numbers?|clipboard)(_|$|[a-z]*$)", re.I)
DRV_NONMECH_RE = re.compile(r"^(reload|refresh|undo|redo|zoom\w*|scroll\w*|key|keys|hotkey|press|sleep|wait\w*|back|forward|home|nav\w*|open|goto)$")
CONTENT_ROLES_A2 = {"row", "record_row", "listtitle", "listitem", "list item", "option", "tag", "keyword", "cell", "gridcell", "treeitem",
                    "data", "tag_chip", "chip", "word", "token", "link", "a", "text", "td", "bullet", "rowmenu", "note-row", "entry_row", "item_row"}
SHELL_ROLES = {"header", "footer", "banner", "extlink", "lang", "language", "accountmenu", "account", "ad", "ads", "advert",
               "cookie", "consent", "share", "social", "logo", "skiplink", "contentinfo", "promo", "upsell", "newsletter",
               "copyright", "brand", "sponsor"}
NAV_ROLES = {"nav", "navlink", "navitem", "navbtn", "nav_item", "crumb", "breadcrumb", "side", "sidebar", "site_link", "sitelink",
             "pagelink", "pager", "pagination", "menu_link", "toc", "related", "doc", "doclink", "footer_link", "body_link", "side_link",
             "nav_logo", "nav_menu", "tablink", "category", "catlink"}
STATIC_ROLES = {"text", "div", "span", "presentation", "group", "section", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6",
                "heading", "img", "image", "use", "svg", "path", "p", "label", "region", "generic", "main", "article", "form",
                "table", "tbody", "thead", "tr", "td", "th", "list", "listitem", "separator", "paragraph", "figure", "statictext",
                "document", "pane", "status", "tooltip", "note", "aside", "strong", "em", "b", "i", "small", "code", "pre",
                "icon", "dialog", "alert", "log", "timer", "marquee", "progressbar", "meter", "caption", "legend", "fieldset",
                "output", "result", "title", "html", "body", "iframe", "canvas", "hr", "br", "none", "unknown", "window", "titlebar",
                "scrollbar", "thumb", "grip", "custom", "dd", "dt", "dl", "blockquote", "nav_container", "container", "panel",
                "card", "tile", "badge", "chip_static", "count", "hint", "placeholder", "empty", "spinner", "skeleton", "overlay"}
INTERACTIVE_KINDS = {"button", "input", "select", "textarea", "a", "option", "checkbox", "radio", "range", "number", "submit",
                     "contenteditable", "summary", "details"}
DATA_ROLES = {"row", "record_row", "listtitle", "note-row", "card_row", "treeitem", "gridcell", "cell", "table_week", "day",
              "event", "entry_row", "item_row", "task", "task_row", "board", "tag_chip", "person", "avatar", "file_row", "history_row"}
INPUT_ROLES = {"input", "textfield", "textarea", "textbox", "text_input", "number", "entry", "editor", "edit", "search", "searchbox",
               "range", "slider", "spinbutton", "date", "time", "color", "file", "file-picker", "filepicker", "upload", "dropzone_file",
               "current_title_editor", "quickadd", "code_editor", "codemirror", "monaco", "field", "spin"}
SELECT_ROLES = {"select", "combobox", "unit", "listbox", "dropdown", "picker", "setting_select"}
OPTION_ROLES = {"option", "select_option", "listitem_value", "radio_option", "icon_choice", "math", "choice", "swatch"}
CHECK_ROLES = {"checkbox", "toggle", "switch", "check", "menuitemcheckbox"}
RADIO_ROLES = {"radio", "menuitemradio", "segment"}
MENU_ROLES = {"menuitem", "menu", "contextmenu"}
LINK_KINDS = {"a", "link"}

SHELL_RE = re.compile(
    r"\b(log ?in|sign ?in|sign ?up|register|log ?out|sign ?out|create (an )?account|forgot password|help( center)?|support|"
    r"learn more|docs?|documentation|tutorials?|how to use|getting started|faq|feedback|report (a |this )?(bug|problem|issue)|"
    r"privacy|terms|cookies?|gdpr|legal|imprint|disclaimer|licen[cs]e|about( us)?|contact( us)?|careers?|press|blog|"
    r"change ?log|what'?s new|release notes|sitemap|advertis\w*|sponsor\w*|donate|upgrade|go pro|premium|pricing|plans?|"
    r"free trial|trial|create free account|not connected to \w+ account|buy now|subscribe|newsletter|follow us|twitter|facebook|linkedin|youtube|instagram|github|discord|"
    r"reddit|pinterest|tiktok|telegram|whatsapp|wechat|weibo|rss|bookmark us|rate us|install (the )?app|get the app|"
    r"download (the )?app|app store|google play|keyboard shortcuts|accessibility statement)\b"
    r"|帮助|文档|反馈|隐私|条款|协议|关于|联系|教程|小程序|登录|注册|退出|会员|充值|广告|版权|备案|公众号|下载客户端|意见", re.I)
ACTION_RE = re.compile(
    r"\b(copy|download|save|export|import|print|share|clear|reset|upload|open|load|sample|example|run|execute|submit|send|"
    r"calculate|compute|convert|generate|encode|decode|format|beautify|minify|validate|check|test|apply|add|new|create|delete|"
    r"remove|edit|rename|duplicate|undo|redo|swap|toggle|expand|collapse|show|hide|preview|fullscreen|zoom|refresh|reload|"
    r"compress|decompress|encrypt|decrypt|hash|sort|filter|search|find|replace|merge|split|compare|diff|play|stop|pause|start)\b"
    r"|复制|下载|保存|导出|导入|打印|清空|重置|上传|打开|加载|示例|运行|执行|提交|计算|转换|生成|编码|解码|格式化|压缩|校验|验证|"
    r"新建|删除|编辑|撤销|重做|交换|预览|全屏|刷新|加密|解密|排序|过滤|搜索|查找|替换|合并|拆分|比较|对比", re.I)
MECH_RE = re.compile(
    r"^(copy( to clipboard| output| result| text| code| all| link)?|copied|download( output| result| file| as \w+)?|save( as)?|"
    r"save (to|output)( \w+)?|print|share|fav(orite|ourite)?|add to favou?rites?|star|bookmark|(load |use |try )?(a )?(sample|example)"
    r"( data| text| input| json| xml| csv| url)?|clear( all| input| output| text)?|reset( all| form)?|upload( file)?|open file|"
    r"browse|choose file|select file|full ?screen|exit full ?screen|(dark|light) (mode|theme)|theme|toggle theme|undo|redo|swap|"
    r"settings|options|preferences|refresh|reload|select all|paste|cut|zoom (in|out)|wrap|word wrap|line numbers?|"
    r"复制|复制结果|下载|保存|打印|分享|收藏|示例|清空|清除|重置|上传|全屏|主题|撤销|重做|交换|设置|刷新|全选|粘贴)$", re.I)
PRIMARY_RE = re.compile(
    r"\b(calculate|compute|convert|generate|encode|decode|format|beautify|minify|validate|run|execute|submit|send|solve|"
    r"evaluate|check|test|compress|decompress|encrypt|decrypt|hash|parse|translate|transform|count|analy[sz]e|compare|diff|"
    r"process|go|ok|apply|create|build|render|preview|search|lookup|minimi[sz]e|optimi[sz]e|clean|escape|unescape|sort)\b"
    r"|计算|转换|生成|编码|解码|格式化|压缩|解压|加密|解密|校验|验证|运行|执行|提交|查询|对比|统计|排序|美化", re.I)
MODE_RE = re.compile(
    r"unit|format|lang|language|encod|charset|mode|type|case|indent|separator|delimiter|precision|decimal|version|algorithm|"
    r"method|style|output|input|base|radix|level|quality|size|direction|order|sort|scheme|dialect|syntax|standard|protocol|"
    r"compression|newline|eol|tab|quote|escape|frequency|period|interval|operator|function|op\b|"
    r"单位|格式|语言|编码|模式|类型|大小写|缩进|分隔|精度|小数|版本|算法|方法|风格|输出|输入|进制|级别|质量|方向|顺序|排序|货币|频率|周期", re.I)
CONTENT_ENUM_RE = re.compile(
    r"countr|nation|state|province|city|region|month|weekday|day of|year|timezone|time zone|tz\b|font|colou?r name|zip|postal|"
    r"currenc|birth|dob|gender|title\b|salutation|airport|icao|iata|stock|ticker|company|team|assignee|member|user|owner|list|board|"
    r"project|folder|notebook|workspace|国家|省|城市|月|星期|年份|时区|字体|成员|项目|文件夹", re.I)
NUMLIKE_RE = re.compile(r"^[#\s.,:/+\-%x×]*$|^(<time>|<id>|<data>|<user>|#)+$")
HELP_ROLES = {"help", "docs", "doc", "legal", "faq"}

_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_TILDE = re.compile(r"~[0-9a-f]{6,}", re.I)
_HEX = re.compile(r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_USER = re.compile(r"<ACCOUNT[^>]*>|\btest_?user\w*", re.I)
_DATE = re.compile(
    r"\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b|\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b|"
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.? \d{1,2}(st|nd|rd|th)?(,? \d{4})?\b|"
    r"\b\d{1,2} (jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?( \d{4})?\b|"
    r"\b(mon|tue|wed|thu|fri|sat|sun)[a-z]*day\b|\b\d{1,2}:\d{2}(:\d{2})?\s*([ap]\.?m\.?)?\b|"
    r"\b(january|february|march|april|may|june|july|august|september|october|november|december),? \d{4}\b|"
    r"\b(\d+|a|an|one) (sec|second|min|minute|hour|hr|day|week|month|year)s? ago\b|\bjust now\b|\byesterday\b|\btoday\b|\btomorrow\b|"
    r"\d{4}年\d{1,2}月(\d{1,2}日)?|\d{1,2}月\d{1,2}日|\d+\s*(分钟|小时|天)前|刚刚", re.I)
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


COMMON_WORDS = {"the", "and", "add", "new", "copy", "text", "name", "title", "date", "time", "list", "card", "board", "note", "notes",
                "task", "tasks", "item", "items", "page", "file", "edit", "save", "open", "close", "done", "doing", "todo", "test", "hello",
                "world", "line", "first", "second", "third", "data", "value", "input", "output", "result", "search", "filter", "sort",
                "delete", "remove", "clear", "reset", "submit", "send", "upload", "download", "comment", "description", "label", "tag",
                "tags", "status", "project", "user", "users", "admin", "home", "settings", "help", "more", "less", "all", "none", "yes"}


def norm_label(s, user_tokens=None, data_labels=None):
    tags = set()
    x = str(s or "").replace(" ", " ")
    x = re.sub(r"\s+", " ", x).strip()
    if not x:
        return "", tags
    lx = x.lower()
    if lx.startswith("icon:"):
        return re.sub(r":svg.*$", "", lx)[:60], {"icon"}
    if data_labels and lx in data_labels:
        return "<data>", {"data"}
    if user_tokens:
        for t in user_tokens:
            if t in lx:
                lx = lx.replace(t, "<data>"); tags.add("data")
    for rx, ph, tg in ((_UUID, "<id>", "id"), (_TILDE, "", "id"), (_EMAIL, "<user>", "user"), (_USER, "<user>", "user"),
                       (_DATE, "<time>", "time"), (_HEX, "<id>", "id"), (_NUM, "#", "num")):
        y = rx.sub(ph, lx)
        if y != lx:
            tags.add(tg); lx = y
    lx = re.sub(r"\s+", " ", lx).strip(" :|-")
    return lx[:60], tags


IDLIKE_RE = re.compile(r"[A-Za-z_][\w@.\[\]\-]*")


def ctl_ident(raw):
    r = str(raw or "").strip()
    if r and IDLIKE_RE.fullmatch(r) and re.search(r"\d", r): return r.lower()[:60]
    return norm_label(r)[0]


def opt_canon(o):
    toks = re.findall(r"[^\W_]+", str(o or "").lower())
    return "".join(t[:-1] if len(t) > 3 and t.endswith("s") else t for t in toks)


def is_placeholder_only(n):
    return not n or bool(NUMLIKE_RE.match(n)) or not re.sub(r"<(time|id|data|user)>|[#\W_]", "", n)


def slug(s):
    return UK.slug(s)


def split_key(k):
    p = str(k).split("|")
    if len(p) >= 4 and "/" in p[0]:
        return p[1], "|".join(p[2:-1]), p[-1]
    if len(p) >= 3:
        return p[0], "|".join(p[1:-1]), p[-1]
    if len(p) == 2:
        return p[0], p[1], ""
    return "", p[0], ""


class Cell:
    __slots__ = ("page", "cell", "rounds", "inv", "jsonl", "pre")

    def __init__(self, page, cell, rounds, inv, jsonl, pre=None):
        self.page, self.cell, self.rounds, self.inv, self.jsonl, self.pre = page, cell, rounds, inv, jsonl, pre


class RunsData:
    def __init__(self):
        self.cells = []                     # [Cell]
        self.typed = set()
        self.typed_words = set()
        self.sel_values = collections.defaultdict(set)    # (page, key) -> {value}
        self.sel_sigs = collections.defaultdict(dict)
        self.jsonl_skipped = 0
        self.error_pages = {}
        self.source = "runs"


def _delta_sig(fd):
    if not isinstance(fd, dict):
        return ""
    out = []
    for c in fd.get("changed") or []:
        k = str(c.get("k", "")) if isinstance(c, dict) else ""
        if not k or k.startswith(("select|", "_ck", "_path", "_url", "_scroll", "_focus")) or k.startswith("unit|"):
            continue
        out.append((k, json.dumps(c.get("to"), sort_keys=True, ensure_ascii=False, default=str)[:200]))
    for k in ("added", "removed"):
        out += [(k, str(x)) for x in (fd.get(k) or [])[:50]]
    return json.dumps(sorted(out), ensure_ascii=False)[:2000] if out else ""


def load_runs(runs_dir, max_jsonl_mb=50):
    D = RunsData()
    metas = sorted(glob.glob(os.path.join(runs_dir, "*.meta.json")))
    err_pages = {}
    for mp in metas:
        try: m = json.load(open(mp, encoding="utf-8"))
        except Exception: continue
        if isinstance(m, dict) and m.get("error_page"):
            cell = str(m.get("cell") or os.path.basename(mp)[:-10]); pg = UK.cell_page(cell)
            e = err_pages.setdefault(pg, {"why": m["error_page"].get("why"), "url": m["error_page"].get("url"), "cells": []}); e["cells"].append(cell)
    D.error_pages = err_pages
    for mp in metas:
        try:
            m = json.load(open(mp, encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(m, dict):
            continue
        cell = str(m.get("cell") or os.path.basename(mp)[:-10])
        if UK.cell_page(cell) in err_pages: continue
        page = UK.cell_page(cell) if PATCH.get("page_path") else (cell.split("__")[0] if "__" in cell else cell)
        if PATCH.get("uia_adapt"):
            for rx, tgt in UIA_SURFACE_PARENT:
                if rx.match(page):
                    page = rx.sub(tgt, page); break
        inv = m.get("inventory") if isinstance(m.get("inventory"), dict) else {}
        rounds = []
        for r in m.get("rounds") or []:
            if isinstance(r, dict) and isinstance(r.get("inv_norm_keys"), list):
                rounds.append(set(map(str, r["inv_norm_keys"])))
        jp = mp[:-10] + ".jsonl"
        pre = str(m.get("P") or "") or (re.search(r"__E\d+_(P\d)", cell).group(1) if re.search(r"__E\d+_(P\d)", cell) else None)
        D.cells.append(Cell(page, cell, rounds, inv, jp, pre))
        try:
            sz = os.path.getsize(jp)
        except OSError:
            continue
        if sz > max_jsonl_mb * 1e6:
            D.jsonl_skipped += 1
            continue
        with open(jp, encoding="utf-8", errors="ignore") as f:
            for line in f:
                if '"action"' not in line:
                    continue
                try:
                    a = json.loads(line)
                except Exception:
                    continue
                act = str(a.get("action") or "")
                arg = a.get("arg")
                if act in ("type", "configure", "fill", "set_text", "input") and isinstance(arg, str):
                    for t in re.split(r"[\n\r]+", arg):
                        t = t.strip().lower()
                        if len(t) >= 6 or (len(t) >= 4 and " " in t):
                            D.typed.add(t)
                    if len(D.typed_words) < 20000:
                        D.typed_words.update(w for w in re.findall(r"[^\W\d_]{3,}", arg.lower()))
                elif act == "select" and a.get("ctrl") and arg not in (None, ""):
                    key = (page, str(a["ctrl"]))
                    v = str(arg)
                    D.sel_values[key].add(v)
                    D.sel_sigs[key].setdefault(v, _delta_sig(a.get("fine_delta")))
    return D


def load_inventory(inv_path):
    D = RunsData()
    D.source = "inventory"
    per_page = collections.defaultdict(dict)
    with open(inv_path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            try:
                r = json.loads(line)
            except Exception:
                continue
            fs = str(r.get("first_seen") or "")
            page = UK.cell_page(fs) if fs else "main"
            role = str(r.get("surface") or "")
            kinds = r.get("kinds") or [""]
            key = "%s|%s|%s" % (role, r.get("label") or "", kinds[0] if kinds else "")
            per_page[page][key] = {"role": role, "name": r.get("label") or "", "kind": kinds[0] if kinds else "",
                                   "_round": r.get("round", 1)}
    for page, inv in per_page.items():
        r1 = {k for k, v in inv.items() if v.get("_round", 1) == 1}
        D.cells.append(Cell(page, page, [r1, set(inv)], inv, None))
    return D


def load(src, max_jsonl_mb=50):
    src = str(src).rstrip("/")
    if src.endswith(".jsonl"):
        return load_inventory(src)
    for runs in (src, os.path.join(src, "runs"), os.path.join(src, "exploration", "runs")):
        if os.path.isdir(runs) and glob.glob(os.path.join(runs, "*.meta.json")):
            return load_runs(runs, max_jsonl_mb)
    for inv in (os.path.join(src, "inventory.jsonl"), os.path.join(src, "exploration", "inventory.jsonl")):
        if os.path.exists(inv):
            return load_inventory(inv)
    D = RunsData(); D.source = "none"
    return D


LINKISH_ROLES = {"link", "a", "tab", "site_link", "navlink", "nav", "side", "crumb", "menu_link"}


ROLE_ALIAS = {"check box": "checkbox", "dlg_checkbox": "checkbox", "dialogswitch": "checkbox", "combo box": "select", "combo": "select",
              "styled-select": "select", "dialogselect": "select", "setting_field": "select",
              "radiobutton": "radio", "dlg_radiobutton": "radio", "menu item": "menuitem", "submenuitem": "menuitem",
              "menubar": "menuitem", "menu_opener": "menuitem", "settings_option": "menuitem",
              "dialoginput": "input", "copyfield": "input", "input-like": "input", "colorpicker": "input", "date picker": "input",
              "navigation": "nav", "sidelink": "nav", "sidenav": "nav", "navgroup": "nav", "jump": "nav", "nav button": "nav", "rail": "nav",
              "sidetab": "nav", "nav_toggle": "nav", "hyperlink": "link", "external": "extlink",
              "data": "row", "dataitem": "row", "rowheader": "row", "tag-names": "row", "delegated": "row",
              "display": "text", "geometry": "text", "glyph": "text", "columnheader": "text", "header item": "text", "tablist": "group",
              "tabpanel": "group", "tree": "group", "grid": "group", "rowgroup": "group", "scrollregion": "group", "menu_container": "group",
              "surface": "group", "blocks": "group", "radiogroup": "group", "error": "text", "message": "text", "validation": "text",
              "tab item": "tab", "tabitem": "tab", "settab": "tab", "settingstab": "tab", "dlg_tabitem": "tab",
              "datalink": "row", "data-row": "row", "external_link": "extlink",
              "home": "nav", "feedback": "help", "msg": "text", "event_container": "group", "pointer_surface": "group",
              "toclink": "nav", "anchor": "nav"}


def norm_role(role):
    r = (role or "").strip().lower()
    r = r.split("@")[0].strip()                       # strip surface suffix e.g. "menuitem@main" → "menuitem"
    if r.startswith("ctx:") or r.startswith("tbmenu:"):
        return "menuitem"
    for pre in ("ui:", "dlg:", "dlg_"):
        if r.startswith(pre) and r[len(pre):]:
            r2 = r[len(pre):]
            r = {"button": "button", "checkbox": "checkbox", "combobox": "select", "tabitem": "tab", "listitem": "row",
                 "list": "group", "tree": "group", "splitbutton": "button", "radiobutton": "radio"}.get(r2, r2)
            break
    return ROLE_ALIAS.get(r, r)


UIA_TYPE = re.compile(r"(?:^|/)(Edit|ComboBox|CheckBox|RadioButton|Button|List|ListBox|Tab|TabItem|Slider|Spinner|SpinButton|Document|Text)[:@]")
UIA_MAP = {"edit": "input", "combobox": "select", "checkbox": "checkbox", "radiobutton": "radio", "button": "button", "list": "option",
           "listbox": "option", "tab": "tab", "tabitem": "tab", "slider": "input", "spinner": "input", "spinbutton": "input",
           "document": "input", "text": "text"}


def _readonly(attrs):
    for k in ("readonly", "readOnly", "aria-readonly", "aria_readonly"):
        if k in attrs:
            v = attrs[k]
            if v is True or (isinstance(v, (int, float)) and v) or (isinstance(v, str) and v.strip().lower() not in ("false", "0")): return True
    return False


def ctrl_class(role, kind, name, attrs):
    r = norm_role(role)
    m = UIA_TYPE.search(str(name or ""))
    if m and r in ("dlgctl", "panectl", "dialogctl", "control", "button", ""):
        r = UIA_MAP.get(m.group(1).lower(), r)
    k = (kind or "").strip().lower()
    attrs = attrs if isinstance(attrs, dict) else {}
    lab = str(name or "")
    if PATCH.get("uia_adapt") and (k in ("uia", "uia-native") or str(role or "").lower().startswith(("ui:", "dlg:"))):
        if UIA_CHROME.match(lab.strip()) and r in ("button", "titlebar", "menuitem", "menu", ""):
            return None, "shell:window_chrome"
        r = UIA_ROLE.get(r, r)
    if r.startswith(("http://", "https://", "/")):
        return None, "nav:url_role"
    if attrs.get("ext"):
        return None, "shell:extlink"
    if r in SHELL_ROLES:
        return None, "shell:" + r
    if r in HELP_ROLES:
        return None, "shell:help"
    if r in NAV_ROLES:
        ls0 = lab.strip()
        if not (PATCH.get("nav_action") and r not in ("crumb", "breadcrumb", "pager", "pagination", "toc") and k not in LINK_KINDS
                and ((k in ("button", "submit") and (MECH_RE.match(ls0) or (len(ls0.split()) <= 4 and ACTION_RE.match(ls0) and not SHELL_RE.search(ls0))))
                     or re.fullmatch(r"(toggle )?(dark|light|color)? ?(mode|theme)( toggle| switch)?", ls0.lower()))):
            return None, "nav:" + r
        r = "button"
    if r in ("text", "label", "field") and (attrs.get("key") or attrs.get("field")) and k in ("text", "input", "", "number", "textarea"):
        r = "input"
    if r in ("output", "result") or (k in ("input", "textarea", "text", "number", "contenteditable", "")
                                     and _readonly(attrs)):
        return None, "static:output"
    if r in CHECK_ROLES or k == "checkbox":
        cls = "checkbox"
    elif r in RADIO_ROLES or k == "radio":
        cls = "radio"
    elif r in SELECT_ROLES or k == "select":
        cls = "select"
    elif r in OPTION_ROLES or k == "option":
        cls = "option"
    elif r in INPUT_ROLES or (k in ("input", "textarea", "contenteditable", "number", "range") and r not in ("button", "submit", "action")):
        cls = "input"
    elif r in MENU_ROLES:
        cls = "menu"
    elif r in DATA_ROLES:
        cls = "data"
    elif r in LINKISH_ROLES or (k in LINK_KINDS and r in ("", "a", "link")):
        href = str(attrs.get("href") or "")
        ls = lab.strip()
        actiony = bool(MECH_RE.match(ls)) or (bool(re.fullmatch(r"[\w\s\-'’!…\.]{1,40}", ls)) and len(ls.split()) <= 4
                                               and "." not in ls.rstrip(".…") and bool(ACTION_RE.match(ls)))
        if PATCH.get("content_link") and r != "tab" and href.startswith(("/", "http", "./", "../")) and not MECH_RE.match(ls):
            return None, "nav:content_link"
        if r == "tab" and k not in LINK_KINDS:
            cls = "button"
        elif actiony and not (href and not href.startswith(("#", "javascript")) and r == "tab"):
            cls = "button"
        elif href.startswith(("javascript", "#")) and href not in ("#", ""):
            cls = "button"
        else:
            return None, "nav:link"
    elif r in STATIC_ROLES:
        if r in ("output", "result"):
            return None, "static:output"
        if k in INTERACTIVE_KINDS and k not in LINK_KINDS:
            cls = "button" if k in ("button", "submit", "summary", "details") else ("input" if k in ("input", "textarea") else "button")
        elif r == "label" or r == "text" or r in ("img", "image", "icon", "svg", "use", "path"):
            return None, "static:" + r
        else:
            return None, "static:" + r
    else:
        cls = "button"
    if cls in ("button", "menu", "link") and SHELL_RE.search(lab):
        return None, "shell:label"
    if cls in ("button", "menu", "data") and k in LINK_KINDS:
        href = str(attrs.get("href") or "")
        if href.startswith("#") and len(href) > 1 and not ACTION_RE.search(lab):
            return None, "nav:anchor"
        if href.startswith(("/", "http", "./", "../")) and not (ACTION_RE.search(lab) or MECH_RE.match(lab.strip())):
            return None, "nav:href" if cls != "data" else "nav:data_link"
    return cls, None


class Result:
    def __init__(self):
        self.cells = []
        self.dropped = collections.Counter()
        self.merged = collections.Counter()
        self.raw_keys = 0
        self.source = ""
        self.page_keys = collections.defaultdict(set)
        self.key_pages = collections.defaultdict(set)
        self.round_units = []
        self.data = None
        self.unit_of = {}
        self.ids = collections.defaultdict(set)
        self.value_classes = {}
        self.warn_select_over30 = []
        self.capped = None

    def oplevel(self):
        out = set()
        for p, k, v in self.cells:
            cls = k.split("|")[0]
            if cls == "input":
                out.add((p, "set_field", "-"))
            elif cls == "radio":
                out.add((p, "radio", "-"))
            elif cls == "select":
                out.add((p, k, "-"))
                if v not in ("-",):
                    out.add((p, k, v))
            else:
                out.add((p, k, v))
        return len(out)

    def summary(self):
        by_cls = collections.Counter(c[1].split("|")[0] for c in self.cells)
        return {"source": self.source, "raw_keys": self.raw_keys, "n_cells": len(self.cells), "n_oplevel": self.oplevel(), "by_class": dict(by_cls),
                "dropped": dict(self.dropped.most_common()), "merged": dict(self.merged.most_common())}


def _page_of(cell_page, v, pageset=None):
    via = v.get("via") if isinstance(v, dict) else None
    if pageset and isinstance(via, (list, tuple)) and len(via) >= 2 and isinstance(via[1], str):
        vr, vn, vk = split_key(via[1])
        sv = slug(vn)
        if sv and sv in pageset and (vr.lower() in LINKISH_ROLES or vk.lower() in LINK_KINDS):
            return sv
    return slug(cell_page)


HOMO_LABEL_RE = re.compile(
    r"countr|nation|province|\bcity\b|cities|region|\bmonths?\b|weekday|day of|\byears?\b|birth|timezone|time zone|\btz\b|"
    r"\bfonts?\b|font ?(family|type|face)|typeface|\bthemes?\b|colou?r ?(scheme|name|tone)|palette|\bvoices?\b|currenc|"
    r"charset|character set|collation|\bradix\b|\bbase\b|number system|locale|regional|"
    r"国家|省|城市|月份|星期|年份|时区|字体|主题|配色|货币|语音|字符集|进制", re.I)
PROG_LANG = {"javascript", "js", "typescript", "python", "python3", "java", "c", "c++", "cpp", "c#", "csharp", "go", "golang", "rust",
             "ruby", "php", "perl", "swift", "kotlin", "scala", "sql", "mysql", "html", "css", "xml", "json", "yaml", "markdown", "bash",
             "shell", "powershell", "lua", "r", "dart", "haskell", "elixir", "erlang", "clojure", "groovy", "objective-c", "vb", "vbscript",
             "pascal", "fortran", "cobol", "assembly", "matlab", "julia", "scss", "less", "jsx", "tsx", "graphql", "dockerfile", "plaintext",
             "plain text", "text", "nodejs", "node.js", "coffeescript", "f#", "ocaml", "lisp", "scheme", "prolog", "sass", "latex", "toml"}
NAT_LANG = {"english", "french", "german", "spanish", "italian", "portuguese", "russian", "chinese", "japanese", "korean", "arabic",
            "hindi", "dutch", "swedish", "polish", "turkish", "greek", "hebrew", "thai", "vietnamese", "indonesian", "czech", "danish",
            "finnish", "norwegian", "hungarian", "romanian", "ukrainian", "bengali", "malay", "persian", "urdu", "tamil", "catalan",
            "bulgarian", "croatian", "serbian", "slovak", "slovenian", "lithuanian", "latvian", "estonian", "filipino", "swahili",
            "chinese (simplified)", "chinese (traditional)", "english (us)", "english (uk)", "简体中文", "繁體中文", "中文", "英语", "日语",
            "afrikaans", "deutsch", "español", "français", "italiano", "português", "nederlands", "polski", "dansk", "norsk", "norsk bokmål",
            "svenska", "suomi", "magyar", "čeština", "română", "русский", "日本語", "한국어", "català", "galego", "euskara", "hrvatski",
            "slovenčina", "slovenščina", "türkçe", "ελληνικά", "українська", "български", "bahasa indonesia", "bahasa melayu", "latviešu",
            "lietuvių", "eesti", "íslenska", "tiếng việt", "ไทย", "हिन्दी", "العربية", "עברית", "فارسی"}
COUNTRY = {"united states", "usa", "united kingdom", "uk", "canada", "australia", "germany", "france", "china", "japan", "india", "brazil",
           "mexico", "italy", "spain", "russia", "south korea", "netherlands", "sweden", "switzerland", "norway", "denmark", "finland",
           "poland", "belgium", "austria", "ireland", "new zealand", "singapore", "south africa", "argentina", "chile", "colombia",
           "egypt", "nigeria", "turkey", "saudi arabia", "united arab emirates", "israel", "indonesia", "thailand", "vietnam",
           "philippines", "malaysia", "pakistan", "bangladesh", "portugal", "greece", "ukraine", "afghanistan", "albania", "algeria"}
FONTS = {"arial", "helvetica", "times new roman", "times", "courier", "courier new", "verdana", "georgia", "tahoma", "trebuchet ms",
         "garamond", "comic sans ms", "impact", "palatino", "roboto", "open sans", "lato", "monospace", "serif", "sans-serif", "consolas",
         "menlo", "monaco", "lucida console", "segoe ui", "calibri", "cambria", "inter", "montserrat", "source code pro", "fira code"}
CUR_CODES = {"usd", "eur", "gbp", "jpy", "cny", "rmb", "inr", "aud", "cad", "chf", "hkd", "sgd", "nzd", "krw", "sek", "nok", "dkk", "pln",
             "czk", "huf", "ron", "bgn", "try", "rub", "uah", "brl", "mxn", "ars", "clp", "cop", "pen", "zar", "ngn", "egp", "aed", "sar",
             "qar", "kwd", "ils", "thb", "myr", "idr", "php", "vnd", "pkr", "bdt", "twd", "isk", "mad", "kes", "ghs", "btc", "eth"}
_CUR = re.compile(r"^((usd|eur|gbp|jpy|cny|inr|aud|cad|chf|hkd|sgd|nzd|krw|sek|nok|dkk|pln|czk|huf|ron|brl|mxn|zar|aed|sar|thb|myr|idr|php|vnd|twd|rub|try)\b"
                  r"|.*\b(dollar|euro|yen|pound|peso|rupee|franc|krona|krone|won|yuan|real|rand|ruble|lira|dinar|dirham|"
                  r"riyal|shilling|baht|ringgit|dong|zloty|forint|koruna|lev|leu|kuna|rupiah|taka|naira|cedi)s?\b|[$€£¥₹₩₽₺₫])", re.I)
_TZ = re.compile(r"^(utc|gmt)\s*[+\-−]?\s*\d|^(africa|america|asia|europe|australia|pacific|atlantic|indian|antarctica|etc)/|"
                 r"\b(standard|daylight) time\b|^(utc|gmt)$", re.I)
_CHARSET = re.compile(r"^(utf-?\d+|iso-?8859|windows-?12\d\d|cp-?\d{3,4}|ascii|us-ascii|latin-?\d|koi8|big5|gb2312|gbk|gb18030|shift_jis|"
                      r"euc-|mac\w*roman|ibm\d+|\w+_(general|unicode|bin)_ci)", re.I)
_RADIX = re.compile(r"^(base[\s\-]?\d+|binary|octal|decimal|hex(adecimal)?|duodecimal|ternary|quaternary|\d+\s*\(.*\))$", re.I)
SPECIAL_OPT = re.compile(r"^(auto|automatic|auto[\s\-]?detect(ion)?|detect( language)?|custom( \w+)?|other|others|none|no conversion|"
                         r".*\(no conv\.?\)|default|system( default)?|自动|自动检测|其他|自定义|无)$", re.I)
PLACEHOLDER_OPT = re.compile(r"^(-+.*-+|-+\s*(select|choose|pick)\b.*|-+|select( an?| one| a \w+)?|select\s.*|choose( an?| one)?.*|please (select|choose).*|请选择.*|--|)$", re.I)
TEMPLATE_KEY_RE = re.compile(r"(@|\[\]|\s=\s*$|^=)")
UNIT_Q = [
    ("length", r"(milli|centi|deci|kilo|micro|nano)?met(er|re)s?|mm|cm|dm|km|μm|nm|inch(es)?|in|feet|foot|ft|yards?|yd|miles?|mi|"
               r"nautical miles?|nmi|light ?years?|ly|astronomical units?|au|parsecs?|pc|angstroms?|furlongs?|chains?|rods?|hands?|leagues?"),
    ("mass", r"(milli|centi|kilo|micro)?grams?|mg|g|kg|μg|tonnes?|t|tons?|metric tons?|pounds?|lbs?|ounces?|oz|stones?|st|carats?|ct|grains?|gr|slugs?"),
    ("time", r"(milli|micro|nano)?seconds?|ms|s|sec|μs|ns|minutes?|min|hours?|h|hr|days?|d|weeks?|wk|months?|mo|years?|yr|decades?|centur(y|ies)|fortnights?"),
    ("volume", r"(milli|centi|deci)?lit(er|re)s?|ml|cl|dl|l|cubic (meters?|centimeters?|inch(es)?|feet|foot|yards?)|m3|m³|cm3|cm³|in3|ft3|"
               r"gallons?|gal|quarts?|qt|pints?|pt|cups?|fluid ounces?|fl oz|tablespoons?|tbsp|teaspoons?|tsp|barrels?|bbl"),
    ("area", r"square (meters?|kilometers?|centimeters?|millimeters?|miles?|yards?|feet|foot|inch(es)?)|m2|m²|km2|km²|cm2|cm²|sq ?(ft|in|mi|yd|m|km)|"
             r"ft2|ft²|in2|acres?|ac|hectares?|ha|ares?"),
    ("speed", r"(meters?|kilometers?|km|m|miles?|mi|feet|ft)\s*(per|/)\s*(second|sec|s|hour|hr|h|minute|min)|m/s|km/h|kph|mph|fps|ft/s|knots?|kn|mach"),
    ("energy", r"joules?|j|kilojoules?|kj|megajoules?|mj|calories?|cal|kilocalories?|kcal|watt[\s\-]?hours?|wh|kwh|kilowatt[\s\-]?hours?|"
               r"electron[\s\-]?volts?|ev|btus?|british thermal units?|therms?|ergs?|foot[\s\-]?pounds?|ft[\s\-]?lbf?"),
    ("power", r"watts?|w|kilowatts?|kw|megawatts?|mw|horsepower|hp|btu/h|btu/hr"),
    ("pressure", r"pascals?|pa|kilopascals?|kpa|megapascals?|mpa|bars?|millibars?|mbar|atmospheres?|atm|psi|torr|mmhg|inhg|hectopascals?|hpa"),
    ("data", r"bits?|bytes?|b|kb|mb|gb|tb|pb|kib|mib|gib|tib|kilobytes?|megabytes?|gigabytes?|terabytes?|petabytes?|kilobits?|megabits?|gigabits?"),
    ("angle", r"degrees?|deg|°|radians?|rad|gradians?|grad|gons?|arcminutes?|arcseconds?|turns?|revolutions?"),
    ("frequency", r"hertz|hz|kilohertz|khz|megahertz|mhz|gigahertz|ghz|rpm"),
    ("force", r"newtons?|n|kilonewtons?|kn|dynes?|pound[\s\-]?force|lbf|kilogram[\s\-]?force|kgf"),
]
_UNIT_RX = [(q, re.compile(r"^(%s)(\s*\(.*\))?$" % rx, re.I)) for q, rx in UNIT_Q]
_TEMP = re.compile(r"^(°?\s*[cfk]|celsius|fahrenheit|kelvin|rankine|réaumur|reaumur|degrees? (celsius|fahrenheit))(\s*\(.*\))?$", re.I)
UNIT_LABEL_RE = re.compile(r"\bunits?\b|\bfrom\b|\bto\b|单位", re.I)


def strip_page_prefix(label, page=None):
    x = str(label or "")
    for sep in (" · ", " • ", " › ", " > ", " / ", " | ", ": "):
        if sep in x:
            x = x.split(sep)[-1].strip()
    if page:
        ps = UK.slug(str(page).split("@")[0])
        ws = x.split()
        while len(ws) > 1 and UK.slug(ws[0]) and UK.slug(ws[0]) in ps:
            ws = ws[1:]
        x = " ".join(ws)
    return x


def _share(nopts, pred):
    xs = [o for o in nopts if not SPECIAL_OPT.match(o)]
    return (sum(1 for o in xs if pred(o)) / len(xs)) if xs else 0.0


UNIT_KW = [("currency", r"dollar|euro|pound sterling|yen|yuan|franc|rupee|peso|krona|krone|ruble|lira|real\b|rand\b|won\b|\b(usd|eur|gbp|cny|jpy|aud|cad|chf)\b"),
           ("temperature", r"celsius|fahrenheit|kelvin|rankine|r[eé]aumur|triple point|°[cfkr]"),
           ("current", r"ampere|\baba\b|biot|of current|\bamp\b"), ("charge", r"coulomb|faraday|ampere[\s\-]?hour|franklin|statc"),
           ("potential", r"volt|of electric potential"), ("resistance", r"ohm|of resistance"), ("conductance", r"mho|siemens"),
           ("capacitance", r"farad"), ("inductance", r"henry|henries"), ("magnetic", r"tesla|gauss|weber|maxwell|oersted|gilbert"),
           ("energy", r"joule|calorie|\bbtu\b|btu \(|watt[\s\-]?hour|electron[\s\-]?volt|erg\b|therm|foot[\s\-]?pound|kwh|\bev\b"),
           ("power", r"watt|horsepower|\bhp\b"), ("pressure", r"pascal|\bbar\b|atmosphere|\batm\b|psi\b|torr|mmhg|inhg|of mercury|of water"),
           ("force", r"newton|dyne|pound[\s\-]?force|kip|poundal|kilogram[\s\-]?force"),
           ("radiation", r"gray|sievert|becquerel|curie|roentgen|\brad\b|\brem\b"), ("light", r"lux|lumen|candela|candle|phot\b|foot[\s\-]?candle|nit\b"),
           ("viscosity", r"poise|stokes"), ("data", r"\bbits?\b|\bbytes?\b|byte|nibble|word\b|block\b"),
           ("frequency", r"hertz|\bhz\b|rpm|revolutions? per"), ("angle", r"degree|radian|gradian|\bgon\b|arc ?minute|arc ?second|\bmil\b"),
           ("time", r"second|minute|hour|day\b|week|month|year|century|millennium|shake"),
           ("volume", r"liter|litre|gallon|quart|pint|\bcup|barrel|bushel|peck|cubic|cord\b|acre[\s\-]?foot|tablespoon|teaspoon|fluid"),
           ("area", r"square|acre|hectare|\bare\b|barn\b|township|section\b"),
           ("mass", r"gram|tonne|\bton\b|pound|ounce|stone|carat|grain|slug|dalton|atomic mass|pennyweight|quintal"),
           ("length", r"meter|metre|inch|foot|feet|yard|mile|league|fathom|furlong|chain|rod\b|angstrom|parsec|light[\s\-]?year|astronomical|micron|cubit|hand\b|span\b|link\b|nautical")]
_UNIT_KW = [(q, re.compile(rx, re.I)) for q, rx in UNIT_KW]


def _unit_q(o, loose=False):
    o = re.sub(r"\s*\[.*?\]\s*$", "", str(o)).strip()
    if _TEMP.match(o): return "temperature"
    for q, rx in _UNIT_RX:
        if rx.match(o): return q
    if not loose:
        return None
    if "/" in o and not o.startswith("/"):
        a_, b_ = o.split("/", 1)
        qa, qb = _unit_q(a_, True), _unit_q(b_.split("/")[0], True)
        if qa and qb: return "%s/%s" % (qa, qb)
    for q, rx in _UNIT_KW:
        if rx.search(o): return q
    return None


def homo_kind(label, idname, nopts):
    ctx = "%s %s" % (label, idname)
    if _share(nopts, lambda o: o in PROG_LANG) >= 0.5:
        return None
    if _share(nopts, lambda o: o in CUR_CODES or bool(_CUR.match(o))) >= 0.6: return "currency"
    if _share(nopts, lambda o: o in COUNTRY) >= 0.4: return "country"
    if _share(nopts, lambda o: o in NAT_LANG or o.split(" (")[0] in NAT_LANG) >= 0.5: return "language"
    if re.search(r"lang|locale|语言", ctx, re.I) and sum(1 for o in nopts if o in NAT_LANG or o.split(" (")[0] in NAT_LANG) >= 3:
        return "language"
    if _share(nopts, lambda o: bool(_TZ.match(o))) >= 0.5: return "timezone"
    if _share(nopts, lambda o: o in FONTS) >= 0.4: return "font"
    if _share(nopts, lambda o: bool(_CHARSET.match(o))) >= 0.6: return "charset"
    if _share(nopts, lambda o: bool(_RADIX.match(o))) >= 0.6: return "radix"
    if (CONTENT_ENUM_RE.search(ctx) or HOMO_LABEL_RE.search(ctx)) and not MODE_RE.search(label):
        return "content"
    if HOMO_LABEL_RE.search(label) and not re.search(r"\b(algorithm|hash|mode|format|type|operation|method|unit)", label, re.I):
        return "content"
    return None


def _group_select_values(label, idname, opts, sigs, split_max, page=None):
    label = strip_page_prefix(label, page)
    nopts, numl = [], 0
    for o in opts:
        o = re.sub(r"\s+", " ", str(o)).strip().lower()[:60]
        if o and o not in nopts and not PLACEHOLDER_OPT.match(o):
            nopts.append(o)
            numl += is_placeholder_only(norm_label(o)[0])
    if not nopts:
        return ["-"], "select:no_options", {}
    specials = [o for o in nopts if SPECIAL_OPT.match(o)]

    def merged(cls, how):
        vm = {o: (o if o in specials else cls) for o in nopts}
        return list(dict.fromkeys(vm.values())), how, vm
    if numl >= 0.8 * len(nopts):
        return merged("<enum>", "select:numeric_enum")
    ctx = "%s %s" % (label, idname)
    hk = homo_kind(label, idname, nopts)
    if hk:
        return merged("<enum>", "select:homo_" + hk)
    uq = {o: _unit_q(o) for o in nopts}
    strict = sum(1 for q in uq.values() if q)
    loose = sum(1 for o in nopts if uq[o] or _unit_q(o, loose=True)) if UNIT_LABEL_RE.search(ctx) else 0
    if (UNIT_LABEL_RE.search(ctx) and (strict >= 0.3 * len(nopts) or loose >= 0.6 * len(nopts))) or strict >= max(3, 0.6 * len(nopts)):
        uq = {o: (uq[o] or _unit_q(o, loose=True)) for o in nopts}
        vm = {o: ("<unit:%s>" % uq[o] if uq[o] and uq[o] not in ("temperature", "currency") else o) for o in nopts}
        if any(q == "currency" for q in uq.values()):
            vm.update({o: "<unit:currency>" for o, q in uq.items() if q == "currency"})
        return list(dict.fromkeys(vm.values())), "select:unit_quantity", vm
    if MODE_RE.search(ctx) or sum(1 for n in nopts if MODE_RE.search(n)) >= 0.3 * len(nopts):
        how = "select:mode_split"
    elif sigs and len({s for s in sigs.values() if s}) >= 2:
        how = "select:delta_split"
    elif len(nopts) <= split_max:
        how = "select:small_split"
    else:
        return merged("<enum>", "select:large_enum")
    vm = _families_map(nopts)
    return list(dict.fromkeys(vm.values())), how, vm


def _families_map(nopts):
    fam = collections.defaultdict(list)
    for o in nopts:
        m = re.match(r"^([^\d]*?)[\s\-_]*\d", o)
        fam[(m.group(1).strip() + "#") if m else o].append(o)
    vm = {}
    for f, members in fam.items():
        for o in members:
            vm[o] = f if len(members) >= 3 else o
    return vm


def _families(nopts):
    fam = collections.defaultdict(list)
    for o in nopts:
        m = re.match(r"^([^\d]*?)[\s\-_]*\d", o)
        fam[(m.group(1).strip() + "#") if m else o].append(o)
    out = []
    for f, members in fam.items():
        out += [f] if len(members) >= 3 else members
    return out


_SEL_ID = re.compile(r"#([A-Za-z][\w\-]{1,60})")


def icon_name(name, v, attrs):
    n0 = str(name or "").strip()
    low = n0.lower()
    is_icon = low.startswith("icon:") or low.startswith("icon ")
    if low not in GENERIC_NAMES and not is_icon and not re.fullmatch(r"[\s\W_]*", n0):
        return None
    pools = [attrs, v if isinstance(v, dict) else {}, (v.get("annotation") if isinstance(v, dict) and isinstance(v.get("annotation"), dict) else {})]
    for pool in pools:
        for k in NAME_ATTRS:
            x = pool.get(k)
            if isinstance(x, str) and x.strip() and x.strip().lower() not in GENERIC_NAMES and len(x.strip()) <= 80:
                return x.strip()
    aid = str(attrs.get("id") or "").strip()
    if aid and aid.lower() not in GENERIC_NAMES:
        return "id:" + aid
    ident = str((v or {}).get("identity") or attrs.get("identity") or "")
    m = re.match(r"^id:([\w\-]+)", ident)
    if m:
        return "id:" + m.group(1)
    sels = []
    for pool in pools[:2]:
        for k in ("selector", "locator", "css"):
            x = pool.get(k)
            if isinstance(x, list):
                x = " ".join(str(y.get("selector") if isinstance(y, dict) else y) for y in x)
            if isinstance(x, str):
                sels.append(x)
    if "::" in ident:
        sels.append(ident)
    for x in sels:
        ids = _SEL_ID.findall(x)
        if ids:
            return "id:" + ids[-1]
    if is_icon:
        m = re.match(r"^icon[:\s]+\s*([a-z][a-z0-9\-]{1,40})", low)
        if m and not m.group(1).startswith("svg") and m.group(1) not in ("app", "header", "sidebar", "main", "toolbar"):
            return "icon:" + m.group(1)
    if "::" in ident:                          # composite identity e.g. "role::type::Label"
        t = ident.split("::")[-1].strip()
        if t and t.lower() not in GENERIC_NAMES:
            return t
    return None


DRV_MECH_WORDS = {"copy", "cut", "paste", "clear", "reset", "swap", "download", "upload", "export", "import", "print", "share", "fav", "favorite",
                  "favourite", "bookmark", "sample", "example", "theme", "randomize", "randomise", "random", "shuffle", "save", "wrap", "fullscreen",
                  "clipboard"}
DRV_MECH_STOP = {"open", "close", "return", "view", "prepare", "fixture", "consume", "capture", "begin", "end", "diagnostic", "baseline",
                 "source", "owned", "own", "native", "core", "read", "probe", "check", "verify", "commit", "cancel", "dismiss", "panel", "menu"}


def is_drv_mech(op):
    o = op.lower()
    if o in ("select_all", "selectall"):
        return True
    toks = [t for t in re.split(r"[_\-]+", o) if t and not re.fullmatch(r"[vsp]\d+|\d+", t)]
    if not toks or len(toks) > 2 or any(t in DRV_MECH_STOP for t in toks):
        return False
    return toks[0] in DRV_MECH_WORDS or toks[-1] in DRV_MECH_WORDS


def app_dir_of(src):
    d = os.path.abspath(str(src).rstrip("/"))
    if d.endswith(".jsonl"):
        d = os.path.dirname(d)
    for _ in range(4):
        if os.path.isdir(os.path.join(d, "mech")) or os.path.exists(os.path.join(d, "tier_config.json")):
            return d
        d = os.path.dirname(d)
    return None


def load_driver_ops(app_dir):
    ops = []
    if not app_dir:
        return ops
    try:
        o = json.load(open(os.path.join(app_dir, "mech", "ops.json"), encoding="utf-8"))
        ops += list(o) if isinstance(o, (list, dict)) else []
    except Exception:
        pass
    try:
        tc = json.load(open(os.path.join(app_dir, "tier_config.json"), encoding="utf-8"))
        for k in ("copy_ops", "heldout_mechanism_ops"):
            ops += [x for x in (tc.get(k) or []) if isinstance(x, str)]
    except Exception:
        pass
    return list(dict.fromkeys(str(x) for x in ops if x))


def derive(src, k_mech=2, k_common=3, split_max=20, max_jsonl_mb=50, dup_thr=0.85, palette_min=40, mode_max=30, data=None, ops=None):
    D = data if data is not None else load(src, max_jsonl_mb)
    R = Result()
    _ad = app_dir_of(src)
    R.drv_ops = list(ops) if ops is not None else load_driver_ops(_ad)
    R.fields_path = os.path.join(_ad, "fields.json") if _ad else None
    R.drv_mech = []
    R.drop_of = {}
    R.state_pages = collections.Counter()
    R.source = D.source
    R.data = D
    data_labels = set()
    for c in D.cells:
        for key, v in c.inv.items():
            role, name, kind = (v.get("role"), v.get("name"), v.get("kind")) if isinstance(v, dict) and v.get("role") is not None else split_key(key)
            if str(role).lower() in DATA_ROLES and name and len(str(name).strip()) >= 2 and str(name).strip() != "*":
                data_labels.add(re.sub(r"\s+", " ", str(name)).strip().lower())
    typed_words = {w for w in D.typed_words if w not in COMMON_WORDS}
    if not PATCH.get("typed_words_content_only"):
        data_labels |= typed_words
    typed = {t for t in D.typed if t not in ("<data>",)}
    typed = sorted(typed, key=len, reverse=True)[:3000]
    R.data_vocab = set(data_labels) | set(typed) | set(typed_words)

    cache = {}

    def unit_of(page, key, v):
        ck = (key, json.dumps(v.get("attrs"), sort_keys=True, default=str)[:300] if isinstance(v, dict) else "")
        if ck in cache:
            return cache[ck]
        if isinstance(v, dict) and v.get("role") is not None:
            role, name, kind = v.get("role"), v.get("name") or "", v.get("kind") or ""
        else:
            role, name, kind = split_key(key)
        ctl = v.get("control") if isinstance(v, dict) else None
        if isinstance(ctl, dict) and ctl.get("name") is not None:
            name = ctl.get("name") or ""
        elif str(name).count(" / ") >= 2:
            name = str(name).split(" / ")[-1]
        attrs = v.get("attrs") if isinstance(v, dict) and isinstance(v.get("attrs"), dict) else {}
        if PATCH.get("icon_name"):
            nm2 = icon_name(name, v, attrs)
            if nm2 is not None:
                name = nm2; R.merged["icon_name:" + nm2.split(":")[0]] += 1
        if PATCH.get("icon_name") and isinstance(name, str) and " " not in name.strip() and ctrl_class(role, kind, name, attrs)[0] in ("button", "menu") and \
                (re.search(r"[a-z][A-Z]", name) or re.fullmatch(r"[\w\-]+/[\w\-/]+", name.strip())) and len(name) <= 80 and "://" not in name:
            nm3 = name.strip().rstrip("/").split("/")[-1]                # camelCase/path name e.g. "section/calculateButton" → "calculate Button"
            nm3 = re.sub(r"([a-z])([A-Z])", r"\1 \2", nm3)
            nm3 = re.sub(r"[_\-]+", " ", nm3).strip()
            if nm3 and nm3 != name:
                name = nm3; R.merged["icon_name:decamel"] += 1
        cls, why = ctrl_class(role, kind, name, attrs)
        if cls is None:
            out = (None, why, None)
        else:
            if str(name).strip() == "*":
                n, tags = "<data>", {"wildcard"}
            else:
                n, tags = norm_label(name, typed, data_labels)
                if PATCH.get("typed_words_content_only") and n.strip() in typed_words and str(role).lower() in CONTENT_ROLES_A2:
                    n, tags = "<data>", tags | {"data"}
            if cls == "data":
                n, tags = "<data>", tags | {"data_role"}
            elif cls == "option" and " = " in str(name) and str(role).lower() in ("select_option", "option", "setting", "listitem_value"):
                nm_raw, val_raw = str(name).split(" = ", 1)
                n = ctl_ident(nm_raw) + " = " + re.sub(r"\s+", " ", val_raw).strip()
            elif cls in ("select", "radio") and isinstance(name, str) and IDLIKE_RE.fullmatch(name.strip() or "-") and re.search(r"\d", name):
                n = ctl_ident(name)
            if not n:
                aid = str(attrs.get("id") or "").strip()
                if aid:
                    n = "id:" + norm_label(aid)[0]
                else:
                    out = (None, "static:unnamed", None)
                    cache[ck] = out
                    return out
            elif is_placeholder_only(n):
                n = "<data>"; tags = tags | {"instance"}
            out = (cls, n, (attrs, tags, str(role).lower(), str(kind).lower()))
        cache[ck] = out
        return out

    pageset = {slug(c.page) for c in D.cells}
    key_tiers = {}
    stateful = set()
    if PATCH.get("saas_state"):
        surf_P = collections.defaultdict(set)
        for c in D.cells:
            if c.pre:
                surf_P[slug(c.page)].add(c.pre)
        stateful = {sp for sp, ps in surf_P.items() if len(ps) >= 3}
        for c in D.cells:
            sp = slug(c.page)
            if sp not in stateful:
                continue
            tier = SAAS_STATE_TIER.get(c.pre or "", "")
            allk = set(c.inv) | set().union(*c.rounds) if c.rounds else set(c.inv)
            for key in allk:
                v = c.inv.get(key) or {}
                t = tier
                via = v.get("via") if isinstance(v, dict) else None
                if t == "" and isinstance(via, (list, tuple)) and len(via) >= 2 and isinstance(via[1], str) and \
                        norm_role(split_key(via[1])[0]) in DATA_ROLES:
                    t = "selected"
                key_tiers.setdefault((sp, key), set()).add(t)
    R.stateful = sorted(stateful)

    def page_for(c, key, v):
        page = _page_of(c.page, v, pageset)
        if page in stateful and page == slug(c.page):
            ts = key_tiers.get((page, key)) or {""}
            t = next((x for x in SAAS_STATE_ORDER if x in ts), "")
            if t:
                page = page + "@" + t
        return page
    seen_raw = set()
    units = {}                                    # (page, cls, norm) -> info
    sel_vals = collections.defaultdict(set)
    sel_sigs = collections.defaultdict(dict)
    sel_js = collections.defaultdict(set)
    for c in D.cells:
        allkeys = set(c.inv) | set().union(*c.rounds) if c.rounds else set(c.inv)
        for key in sorted(allkeys):
            v = c.inv.get(key)
            if v is None:
                v = {}
            page = page_for(c, key, v)
            nm = str(v.get("name") or "") if isinstance(v, dict) else ""
            if nm.count(" / ") >= 2 and slug(nm.split(" / ")[0]) in pageset:
                page = slug(nm.split(" / ")[0])
            if (page, key) in seen_raw:
                continue
            seen_raw.add((page, key))
            cls, n, extra = unit_of(page, key, v)
            if cls is None:
                R.dropped[n] += 1
                R.unit_of[(page, key)] = None
                R.drop_of[(page, key)] = n
                continue
            attrs, tags, role, kind = extra
            for t in tags:
                R.merged["dyn:" + t] += 1
            R.unit_of[(page, key)] = "%s|%s" % (cls, n)
            info = units.setdefault((page, cls, n), {"attrs": attrs, "role": role, "kind": kind, "n_raw": 0, "labels": set(), "srcs": set()})
            info["srcs"].add((page, cls, n))
            info["n_raw"] += 1
            for ak in ("id", "key", "name", "field", "tid", "for"):
                if attrs.get(ak):
                    info.setdefault("ids", set()).add(str(attrs[ak]))
            if len(info["labels"]) < 5:
                info["labels"].add(str(v.get("name") if v else split_key(key)[1])[:60])
            if cls == "select":
                for o in attrs.get("options") or []:
                    sel_vals[(page, n)].add(str(o.get("text") or o.get("label") or o.get("value") if isinstance(o, dict) else o))
                vals = D.sel_values.get((c.page, key))
                if vals:
                    sel_js[(page, n)] |= vals
                    sel_sigs[(page, n)].update(D.sel_sigs.get((c.page, key)) or {})
    R.raw_keys = len(seen_raw)

    u2 = {}
    for (page, cls, n), info in units.items():
        if cls == "option" and " = " in n and info["role"] in ("select_option", "option", "setting", "listitem_value"):
            nm, val = n.split(" = ", 1)
            key2 = (page, "select", nm.strip())
            if key2 not in u2:
                u2[key2] = dict(info, n_raw=0, srcs=set())
            u2[key2]["n_raw"] += info["n_raw"]; u2[key2]["srcs"] |= info["srcs"]
            if val.strip() and not PLACEHOLDER_OPT.match(val.strip()) and not TEMPLATE_KEY_RE.search(val.strip()):
                sel_vals[(page, nm.strip())].add(val.strip())
            else:
                R.dropped["select:placeholder_option"] += 1
            R.merged["option:name=value→select"] += 1
        elif (page, cls, n) in u2:
            u2[(page, cls, n)] = dict(info, n_raw=info["n_raw"] + u2[(page, cls, n)]["n_raw"], srcs=info["srcs"] | u2[(page, cls, n)]["srcs"])
        else:
            u2[(page, cls, n)] = info
    units = u2
    for k_, js in sel_js.items():
        real = sel_vals.get(k_) or set()
        if not real: sel_vals[k_] = set(js); continue
        cm = {opt_canon(o): o for o in sorted(real)}
        for v_ in js:
            if opt_canon(v_) in cm: continue
            R.dropped["select:value_not_on_page"] += 1
    grp = collections.defaultdict(list)
    for (page, cls, n), info in units.items():
        if cls in ("button", "option", "menu"):
            grp[(page, info["role"], info["kind"], str(info["attrs"].get("cls") or ""))].append(n)
    SPECIAL = {"option", "calckey", "key", "swatch", "icon_choice", "math", "choice", "listitem_value", "radio_option"}

    def _actiony(x):
        y = re.sub(r"[_\-.]+", " ", x)
        return bool(ACTION_RE.search(y) or MECH_RE.match(y) or PRIMARY_RE.search(y) or re.search(r"\b(focus|toggle|move|insert|indent|outdent|zoom|select|go to|jump|set|mark|complete|archive|duplicate|copy|open|close)\b", y))

    def _ct_ok(ns):
        return sum(map(_actiony, ns)) <= 0.2 * len(ns)

    def valuelike(n):
        x = n.replace("<data>", "").strip()
        return (len(x) <= 3 or bool(re.fullmatch(r"#[#a-f0-9]{0,8}", x)) or is_placeholder_only(n)
                or bool(re.match(r"^\\[a-z]+", x)))
    def _menu_ok(g, ns):
        if not PATCH.get("menu_each_item") or not (g[1] in MENU_ROLES or g[1] in ("menu", "menuitem")):
            return True
        return len(ns) > mode_max and _ct_ok(ns)
    big = {g for g, ns in grp.items() if len(ns) >= palette_min and _menu_ok(g, ns) and
           (g[3] or g[1] in SPECIAL or sum(map(valuelike, ns)) >= 0.7 * len(ns)
            or (PATCH.get("content_table") and _ct_ok(ns)))}
    ct_only = {g for g, ns in grp.items() if g in big and not (g[3] or g[1] in SPECIAL or sum(map(valuelike, ns)) >= 0.7 * len(ns))}
    R.ct_groups = [(g[0], g[1], len(ns), sorted(ns)[:12]) for g, ns in grp.items() if g in big and not (g[3] or g[1] in SPECIAL or sum(map(valuelike, ns)) >= 0.7 * len(ns))]
    if big:
        u2 = {}
        for (page, cls, n), info in units.items():
            g = (page, info["role"], info["kind"], str(info["attrs"].get("cls") or ""))
            if cls in ("button", "option", "menu") and g in big and not (g in ct_only and _actiony(n)):
                R.merged["palette:collapsed"] += 1
                key2 = (page, "option", "palette:" + info["role"])
                if key2 not in u2:
                    u2[key2] = dict(info, role="palette", n_raw=0, srcs=set())
                u2[key2]["n_raw"] += info["n_raw"]; u2[key2]["srcs"] |= info["srcs"]
            else:
                u2[(page, cls, n)] = info
        units = u2

    for (page, cls, n) in units:
        R.page_keys[page].add("%s|%s" % (cls, n))
    R.page_canon = templates(R.page_keys, dup_thr, min_keys=3)
    if PATCH.get("saas_state"):
        R.page_canon = {p_: (q_ if (p_.split("@")[0] == q_.split("@")[0] or ("@" not in p_ and "@" not in q_)) else p_)
                        for p_, q_ in R.page_canon.items()}
    def _sel_ok(p_, q_):
        nz = lambda o: re.sub(r"\s+", " ", str(o)).strip().lower()
        sp = {n_: {nz(o) for o in v_} for (pp, n_), v_ in sel_vals.items() if pp == p_ and v_}
        sq = {n_: {nz(o) for o in v_} for (pp, n_), v_ in sel_vals.items() if pp == q_ and v_}
        return all(sp[n_] == sq[n_] for n_ in set(sp) & set(sq))
    R.page_canon = {p_: (q_ if p_ == q_ or _sel_ok(p_, q_) else p_) for p_, q_ in R.page_canon.items()}
    R.merged["xpage:page_instance"] += sum(1 for p, q in R.page_canon.items() if p != q)
    if any(p != q for p, q in R.page_canon.items()):
        u2 = {}
        for (page, cls, n), info in units.items():
            q = R.page_canon.get(page, page)
            if (q, cls, n) in u2:
                u2[(q, cls, n)]["n_raw"] += info["n_raw"]; u2[(q, cls, n)]["srcs"] = u2[(q, cls, n)]["srcs"] | info["srcs"]
            else:
                u2[(q, cls, n)] = info
            if (page, n) in sel_vals and q != page and not sel_vals.get((q, n)):
                sel_vals[(q, n)] = set(sel_vals[(page, n)]); sel_sigs[(q, n)].update(sel_sigs.get((page, n)) or {})
        units = u2
    for (page, cls, n) in units:
        R.key_pages[(cls, n)].add(page)

    page_sel_opts = collections.defaultdict(set)
    for (page, n), vals in sel_vals.items():
        for o in vals:
            page_sel_opts[page].add(norm_label(o)[0])

    cells = set()
    R.final_of = {}
    R.selects = []
    def _emit(c, info):
        cells.add(c)
        for sk in info.get("srcs") or ():
            R.final_of.setdefault(sk, set()).add((c[0], c[1]))
    for (page, cls, n), info in units.items():
        npages = len(R.key_pages[(cls, n)])
        if n == "<data>":
            R.merged["dyn:collapsed_instance"] += info["n_raw"] - 1
        if cls in ("button", "checkbox", "menu", "option", "link") and npages >= k_mech and MECH_RE.match(n.replace("#", "").strip()):
            _emit(("*", "mech|" + n, "-"), info); R.merged["xpage:mechanism"] += 1
            continue
        primary = cls in ("input", "select", "radio") or (cls == "button" and (PRIMARY_RE.search(n) or info["role"] == "submit"))
        if not primary and n != "<data>" and npages >= k_common:
            if cls == "option":
                _emit(("*", "option|" + info["role"], n), info)
            else:
                _emit(("*", "%s|%s" % (cls, n), "-"), info)
            R.merged["xpage:template_common"] += 1
            continue
        if cls == "select":
            idname = str(info["attrs"].get("id") or info["attrs"].get("name") or "")
            vcs, how, vmap = _group_select_values(n, idname, sorted(sel_vals.get((page, n)) or []), sel_sigs.get((page, n)), split_max, page=page)
            orig = {}
            for o in sorted(sel_vals.get((page, n)) or []):
                orig.setdefault(re.sub(r"\s+", " ", str(o)).strip().lower()[:60], re.sub(r"\s+", " ", str(o)).strip()[:60])
            vcs = [orig.get(x, x) for x in vcs]
            vmap = {orig.get(k, k): orig.get(v, v) for k, v in vmap.items()}
            R.selects.append({"page": page, "label": n, "id": idname, "opts": sorted(sel_vals.get((page, n)) or [])[:400], "n_opts": len(sel_vals.get((page, n)) or []), "vcs_pre": list(vcs), "how": how, "role": info["role"]})
            if len(vcs) > mode_max:
                R.warn_select_over30.append({"page": page, "ctrl_key": "select|" + n, "n_classes": len(vcs), "n_opts": len(vmap), "how": how})
            if any(k != v for k, v in vmap.items()):
                R.value_classes[UK.key(page, "select|" + n)] = {"map": {k: v for k, v in sorted(vmap.items())}, "how": how}
            R.merged[how] += 1
            for vc in vcs:
                _emit((page, "select|" + n, vc), info)
        elif cls == "option" and info["role"] == "palette":
            _emit((page, "option|" + n, "<enum>"), info)
        elif cls == "option":
            if n in page_sel_opts.get(page, ()):
                R.dropped["dup:option"] += info["n_raw"]
                for sk in info.get("srcs") or ():
                    R.final_of.setdefault(sk, set()).add((page, "select|<dupopt>"))
                continue
            _emit((page, "option|" + info["role"], "<enum>" if is_placeholder_only(n) else n), info)
        elif cls == "radio":
            grp = str(info["attrs"].get("group") or info["attrs"].get("name") or info["attrs"].get("key") or info["role"])
            _emit((page, "radio|" + norm_label(grp)[0], n), info)
        else:
            _emit((page, "%s|%s" % (cls, n), "-"), info)
    if PATCH.get("drv_mech") and R.drv_ops:
        have = {k.split("|", 1)[1] for (_p, k, _v) in cells if _p == "*" and k.split("|")[0] in ("mech", "button", "menu")}
        for op in R.drv_ops:
            if DRV_NONMECH_RE.match(op) or not is_drv_mech(op):
                continue
            lab = re.sub(r"[_\-]+", " ", op).strip().lower()
            if lab in have:
                R.merged["drv_mech:dup_visible"] += 1; continue
            cells.add(("*", "mech|" + op, "-")); R.drv_mech.append(op); R.merged["drv_mech:added"] += 1
    for (p_, k_, v_) in cells:
        if "@" in p_:
            R.state_pages[p_.split("@", 1)[1]] += 1
    R.cells = sorted(cells)
    for (page, cls, n), info in units.items():
        for x in info.get("ids") or ():
            R.ids[(page, "%s|%s" % (cls, n))].add(x)
        for x in info.get("labels") or ():
            R.ids[(page, "%s|%s" % (cls, n))].add(x)
    for c in D.cells:
        for i, ks in enumerate(c.rounds):
            for key in ks:
                v = c.inv.get(key) or {}
                page = page_for(c, key, v)
                u = R.unit_of.get((page, key))
                if u is None and (page, key) not in R.unit_of:
                    cls, n, _ = unit_of(page, key, v)
                    u = "%s|%s" % (cls, n) if cls else None
                R.round_units.append((page, i, key, u))
    return R


def jaccard(a, b):
    return len(a & b) / len(a | b) if (a or b) else 1.0


def templates(page_keys, thr=0.5, min_keys=0):
    items = sorted(page_keys.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    leaders = []
    out = {}
    for p, ks in items:
        ks = {k for k in ks if not k.endswith("|<data>")}
        best, bj = None, 0.0
        if len(ks) < min_keys:
            out[p] = p; continue
        for lp, lks in leaders:
            j = jaccard(ks, lks)
            if min_keys and ks and len(ks & lks) / len(ks) >= thr:
                j = max(j, len(ks & lks) / len(ks))
            if j > bj:
                best, bj = lp, j
        if best is not None and bj >= thr:
            out[p] = best
        else:
            leaders.append((p, ks)); out[p] = p
    return out


def saturation(R, thr=0.5, later="second"):
    T = templates(R.page_keys, thr)
    sets = {k: [set(), set()] for k in ("raw", "func", "tmpl", "tmpl_type")}
    origin = {}
    has2 = False
    for page, i, key, u in R.round_units:
        if later == "second" and i > 1:
            continue
        b = 0 if i == 0 else 1
        if b:
            has2 = True
        role, name, _ = split_key(key)
        sets["raw"][b].add("%s|%s" % (role, name))
        if u is None:
            continue
        t = T.get(page, page)
        sets["func"][b].add(u)
        sets["tmpl"][b].add((t, u))
        sets["tmpl_type"][b].add((t, u.split("|")[0]))
        if b and (t, u) not in origin:
            origin[(t, u)] = (page, key)
    out = {"has_round2": has2, "n_templates": len(set(T.values())), "n_pages": len(T)}
    for k, (s1, s2) in sets.items():
        new = s2 - s1
        out[k] = {"n1": len(s1), "n_new": len(new), "rate": (len(new) / len(s1)) if s1 else None}
    out["new_units"] = sorted((t, u, origin[(t, u)][0], origin[(t, u)][1]) for (t, u) in (sets["tmpl"][1] - sets["tmpl"][0]))
    return out


OPMAP_NONCONTROL = re.compile(r"^(reload|page_reload|refresh|undo|redo|key|keys|keypress|hotkey|shortcut|press|wait\w*|sleep|home|back|forward|goto|go_to|"
                              r"open|open_page|page_open|nav|nav_\w+|navigate|crumb|focus|hover|blur|scroll\w*|zoom\w*|restart|relaunch|launch|"
                              r"close_app|escape|esc|type|prepare_\w+|fixture\w*|capture\w*|read\w*|get_\w+|dump\w*|probe\w*|snapshot\w*)$")
OPMAP_RULES = [
    (re.compile(r"^(set|set_field|set_value|type_text|fill|input|enter|append_text|paste|set_text|editor_set|kv_set|set_url|text|write)$"), "cls=input"),
    (re.compile(r"^(select|choose_option|pick_option|set_select|dropdown)$"), "cls=select"),
    (re.compile(r"^(radio|set_radio|choose_radio)$"), "cls=radio"),
    (re.compile(r"^(check|uncheck|toggle|set_check|checkbox|switch)$"), "cls=checkbox"),
    (re.compile(r"^(calculate|compute|submit|convert|run|execute|go|generate|encode|decode|format|beautify|minify|validate|solve|apply)$"),
     "cls=button & label~(calculate|compute|submit|convert|run|execute|go|generate|encode|decode|format|beautify|minify|validate|solve|apply)"),
]
OPMAP_STOP = {"click", "button", "btn", "open", "close", "set", "get", "do", "the", "a", "to", "of", "on", "in", "item", "menu", "op", "action",
              "control", "ctrl", "v", "main", "page", "panel", "dialog", "modal", "tab", "field", "value", "pick", "choose", "select", "toggle", "show"}


def build_op_map(R, prev=None, max_suggest=12):
    prev = prev or {}
    cells = [c for c in R.cells]
    lab = {}
    for c in cells:
        ws = set(re.findall(r"[a-z0-9]+", (c[1].split("|", 1)[-1] + " " + " ".join(sorted((getattr(R, "ids", {}) or {}).get((c[0], c[1]), ()))[:6])).lower()))
        lab[c] = ws
    out = {}
    for op in R.drv_ops:
        if op in prev and (prev[op] or {}).get("status") in ("confirmed", "agent", "no_control"):
            out[op] = prev[op]; continue
        e = {"status": "todo", "cells": [], "rule": None, "how": None, "note": ""}
        if OPMAP_NONCONTROL.match(op):
            e.update(status="noncontrol", how="noncontrol_re")
            out[op] = e; continue
        for rx, rule in OPMAP_RULES:
            if rx.match(op):
                e.update(status="auto", rule=rule, how="generic_rule")
                break
        if ("*", "mech|" + op, "-") in set(cells):
            e["cells"].append(["*", "mech|" + op, "-"]); e.update(status="auto", how=(e["how"] or "") + "+drv_mech" if e["how"] else "drv_mech")
        ws = [w for w in re.split(r"[_\-\s]+", op.lower()) if len(w) >= 2 and w not in OPMAP_STOP and not re.fullmatch(r"v\d+|s\d+|p\d+|\d+", w)]
        if ws:
            full = [c for c in cells if set(ws) <= lab[c]]
            part = [c for c in cells if c not in full and lab[c] & set(ws) and len(ws) >= 1 and max(len(w) for w in set(ws) & lab[c]) >= 4]
            sug = (full + part)[:max_suggest]
            for c in sug:
                if list(c) not in e["cells"]:
                    e["cells"].append(list(c))
            if sug:
                e.update(status="auto", how=((e["how"] + "+") if e["how"] else "") + ("words_full" if full else "words_part"))
                e["n_more"] = max(0, len(full) + len(part) - max_suggest)
        out[op] = e
    return out


def write_fields_template(R, path, app=None):
    import time
    f = {}
    if os.path.exists(path):
        try:
            f = json.load(open(path, encoding="utf-8"))
        except Exception:
            f = {}
    prev = f.get("op_controls") or {}
    om = build_op_map(R, prev)
    f["op_controls"] = om
    pc = collections.Counter(c[0] for c in R.cells)
    f["derived_pages"] = {p_: n_ for p_, n_ in sorted(pc.items())}
    f.setdefault("page_alias", {})
    vc = f.setdefault("value_classes", {})
    for k_, v_ in (getattr(R, "value_classes", None) or {}).items():
        if k_ not in vc or (vc[k_] or {}).get("auto", True):
            vc[k_] = dict(v_, auto=True)
    f.setdefault("_op_controls_meta", {})
    f["_op_controls_meta"].update({"generated_by": "tools/explore/derive_cells.py " + VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "app": app,
                                   "n_ops": len(om), "status": dict(collections.Counter(e.get("status") for e in om.values())),
                                   "doc": "standards/GATES.md(Gate 1 复核说明)"})
    tmp = path + ".tmp"
    json.dump(f, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return f["_op_controls_meta"]


CELL_CAP = 300
HARD_CAP = 300


def hard_cap_of(app_dir):
    try:
        import cell_cap
        return int(cell_cap.effective(app_dir)["cap"] or HARD_CAP)
    except Exception:
        return HARD_CAP
SOFT_FULL_BELOW = 400
SOFT_TARGET = 270


def page_priority(R, scope=None):
    by_page = collections.Counter(c[0] for c in R.cells if c[0] != "*")
    pages = sorted(by_page)
    order = []
    if scope and scope.get("order"):
        idx = {UK.slug(UK.surface_to_page(p)): i for i, p in enumerate(scope["order"])}
        known = sorted((p for p in pages if UK.slug(p.split("@")[0]) in idx), key=lambda p: (idx[UK.slug(p.split("@")[0])], p))
        order = known
    rest = [p for p in pages if p not in set(order)]
    if rest:
        import precrawl_scope as PS
        T = templates(R.page_keys, 0.5)
        kinds = {p: {c[1].split("|")[0] for c in R.cells if c[0] == p} for p in rest}
        ranked, _u, _o = PS.select_pages(rest, lambda p: by_page[p], lambda p: T.get(p, p), lambda p: T.get(p, p),
                                         lambda p: by_page[p] + 5 * len(kinds[p]), float("inf"))
        order += ranked
    return order


def apply_hard_cap(R, cap=HARD_CAP, scope=None, must_pages=()):
    if len(R.cells) <= cap: return R
    if not hasattr(R, "cells_all") or R.capped is None: R.cells_all = list(R.cells)
    by_page = collections.Counter(c[0] for c in R.cells)
    ms = {UK.slug(x) for x in must_pages or ()}
    order = page_priority(R, scope)
    is_must = lambda p_: UK.slug(p_.split("@")[0]) in ms or UK.slug(p_) in ms
    floor = by_page.get("*", 0) + sum(by_page[p_] for p_ in order if is_must(p_) or (order and p_ == order[0]))
    if floor > cap:
        cp = dict(R.capped or {})
        cp.update({"cap": cap, "hard": True, "n_after": len(R.cells),
                   "unresolved": {"floor": floor, "top_page": order[0] if order else None, "top_page_cells": by_page[order[0]] if order else 0,
                                  "why": "整页剔到不了上限:最高优先级页 + '*' + must 页已 %d > %d;不剔页,页内按格裁剪(A3 复核记理由 cap)或申请人工批准上限例外" % (floor, cap)}})
        cp.setdefault("n_before", len(R.cells_all)); cp.setdefault("source", "post_derive"); cp.setdefault("out_pages", list(cp.get("out_pages") or []))
        R.capped = cp
        return R
    total = len(R.cells); dropped = []
    for p_ in reversed(order):
        if total <= cap: break
        if UK.slug(p_.split("@")[0]) in ms or UK.slug(p_) in ms: continue
        dropped.append(p_); total -= by_page[p_]
    ds = set(dropped)
    R.cells = [c for c in R.cells if c[0] not in ds]
    cp = dict(R.capped or {}); prev_out = list(cp.get("out_pages") or [])
    cp.update({"cap": cap, "hard": True, "n_after": len(R.cells), "out_pages": sorted(set(prev_out) | ds),
               "out_reason": dict({p_: (cp.get("out_reason") or {}).get(p_, "cap") for p_ in prev_out}, **{p_: "cap_post_derive" for p_ in dropped}),
               "dropped_post_derive": sorted(dropped), "sampled_pages": sorted({c[0] for c in R.cells if c[0] != "*"})})
    cp.setdefault("n_before", len(R.cells_all)); cp.setdefault("source", "post_derive")
    R.capped = cp
    return R


def apply_scope(R, scope):
    R.cells_all = list(R.cells)
    outs = {UK.slug(p_) for p_ in scope.get("out_pages") or []}
    out = sorted({c[0] for c in R.cells if c[0] != "*" and UK.slug(c[0].split("@")[0]) in outs})
    R.cells = [c for c in R.cells if c[0] not in set(out)]
    R.capped = {"cap": None, "source": "precrawl_scope", "n_before": len(R.cells_all), "n_after": len(R.cells),
                "sampled_pages": sorted({c[0] for c in R.cells if c[0] != "*"}), "out_pages": out, "out_reason": {p_: "cap" for p_ in out},
                "est_in": scope.get("est_in")}
    return R


def apply_cap(R, cap=CELL_CAP, must_pages=(), thr=0.5, seed=0):
    import hashlib
    R.cells_all = list(R.cells)
    if cap is None or len(R.cells) <= cap:
        R.capped = None
        return R
    by_page = collections.defaultdict(list)
    for c in R.cells:
        by_page[c[0]].append(c)
    common = by_page.pop("*", [])
    T = templates(R.page_keys, thr)
    tmpl = collections.defaultdict(list)
    for p_ in by_page:
        tmpl[T.get(p_, p_)].append(p_)
    ms = {UK.slug(x) for x in must_pages or ()}
    chosen, total = set(), len(common)
    for p_ in by_page:
        if UK.slug(p_.split("@")[0]) in ms or UK.slug(p_) in ms:
            chosen.add(p_); total += len(by_page[p_])
    order = lambda p_: hashlib.sha1(("%s|%s" % (seed, p_)).encode()).hexdigest()
    queues = {t: [p_ for p_ in sorted(ps, key=order) if p_ not in chosen] for t, ps in tmpl.items()}
    torder = sorted(queues, key=lambda t: (-sum(len(by_page[p_]) for p_ in tmpl[t]), t))
    progress = True
    while progress:
        progress = False
        for t in torder:
            q = queues[t]
            while q:
                p_ = q[0]
                if total + len(by_page[p_]) <= cap:
                    q.pop(0); chosen.add(p_); total += len(by_page[p_]); progress = True
                    break
                q.pop(0)
    out = sorted(p_ for p_ in by_page if p_ not in chosen)
    R.cells = sorted(common + [c for p_ in chosen for c in by_page[p_]])
    R.capped = {"cap": cap, "n_before": len(R.cells_all), "n_after": len(R.cells), "sampled_pages": sorted(chosen), "out_pages": out,
                "must_pages": sorted(must_pages or ()), "n_templates": len(tmpl),
                "templates_covered": len({T.get(p_, p_) for p_ in chosen}), "seed": seed}
    return R


def unit_map(R, fields=None, step_pages=()):
    out = {}
    for (p_, k_, v_) in R.cells:
        out[json.dumps([p_, k_, v_], ensure_ascii=False)] = UK.ctrl_units(p_, k_, v_, fields=fields, step_pages=step_pages)
    return out


def cells_doc(R, app=None, fields=None):
    """SCHEMAS §7.2 cells_a3.json"""
    import time
    um = unit_map(R, fields)
    return {"app": app, "version": VERSION, "units_version": UK.VERSION, "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            "cells": R.cells, "n_cells": len(R.cells), "units": um, "n_mapped": sum(1 for v in um.values() if v),
            "dropped": dict(R.dropped), "merged": dict(R.merged), "summary": R.summary(),
            "capped": R.capped, "value_classes": R.value_classes, "warn_select_over30": R.warn_select_over30,
            "drv_mech": R.drv_mech, "stateful": R.stateful, "state_pages": dict(R.state_pages), "patch": PATCH,
            "error_pages": dict(getattr(getattr(R, "data", None), "error_pages", None) or {})}


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--json", default=None)
    ap.add_argument("--show", type=int, default=30)
    ap.add_argument("--max-jsonl-mb", type=float, default=50)
    ap.add_argument("--fields", default=None, help="④ 把「驱动 op ↔ 爬虫控件」对照模板写进这个 fields.json(只更新 op_controls / derived_pages / page_alias / value_classes 键)")
    ap.add_argument("--cells-out", default=None, help="功能格清单 JSON(SCHEMAS §7.2),给 agent 复核 / 门1 / F 账本用")
    ap.add_argument("--cap", type=int, default=None, help="对照用:旧分层抽页到给定格数(缺省:爬前范围 + 有效硬上限 300 / 人工批准上限例外，见 hard_cap_of)")
    ap.add_argument("--must-pages", nargs="*", default=[], help="演示要用的页(必选进范围)")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    R = derive(a.src, max_jsonl_mb=a.max_jsonl_mb)
    ad = app_dir_of(a.src)
    sp = os.path.join(ad, "exploration", "precrawl_scope.json") if ad else None
    scope = json.load(open(sp, encoding="utf-8")) if sp and os.path.exists(sp) else None
    if a.cap is not None:
        apply_cap(R, a.cap or None, a.must_pages, seed=a.seed)
    else:
        apply_cap(R, None)
        if scope and not scope.get("full"):
            apply_scope(R, scope)
        apply_hard_cap(R, hard_cap_of(ad) if ad else HARD_CAP, scope, a.must_pages)
    fj = None
    if a.fields:
        R.fields_path = a.fields
        print("fields.json op_controls:", json.dumps(write_fields_template(R, a.fields, app=os.path.basename(app_dir_of(a.src) or a.src)), ensure_ascii=False))
        try:
            fj = json.load(open(a.fields, encoding="utf-8"))
        except Exception:
            fj = None
    elif app_dir_of(a.src) and os.path.exists(os.path.join(app_dir_of(a.src), "fields.json")):
        try:
            fj = json.load(open(os.path.join(app_dir_of(a.src), "fields.json"), encoding="utf-8"))
        except Exception:
            fj = None
    if a.cells_out:
        os.makedirs(os.path.dirname(os.path.abspath(a.cells_out)), exist_ok=True)
        doc = cells_doc(R, app=os.path.abspath(app_dir_of(a.src) or a.src), fields=fj)
        tmp = a.cells_out + ".tmp"
        json.dump(doc, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, a.cells_out)
        print("cells_a3:", a.cells_out, "n_cells=%d mapped=%d capped=%s warn_select_over30=%d" % (
            doc["n_cells"], doc["n_mapped"], bool(R.capped), len(R.warn_select_over30)))
    s = R.summary()
    print(json.dumps(s, ensure_ascii=False, indent=1))
    for c in R.cells[:a.show]:
        print("  ", c)
    sat = saturation(R)
    print(json.dumps({k: v for k, v in sat.items() if k != "new_units"}, ensure_ascii=False))
    if a.json:
        json.dump({"summary": s, "cells": R.cells, "saturation": sat}, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:])
