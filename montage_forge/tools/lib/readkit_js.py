#!/usr/bin/env python3
# -*- coding: utf-8 -*-

RK_JS = r"""
(function(){
if (window.RK && window.RK.__v >= 1) return;
var RK = {__v: 1};
var ICON_RE = /^[\s\u00D7\u2715\u2716\u29C9\u2398\u22EF\u2026\u25BE\u25B8\u25BC\u25B6\u2630\uE000-\uF8FF]+$/;
var PUA_RE = /[\uE000-\uF8FF]/g;
var NOTT = {color:1, range:1, date:1, time:1, 'datetime-local':1, month:1, week:1, number:1, file:1, checkbox:1, radio:1};
var RELATED_RE = /^\s*(Related|See also|You may also|Recommended|推荐|相关)/i;
var STOP_SEL = 'form,aside,nav,footer,[role=complementary],ins.adsbygoogle,[id^="div-gpt-ad"],iframe[id^="google_ads"]';
function cs(e){ try { return getComputedStyle(e); } catch(x){ return null; } }
function norm(s){ return (s == null ? s : String(s).replace(/\r\n?/g, '\n').replace(/[\u00A0\u202F]/g, ' ').replace(/[\u200B\u200C\u200D\u2060\uFEFF\u00AD]/g, '')); }
RK.norm = norm;
RK.vis = function(e){
  var out = {shown: false, inView: false, area: 0};
  if (!e || !e.getBoundingClientRect) return out;
  for (var a = e; a && a.nodeType === 1; a = a.parentElement) {
    var s = cs(a); if (!s) break;
    if (s.display === 'none' || s.contentVisibility === 'hidden') return out;
    if (parseFloat(s.opacity) === 0) return out;
    if (a.getAttribute && a.getAttribute('aria-hidden') === 'true') return out;
    var p = a.parentElement;
    if (p && p.tagName === 'DETAILS' && !p.open && a.tagName !== 'SUMMARY') return out;
  }
  var s0 = cs(e); if (s0 && (s0.visibility === 'hidden' || s0.visibility === 'collapse')) return out;
  var r = e.getBoundingClientRect(); var area = r.width * r.height;
  if (r.width < 2 || r.height < 2) return out;
  out.shown = true; out.area = area;
  var L = Math.max(0, r.left), T = Math.max(0, r.top), R = Math.min(innerWidth, r.right), B = Math.min(innerHeight, r.bottom);
  for (var q = e.parentElement; q && q !== document.body && q !== document.documentElement; q = q.parentElement) {
    var qs = cs(q); if (!qs) break;
    if (qs.overflow !== 'visible' || qs.overflowX !== 'visible' || qs.overflowY !== 'visible') {
      var qr = q.getBoundingClientRect(); L = Math.max(L, qr.left); T = Math.max(T, qr.top); R = Math.min(R, qr.right); B = Math.min(B, qr.bottom);
    }
  }
  var vis = Math.max(0, R - L) * Math.max(0, B - T);
  out.inView = area > 0 && vis / area >= 0.5;
  return out;
};
RK.inViewport = function(e){ return RK.vis(e).inView; };
function tt(v, t){
  if (!v) return v;
  if (t === 'uppercase') return v.toUpperCase();
  if (t === 'lowercase') return v.toLowerCase();
  if (t === 'capitalize') return v.replace(/(^|[\s\-–—(\["'])(\S)/g, function(m, a, b){ return a + b.toUpperCase(); });
  return v;
}
var SUP = {'0':'⁰','1':'¹','2':'²','3':'³','4':'⁴','5':'⁵','6':'⁶','7':'⁷','8':'⁸','9':'⁹','+':'⁺','-':'⁻','=':'⁼','(':'⁽',')':'⁾'};
var SUB = {'0':'₀','1':'₁','2':'₂','3':'₃','4':'₄','5':'₅','6':'₆','7':'₇','8':'₈','9':'₉','+':'₊','-':'₋','=':'₌','(':'₍',')':'₎'};
function conv(t, map){ var o = ''; for (var i = 0; i < t.length; i++) { var c = map[t[i]]; if (c == null) return null; o += c; } return o; }
var BLOCK = {block:1, 'list-item':1, table:1, 'table-row':1, flex:1, grid:1, 'table-caption':1};
function walk(n, out){
  if (n.nodeType === 3) { out.push(n.nodeValue.replace(/\s+/g, ' ')); return; }
  if (n.nodeType !== 1) return;
  if (!RK.vis(n).shown && n.tagName !== 'BR') return;
  if (n.tagName === 'BR') { out.push('\n'); return; }
  var s = cs(n), blk = s && BLOCK[s.display];
  if (n.tagName === 'SUP' || n.tagName === 'SUB') {
    var t = (n.textContent || '').trim(), c = conv(t, n.tagName === 'SUP' ? SUP : SUB);
    out.push(c == null ? t : c); return;
  }
  if (blk) out.push('\n');
  for (var k = n.firstChild; k; k = k.nextSibling) walk(k, out);
  if (blk) out.push('\n');
}
function cleanLines(t){
  return norm(t).split('\n').map(function(x){ return x.replace(PUA_RE, '').replace(/[ \t]+$/,''); })
    .filter(function(x){ return x.trim() !== '' && !ICON_RE.test(x); }).join('\n');
}
RK.rendered = function(e, opts){
  opts = opts || {};
  if (!e) return {text: null, src: 'missing'};
  var tag = e.tagName, s = cs(e);
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
    if (!RK.vis(e).shown) return {text: null, src: 'hidden'};
    var v = tag === 'SELECT' ? ((e.selectedOptions && e.selectedOptions[0]) ? e.selectedOptions[0].text : '') : String(e.value == null ? '' : e.value);
    var typ = (e.getAttribute('type') || '').toLowerCase();
    if (tag === 'INPUT' && NOTT[typ]) return {text: norm(v), src: 'value'};
    var t2 = tt(v, s && s.textTransform);
    var clipped = s && s.textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 1;
    return {text: norm(t2), src: clipped ? 'clipped' : (t2 !== v ? 'value+tt' : 'value')};
  }
  if (!RK.vis(e).shown) return {text: null, src: 'hidden'};
  var raw;
  if (!opts.noSup && e.querySelector && e.querySelector('sup,sub')) { var buf = []; walk(e, buf); raw = buf.join('').replace(/ *\n */g, '\n').replace(/\n{2,}/g, '\n'); }
  else raw = e.innerText;
  var txt = cleanLines(raw || '');
  if (!txt.trim()) {
    var aria = e.getAttribute && (e.getAttribute('aria-label') || e.getAttribute('title'));
    return {text: null, src: aria ? 'aria' : 'empty'};
  }
  if (s && s.textOverflow === 'ellipsis' && e.scrollWidth > e.clientWidth + 1) return {text: txt, src: 'clipped'};
  return {text: txt, src: (raw !== e.innerText ? 'walk' : 'text')};
};
RK.text = function(e){ var r = RK.rendered(e); return (r.src === 'hidden' || r.src === 'aria' || r.src === 'clipped' || r.src === 'missing') ? null : r.text; };
function isStop(n, marker, extra){
  if (!n || n.nodeType !== 1) return false;
  if (marker && (n === marker || n.contains(marker))) return false;
  if (n.matches && n.matches(STOP_SEL + (extra ? ',' + extra : ''))) return true;
  if (n.tagName === 'H2' && marker && !marker.contains(n) && !n.contains(marker) && (marker.compareDocumentPosition(n) & 4)) return true;
  if (n.tagName === 'FIELDSET') { var lg = n.querySelector('legend'); if (lg && RELATED_RE.test(lg.textContent || '')) return true; }
  return false;
}
function hasStop(n, marker, extra){
  if (isStop(n, marker, extra)) return true;
  var c = n.querySelectorAll ? n.querySelectorAll(STOP_SEL + ',h2,fieldset' + (extra ? ',' + extra : '')) : [];
  for (var i = 0; i < c.length; i++) if (isStop(c[i], marker, extra)) return true;
  return false;
}
function sig(e){ if (!e) return null; var s = e.tagName.toLowerCase(); if (e.id) s += '#' + e.id; if (e.className && typeof e.className === 'string') s += '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.'); return s; }
RK.resultScope = function(root, opts){
  opts = opts || {};
  root = typeof root === 'string' ? document.querySelector(root) : (root || document.body);
  if (!root) return null;
  var ms = root.querySelectorAll(opts.markers || '[class*=result],[id*=result]'), marker = null;
  for (var i = 0; i < ms.length; i++) if (RK.vis(ms[i]).shown) { marker = ms[i]; break; }
  if (!marker) return null;
  var box = opts.container ? marker.closest(opts.container) : null;
  if (!box) {
    box = marker;
    while (box.parentElement && box.parentElement !== root && box.parentElement !== document.body && !hasStop(box.parentElement, marker, opts.stops)) box = box.parentElement;
  }
  var out = [], st = {stopped: null};
  (function collect(n){
    for (var k = n.firstChild; k && !st.stopped; k = k.nextSibling) {
      if (k.nodeType === 3) { var t = k.nodeValue.trim(); if (t) out.push(t); continue; }
      if (k.nodeType !== 1) continue;
      if (isStop(k, marker, opts.stops)) { st.stopped = sig(k) + (k.tagName === 'FIELDSET' ? '[' + ((k.querySelector('legend') || {}).textContent || '').trim() + ']' : ''); return; }
      if (!RK.vis(k).shown) continue;
      if (hasStop(k, marker, opts.stops)) collect(k);
      else { var r = RK.text(k); if (r) out.push(r); }
    }
  })(box);
  var lines = cleanLines(out.join('\n')).split('\n').map(function(x){ return x.trim(); }).filter(Boolean);
  return {lines: lines, text: lines.join('\n'), container_sig: sig(box), stopped_at: st.stopped};
};
RK.editorValue = function(e){
  if (!e) return null;
  var tag = e.tagName;
  if (tag === 'TEXTAREA' || tag === 'INPUT') {
    var cm5 = e.closest && e.closest('.CodeMirror'); if (cm5 && cm5.CodeMirror) return cm5.CodeMirror.getValue();
    var ace0 = e.closest && e.closest('.ace_editor'); if (!ace0 && !(e.closest && e.closest('.monaco-editor'))) return String(e.value);
  }
  var a = e.closest && e.closest('.ace_editor');
  if (a) { try { if (a.env && a.env.editor) return a.env.editor.getValue(); if (window.ace) return window.ace.edit(a).getValue(); } catch(x){} return null; }
  var m = e.closest && e.closest('.monaco-editor');
  if (m) { try { var eds = window.monaco && window.monaco.editor.getEditors ? window.monaco.editor.getEditors() : [];
    for (var i = 0; i < eds.length; i++) if (eds[i].getDomNode() && eds[i].getDomNode().contains(e)) return eds[i].getValue(); } catch(x){} return null; }
  var c5 = e.closest && e.closest('.CodeMirror'); if (c5) return c5.CodeMirror ? c5.CodeMirror.getValue() : null;
  var c6 = e.closest && e.closest('.cm-editor');
  if (c6) { try { var cnt = c6.querySelector('.cm-content'); var v = cnt && cnt.cmView && cnt.cmView.view; if (v) return v.state.doc.toString(); } catch(x){} return null; }
  if (e.isContentEditable) return norm(e.innerText);
  return null;
};
RK.labelValue = function(el, label){
  if (!el) return null;
  var re = new RegExp('(?:^|\\s)' + label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*[:\uFF1A=]?\\s*([-+\u2212]?\\d[\\d,]*(?:\\.\\d+)?%?|[^\\s:]+)');
  var all = [el].concat([].slice.call(el.querySelectorAll('*')));
  for (var i = 0; i < all.length; i++) {
    var n = all[i]; if (!RK.vis(n).shown) continue;
    var own = ''; for (var k = n.firstChild; k; k = k.nextSibling) if (k.nodeType === 3) own += k.nodeValue;
    own = norm(own).trim();
    if (!own) continue;
    if (own === label || own === label + ':' || own === label + '\uFF1A') {
      for (var sib = n.nextSibling; sib; sib = sib.nextSibling) {
        var t = sib.nodeType === 3 ? sib.nodeValue.trim() : (sib.nodeType === 1 ? RK.text(sib) : '');
        if (t) return t.replace(/^[:\uFF1A=]\s*/, '').split('\n')[0].trim();
      }
      var p = n.parentElement && n.parentElement.nextElementSibling; if (p) { var tp = RK.text(p); if (tp) return tp.split('\n')[0].trim(); }
    }
    var m = own.match(re); if (m) return m[1].trim();
  }
  return null;
};
RK.visualLines = function(e){
  if (!e || !RK.vis(e).shown) return null;
  var s = cs(e);
  if (e.tagName === 'PRE' || (s && /^pre/.test(s.whiteSpace))) return norm(e.textContent);
  var tw = document.createTreeWalker(e, NodeFilter.SHOW_TEXT, null), n, pieces = [];
  while ((n = tw.nextNode())) {
    if (!n.nodeValue.trim() || !RK.vis(n.parentElement).shown) continue;
    var r = document.createRange(); r.selectNodeContents(n); var rs = r.getClientRects(); if (!rs.length) continue;
    var words = n.nodeValue.replace(/\s+/g, ' ').trim();
    var txt = n.parentElement && cs(n.parentElement) ? tt(words, cs(n.parentElement).textTransform) : words;
    pieces.push({top: rs[0].top, bottom: rs[0].bottom, left: rs[0].left, text: txt.replace(PUA_RE, '')});
  }
  pieces.sort(function(a, b){ return a.top - b.top || a.left - b.left; });
  var lines = [], cur = null;
  pieces.forEach(function(p){
    if (cur && Math.abs(p.top - cur.top) < 0.5 * Math.max(4, cur.bottom - cur.top)) cur.items.push(p);
    else { cur = {top: p.top, bottom: p.bottom, items: [p]}; lines.push(cur); }
  });
  return lines.map(function(l){
    l.items.sort(function(a, b){ return a.left - b.left; });
    return l.items.map(function(p){ return p.text; }).filter(function(t){ return t && !ICON_RE.test(t); }).join(' ').replace(/\s+([:;,.])/g, '$1');
  }).filter(Boolean).join('\n');
};
window.RK = RK;
})();
"""


RK2_JS = r"""
(function(){
if (window.RK2 && window.RK2.__v >= 2) return;
var RK2 = {__v: 2};
function cs(e){ try { return getComputedStyle(e); } catch(x){ return null; } }
function norm(s){ return (s == null ? s : String(s).replace(/\r\n?/g, '\n').replace(/[  ]/g, ' ').replace(/[​‌‍⁠﻿­]/g, '')); }
function occluded(e, r){
  if (r.bottom <= 0 || r.right <= 0 || r.top >= innerHeight || r.left >= innerWidth) return false;     // 视口外:不算遮挡(滚动可见)
  var pts = [[(r.left + r.right) / 2, (r.top + r.bottom) / 2], [r.left + 1, r.top + 1], [r.right - 1, r.top + 1], [r.left + 1, r.bottom - 1], [r.right - 1, r.bottom - 1]];
  var hit = 0, tried = 0;
  for (var i = 0; i < pts.length; i++) {
    var x = pts[i][0], y = pts[i][1];
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
    tried++;
    var top = document.elementFromPoint(x, y);
    if (top && (top === e || e.contains(top) || top.contains(e))) hit++;
  }
  return tried > 0 && hit === 0;
}
RK2.vis = function(e){
  if (!e || e.nodeType !== 1 || !e.getBoundingClientRect) return {shown: false, why: 'missing'};
  for (var a = e; a && a.nodeType === 1; a = a.parentElement) {
    var s = cs(a); if (!s) break;
    if (s.display === 'none') return {shown: false, why: 'display:none'};
    if (s.contentVisibility === 'hidden') return {shown: false, why: 'content-visibility'};
    if (parseFloat(s.opacity) === 0) return {shown: false, why: 'opacity:0'};
    if (a.getAttribute && a.getAttribute('aria-hidden') === 'true') return {shown: false, why: 'aria-hidden'};
    var p = a.parentElement;
    if (p && p.tagName === 'DETAILS' && !p.open && a.tagName !== 'SUMMARY') return {shown: false, why: 'details-closed'};
  }
  var s0 = cs(e); if (s0 && (s0.visibility === 'hidden' || s0.visibility === 'collapse')) return {shown: false, why: 'visibility:hidden'};
  var r = e.getBoundingClientRect();
  if (r.width <= 0 || r.height <= 0) return {shown: false, why: 'zero-size'};
  if (occluded(e, r)) return {shown: false, why: 'occluded'};
  return {shown: true, why: null};
};
RK2.rendered = function(e){
  if (!e) return {text: null, src: 'missing', hidden: []};
  var v = RK2.vis(e); if (!v.shown) return {text: null, src: 'hidden:' + v.why, hidden: [norm(e.textContent || '').trim()].filter(Boolean)};
  var tag = e.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') {
    var typ = (e.getAttribute('type') || '').toLowerCase();
    if (typ === 'password') return {text: null, src: 'masked', hidden: []};
    var val = tag === 'SELECT' ? ((e.selectedOptions && e.selectedOptions[0]) ? e.selectedOptions[0].text : '') : String(e.value == null ? '' : e.value);
    return {text: norm(val), src: 'value', hidden: []};
  }
  var out = [], hid = [], pse = [];
  (function walk(n){
    if (n.nodeType === 3) { out.push(n.nodeValue); return; }
    if (n.nodeType !== 1) return;
    if (n.tagName === 'BR') { out.push('\n'); return; }
    if (n !== e) { var vv = RK2.vis(n); if (!vv.shown) { var t = norm(n.textContent || '').trim(); if (t) hid.push(t); return; } }
    var s = cs(n), blk = s && /^(block|list-item|table|table-row|flex|grid|table-caption)$/.test(s.display);
    ['::before', '::after'].forEach(function(w){ try { var c = getComputedStyle(n, w).content; if (c && c !== 'none' && c !== 'normal' && !/^["']{2}$/.test(c) && !/^(counter|attr|url)\(/.test(c)) pse.push(c.replace(/^["']|["']$/g, '').replace(/\\(.)/g, '$1')); } catch(x){} });
    if (blk) out.push('\n');
    for (var k = n.firstChild; k; k = k.nextSibling) walk(k);
    if (blk) out.push('\n');
  })(e);
  var txt = norm(out.join('')).split('\n').map(function(x){ return x.replace(/[ \t]+/g, ' ').trim(); }).filter(Boolean).join('\n');
  return {text: txt || null, src: 'visible-walk', hidden: hid, pseudo: pse};
};
RK2.text = function(e){ return RK2.rendered(e).text; };
window.RK2 = RK2;
})();
"""


#   RKW.probe(opts) → {busy, inflight, net_idle_ms, saved, saving, ready}
RKW_JS = r"""
(function(){
if (window.RKW && window.RKW.__v >= 7) return;
var W = {__v: 7, inflight: [], lastEnd: 0, installed: performance.now()};
var IGN = /google-analytics|googletagmanager|doubleclick|googlesyndication|adservice|pagead|\/collect\?|clarity\.ms|hotjar|sentry|segment\.io|mixpanel|amplitude|facebook\.com\/tr|bat\.bing|beacon|heartbeat|\/ping\b|telemetry|browser-intake|rum\b/i;
W.ign = IGN;
function now(){ return performance.now(); }
function track(url){ var u = String(url || ''); if (W.ign && W.ign.test(u)) return null; var r = {u: u.slice(0, 160), t: now()}; W.inflight.push(r); return r; }
function done(r){ if (!r) return; var i = W.inflight.indexOf(r); if (i >= 0) W.inflight.splice(i, 1); W.lastEnd = Math.max(W.lastEnd, now()); }
try {
  var of = window.fetch;
  if (of && !of.__rkw) {
    var nf = function(input){ var r = track(input && input.url ? input.url : input); var p;
      try { p = of.apply(this, arguments); } catch (e) { done(r); throw e; }
      try { p.then(function(){ done(r); }, function(){ done(r); }); } catch (e) { done(r); }
      return p; };
    nf.__rkw = 1; window.fetch = nf;
  }
} catch (e) {}
try {
  var XP = XMLHttpRequest.prototype, oo = XP.open, os = XP.send;
  if (!os.__rkw) {
    XP.open = function(m, u){ this.__rkwu = u; return oo.apply(this, arguments); };
    var ns = function(){ var x = this, r = track(x.__rkwu); var f = function(){ done(r); };
      x.addEventListener('loadend', f); return os.apply(this, arguments); };
    ns.__rkw = 1; XP.send = ns;
  }
} catch (e) {}
try {
  var po = new PerformanceObserver(function(l){ l.getEntries().forEach(function(e){ if (!(W.ign && W.ign.test(e.name))) W.lastEnd = Math.max(W.lastEnd, e.responseEnd || (e.startTime + e.duration) || 0); }); });
  po.observe({type: 'resource', buffered: true});
} catch (e) {}
// 只认"加载中"语义明确的指示;[class*=spinner] 这类宽匹配会误中常驻元素(如 .wheel-spinner 类业务转盘控件),不用。
// 确定进度条(带 aria-valuenow:密码强度表等常驻控件)不算忙,只认不确定进度条。
W.lastMut = performance.now();
try {
  var mo = new MutationObserver(function(){ W.lastMut = performance.now(); });
  mo.observe(document.documentElement, {childList: true, subtree: true, characterData: true});
  ['input', 'change'].forEach(function(t){ document.addEventListener(t, function(){ W.lastMut = performance.now(); }, true); });
} catch (e) {}
var BUSY_SEL = '[aria-busy=true],[role=progressbar]:not([aria-valuenow]),.spinner,.loader,.loading,.loading-spinner,.spinner-border,.spinner-grow,.lds-ring,.fa-spinner,.fa-spin,.MuiCircularProgress-root,.ant-spin-spinning,.busy-indicator';
var BUSY_RE = /^(processing|loading|saving|please wait|calculating|generating|converting|uploading|running)(\.{2,3}|…)?$/i;
var SAVED_RE = /^(all changes saved|saved|changes saved|已保存|保存成功)$/i;
var SAVING_RE = /^(saving(\.{2,3}|…)?|reconnecting(\.{2,3}|…)?|保存中.*|正在保存.*)$/i;
function shown(e){
  if (!e || !e.getBoundingClientRect) return false;
  var r = e.getBoundingClientRect(); if (r.width < 1 || r.height < 1) return false;
  if (r.bottom < 0 || r.right < 0 || r.top > innerHeight || r.left > innerWidth) return false;
  for (var a = e; a && a.nodeType === 1; a = a.parentElement) {
    var s = getComputedStyle(a);
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0 || (a.getAttribute && a.getAttribute('aria-hidden') === 'true')) return false;
  }
  return true;
}
function rx(s, d){ if (!s) return d; try { return new RegExp(s, 'i'); } catch (e) { return d; } }
W.probe = function(o){
  o = o || {};
  var out = {busy: null, inflight: 0, net_idle_ms: null, saved: null, saving: false, ready: document.readyState};
  if (o.net_ignore_re && W.ignExtra !== o.net_ignore_re) { try { W.ign = new RegExp(IGN.source + '|' + o.net_ignore_re, 'i'); W.ignExtra = o.net_ignore_re; } catch (e) {} }
  var t = now(), maxAge = o.inflight_max_age_ms || 5000;
  out.inflight = W.inflight.filter(function(r){ return t - r.t < maxAge; }).length;
  var last = Math.max(W.lastEnd, W.installed);
  W.inflight.forEach(function(r){ if (t - r.t < maxAge) last = Math.max(last, r.t); });
  out.net_idle_ms = Math.round(t - last);
  if (document.readyState !== 'complete') out.busy = 'readyState:' + document.readyState;
  if (!out.busy) { var fr = document.querySelectorAll('iframe'); for (var fi = 0; fi < fr.length && fi < 20; fi++) { try { var fd = fr[fi].contentDocument; if (fd && fd.readyState !== 'complete' && shown(fr[fi])) { out.busy = 'iframe:' + fd.readyState; break; } } catch (x) {} } }
  var bre = rx(o.busy_re, BUSY_RE), sre = rx(o.saved_re, SAVED_RE), sgre = rx(o.saving_re, SAVING_RE);
  if (!out.busy && o.busy !== false) {
    var sel = o.busy_sel ? (o.busy_sel_only ? o.busy_sel : BUSY_SEL + ',' + o.busy_sel) : BUSY_SEL, ign = o.busy_ignore_sel;
    var decor = o.decor || [];
    var els = []; try { els = document.querySelectorAll(sel); } catch (e) { els = document.querySelectorAll(BUSY_SEL); }
    for (var i = 0; i < els.length && !out.busy; i++) {
      var e = els[i]; if (ign) { try { if (e.closest(ign)) continue; } catch (x) {} }
      if (!shown(e)) continue;
      var sg0 = 'sel:' + (e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/)[0] : ''));
      if (decor.indexOf(sg0) >= 0) continue;
      out.busy = sg0;
    }
  }
  // 进行中的有限动画 / 过渡(document.getAnimations;无限循环的装饰动画不算)— 确认无 playState=running 的有限动画
  if (!out.busy && o.busy !== false && o.anim !== false && document.getAnimations) {
    try {
      var an = document.getAnimations().filter(function(a){
        if (a.playState !== 'running' || !a.effect) return false;
        var ct = a.effect.getComputedTiming(); if (!isFinite(ct.endTime) || ct.iterations === Infinity) return false;
        var tg = a.effect.target; if (tg && tg.nodeType === 1 && !shown(tg)) return false;
        if (o.busy_ignore_sel && tg && tg.closest) { try { if (tg.closest(o.busy_ignore_sel)) return false; } catch (x) {} }
        return true; });
      var dec = o.decor || [];
      an = an.filter(function(a){ var g = a.effect.target; var sg = 'anim:' + (g && g.tagName ? g.tagName.toLowerCase() + (g.id ? '#' + g.id : '') : '?'); return dec.indexOf(sg) < 0; });
      if (an.length) { var tg0 = an[0].effect.target; out.busy = 'anim:' + (tg0 && tg0.tagName ? tg0.tagName.toLowerCase() + (tg0.id ? '#' + tg0.id : '') : '?'); }
    } catch (x) {}
  }
  // 叶子文本:busy / saved / saving 标签
  var tw = document.createTreeWalker(document.body || document.documentElement, NodeFilter.SHOW_TEXT, null), n, k = 0;
  while ((n = tw.nextNode()) && k < 20000) {
    k++; var s = n.nodeValue; if (!s || s.length > 60) continue; s = s.replace(/[\s ]+/g, ' ').trim(); if (!s) continue;
    var b = bre.test(s), sv = sre.test(s), sg = sgre.test(s);
    if (!(b || sv || sg)) continue;
    var pe = n.parentElement; if (!shown(pe)) continue;
    if (o.busy_ignore_sel) { try { if (pe.closest(o.busy_ignore_sel)) continue; } catch (x) {} }
    if (b && !out.busy && o.busy !== false) out.busy = 'text:' + s;
    if (sg) out.saving = true;
    if (sv) out.saved = true;
  }
  if (out.saving) out.saved = false;
  if (o.fp !== false) out.fp = W.fp(o);
  return out;
};
// R1 页内一次完成:每 o.poll_ms(250)采样一次 probe,直到"门放行(无加载指示 ∧ 无在途请求 ∧ 网络空闲 ≥ net_idle_ms)且指纹连续
// ≥ same_reads 次相同、跨度 ≥ min_span_ms",或到 cap_ms。只一次往返(Runtime.evaluate awaitPromise),不受 driver 求值通道延迟影响。
// 返回 {stable, waited_ms, samples, changed, quiet0_ms(开始时距最后一次 DOM / 输入变化), fp0, fp, blocks:[原因…], last:probe}
W.settle = function(o){
  o = o || {};
  var poll = Math.max(300, o.poll_ms || 300), cap = o.cap_ms || 8000, span = o.min_span_ms || 1000, need = o.same_reads || 3, idle = o.net_idle_ms || 500;
  var t0 = performance.now(), quiet0 = Math.round(t0 - (W.lastMut || W.installed)), e0 = Date.now();
  var fp0 = null, run = [], changed = 0, n = 0, blocks = [], last = null, streak = 0;
  function gate(p){ if (p.busy) return 'busy:' + p.busy; if (p.inflight > 0) return 'net:inflight=' + p.inflight; if (p.net_idle_ms < idle) return 'net:idle=' + p.net_idle_ms + 'ms'; return null; }
  return new Promise(function(res){
    (function step(){
      var p = W.probe(o), t = performance.now(); n++; last = p;
      if (fp0 === null) fp0 = p.fp;
      var g = gate(p);
      if (g) { blocks.push(g); run = []; }
      else {
        if (run.length && run[run.length - 1].fp !== p.fp) { changed++; run = []; streak++; } else streak = 0;
        if (o.tick_exit !== false && streak >= 4 && blocks.length === 0) return res({stable: false, ticking: true, waited_ms: Math.round(t - t0), samples: n, changed: changed, quiet0_ms: quiet0, t0_epoch_ms: e0, fp0: fp0, fp: p.fp, blocks: [], blocks_n: 0, last: p});
        run.push({t: t, fp: p.fp});
        if (run.length >= need && run[run.length - 1].t - run[0].t >= span) return res({stable: true, waited_ms: Math.round(t - t0), samples: n, changed: changed, quiet0_ms: quiet0, t0_epoch_ms: e0, fp0: fp0, fp: p.fp, blocks: blocks.slice(-5), blocks_n: blocks.length, last: p});
      }
      if (t - t0 >= cap) return res({stable: false, waited_ms: Math.round(t - t0), samples: n, changed: changed, quiet0_ms: quiet0, t0_epoch_ms: e0, fp0: fp0, fp: p.fp, blocks: blocks.slice(-5), blocks_n: blocks.length, last: p});
      setTimeout(step, poll);
    })();
  });
};
// 页面指纹(R1 的廉价读值):可见文本 + 表单值 + 编辑器模型值 + URL / 标题 的 32 位哈希;fp_ignore_sel 命中的子树(时钟 / 轮播 / 广告)不计
W.fp = function(o){
  o = o || {};
  var parts = [location.href, document.title];
  try {
    var b = document.body; if (!b) return null;
    var ign = o.fp_ignore_sel ? Array.prototype.slice.call(document.querySelectorAll(o.fp_ignore_sel)) : [];
    var txt = b.innerText || '';
    ign.forEach(function(e){ var t = e.innerText; if (t) txt = txt.split(t).join(''); });
    parts.push(txt);
    var f = document.querySelectorAll('input,textarea,select');
    for (var i = 0; i < f.length && i < 400; i++) { var e = f[i]; if (e.type === 'password') continue; parts.push(e.type === 'checkbox' || e.type === 'radio' ? String(e.checked) : String(e.value == null ? '' : e.value).slice(0, 4000)); }
    var cm = document.querySelectorAll('.CodeMirror'); for (var j = 0; j < cm.length; j++) if (cm[j].CodeMirror) parts.push(cm[j].CodeMirror.getValue().slice(0, 20000));
    var ae = document.querySelectorAll('.ace_editor'); for (var k = 0; k < ae.length; k++) if (ae[k].env && ae[k].env.editor) parts.push(ae[k].env.editor.getValue().slice(0, 20000));
    if (window.monaco && monaco.editor.getModels) monaco.editor.getModels().forEach(function(m){ parts.push(m.getValue().slice(0, 20000)); });
    var ifr = document.querySelectorAll('iframe');                      // 同源 iframe 的文字也算(跨源读不到,只记 src)
    for (var q2 = 0; q2 < ifr.length && q2 < 20; q2++) { try { var dd = ifr[q2].contentDocument; parts.push(dd && dd.body ? (dd.readyState + ':' + (dd.body.innerText || '').slice(0, 20000)) : 'x:' + ifr[q2].src); } catch (x) { parts.push('x:' + ifr[q2].src); } }
  } catch (x) { parts.push('err:' + x.message); }
  var s = parts.join('\u0001'), h = 2166136261;
  for (var q = 0; q < s.length; q++) { h ^= s.charCodeAt(q); h = Math.imul(h, 16777619) >>> 0; }
  return h.toString(16) + ':' + s.length;
};
window.RKW = W;
})();
"""

def rkw_probe_short_js(opts=None):
    import json as _j
    return "(function(){return (window.RKW&&window.RKW.__v>=7)?window.RKW.probe(" + _j.dumps(opts or {}) + "):'__noRKW';})()"

def rkw_settle_js(opts=None):
    import json as _j
    return RKW_JS + "\n;(function(){return window.RKW.settle(" + _j.dumps(opts or {}) + ");})()"

def rkw_probe_js(opts=None):
    import json as _j
    return RKW_JS + "\n;(function(){return window.RKW.probe(" + _j.dumps(opts or {}) + ");})()"


#   RK.vp      / RKG.vp       → [innerWidth, innerHeight, scrollX, scrollY]
RKG_JS = r"""
(function(){
var G = window.RKG = window.RKG || {};
G.__v = 1;
function cs(e){ try { return getComputedStyle(e); } catch(x){ return null; } }
function rnd(r){ return [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]; }
G.shown = function(e){
  if (!e || e.nodeType !== 1 || !e.getBoundingClientRect) return false;
  for (var a = e; a && a.nodeType === 1; a = a.parentElement) {
    var s = cs(a); if (!s) break;
    if (s.display === 'none' || s.contentVisibility === 'hidden' || parseFloat(s.opacity) === 0) return false;
    if (a.getAttribute && a.getAttribute('aria-hidden') === 'true') return false;
    var p = a.parentElement; if (p && p.tagName === 'DETAILS' && !p.open && a.tagName !== 'SUMMARY') return false;
  }
  var s0 = cs(e); if (s0 && (s0.visibility === 'hidden' || s0.visibility === 'collapse')) return false;
  var r = e.getBoundingClientRect(); return r.width >= 2 && r.height >= 2;
};
G.geom = function(e){ if (!e || !e.getBoundingClientRect) return null; return rnd(e.getBoundingClientRect()); };
G.vp = function(){ return [innerWidth, innerHeight, Math.round(scrollX), Math.round(scrollY)]; };
function scrollable(q){
  var s = cs(q); if (!s) return false;
  return /(auto|scroll|overlay)/.test(s.overflowY) && q.scrollHeight > q.clientHeight + 1;
}
function clipRect(e){
  var L = 0, T = 0, R = innerWidth, B = innerHeight;
  for (var q = e.parentElement; q && q !== document.body && q !== document.documentElement; q = q.parentElement) {
    var qs = cs(q); if (!qs) break;
    if (qs.overflow !== 'visible' || qs.overflowX !== 'visible' || qs.overflowY !== 'visible') {
      var qr = q.getBoundingClientRect(); L = Math.max(L, qr.left); T = Math.max(T, qr.top); R = Math.min(R, qr.right); B = Math.min(B, qr.bottom);
    }
  }
  return {left: L, top: T, right: R, bottom: B};
}
G.clip = function(e){ var c = clipRect(e); return rnd(c); };
G.offview = function(e){
  if (!G.shown(e)) return false;
  var r = e.getBoundingClientRect(), c = clipRect(e);
  return Math.min(r.right, c.right) - Math.max(r.left, c.left) <= 0 || Math.min(r.bottom, c.bottom) - Math.max(r.top, c.top) <= 0;
};
G.meta = function(m){
  var out = {geom: {}, vp: G.vp(), offview: []};
  for (var k in m) { if (!m.hasOwnProperty(k)) continue; var e = m[k]; if (!e) continue;
    var g = G.geom(e); if (g) out.geom[k] = g; if (G.offview(e)) out.offview.push(k); }
  return out;
};
function occluded(e, r){                       // = RK2_JS occluded()(同一算法;RK2_JS 不改,所以这里复刻一份)
  if (r.bottom <= 0 || r.right <= 0 || r.top >= innerHeight || r.left >= innerWidth) return false;
  var pts = [[(r.left + r.right) / 2, (r.top + r.bottom) / 2], [r.left + 1, r.top + 1], [r.right - 1, r.top + 1], [r.left + 1, r.bottom - 1], [r.right - 1, r.bottom - 1]];
  var hit = 0, tried = 0;
  for (var i = 0; i < pts.length; i++) {
    var x = pts[i][0], y = pts[i][1];
    if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) continue;
    tried++;
    var top = document.elementFromPoint(x, y);
    if (top && (top === e || e.contains(top) || top.contains(e))) hit++;
  }
  return tried > 0 && hit === 0;
}
G.occluded = function(e){ return !!(e && e.getBoundingClientRect && occluded(e, e.getBoundingClientRect())); };
G.host = function(e){
  for (var q = e.parentElement; q && q !== document.body && q !== document.documentElement; q = q.parentElement) if (scrollable(q)) return q;
  return null;                                  // null = 文档滚动
};
function sig(e){ if (!e) return 'doc'; var s = e.tagName.toLowerCase(); if (e.id) s += '#' + e.id; if (e.className && typeof e.className === 'string') s += '.' + e.className.trim().split(/\s+/).slice(0, 2).join('.'); return s; }
function hostView(h){
  if (!h) return {left: 0, top: 0, right: innerWidth, bottom: innerHeight};
  var r = h.getBoundingClientRect(), c = clipRect(h);
  return {left: Math.max(r.left, c.left, 0), top: Math.max(r.top, c.top, 0), right: Math.min(r.right, c.right, innerWidth), bottom: Math.min(r.bottom, c.bottom, innerHeight)};
}
function room(h, dir){
  var se = h || document.scrollingElement || document.documentElement;
  var top = h ? h.scrollTop : (scrollY || se.scrollTop), max = se.scrollHeight - (h ? h.clientHeight : innerHeight);
  return dir > 0 ? Math.max(0, max - top) : Math.max(0, top);
}
function wheelOk(x, y, h){                    // 滚轮落点:命中的元素往上第一个可滚容器就是 h(或都不可滚 = 文档),且不落在 iframe 上
  var t = document.elementFromPoint(x, y); if (!t) return false;
  if (t.tagName === 'IFRAME' || t.tagName === 'EMBED' || t.tagName === 'OBJECT') return false;
  for (var q = t; q && q !== document.body && q !== document.documentElement; q = q.parentElement) {
    if (q === h) return true;
    if (scrollable(q) || q.tagName === 'TEXTAREA' || q.tagName === 'SELECT') return false;
  }
  return !h;
}
function unionRect(es){
  var u = null;
  es.forEach(function(x){ var r = x.getBoundingClientRect(); u = u ? {left: Math.min(u.left, r.left), top: Math.min(u.top, r.top), right: Math.max(u.right, r.right), bottom: Math.max(u.bottom, r.bottom)} : {left: r.left, top: r.top, right: r.right, bottom: r.bottom}; });
  return u;
}
G.plan = function(e, o){
  o = o || {}; var margin = o.margin == null ? 24 : o.margin;
  var many = Array.isArray(e), es = (many ? e : [e]).filter(function(x){ return !!x; });
  if (!es.length) return {need: false, why: 'missing'};
  es = es.filter(G.shown);
  if (!es.length) return {need: false, why: 'hidden'};
  var h = G.host(es[es.length - 1]);
  var same = es.filter(function(x){ return G.host(x) === h; });       // 一组路径:只和最后一条同一滚动容器的一起滚(不同容器的各自单滚)
  var hv = hostView(h);
  if (h && (hv.bottom - hv.top < Math.min(80, (h.getBoundingClientRect().height || 0) * 0.5) || hv.right - hv.left < 20)) {
    var p0 = G.plan(h, {margin: margin}); p0.outer = true; p0.inner = sig(h); return p0;      // 容器本身在视口外:先把容器滚进来
  }
  var r = unionRect(same), top = hv.top + margin, bot = hv.bottom - margin, dy = 0;
  if (many && r.bottom - r.top > bot - top) { r = unionRect([es[es.length - 1]]); }      // 一组放不下:只保最后一条(调用方逐条复核,放不下的记失败)
  if (r.top < top) dy = r.top - top;
  else if (r.bottom > bot) dy = Math.min(r.bottom - bot, r.top - top);
  var out = {need: false, dy: 0, host: sig(h), hostRect: rnd(hv), rect: rnd(r), vp: G.vp(), n: same.length};
  if (Math.abs(dy) < 2) return out;
  var rm = room(h, dy); out.room = Math.round(rm);
  if (rm < 1) { out.stuck = true; out.why = 'no_scroll_room'; return out; }
  out.need = true; out.dy = Math.round(dy > 0 ? Math.min(dy, rm) : -Math.min(-dy, rm));
  var cx = Math.min(Math.max((r.left + r.right) / 2, hv.left + 12), hv.right - 12), cy = (hv.top + hv.bottom) / 2;
  var cand = [[cx, cy], [hv.left + 24, cy], [hv.right - 24, cy], [cx, hv.top + (hv.bottom - hv.top) * 0.3], [cx, hv.top + (hv.bottom - hv.top) * 0.7], [(hv.left + hv.right) / 2, cy]];
  for (var i = 0; i < cand.length; i++) if (wheelOk(cand[i][0], cand[i][1], h)) { out.point = [Math.round(cand[i][0]), Math.round(cand[i][1])]; return out; }
  out.point = [Math.round(cx), Math.round(cy)]; out.warn = 'no_clean_wheel_point'; return out;
};
G.check = function(e){
  if (Array.isArray(e)) return e.map(function(x){ return G.check(x); });
  if (!e) return {shown: false, inView: false, occluded: false, why: 'missing'};
  var sh = G.shown(e), r = e.getBoundingClientRect(), c = clipRect(e);
  var w = Math.max(0, Math.min(r.right, c.right) - Math.max(r.left, c.left)), hh = Math.max(0, Math.min(r.bottom, c.bottom) - Math.max(r.top, c.top));
  var full = Math.max(1, Math.min(r.width, c.right - c.left)) * Math.max(1, Math.min(r.height, c.bottom - c.top));
  var ratio = sh ? Math.min(1, (w * hh) / full) : 0;
  return {shown: sh, ratio: Math.round(ratio * 1000) / 1000, inView: sh && ratio >= 0.9, occluded: sh && occluded(e, r), rect: rnd(r), vp: G.vp()};
};
G.reach = function(e){
  if (!G.shown(e)) return false;
  var r = e.getBoundingClientRect(), se = document.scrollingElement || document.documentElement;
  var dTop = r.top + scrollY, dLeft = r.left + scrollX;
  if (dTop + r.height <= 0 || dLeft + r.width <= 0 || dTop >= se.scrollHeight || dLeft >= se.scrollWidth) return false;
  for (var q = e.parentElement; q && q !== document.body && q !== document.documentElement; q = q.parentElement) {
    var qs = cs(q); if (!qs || qs.overflowY === 'visible' && qs.overflowX === 'visible') continue;
    if (!/(auto|scroll|overlay)/.test(qs.overflowY + ' ' + qs.overflowX)) {               // hidden / clip:裁掉的部分滚不出来
      var qr = q.getBoundingClientRect();
      if (r.bottom <= qr.top || r.top >= qr.bottom || r.right <= qr.left || r.left >= qr.right) return false;
    }
  }
  return true;
};
if (window.RK) { window.RK.geom = G.geom; window.RK.vp = G.vp; window.RK.offview = G.offview; }
})();
"""
