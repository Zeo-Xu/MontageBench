"""cdp_fast.py — CDP driver acceleration helpers (in-page ready wait, fast write ops, preroll)."""
import json
import os
import time

READY_JS = r"""(async () => {
  const expected = EXPECTED; const sigf = () => { try { return SIG; } catch (e) { return null; } };
  const t0 = Date.now(); let prev = null, stable = 0;
  await new Promise(r => setTimeout(r, 300));
  while (Date.now() - t0 < TIMEOUT) {
    const s = {u: location.href, r: document.readyState, v: document.visibilityState, b: !!document.body && document.body.innerText.length > 20, x: sigf()};
    const ok = s.r === 'complete' && s.v === 'visible' && s.b && (!expected || s.u === expected);
    const k = JSON.stringify(s); stable = ok && k === prev ? stable + 1 : 0; prev = k;
    if (stable >= 2) return true;
    await new Promise(r => setTimeout(r, 250));
  }
  return false; })()"""

LOCATE_JS = r"""(() => {
  const e = document.querySelector(SEL); if (!e) throw Error('fast_locate: not found');
  e.scrollIntoView({block: 'nearest', inline: 'nearest'}); const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
  if (r.width < 2 || r.height < 2 || s.display === 'none' || s.visibility === 'hidden') throw Error('fast_locate: hidden');
  const o = ORIGIN;
  return {x: Math.round(o[0] + r.x + r.width / 2), y: Math.round(o[1] + r.y + r.height / 2), value: e.value ?? null,
          options: e.options ? [...e.options].map(x => x.text) : null, selected: e.selectedIndex ?? null};
})()"""

PREROLL_JS = r"""(() => { const f = document.querySelector(SEL); if (!f) return false;
  const y = Math.max(0, scrollY + f.getBoundingClientRect().top - 8); window.scrollTo({top: y, behavior: 'smooth'}); return y; })()"""

ORIGIN_JS = "[Math.max(0, screenX + Math.max(0, (outerWidth - innerWidth) / 2)), Math.max(0, screenY + Math.max(0, outerHeight - innerHeight))]"


class FastCDPMixin:
    READY_SIG_JS = "null"
    FAST_OPS = {}
    VERIFY_JS = {}
    PREROLL_SELECTOR = None
    FAST_ENV = "MONTAGE_FAST_OPS"  # Set to 0 to disable fast write ops

    def _eval_direct(self, js): raise NotImplementedError("CDP Runtime.evaluate channel required")
    def _input_cmds(self, cmds): raise NotImplementedError("UI input command channel required")

    def screen_origin(self):
        o = getattr(self, "_origin", None)
        if o is None: o = self._origin = self._eval_fast(ORIGIN_JS)
        return o

    def _eval_fast(self, js):
        return self._eval_direct(js)

    def wait_ready_inpage(self, expected=None, timeout_ms=16000):
        try:
            return self._eval_fast(READY_JS.replace("EXPECTED", json.dumps(expected)).replace("SIG", self.READY_SIG_JS or "null")
                                   .replace("TIMEOUT", str(int(timeout_ms)))) is True
        except Exception:
            return False

    def fast_locate(self, sel):
        return self._eval_fast(LOCATE_JS.replace("SEL", json.dumps(sel)).replace("ORIGIN", json.dumps(self.screen_origin())))

    def try_fast(self, op, args):
        spec = self.FAST_OPS.get(op)
        if not spec or os.environ.get(self.FAST_ENV, "1") == "0": return False
        kind, sel, key = (list(spec) + [None, None])[:3]
        val = (args or {}).get(key) if key else None
        if isinstance(val, str) and "$CLIP" in val: return False
        try:
            c = self.fast_locate(sel)
            if kind == "type":
                text = str(val or "")
                if not text or "\t" in text or "\n" in text: return False
                self._input_cmds([["glideto", c["x"], c["y"]], ["click", c["x"], c["y"]], ["hotkey", "ctrl+a"], ["key", "delete"], ["text", text]])
                if self._eval_fast("(document.querySelector(%s)||{}).value" % json.dumps(sel)) != text: return False
            elif kind == "select":
                opts = c.get("options") or []
                if str(val) not in opts: return False
                idx = opts.index(str(val))
                self._input_cmds([["glideto", c["x"], c["y"]], ["click", c["x"], c["y"]], ["sleep", 550], ["key", "home"]] + [["key", "down"]] * idx + [["key", "enter"]])
            elif kind == "click":
                self._input_cmds([["glideto", c["x"], c["y"]], ["click", c["x"], c["y"]]])
            else:
                return False
            self.wait_ready_inpage()
            if kind == "select" and self._eval_fast("(document.querySelector(%s)||{}).selectedIndex" % json.dumps(sel)) != idx: return False
            if op in self.VERIFY_JS and self._eval_fast(self.VERIFY_JS[op]) is not True: return False
            return True
        except Exception:
            return False

    def preroll(self):
        if not self.PREROLL_SELECTOR: return False
        try:
            time.sleep(0.4); r = self._eval_fast(PREROLL_JS.replace("SEL", json.dumps(self.PREROLL_SELECTOR))); time.sleep(0.8)
            return r is not False
        except Exception:
            return False
