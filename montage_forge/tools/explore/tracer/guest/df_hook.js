//# sourceURL=__dftrace__
// df_hook.js — data-flow tracing hooks. Injected via CDP at document start (Page.addScriptToEvaluateOnNewDocument)
// and once into the live document. Emits through the CDP binding window.__dfEmit (Runtime.addBinding).
// Channels: ls/ss (Web Storage, method + property access), idb (IndexedDB store ops), ck (document.cookie),
//           dom (form-control value reads by PAGE code / trusted user input writes), ace/cm (editor getValue),
//           fs (Electron renderer require('fs'|'original-fs')).
// A read/write is attributed to the page only if the JS stack has a frame from a real script URL (http/https/app/file) that is not
// this file: reads done by the driver's Runtime.evaluate (snapshot) have only <anonymous> frames and are dropped (except trusted input).
(function () {
  if (window.__dfHooked) return;
  try { Object.defineProperty(window, '__dfHooked', { value: 1, enumerable: false }); } catch (e) { window.__dfHooked = 1; }
  var MAXN = 4, seen = new Map();
  try { Object.defineProperty(window, '__dfSeen', { value: seen, enumerable: false }); } catch (e) { }
  var URLRE = /(https?|app|file|chrome-extension):\/\//;
  function origin() {
    var s = '';
    try { s = (new Error()).stack || ''; } catch (e) { }
    var L = s.split('\n');
    for (var i = 1; i < L.length; i++) {
      var l = L[i];
      if (l.indexOf('__dftrace__') >= 0) continue;
      if (URLRE.test(l)) return l.replace(/^\s*at\s+/, '').slice(0, 140);
    }
    return null;
  }
  function short(v) {
    if (v === null || v === undefined) return v;
    try { if (typeof v !== 'string') v = JSON.stringify(v); } catch (e) { v = String(v); }
    return String(v).slice(0, 160);
  }
  function emit(ch, rw, key, extra, force) {
    var org = origin();
    if (!org && !force) return;
    var k = ch + '|' + rw + '|' + key, n = seen.get(k) || 0;
    if (n >= MAXN) return;
    seen.set(k, n + 1);
    var o = { ch: ch, rw: rw, key: String(key).slice(0, 300), org: org, href: String(location.href).slice(0, 160), tt: Date.now() };
    if (extra) for (var x in extra) o[x] = extra[x];
    try { var b = window.__dfEmit; if (typeof b === 'function') b(JSON.stringify(o)); } catch (e) { }
  }
  window.__dfEmitRaw = emit;

  // ---------------------------------------------------------------- Web Storage (methods + property access via Proxy)
  try {
    var SP = Storage.prototype, oGet = SP.getItem, oSet = SP.setItem, oRem = SP.removeItem, oClr = SP.clear, oKey = SP.key;
    var realLS = null, realSS = null;
    try { realLS = window.localStorage; } catch (e) { }
    try { realSS = window.sessionStorage; } catch (e) { }
    function area(s) { return s === realLS ? 'ls' : (s === realSS ? 'ss' : 'st'); }
    SP.getItem = function (k) { var v = oGet.apply(this, arguments); emit(area(this), 'r', k, { val: short(v) }); return v; };
    SP.setItem = function (k, v) { emit(area(this), 'w', k, { val: short(v) }); return oSet.apply(this, arguments); };
    SP.removeItem = function (k) { emit(area(this), 'w', k, { del: 1 }); return oRem.apply(this, arguments); };
    SP.clear = function () { emit(area(this), 'w', '*', { clear: 1 }); return oClr.apply(this, arguments); };
    SP.key = function (i) { var v = oKey.apply(this, arguments); emit(area(this), 'r', '*keys', null); return v; };
    function wrapArea(real, nm) {
      if (!real) return;
      var methods = { getItem: 1, setItem: 1, removeItem: 1, clear: 1, key: 1 };
      var px = new Proxy(real, {
        get: function (t, p) {
          if (typeof p === 'symbol') return Reflect.get(t, p);
          if (p === 'length') { emit(nm, 'r', '*keys', null); return t.length; }
          if (methods[p]) return function () { return SP[p].apply(t, arguments); };
          var v = Reflect.get(t, p);
          if (typeof v === 'function') return v.bind(t);
          emit(nm, 'r', p, { val: short(v), prop: 1 });
          return v;
        },
        set: function (t, p, v) { emit(nm, 'w', p, { val: short(v), prop: 1 }); oSet.call(t, p, v); return true; },
        deleteProperty: function (t, p) { emit(nm, 'w', p, { del: 1, prop: 1 }); oRem.call(t, p); return true; },
        ownKeys: function (t) { emit(nm, 'r', '*keys', null); return Reflect.ownKeys(t); },
        has: function (t, p) { emit(nm, 'r', p, { has: 1 }); return Reflect.has(t, p); },
        getOwnPropertyDescriptor: function (t, p) { return Reflect.getOwnPropertyDescriptor(t, p); }
      });
      try { Object.defineProperty(window, nm === 'ls' ? 'localStorage' : 'sessionStorage', { get: function () { return px; }, configurable: true }); } catch (e) { }
    }
    wrapArea(realLS, 'ls'); wrapArea(realSS, 'ss');
  } catch (e) { }

  // ---------------------------------------------------------------- IndexedDB
  try {
    function sname(st) { try { return 'idb:' + st.transaction.db.name + '/' + st.name; } catch (e) { return 'idb:?/' + (st && st.name); } }
    function rk(k) { return (typeof k === 'string' || typeof k === 'number') ? String(k).slice(0, 80) : null; }
    var OS = IDBObjectStore.prototype;
    ['get', 'getAll', 'getAllKeys', 'getKey', 'count', 'openCursor', 'openKeyCursor'].forEach(function (m) {
      var o = OS[m]; if (!o) return;
      OS[m] = function (q) { emit('idb', 'r', sname(this), { m: m, rec: rk(q) }); return o.apply(this, arguments); };
    });
    ['put', 'add'].forEach(function (m) {
      var o = OS[m]; if (!o) return;
      OS[m] = function (v, k) { var kk = rk(k); try { if (kk === null && this.keyPath && v && typeof this.keyPath === 'string') kk = rk(v[this.keyPath]); } catch (e) { }
        emit('idb', 'w', sname(this), { m: m, rec: kk, val: short(v) }); return o.apply(this, arguments); };
    });
    ['delete', 'clear'].forEach(function (m) {
      var o = OS[m]; if (!o) return;
      OS[m] = function (k) { emit('idb', 'w', sname(this), { m: m, rec: rk(k) }); return o.apply(this, arguments); };
    });
    var IX = IDBIndex.prototype;
    ['get', 'getAll', 'getAllKeys', 'getKey', 'count', 'openCursor', 'openKeyCursor'].forEach(function (m) {
      var o = IX[m]; if (!o) return;
      IX[m] = function (q) { emit('idb', 'r', sname(this.objectStore), { m: 'ix.' + m, rec: rk(q) }); return o.apply(this, arguments); };
    });
    var CU = IDBCursor.prototype;
    ['update', 'delete'].forEach(function (m) {
      var o = CU[m]; if (!o) return;
      CU[m] = function () { var st = this.source && this.source.objectStore ? this.source.objectStore : this.source; emit('idb', 'w', sname(st), { m: 'cursor.' + m }); return o.apply(this, arguments); };
    });
  } catch (e) { }

  // ---------------------------------------------------------------- cookies
  try {
    var cd = Object.getOwnPropertyDescriptor(Document.prototype, 'cookie');
    if (cd && cd.get && cd.set) Object.defineProperty(Document.prototype, 'cookie', {
      configurable: true, enumerable: cd.enumerable,
      get: function () { emit('ck', 'r', '*', null); return cd.get.call(this); },
      set: function (v) { emit('ck', 'w', String(v).split('=')[0].trim(), { val: short(String(v).split(';')[0]) }); return cd.set.call(this, v); }
    });
  } catch (e) { }

  // ---------------------------------------------------------------- DOM form controls
  function ekey(el) {
    try {
      var ed = el.closest && el.closest('.ace_editor');
      if (ed) return 'ace#' + (ed.id || 'anon');
      var cm = el.closest && el.closest('.CodeMirror');
      if (cm) return 'cm#' + (cm.id || (cm.parentElement && cm.parentElement.id) || 'anon');
      var id = el.id || el.getAttribute('name');
      if (id) return el.tagName.toLowerCase() + '#' + id;
      var tag = el.tagName.toLowerCase(), all = document.getElementsByTagName(tag), i = 0;
      for (; i < all.length; i++) if (all[i] === el) break;
      return tag + '[' + i + ']';
    } catch (e) { return '?'; }
  }
  function pkey(el) { return location.pathname + ' ' + ekey(el); }
  try {
    [[HTMLInputElement, ['value', 'checked', 'valueAsNumber']], [HTMLTextAreaElement, ['value']], [HTMLSelectElement, ['value', 'selectedIndex']]].forEach(function (pair) {
      var P = pair[0].prototype;
      pair[1].forEach(function (prop) {
        var d = Object.getOwnPropertyDescriptor(P, prop); if (!d || !d.get) return;
        Object.defineProperty(P, prop, {
          configurable: true, enumerable: d.enumerable,
          get: function () { var v = d.get.call(this); emit('dom', 'r', pkey(this), { val: short(v) }); return v; },
          set: function (v) { emit('dom', 'w', pkey(this), { val: short(v), by: 'script' }); return d.set.call(this, v); }
        });
      });
    });
  } catch (e) { }
  function onUser(ev) {
    try {
      if (!ev.isTrusted) return;
      var t = ev.target; if (!t || !t.tagName) return;
      var v = null; try { v = ('value' in t) ? short(Object.getOwnPropertyDescriptor(Object.getPrototypeOf(t), 'value') ? t.value : null) : short(t.textContent); } catch (e) { }
      emit('dom', 'w', pkey(t), { val: v, by: 'user', ev: ev.type }, true);
    } catch (e) { }
  }
  try { document.addEventListener('input', onUser, true); document.addEventListener('change', onUser, true); } catch (e) { }

  // ---------------------------------------------------------------- editors (ACE / CodeMirror 5) — patched when they appear
  var edDone = { ace: 0, cm: 0 };
  function patchEditors() {
    try {
      if (!edDone.ace && window.ace && window.ace.require) {
        var Ed = window.ace.require('ace/editor'); var ES = window.ace.require('ace/edit_session');
        if (Ed && Ed.Editor && !Ed.Editor.prototype.__df) {
          var og = Ed.Editor.prototype.getValue, os = Ed.Editor.prototype.setValue;
          Ed.Editor.prototype.getValue = function () { emit('dom', 'r', location.pathname + ' ace#' + ((this.container && this.container.id) || 'anon'), { m: 'ace.getValue' }); return og.apply(this, arguments); };
          Ed.Editor.prototype.setValue = function (v) { emit('dom', 'w', location.pathname + ' ace#' + ((this.container && this.container.id) || 'anon'), { m: 'ace.setValue', val: short(v), by: 'script' }); return os.apply(this, arguments); };
          Ed.Editor.prototype.__df = 1;
        }
        if (ES && ES.EditSession && !ES.EditSession.prototype.__df) {
          var sg = ES.EditSession.prototype.getValue;
          ES.EditSession.prototype.getValue = function () {
            var id = 'anon';
            try { var eds = document.querySelectorAll('.ace_editor'); for (var i = 0; i < eds.length; i++) { var e = eds[i].env && eds[i].env.editor; if (e && e.session === this) { id = eds[i].id || ('idx' + i); break; } } } catch (e) { }
            emit('dom', 'r', location.pathname + ' ace#' + id, { m: 'ace.session.getValue' }); return sg.apply(this, arguments);
          };
          ES.EditSession.prototype.__df = 1;
        }
        edDone.ace = 1;
      }
      if (!edDone.cm && window.CodeMirror && window.CodeMirror.prototype && window.CodeMirror.prototype.getValue) {
        var CP = window.CodeMirror.prototype, cg = CP.getValue;
        CP.getValue = function () { var w = this.getWrapperElement && this.getWrapperElement(); emit('dom', 'r', location.pathname + ' cm#' + ((w && (w.id || (w.parentElement && w.parentElement.id))) || 'anon'), { m: 'cm.getValue' }); return cg.apply(this, arguments); };
        edDone.cm = 1;
      }
    } catch (e) { }
  }

  // ---------------------------------------------------------------- Electron renderer: node fs
  var FS_R = { readFile: 'data', readFileSync: 'data', readdir: 'list', readdirSync: 'list', stat: 'meta', statSync: 'meta', lstat: 'meta', lstatSync: 'meta', existsSync: 'meta', access: 'meta', accessSync: 'meta', realpath: 'meta', realpathSync: 'meta' };
  var FS_W = { writeFile: 1, writeFileSync: 1, appendFile: 1, appendFileSync: 1, unlink: 1, unlinkSync: 1, rename: 1, renameSync: 1, mkdir: 1, mkdirSync: 1, rm: 1, rmSync: 1, rmdir: 1, rmdirSync: 1, copyFile: 1, copyFileSync: 1, utimes: 1, utimesSync: 1, truncate: 1, truncateSync: 1 };
  function fpath(p) { try { if (p && typeof p === 'object' && p.toString) p = p.toString(); return String(p).replace(/\\/g, '/'); } catch (e) { return '?'; } }
  function patchFsObj(o, tag) {
    if (!o || o.__df) return;
    try { Object.defineProperty(o, '__df', { value: 1, enumerable: false }); } catch (e) { return; }
    Object.keys(FS_R).forEach(function (m) {
      var f = o[m]; if (typeof f !== 'function') return;
      o[m] = function (p) { emit('fs', 'r', fpath(p), { kind: FS_R[m], m: tag + m }); return f.apply(this, arguments); };
    });
    Object.keys(FS_W).forEach(function (m) {
      var f = o[m]; if (typeof f !== 'function') return;
      o[m] = function (p, q) {
        emit('fs', 'w', fpath(p), { kind: 'data', m: tag + m, val: (m.indexOf('write') === 0 || m.indexOf('append') === 0) ? short(q) : null });
        if (m.indexOf('rename') === 0 || m.indexOf('copyFile') === 0) emit('fs', 'w', fpath(q), { kind: 'data', m: tag + m + '.dst' });
        return f.apply(this, arguments);
      };
    });
  }
  function patchFs() {
    try {
      var req = window.require; if (typeof req !== 'function') return;
      ['fs', 'original-fs'].forEach(function (m) {
        try { var fs = req(m); patchFsObj(fs, m === 'fs' ? '' : 'o.'); if (fs.promises) patchFsObj(fs.promises, (m === 'fs' ? '' : 'o.') + 'p.'); } catch (e) { }
      });
    } catch (e) { }
  }
  patchFs();

  var tries = 0;
  var iv = setInterval(function () { tries++; patchEditors(); if (tries > 240) clearInterval(iv); }, 250);
  try { document.addEventListener('DOMContentLoaded', function () { patchEditors(); }); } catch (e) { }
})();
