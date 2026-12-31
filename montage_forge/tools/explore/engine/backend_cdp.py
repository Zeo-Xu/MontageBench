# -*- coding: utf-8 -*-
from .backend_base import Backend

ENUM_JS = r"""(function(){
 function deep(sel){var out=[];function walk(r){try{[].push.apply(out,r.querySelectorAll(sel));}catch(e){}var a=r.querySelectorAll('*');for(var i=0;i<a.length;i++){if(a[i].shadowRoot)walk(a[i].shadowRoot);}}walk(document);return out;}
 function vis(e){var r=e.getBoundingClientRect();if(r.width<2||r.height<2)return false;var cs=getComputedStyle(e);return cs.visibility!=='hidden'&&cs.display!=='none';}
 function nm(e){return ((e.getAttribute&&(e.getAttribute('aria-label')||e.getAttribute('data-testid')||e.getAttribute('placeholder')||e.getAttribute('title')))||(e.innerText||e.value||'')).replace(/\s+/g,' ').trim().slice(0,60);}
 var sel='input:not([type=hidden]),textarea,select,button,[role],a[href],[contenteditable],label,li,[data-testid],svg[class*=fa-]';
 var els=deep(sel).filter(vis);var out=[];window.__reg=els;
 els.forEach(function(e,i){var r=e.getBoundingClientRect();var kind=e.tagName.toLowerCase();var role=(e.getAttribute&&e.getAttribute('role'))||'';
   if(kind==='svg'){var c=String(e.className.baseVal||'').match(/fa-[a-z-]+/);role='icon';var name=c?c[0]:'svg';}else{var name=nm(e);}
   if(!name&&kind!=='input'&&kind!=='textarea')return;
   out.push({k:i,kind:kind,role:role||kind,name:name,value:(e.value!==undefined?String(e.value).slice(0,60):null),
     checked:(e.checked!==undefined?!!e.checked:(e.getAttribute('aria-checked')||null)),
     isInput:(kind==='input'||kind==='textarea'||e.isContentEditable),bbox:[Math.round(r.left),Math.round(r.top),Math.round(r.width),Math.round(r.height)],
     attrs:{cls:String(e.className&&e.className.baseVal!==undefined?e.className.baseVal:e.className||'').slice(0,80),expanded:e.getAttribute('aria-expanded'),sel:e.getAttribute('aria-selected')}});});
 return out;})()"""
FINE_JS = r"""(function(){
 function deep(sel){var out=[];function walk(r){try{[].push.apply(out,r.querySelectorAll(sel));}catch(e){}var a=r.querySelectorAll('*');for(var i=0;i<a.length;i++){if(a[i].shadowRoot)walk(a[i].shadowRoot);}}walk(document);return out;}
 function vis(e){var r=e.getBoundingClientRect();if(r.width<2||r.height<2)return false;var cs=getComputedStyle(e);return cs.visibility!=='hidden'&&cs.display!=='none';}
 function nm(e){return ((e.getAttribute&&(e.getAttribute('aria-label')||e.getAttribute('data-testid')||e.getAttribute('placeholder')))||(e.innerText||e.value||'')).replace(/\s+/g,' ').trim().slice(0,60);}
 var sel='input:not([type=hidden]),textarea,select,button,[role],a[href],[contenteditable],li,[data-testid],.modal,[class*=dialog],[class*=popover]';
 var els=deep(sel).filter(vis);var m={};var idx={};
 els.forEach(function(e){var kind=e.tagName.toLowerCase();var role=(e.getAttribute&&e.getAttribute('role'))||kind;var n=nm(e);
   if(!n){var sv=e.querySelector&&e.querySelector('svg[class*=fa-]');if(sv){var c=String(sv.className.baseVal||'').match(/fa-[a-z-]+/);if(c){n=c[0];role='icon';}}}   // 无文字的图标按钮:按内部 fa-* 图标命名,与 ENUM 的 icon|fa-xxx 同键(闭包对账才能对上)
   if(!n&&kind!=='input'&&kind!=='textarea'&&kind!=='select')return;   // 空名非输入元素:与 ENUM_JS 一致直接丢弃(否则 FINE 产出 'role|'+#idx 空名键,COARSE 永远没有 → 闭包假 gap)
   var base=role+'|'+n;idx[base]=(idx[base]||0)+1;var key=base+'#'+idx[base];
   var cs=getComputedStyle(e);m[key]={v:(e.value!==undefined?String(e.value).slice(0,40):null),c:(e.checked!==undefined?!!e.checked:(e.getAttribute('aria-checked')||null)),
     x:e.getAttribute('aria-expanded'),s:e.getAttribute('aria-selected'),col:cs.color,dsp:cs.display,cls:String(e.className&&e.className.baseVal!==undefined?e.className.baseVal:e.className||'').slice(0,60)};});
 m['_count']=els.length;m['_url']=location.pathname+location.hash;m['_title']=document.title;
 return m;})()"""
COARSE_JS = r"""(function(){
 function deep(sel){var out=[];function walk(r){try{[].push.apply(out,r.querySelectorAll(sel));}catch(e){}var a=r.querySelectorAll('*');for(var i=0;i<a.length;i++){if(a[i].shadowRoot)walk(a[i].shadowRoot);}}walk(document);return out;}
 function vis(e){var r=e.getBoundingClientRect();return r.width>1&&r.height>1;}
 function nm(e){return ((e.getAttribute&&(e.getAttribute('aria-label')||e.getAttribute('placeholder')))||(e.innerText||'')).replace(/\s+/g,' ').trim().slice(0,24).toLowerCase();}
 var els=deep('input:not([type=hidden]),textarea,select,button,[role=button],[role=checkbox],a[href],[contenteditable]').filter(vis);var m={};
 els.forEach(function(e){var k=e.tagName.toLowerCase()+'|'+((e.getAttribute&&e.getAttribute('role'))||'')+'|'+nm(e);m[k]=(m[k]||0)+1;});
 var keys=Object.keys(m).sort().map(function(k){var c=m[k];return k+'#'+(c===1?'1':(c<=3?'2-3':'4+'));});
 var lis=deep('li,[role=listitem]').filter(vis).length;return location.pathname+location.hash+'||'+keys.join(';;')+'||list:'+(lis===0?'0':(lis<=3?'1-3':'4+'))+'||menus:'+deep('[role=menu],[role=dialog]').filter(vis).length;})()"""

PAGE_JS = r"""(function(){var st=null;try{var n=performance.getEntriesByType('navigation')[0];if(n&&n.responseStatus)st=n.responseStatus;}catch(e){}
 var h=document.querySelector('h1');var t=(document.body&&document.body.innerText)||'';
 return {status:st,title:document.title,h1:h?h.innerText.replace(/\s+/g,' ').trim().slice(0,200):null,text:t.slice(0,4000),text_len:t.length};})()"""

class CDPBackend(Backend):
    def __init__(self, evaljs, input_fn, offy=0, reset_fn=None, goto_fn=None, shot_fn=None, op_fn=None):
        self.ev = evaljs; self._input = input_fn; self.offy = offy; self._reset = reset_fn; self._goto = goto_fn; self._shot = shot_fn; self._op = op_fn
    def enum(self): return self.ev(ENUM_JS) or []
    def fine(self): return self.ev(FINE_JS) or {}
    def coarse(self): return self.ev(COARSE_JS) or ""
    def page_info(self):
        try: v = self.ev(PAGE_JS)
        except Exception: return {}
        return v if isinstance(v, dict) else {}
    def reset(self):
        if self._reset: self._reset()
    def goto(self, view):
        if self._goto: self._goto(view)
    def screenshot(self, path):
        if self._shot: self._shot(path)
    def _xy(self, c):
        b = c.get("bbox") if isinstance(c, dict) else None
        if not (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) for v in b)): raise RuntimeError("bad bbox %r" % (b,))
        x, y, w, h = b; return int(x + w / 2), int(y + h / 2 + self.offy)
    def act(self, c, action, arg=None):
        if action == "op":
            if self._op: return self._op(arg)
            raise RuntimeError("no op_fn for precondition recipe")
        if action == "keydown":
            k = str(arg).lower().replace("cmd", "ctrl").replace("esc", "escape").replace(".", "period").replace(",", "comma").replace("/", "slash").replace("'", "quote").replace("`", "backtick")
            k = k.replace("[", "lbracket").replace("]", "rbracket").replace(";", "semicolon").replace("escapeape", "escape")
            return self._input(("hotkey %s" if "+" in k else "key %s") % k)
        if action == "scroll": return self._input("scroll 0 -2000")
        if action == "external": return self._input(str(arg))
        if c is None: raise RuntimeError("action %s needs a control" % action)
        x, y = self._xy(c)
        if action == "click": return self._input("click %d %d" % (x, y))
        if action == "dblclick": return self._input("dblclick %d %d" % (x, y))
        if action == "contextmenu": return self._input("rclick %d %d" % (x, y))
        if action == "hover": return self._input("glideto %d %d sleep 400" % (x, y))
        if action == "type": return self._input('click %d %d sleep 200 text "%s" key enter' % (x, y, str(arg).replace('"', '\\"')))
        if action == "drag":
            x2, y2 = self._xy(arg)
            if x == x2 and abs(y - y2) < 4: raise RuntimeError("drag: source==target")
            return self._input("drag %d %d %d %d sleep 600" % (x, y, x2 + 60, y2 + 4))
        raise RuntimeError("unknown action " + action)
