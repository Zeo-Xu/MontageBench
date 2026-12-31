# -*- coding: utf-8 -*-
"""kernel/cdp_js.py — Clean, 100% generic W3C DOM / Shadow DOM / iframe / ARIA / SVG
read-only JavaScript kernel for CdpBackend (zero app-private or framework-specific classes).

All coordinates are in top-level viewport CSS pixels.
"""
from __future__ import annotations

COMMON = r"""
const TOPW = (() => { try { return window.top.document ? window.top : window; } catch (_) { return window; } })();
const normWs = (s) => String(s == null ? '' : s).replace(/\s+/g, ' ').trim();
const inter = (a, b) => {
  const l = Math.max(a[0], b[0]), t = Math.max(a[1], b[1]), r = Math.min(a[2], b[2]), bt = Math.min(a[3], b[3]);
  return (r - l > 0 && bt - t > 0) ? [l, t, r, bt] : null;
};
const parentOf = (n) => n && n.parentNode ? (n.parentNode.nodeType === 11 && n.parentNode.host ? n.parentNode.host : n.parentNode) : null;
const ccontains = (a, b) => { for (let n = b; n; n = parentOf(n)) { if (n === a) return true; } return false; };
const visCheck = (e) => {
  if (!e || e.nodeType !== 1 || !e.isConnected) return false;
  try {
    if (e.checkVisibility) {
      if (!e.checkVisibility({checkOpacity: true, checkVisibilityCSS: true, opacityProperty: true, visibilityProperty: true})) return false;
    }
  } catch (_) {}
  for (let n = e; n && n.nodeType === 1; n = parentOf(n)) {
    let cs; try { cs = getComputedStyle(n); } catch (_) { break; }
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.visibility === 'collapse' || parseFloat(cs.opacity) === 0) return false;
    if (cs.contentVisibility === 'hidden') return false;
  }
  return true;
};
const clearColor = (v) => !v || v === 'transparent' || /^rgba\([^)]*,\s*0(\.0+)?\)$/.test(v);
const isTransparentOverlay = (h) => {
  if (!h || h.nodeType !== 1) return false;
  let cs; try { cs = getComputedStyle(h); } catch (_) { return false; }
  if (parseFloat(cs.opacity) === 0) return true;
  if (/^(IMG|SVG|CANVAS|VIDEO|IFRAME|FRAME|EMBED|OBJECT|INPUT|TEXTAREA|SELECT)$/.test(h.tagName || '')) return false;
  if (!clearColor(cs.backgroundColor) || cs.backgroundImage !== 'none') return false;
  if (cs.boxShadow !== 'none') return false;
  for (const c of h.childNodes) { if (c.nodeType === 3 && c.data.trim()) return false; }
  return true;
};
function frameChain(el) {
  let w = el.ownerDocument.defaultView, dx = 0, dy = 0, chain = [];
  let clip = [0, 0, TOPW.innerWidth, TOPW.innerHeight];
  while (w && w !== TOPW) {
    let fe; try { fe = w.frameElement; } catch (_) { break; }
    if (!fe) break;
    const r = fe.getBoundingClientRect();
    const cs = w.parent.getComputedStyle(fe);
    const px = (v) => parseFloat(v) || 0;
    const ox = r.left + px(cs.borderLeftWidth) + px(cs.paddingLeft);
    const oy = r.top + px(cs.borderTopWidth) + px(cs.paddingTop);
    chain.unshift({fe, ox, oy});
    dx += ox; dy += oy;
    w = w.parent;
  }
  return {dx, dy, clip, chain};
}
function ancClip(el) {
  let c = null;
  for (let n = parentOf(el); n && n.nodeType === 1; n = parentOf(n)) {
    let cs; try { cs = getComputedStyle(n); } catch (_) { break; }
    if (cs.display === 'contents') continue;
    if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible') {
      const r = n.getBoundingClientRect();
      const b = [r.left, r.top, r.right, r.bottom];
      c = c ? (inter(c, b) || [0, 0, 0, 0]) : b;
    }
  }
  return c;
}
function hitPointOk(el, fc, pt, transparent) {
  let x = pt[0], y = pt[1], doc = TOPW.document;
  for (const c of fc.chain) {
    let h; try { h = doc.elementFromPoint(x, y); } catch (_) { return false; }
    if (h !== c.fe && !ccontains(c.fe, h)) return false;
    x -= c.ox; y -= c.oy; doc = c.fe.contentDocument;
    if (!doc) return false;
  }
  let stack; try { stack = doc.elementsFromPoint(x, y); } catch (_) { return true; }
  for (const h of stack) {
    if (h === el || ccontains(el, h) || ccontains(h, el)) return true;
    if (transparent && isTransparentOverlay(h)) continue;
    return false;
  }
  return false;
}
function implicitRole(el) {
  const r = (el.getAttribute && el.getAttribute('role') || '').trim().toLowerCase();
  if (r) return r.split(/\s+/)[0];
  const tag = (el.tagName || '').toUpperCase();
  const tp = String(el.type || '').toLowerCase();
  if (tag === 'BUTTON') return 'button';
  if (tag === 'A' && el.hasAttribute('href')) return 'link';
  if (tag === 'TEXTAREA') return 'textbox';
  if (tag === 'SELECT') return el.multiple ? 'listbox' : 'combobox';
  if (tag === 'OPTION') return 'option';
  if (tag === 'UL' || tag === 'OL') return 'list';
  if (tag === 'LI') return 'listitem';
  if (tag === 'TABLE') return 'table';
  if (tag === 'TR') return 'row';
  if (tag === 'TD') return 'cell';
  if (tag === 'TH') return 'columnheader';
  if (tag === 'DIALOG') return 'dialog';
  if (tag === 'NAV') return 'navigation';
  if (tag === 'MAIN') return 'main';
  if (tag === 'FORM') return 'form';
  if (tag === 'IMG') return 'img';
  if (tag === 'CANVAS') return 'canvas';
  if (/^H[1-6]$/.test(tag)) return 'heading';
  if (tag === 'INPUT') {
    if (tp === 'checkbox') return 'checkbox';
    if (tp === 'radio') return 'radio';
    if (tp === 'range') return 'slider';
    if (tp === 'number') return 'spinbutton';
    if (tp === 'search') return 'searchbox';
    if (tp === 'button' || tp === 'submit' || tp === 'reset') return 'button';
    return 'textbox';
  }
  return '';
}
function accessibleName(el) {
  if (!el || el.nodeType !== 1) return '';
  const al = el.getAttribute('aria-label');
  if (al && al.trim()) return normWs(al);
  const alb = el.getAttribute('aria-labelledby');
  if (alb) {
    const parts = alb.split(/\s+/).map(id => {
      const ref = el.ownerDocument.getElementById(id);
      return ref ? normWs(ref.innerText || ref.textContent) : '';
    }).filter(Boolean);
    if (parts.length) return parts.join(' ');
  }
  if (el.labels && el.labels.length) {
    const txt = Array.from(el.labels).map(l => normWs(l.innerText || l.textContent)).filter(Boolean).join(' ');
    if (txt) return txt;
  }
  if (el.tagName === 'IMG' && el.alt) return normWs(el.alt);
  if (el.tagName === 'INPUT' && (el.type === 'button' || el.type === 'submit' || el.type === 'reset') && el.value) return normWs(el.value);
  return normWs(typeof el.innerText === 'string' ? el.innerText : el.textContent);
}
function elementGeometryInfo(el, transparent) {
  if (!el || !el.isConnected) return {connected: false, visible: false, clipped: false, occluded: true, visible_fraction: 0, raw_box: [0,0,0,0], visible_box: [0,0,0,0]};
  if (!visCheck(el)) return {connected: true, visible: false, clipped: false, occluded: false, visible_fraction: 0, raw_box: [0,0,0,0], visible_box: [0,0,0,0]};
  const fc = frameChain(el);
  const r = el.getBoundingClientRect();
  if (r.width < 1 || r.height < 1) return {connected: true, visible: false, clipped: true, occluded: false, visible_fraction: 0, raw_box: [r.left+fc.dx, r.top+fc.dy, r.width, r.height], visible_box: [0,0,0,0]};
  const rawRect = [r.left + fc.dx, r.top + fc.dy, r.right + fc.dx, r.bottom + fc.dy];
  let vb = inter(rawRect, fc.clip);
  const ac = ancClip(el);
  if (vb && ac) vb = inter(vb, [ac[0] + fc.dx, ac[1] + fc.dy, ac[2] + fc.dx, ac[3] + fc.dy]);
  if (!vb) return {connected: true, visible: false, clipped: true, occluded: false, visible_fraction: 0, raw_box: [rawRect[0], rawRect[1], r.width, r.height], visible_box: [0,0,0,0]};
  const rawArea = Math.max(1e-6, r.width * r.height);
  const visW = vb[2] - vb[0], visH = vb[3] - vb[1];
  const frac = Math.max(0, Math.min(1, (visW * visH) / rawArea));
  const clipped = frac < 0.99;
  const spots = [[0.5,0.5],[0.25,0.5],[0.75,0.5],[0.5,0.25],[0.5,0.75],[0.15,0.15],[0.85,0.85]];
  let hit = false;
  for (const s of spots) {
    if (hitPointOk(el, fc, [vb[0] + visW * s[0], vb[1] + visH * s[1]], transparent)) { hit = true; break; }
  }
  return {
    connected: true,
    visible: hit && visW >= 1 && visH >= 1,
    clipped,
    occluded: !hit,
    visible_fraction: hit ? frac : 0,
    raw_box: [rawRect[0], rawRect[1], r.width, r.height],
    visible_box: [vb[0], vb[1], visW, visH]
  };
}
function walkRoots(root, fn) {
  const stack = [root];
  const seen = new Set();
  while (stack.length) {
    const cur = stack.pop();
    if (!cur || seen.has(cur)) continue;
    seen.add(cur);
    fn(cur);
    const els = cur.querySelectorAll ? cur.querySelectorAll('*') : [];
    for (const el of els) {
      if (el.shadowRoot) stack.push(el.shadowRoot);
      if ((el.tagName === 'IFRAME' || el.tagName === 'FRAME')) {
        try { if (el.contentDocument) stack.push(el.contentDocument); } catch (_) {}
      }
    }
  }
}
"""

VIEWPORT = r"""(() => ({
  vis: document.visibilityState,
  focus: document.hasFocus(),
  ready: document.readyState,
  url: location.href,
  title: document.title,
  w: window.innerWidth,
  h: window.innerHeight,
  dpr: window.devicePixelRatio || 1
}))()"""

QUERY_REPLICA = "function(logicalId, transparent) {" + COMMON + r"""
  const root = this === window ? document : this;
  const out = [];
  const seen = new Set();
  const esc = (typeof CSS !== 'undefined' && CSS.escape) ? CSS.escape(logicalId) : logicalId.replace(/(["\\])/g, '\\$1');
  const sel = '[data-testid~="' + esc + '"]';
  walkRoots(root, (scope) => {
    if (scope.nodeType === 1 && scope.matches && scope.matches(sel) && !seen.has(scope)) {
      seen.add(scope);
      if (elementGeometryInfo(scope, transparent).visible) out.push(scope);
    }
    if (scope.querySelectorAll) {
      for (const el of scope.querySelectorAll(sel)) {
        if (!seen.has(el)) {
          seen.add(el);
          if (elementGeometryInfo(el, transparent).visible) out.push(el);
        }
      }
    }
  });
  return out;
}"""

QUERY_ORIG_CHAIN = "function(segs, transparent) {" + COMMON + r"""
  const matchOp = (op, want, got) => {
    const g = normWs(got), w = normWs(want);
    if (op === '=') return g === w;
    if (op === '!=') return g !== w;
    if (op === '~=') return g.includes(w);
    if (op === '^=') return g.startsWith(w);
    if (op === '$=') return g.endsWith(w);
    if (op === '/=') return new RegExp(want, 'u').test(String(got || ''));
    return false;
  };
  let cur = [this === window ? document : this];
  for (const seg of segs) {
    const next = [];
    const seen = new Set();
    const pushEl = (el) => { if (el && !seen.has(el)) { seen.add(el); next.push(el); } };
    for (const root of cur) {
      if (seg.kind === 'css') {
        walkRoots(root, (scope) => {
          if (scope.querySelectorAll) {
            for (const el of scope.querySelectorAll(seg.selector)) pushEl(el);
          }
        });
      } else if (seg.kind === 'role') {
        walkRoots(root, (scope) => {
          if (scope.querySelectorAll) {
            for (const el of scope.querySelectorAll('*')) {
              if (implicitRole(el) !== seg.role) continue;
              if (seg.role_name !== null && normWs(accessibleName(el)) !== normWs(seg.role_name)) continue;
              pushEl(el);
            }
          }
        });
      } else if (seg.kind === 'text_re') {
        const rx = new RegExp(seg.pattern, 'u');
        walkRoots(root, (scope) => {
          if (scope.querySelectorAll) {
            for (const el of scope.querySelectorAll('*')) {
              const txt = typeof el.innerText === 'string' ? el.innerText : (el.textContent || '');
              if (rx.test(txt)) pushEl(el);
            }
          }
        });
      } else if (seg.kind === 'text_frag') {
        // Resolve the narrowest visible element(s) containing the exact text fragment
        const cands = [];
        const candSet = new Set();
        const addCand = (el) => {
          if (!el || el.nodeType !== 1 || candSet.has(el)) return;
          const txt = typeof el.innerText === 'string' ? el.innerText : (el.textContent || '');
          if (txt.includes(seg.text_frag) && elementGeometryInfo(el, transparent).visible) {
            candSet.add(el);
            cands.push(el);
          }
        };
        walkRoots(root, (scope) => {
          if (scope.nodeType === 1) addCand(scope);
          if (scope.querySelectorAll) {
            for (const el of scope.querySelectorAll('*')) addCand(el);
          }
        });
        for (const el of cands) {
          let hasMatchingChild = false;
          for (const other of cands) {
            if (other !== el && el.contains(other)) {
              hasMatchingChild = true;
              break;
            }
          }
          if (!hasMatchingChild) pushEl(el);
        }
      }
    }
    let filtered = next.filter(el => {
      if (seg.text_filters && seg.text_filters.length) {
        const txt = typeof el.innerText === 'string' ? el.innerText : (el.textContent || '');
        for (const tf of seg.text_filters) {
          if (!matchOp(tf[0], tf[1], txt)) return false;
        }
      }
      return true;
    });
    if (seg.nth !== null && seg.nth !== undefined) {
      filtered = (seg.nth >= 0 && seg.nth < filtered.length) ? [filtered[seg.nth]] : [];
    }
    cur = filtered;
  }
  return cur.filter(el => elementGeometryInfo(el, transparent).visible);
}"""

GEOMETRY_INFO = "function(transparent) {" + COMMON + r"""
  return elementGeometryInfo(this, !!transparent);
}"""

SANDBOXED_EVAL = r"""function(fnSource, evalArgs) {
  const target = this;
  const records = [];
  const doc = target.ownerDocument || document;
  const obs = new MutationObserver((muts) => { for (const m of muts) records.push(m.type); });
  const obsOpts = {subtree: true, childList: true, attributes: true, characterData: true};
  obs.observe(doc.documentElement || doc, obsOpts);
  const rootNode = (typeof target.getRootNode === 'function') ? target.getRootNode() : null;
  if (rootNode && rootNode !== doc && rootNode !== doc.documentElement) {
    try { obs.observe(rootNode, obsOpts); } catch (_) {}
  }
  let out;
  try {
    const runner = new Function(
      'window', 'document', 'globalThis', 'self', 'top', 'parent', 'frames',
      'fetch', 'XMLHttpRequest', 'WebSocket', 'localStorage', 'sessionStorage',
      'eval', 'Function', '__fnArgs',
      '"use strict"; return (' + fnSource + ').apply(this, __fnArgs);'
    );
    out = runner.call(
      target,
      undefined, undefined, undefined, undefined, undefined, undefined, undefined,
      undefined, undefined, undefined, undefined, undefined,
      undefined, undefined, evalArgs || []
    );
  } finally {
    const pending = obs.takeRecords();
    obs.disconnect();
    for (const m of pending) records.push(m.type);
  }
  if (records.length > 0) {
    return {__idloc_mutation__: true, count: records.length};
  }
  return {__idloc_mutation__: false, value: out};
}"""

READ_TEXT = "function() {" + COMMON + r"""
  const t = (this.tagName || '').toUpperCase();
  if (t === 'INPUT' || t === 'TEXTAREA') return String(this.value || '');
  return String(typeof this.innerText === 'string' ? this.innerText : (this.textContent || ''));
}"""

READ_VALUE = r"""function() {
  if (this.value !== undefined && this.value !== null) return String(this.value);
  const av = this.getAttribute && this.getAttribute('aria-valuenow');
  if (av !== null) return String(av);
  return String(typeof this.innerText === 'string' ? this.innerText : (this.textContent || ''));
}"""

READ_RANGE = r"""function() {
  const num = (v, d) => { const n = parseFloat(v); return isNaN(n) ? d : n; };
  if (this.tagName === 'INPUT') {
    return {value: num(this.value, 0), min: num(this.min, 0), max: num(this.max, 100)};
  }
  return {
    value: num(this.getAttribute('aria-valuenow'), 0),
    min: num(this.getAttribute('aria-valuemin'), 0),
    max: num(this.getAttribute('aria-valuemax'), 100)
  };
}"""

READ_COLOR = r"""function() {
  if (this.tagName === 'INPUT' && String(this.type).toLowerCase() === 'color') return String(this.value || '');
  const cs = getComputedStyle(this);
  const bg = cs.backgroundColor;
  if (bg && bg !== 'transparent' && !/^rgba\([^)]*,\s*0(\.0+)?\)$/.test(bg)) return bg;
  return cs.color || '';
}"""

STATE_BINARY = r"""function(kind) {
  const e = this;
  const at = (n) => e.getAttribute ? e.getAttribute(n) : null;
  const role = (at('role') || '').trim().toLowerCase();
  if (kind === 'checked') {
    if (e.tagName === 'INPUT' && (e.type === 'checkbox' || e.type === 'radio')) {
      return e.indeterminate ? null : !!e.checked;
    }
    const ac = at('aria-checked');
    if (ac !== null) return ac === 'mixed' ? null : ac === 'true';
    if (role === 'radio') {
      const asel = at('aria-selected');
      if (asel !== null) return asel === 'true';
    }
    const ap = at('aria-pressed');
    if (ap !== null) return ap === 'mixed' ? null : ap === 'true';
    return null;
  }
  if (kind === 'selected') {
    if (e.tagName === 'OPTION') return !!e.selected;
    const asel = at('aria-selected');
    if (asel !== null) return asel === 'true';
    const cur = at('aria-current');
    if (cur !== null && cur !== '') return cur !== 'false';
    const ap = at('aria-pressed');
    if (ap !== null) return ap === 'mixed' ? null : ap === 'true';
    if (role === 'radio' || (e.tagName === 'INPUT' && String(e.type || '').toLowerCase() === 'radio')) {
      const ac = at('aria-checked');
      if (ac !== null) return ac === 'mixed' ? null : ac === 'true';
      if (e.tagName === 'INPUT') return !!e.checked;
    }
    const ds = at('data-selected');
    if (ds !== null) return ds === 'true' || ds === '1';
    const da = at('data-active');
    if (da !== null) return da === 'true' || da === '1';
    const dst = (at('data-state') || '').trim().toLowerCase();
    if (dst === 'active' || dst === 'on' || dst === 'selected') return true;
    if (dst === 'inactive' || dst === 'off' || dst === 'unselected') return false;
    return null;
  }
  if (kind === 'expanded') {
    const ax = at('aria-expanded');
    if (ax !== null) return ax === 'true';
    if (e.tagName === 'DETAILS') return !!e.open;
    if (e.tagName === 'SUMMARY' && e.parentElement && e.parentElement.tagName === 'DETAILS') return !!e.parentElement.open;
    return null;
  }
  if (kind === 'enabled') {
    try { if (e.matches(':disabled')) return false; } catch (_) {}
    for (let n = e; n && n.nodeType === 1; n = n.parentElement) {
      const ad = n.getAttribute('aria-disabled');
      if (ad !== null) return ad !== 'true';
    }
    return true;
  }
  return null;
}"""

STATE_ENUM = r"""function() {
  const e = this;
  if (!e.getAttribute) return null;
  for (const attr of ['aria-sort', 'aria-valuetext', 'aria-current', 'aria-live']) {
    const v = e.getAttribute(attr);
    if (v !== null && v !== '') return String(v);
  }
  return null;
}"""

ORIG_STATE_EVAL = "function(expr) {" + COMMON + r"""
  const evalPred = (el, p) => {
    let v = false;
    if (p.kind === 'native') {
      if (el.tagName === 'INPUT' && (el.type === 'checkbox' || el.type === 'radio')) v = !!el.checked;
      else if (el.tagName === 'OPTION') v = !!el.selected;
      else return null;
    } else if (p.kind === 'class') {
      v = !!(el.classList && el.classList.contains(p.name));
    } else if (p.kind === 'attr') {
      const got = el.getAttribute ? el.getAttribute(p.name) : null;
      if (p.op === '^=') v = got !== null && got.startsWith(p.value);
      else if (p.op === '~=') v = got !== null && got.includes(p.value);
      else v = got !== null && (p.values && p.values.length ? p.values.includes(got) : got === p.value);
    } else if (p.kind === 'style') {
      const got = String(getComputedStyle(el).getPropertyValue(p.name) || '').trim();
      if (p.op === '<' || p.op === '<=' || p.op === '>' || p.op === '>=') {
        const a = parseFloat(got), b = parseFloat(p.value);
        v = !(isNaN(a) || isNaN(b)) && (p.op === '<' ? a < b : p.op === '<=' ? a <= b : p.op === '>' ? a > b : a >= b);
      } else if (p.op === '~=') v = got.includes(p.value);
      else v = got === p.value;
    } else if (p.kind === 'text') {
      const raw = typeof el.innerText === 'string' ? el.innerText : (el.textContent || '');
      const got = normWs(raw), w = normWs(p.value);
      if (p.op === '=') v = got === w;
      else if (p.op === '~=') v = got.includes(w);
      else if (p.op === '^=') v = got.startsWith(w);
      else if (p.op === '$=') v = got.endsWith(w);
      else if (p.op === '/=') v = new RegExp(p.value, 'u').test(raw);
    } else {
      return null;
    }
    return p.neg ? !v : v;
  };
  for (const p of (expr.predicates || [])) {
    const r = evalPred(this, p);
    if (r === null) return null;
    if (!r) return false;
  }
  return true;
}"""

ORIG_ENUM_EVAL = "function(branches) { const evalOne = " + ORIG_STATE_EVAL + r""";
  for (const b of branches) {
    const r = evalOne.call(this, b.expr);
    if (r === true) return b.label;
  }
  return null;
}"""

HAS_FOCUS = "function() {" + COMMON + r"""
  let a = document.activeElement;
  while (a && (a.tagName === 'IFRAME' || a.tagName === 'FRAME')) {
    try { a = a.contentDocument.activeElement; } catch (_) { break; }
  }
  while (a && a.shadowRoot && a.shadowRoot.activeElement) a = a.shadowRoot.activeElement;
  return !!a && (a === this || ccontains(this, a));
}"""

TEXT_STYLE = r"""function() {
  const cs = getComputedStyle(this);
  const fw = parseInt(cs.fontWeight, 10);
  return {
    bold: cs.fontWeight === 'bold' || (!isNaN(fw) && fw >= 600),
    italic: cs.fontStyle === 'italic' || cs.fontStyle === 'oblique',
    underline: String(cs.textDecorationLine || cs.textDecoration || '').includes('underline'),
    line_through: String(cs.textDecorationLine || cs.textDecoration || '').includes('line-through'),
    font_size: cs.fontSize || '',
    color: cs.color || ''
  };
}"""

CARET_STATE = r"""function() {
  if (this.tagName === 'INPUT' || this.tagName === 'TEXTAREA') {
    return {
      start: this.selectionStart,
      end: this.selectionEnd,
      collapsed: this.selectionStart === this.selectionEnd,
      selected_text: String(this.value || '').slice(this.selectionStart || 0, this.selectionEnd || 0)
    };
  }
  const sel = (this.ownerDocument.defaultView || window).getSelection();
  if (!sel || sel.rangeCount === 0) return {start: null, end: null, collapsed: true, selected_text: ''};
  return {start: sel.anchorOffset, end: sel.focusOffset, collapsed: sel.isCollapsed, selected_text: String(sel.toString() || '')};
}"""

CHAR_BEFORE_CARET = r"""function() {
  if (this.tagName === 'INPUT' || this.tagName === 'TEXTAREA') {
    const pos = this.selectionStart || 0;
    return pos > 0 ? String(this.value || '')[pos - 1] : '';
  }
  const sel = (this.ownerDocument.defaultView || window).getSelection();
  if (!sel || sel.rangeCount === 0) return '';
  const r = sel.getRangeAt(0);
  const node = r.startContainer, off = r.startOffset;
  if (node && node.nodeType === 3 && off > 0) return String(node.data || '')[off - 1];
  return '';
}"""

COMBOBOX_SELECTION = "function() {" + COMMON + r"""
  if (this.tagName === 'SELECT') {
    const opt = this.options && this.selectedIndex >= 0 ? this.options[this.selectedIndex] : null;
    return opt ? normWs(opt.textContent) : '';
  }
  if (this.value !== undefined && this.value !== null && String(this.value).trim()) return String(this.value);
  return normWs(typeof this.innerText === 'string' ? this.innerText : this.textContent);
}"""

READ_VISIBLE_DOCUMENT = "function() {" + COMMON + r"""
  return String(typeof this.innerText === 'string' ? this.innerText : (this.textContent || ''));
}"""

READ_TEXT_BLOCKS = "function() {" + COMMON + r"""
  const raw = typeof this.innerText === 'string' ? this.innerText : (this.textContent || '');
  return raw.split(/\n+/).map(s => s.trim()).filter(Boolean);
}"""

READ_LEAVES = "function() {" + COMMON + r"""
  const out = [];
  const tw = document.createTreeWalker(this, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = tw.nextNode())) {
    const t = normWs(n.data);
    if (!t) continue;
    const p = n.parentElement;
    if (p && visCheck(p)) out.push(t);
  }
  return out;
}"""

READ_FORM_CONTROLS = "function() {" + COMMON + r"""
  const out = [];
  for (const el of this.querySelectorAll('input,textarea,select,button,[role="textbox"],[role="checkbox"],[role="switch"],[role="combobox"]')) {
    if (!visCheck(el)) continue;
    out.push({
      role: implicitRole(el),
      name: accessibleName(el),
      value: el.value !== undefined ? String(el.value) : normWs(el.innerText || el.textContent)
    });
  }
  return out;
}"""

TREE_STATE = "function() {" + COMMON + r"""
  const raw = Array.from(this.querySelectorAll('[role="treeitem"], li'));
  const uniq = [];
  const seen = new Set();
  const pCnt = new Map();
  for (const el of raw) {
    if (seen.has(el) || !visCheck(el)) continue;
    seen.add(el);
    uniq.push(el);
    if (el.parentElement) pCnt.set(el.parentElement, (pCnt.get(el.parentElement) || 0) + 1);
  }
  const out = [];
  for (const el of uniq) {
    let anc = 0;
    for (const other of uniq) {
      if (other === el) continue;
      const direct = other.contains(el);
      const branchWrap = !direct && other.parentElement && other.parentElement !== el.parentElement
        && pCnt.get(other.parentElement) === 1 && other.parentElement.contains(el);
      if (direct || branchWrap) anc++;
    }
    let level = 1 + anc;
    if (anc === 0) {
      const al = parseInt(el.getAttribute('aria-level') || '', 10);
      if (Number.isInteger(al) && al >= 1) level = al;
    }
    out.push({
      name: accessibleName(el),
      expanded: el.getAttribute('aria-expanded') === null ? null : el.getAttribute('aria-expanded') === 'true',
      selected: el.getAttribute('aria-selected') === null ? null : el.getAttribute('aria-selected') === 'true',
      level
    });
  }
  return out;
}"""

SCROLL_STATE = r"""function() {
  const maxY = Math.max(0, this.scrollHeight - this.clientHeight);
  const maxX = Math.max(0, this.scrollWidth - this.clientWidth);
  return {
    x_ratio: maxX > 0 ? Math.max(0, Math.min(1, this.scrollLeft / maxX)) : 0,
    y_ratio: maxY > 0 ? Math.max(0, Math.min(1, this.scrollTop / maxY)) : 0
  };
}"""

CANVAS_TEXT_BOXES = "function() {" + COMMON + r"""
  const box = this.getBoundingClientRect();
  const w = Math.max(1e-6, box.width), h = Math.max(1e-6, box.height);
  const out = [];
  for (const el of this.querySelectorAll('svg text, svg tspan, [role="img"], span, div, p')) {
    if (el.children.length > 0 && el.tagName.toLowerCase() !== 'text') continue;
    if (!visCheck(el)) continue;
    const t = normWs(el.textContent);
    if (!t) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    out.push({
      text: t,
      rx: Math.max(0, Math.min(1, (r.left + r.width / 2 - box.left) / w)),
      ry: Math.max(0, Math.min(1, (r.top + r.height / 2 - box.top) / h))
    });
  }
  return out;
}"""

FREE_SPOT = "function() {" + COMMON + r"""
  const box = this.getBoundingClientRect();
  const w = Math.max(1, box.width), h = Math.max(1, box.height);
  const obs = [];
  for (const el of this.querySelectorAll('*')) {
    if (el === this || !visCheck(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width >= 4 && r.height >= 4 && r.width < w * 0.9 && r.height < h * 0.9) obs.push(r);
  }
  for (let gx = 1; gx <= 9; gx++) {
    for (let gy = 1; gy <= 9; gy++) {
      const rx = gx / 10, ry = gy / 10;
      const px = box.left + w * rx, py = box.top + h * ry;
      const hit = obs.some(r => px >= r.left - 4 && px <= r.right + 4 && py >= r.top - 4 && py <= r.bottom + 4);
      if (!hit) return [rx, ry];
    }
  }
  // Pass 2 fallback: pick a hit-tested point inside this container avoiding all interactive descendants
  const doc = this.ownerDocument || document;
  const INTERACTIVE = 'a,button,input,textarea,select,option,[role="button"],[role="link"],[role="textbox"],[role="checkbox"],[role="radio"],[role="switch"],[role="menuitem"],[role="tab"],[contenteditable="true"],[contenteditable=""]';
  for (let gx = 1; gx <= 9; gx++) {
    for (let gy = 1; gy <= 9; gy++) {
      const rx = gx / 10, ry = gy / 10;
      const px = box.left + w * rx, py = box.top + h * ry;
      const hit = doc.elementFromPoint(px, py);
      if (!hit || (hit !== this && !this.contains(hit))) continue;
      let bad = false;
      for (let e = hit; e && e !== this; e = e.parentElement) {
        if (e.matches && e.matches(INTERACTIVE)) { bad = true; break; }
      }
      if (!bad) return [rx, ry];
    }
  }
  return [0.5, 0.5];
}"""

LINE_GEOMETRY = r"""function() {
  const r = this.getBoundingClientRect();
  const tag = (this.tagName || '').toLowerCase();
  const base = {tag, width: r.width, height: r.height};
  if (tag === 'line') {
    base.x1 = parseFloat(this.getAttribute('x1') || '0');
    base.y1 = parseFloat(this.getAttribute('y1') || '0');
    base.x2 = parseFloat(this.getAttribute('x2') || '0');
    base.y2 = parseFloat(this.getAttribute('y2') || '0');
  } else if (tag === 'path' && this.getTotalLength) {
    const len = this.getTotalLength();
    const p0 = this.getPointAtLength(0), p1 = this.getPointAtLength(len);
    base.length = len;
    base.start = [p0.x, p0.y];
    base.end = [p1.x, p1.y];
  }
  base.marker_start = this.getAttribute('marker-start') || '';
  base.marker_end = this.getAttribute('marker-end') || '';
  return base;
}"""

CONNECTED_ELEMENTS = "function() {" + COMMON + r"""
  const r = this.getBoundingClientRect();
  const out = [];
  const parent = this.parentElement;
  if (!parent) return out;
  for (const sib of parent.children) {
    if (sib === this || !visCheck(sib)) continue;
    const sr = sib.getBoundingClientRect();
    const touch = !(sr.right < r.left - 6 || sr.left > r.right + 6 || sr.bottom < r.top - 6 || sr.top > r.bottom + 6);
    if (touch) out.push({role: implicitRole(sib), name: accessibleName(sib), tag: sib.tagName.toLowerCase()});
  }
  return out;
}"""

WEB_GEOMETRY = "function() {" + COMMON + r"""
  const r = this.getBoundingClientRect();
  const p = this.parentElement ? this.parentElement.getBoundingClientRect() : {left: 0, top: 0, width: window.innerWidth, height: window.innerHeight};
  return {
    rel_x: p.width > 0 ? (r.left - p.left) / p.width : 0,
    rel_y: p.height > 0 ? (r.top - p.top) / p.height : 0,
    rel_w: p.width > 0 ? r.width / p.width : 0,
    rel_h: p.height > 0 ? r.height / p.height : 0
  };
}"""

NAME_OF = "function() {" + COMMON + r"""
  return accessibleName(this);
}"""

ROLE_AND_SIG = "function() {" + COMMON + r"""
  const tag = (this.tagName || '').toLowerCase();
  const idAttr = this.id ? ('#' + this.id) : '';
  const cls = (typeof this.className === 'string' ? this.className.trim().split(/\s+/).filter(Boolean).slice(0, 2) : []);
  const clsPart = cls.length ? ('.' + cls.join('.')) : '';
  return {
    role: implicitRole(this),
    visible_text: accessibleName(this),
    node_sig: tag + idAttr + clsPart
  };
}"""

FIND_NAMED_MEMBER = "function(name) {" + COMMON + r"""
  const want = normWs(name);
  for (const el of this.querySelectorAll('*')) {
    if (!visCheck(el)) continue;
    if (normWs(accessibleName(el)) === want) return el;
  }
  return null;
}"""

RELATED_ROW = r"""function() {
  return this.closest ? this.closest('tr,[role="row"],li,[role="listitem"]') : null;
}"""

RELATED_HOST = r"""function() {
  return this.closest ? this.closest('[role="dialog"],[role="region"],form,section,article') : null;
}"""

CONTAINING_CELL = r"""function() {
  return this.closest ? this.closest('td,th,[role="gridcell"],[role="cell"]') : null;
}"""

SUBTREE_QUIET_SIG = "function() {" + COMMON + r"""
  const r = this.getBoundingClientRect();
  return [
    this.childElementCount,
    Math.round(r.width),
    Math.round(r.height),
    normWs(typeof this.innerText === 'string' ? this.innerText : (this.textContent || '')).slice(0, 500)
  ].join('|');
}"""

READ_SELECTION = r"""function() {
  const t = (this.tagName || '').toUpperCase();
  if ((t === 'INPUT' || t === 'TEXTAREA') && typeof this.selectionStart === 'number') {
    const v = String(this.value || '');
    return v.slice(this.selectionStart, this.selectionEnd || this.selectionStart);
  }
  const doc = this.ownerDocument || document;
  const sel = doc.getSelection ? doc.getSelection() : null;
  if (!sel || sel.rangeCount === 0) return '';
  const anc = sel.anchorNode;
  if (anc && (anc === this || (this.contains && this.contains(anc)))) {
    return String(sel.toString() || '');
  }
  return '';
}"""

READ_LEAF_BOXES = "function() {" + COMMON + r"""
  const out = [];
  const rootRect = this.getBoundingClientRect();
  const rw = Math.max(1, rootRect.width), rh = Math.max(1, rootRect.height);
  const tw = document.createTreeWalker(this, NodeFilter.SHOW_TEXT);
  let n;
  while ((n = tw.nextNode())) {
    const txt = normWs(n.nodeValue);
    if (!txt) continue;
    const p = n.parentElement;
    if (!p || !elementGeometryInfo(p, false).visible) continue;
    const rng = document.createRange();
    rng.selectNodeContents(n);
    const r = rng.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    out.push({
      text: txt,
      rx: Math.max(0, Math.min(1, (r.left - rootRect.left) / rw)),
      ry: Math.max(0, Math.min(1, (r.top - rootRect.top) / rh)),
      rw: Math.max(0, Math.min(1, r.width / rw)),
      rh: Math.max(0, Math.min(1, r.height / rh))
    });
  }
  return out;
}"""

READ_DIALOGS = "function() {" + COMMON + r"""
  const out = [];
  const seen = new Set();
  walkRoots(this, (scope) => {
    if (!scope.querySelectorAll) return;
    for (const el of scope.querySelectorAll('dialog[open], [role="dialog"], [role="alertdialog"]')) {
      if (seen.has(el)) continue;
      seen.add(el);
      if (!elementGeometryInfo(el, false).visible) continue;
      out.push({
        role: implicitRole(el) || 'dialog',
        name: accessibleName(el),
        text: normWs(typeof el.innerText === 'string' ? el.innerText : (el.textContent || '')).slice(0, 500)
      });
    }
  });
  return out;
}"""

READ_POPUPS = "function() {" + COMMON + r"""
  const out = [];
  const seen = new Set();
  walkRoots(this, (scope) => {
    if (!scope.querySelectorAll) return;
    for (const el of scope.querySelectorAll('[role="menu"], [role="listbox"], [role="tooltip"], [popover]:popover-open')) {
      if (seen.has(el)) continue;
      seen.add(el);
      if (!elementGeometryInfo(el, false).visible) continue;
      out.push({
        role: implicitRole(el) || 'menu',
        name: accessibleName(el),
        text: normWs(typeof el.innerText === 'string' ? el.innerText : (el.textContent || '')).slice(0, 500)
      });
    }
  });
  return out;
}"""
