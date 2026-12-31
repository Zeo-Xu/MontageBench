# -*- coding: utf-8 -*-
ENTRIES = {
    "E1": "主导航/侧边栏每一项", "E2": "菜单栏每个菜单→每个项", "E3": "工具栏每个按钮", "E4": "每个对象行的右键菜单",
    "E5": "每个对象行 hover 出现的控件", "E6": "快捷键表逐条(官方全表)", "E7": "命令面板/快速添加框(输入词表)",
    "E8": "设置页每个 tab 每个控件", "E9": "拖放:每个可拖对象×每个放置区", "E10": "外部入口:URL scheme/文件关联/剪贴板/拖文件",
    "E11": "双击/长按每个对象行", "E12": "滚动到底(虚拟列表/折叠段)",
}
PRECONDS = {"P0": "空状态", "P1": "有≥3个对象", "P2": "每种次态各1个(自动从P1 fine_delta 生成)", "P3": "对象被选中(单/多)",
            "P4": "每个非默认视图", "P5": "每种 opened surface 开着"}
ACTIONS = ["click", "dblclick", "contextmenu", "hover", "keydown", "type", "drag", "scroll"]
KEYS = ["Enter", "Escape", "Delete", "Backspace", "Space", "Tab", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]

SHAPE_MATRIX = {   # shape → (active entries, active preconds)
    "object": (["E1", "E4", "E5", "E6", "E7", "E8", "E9", "E11", "E12"], ["P0", "P1", "P2", "P3", "P4", "P5"]),
    "file":   (["E2", "E3", "E4", "E6", "E10"], ["P1", "P3", "P4"]),
    "tool":   (["E3", "E8", "E7"], ["P0"]),
    "form":   (["E3", "E8", "E7"], ["P0"]),
    "hub":    (["E1"], ["P0"]),
    "site":   (["E1"], ["P0"]),
    "editor": (["E6", "E7", "E8"], ["P1"]),
    "game":   (["E6"], ["P1"]),
    "canvas": (["E6"], ["P1"]),
}
MIN_ACTIONS = {"E1": 3, "E2": 5, "E3": 3, "E4": 3, "E5": 2, "E6": 5, "E7": 3, "E8": 5, "E9": 1, "E10": 1, "E11": 1, "E12": 1}
MUST_HAVE_NEW = {"E4", "E5", "E7", "E9"}

ROW_ENTRIES = {"E4", "E5", "E9", "E11"}
def structural_na(E, P): return E in ROW_ENTRIES and P == "P0"

def expand(profile):
    cells = []; seen = set()
    for surf in profile.get("surfaces") or [{"name": "main", "shape": profile.get("shape", "object")}]:
        es, ps = SHAPE_MATRIX.get(surf.get("shape", "object"), SHAPE_MATRIX["object"])
        for e in es:
            for p in ps:
                k = (surf.get("name", "main"), e, p)
                if k not in seen: seen.add(k); cells.append(k)
    return cells

def cell_id(surface, e, p):
    return "%s__%s_%s" % (surface, e, p)
