#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_frames_typing.py — frames_check.is_typing_step:键入步识别从"只认 op 名"扩到"参数文本出现在步后快照"。离线、不读视频。"""
import os, sys
T = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(T)), "gates"))
sys.dont_write_bytecode = True
import frames_check as FC
R = []
def ck(n, got, want): R.append((n, got == want, got, want))
ck("默认规则: op 名带 add", FC.is_typing_step({"op": "add_items", "args": {}}), True)
ck("默认规则: op 名带 type", FC.is_typing_step({"op": "type_text", "args": {"text": "x"}}), True)
ck("新:question_title 文本出现在快照", FC.is_typing_step({"op": "question_title", "args": {"text": "Where should we send it?"}}, {"question_title": "Where should we send it?", "_t": 1}), True)
ck("新:set_ip 文本出现在快照", FC.is_typing_step({"op": "set_ip", "args": {"text": "198.51.100.42"}}, {"ipAddress": "198.51.100.42"}), True)
ck("新:文本没进快照 → 不是键入步", FC.is_typing_step({"op": "set_ip", "args": {"text": "203.0.113.1"}}, {"ipAddress": "198.51.100.1"}), False)
ck("新:$CLIP 不算", FC.is_typing_step({"op": "paste", "args": {"text": "$CLIP"}}, {"ipAddress": "$CLIP"}), False)
ck("新:只在元数据字段里出现不算", FC.is_typing_step({"op": "question_title", "args": {"text": "hello"}}, {"_debug": "hello", "question_title": None}), False)
ck("下拉取值(value)不算键入", FC.is_typing_step({"op": "select", "args": {"field": "maskBits", "value": "26"}}, {"maskBits": "26"}), False)
ck("单字符文本不算", FC.is_typing_step({"op": "network_class", "args": {"value": "B"}}, {"networkClass": "B"}), False)
bad = 0
for n, ok, g, w in R:
    if not ok: bad += 1
    print("%-4s %s%s" % ("ok" if ok else "FAIL", n, "" if ok else "  got=%r want=%r" % (g, w)))
print("test_frames_typing: %d/%d ok" % (len(R) - bad, len(R))); sys.exit(1 if bad else 0)
