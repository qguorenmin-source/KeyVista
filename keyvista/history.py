"""Selective, reversible edits. No global Blender undo calls or whole-profile restore."""
from .i18n import tr
from pathlib import Path
import copy
import hashlib
import json
import os
import tempfile
import time
import bpy
from . import bindings as B, router
from .gestures import PROTECTED, SIDE, NAMES

LIMIT=50
STALE='Bindings changed. Nothing overwritten. Refresh to review.'
def encode(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':'))

def stacks(context):
    p=B.prefs(context)
    if p and p.journal:
        d=json.loads(p.journal)
        if d.get('v')!=1: raise ValueError(tr('History version mismatch. No changes made.'))
        return d
    return dict(v=1,past=[],future=[])

def folder(create=False):
    path=bpy.utils.user_resource('CONFIG',path='keyvista',create=create)
    if not path: raise ValueError(tr('Cannot access local backup folder'))
    return Path(path)

def _save(file,entry):
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=file.parent,
                prefix='kv-',suffix='.tmp',delete=False) as f:
            temp=Path(f.name)
            f.write(encode(entry))
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp,file)
    except OSError as ex:
        if temp: temp.unlink(missing_ok=True)
        raise ValueError(tr('Backup failed. Nothing applied · ')+str(ex)) from ex

def _slot():
    d=folder(True)
    paths=[d/f'keyvista-{i:02}.json' for i in range(LIMIT)]
    return min(paths,key=lambda p:p.stat().st_mtime_ns if p.exists() else 0)

def backups():
    out=[]
    try: d=folder()
    except ValueError: return out
    for f in d.glob('keyvista-[0-9][0-9].json'):
        try:
            obj=json.loads(f.read_text(encoding='utf8'))
            if (obj['v']==1 and obj.get('done') and obj.get('items') and isinstance(obj.get('end'),dict)
                and isinstance(obj['label'],str) and isinstance(obj['when'],str)):
                out.append((f.stat().st_mtime_ns,obj))
        except (OSError,ValueError,KeyError,TypeError,AttributeError): continue
    return [e for _,e in sorted(out,key=lambda a:a[0],reverse=True)]

def _native(kmi):
    return dict(key=kmi.type,mask=B.mods(kmi),active=bool(kmi.active))

def _fingerprint(i):
    return [i.idname,i.value,i.key_modifier,i.direction,bool(i.repeat),int(getattr(i,'hyper',0)),
        [k for k in B.MOD_BITS if getattr(i,k)==-1],B.signature(i)]

def _native_ref(context,item,expected):
    # IDs may change when Blender rebuilds a map. Reacquire only unambiguous records.
    for km in context.window_manager.keyconfigs.user.keymaps:
        if [km.name,km.space_type,km.region_type]!=item['map'] or km.is_modal: continue
        rows=[i for i in km.keymap_items if i.idname==item['op'] and _native(i)==expected
              and _fingerprint(i)==item['sig']]
        if len(rows)==1: return km,rows[0]
    raise ValueError(tr('Binding changed or duplicated. Cannot identify it safely.'))

def shared_lines(row,title):
    lines=[]
    for name in map(B.map_title,row.maps):
        if not lines or len(lines[-1])+len(name)>26: lines.append(name)
        else: lines[-1]+=tr(', ')+name
    if len(lines)>3 or any(len(n)>28 for n in lines):
        raise ValueError(tr('Too many scopes. Review in PME or override this mode only.'))
    return [title,tr('Affects ')+str(len(row.maps))+tr(' scopes')]+lines

def check_shared_target(context,row,key,mask):
    if not row.shared_menu: return
    plans=router.records(context)
    maps={v[0]:k for k,v in B.MODES.items()}
    for name in row.maps:
        mode=maps.get(name)
        if not mode:
            raise ValueError(B.map_title(name)+tr(' cannot be moved across scopes. Override this mode.'))
        if B.uid(mode,key,mask) in plans or any(
            r.enabled and r.matches(mask) for r in B.scan(context,mode,key).get(key,())):
            raise ValueError(B.map_title(name)+tr(' already uses ')+B.title(key,mask)+tr('. PME unchanged'))

def _pm_ref(context,item,expected):
    pm=B.pme_menu(B.find_pme(context),item['menu'])
    if (not pm or pm.any or pm.key_mod!='NONE' or not pm.enabled or
        [pm.km_name,pm.mode,pm.open_mode]!=[expected.get('maps',item['sig'][0]),*item['sig'][1:]] or
        (pm.key,B.mods(pm))!=(expected['key'],expected['mask'])):
        raise ValueError(tr('PME menu changed. Refresh and try again.'))
    return pm

def _default(context,item):
    for km in context.window_manager.keyconfigs.default.keymaps:
        if [km.name,km.space_type,km.region_type]!=item['map']: continue
        i=km.keymap_items.from_id(item['id'])
        if i and _fingerprint(i)==item['sig']: return _native(i)
    return None

def edit(context,r,how,key=None,mask=0):
    if r.protected or key in PROTECTED: raise ValueError(tr('Native mouse control protected'))
    if how=='move':
        if not router.eligible(key) or r.wild: raise ValueError(tr('Reserved or wildcard binding cannot move directly'))
        if (key in SIDE or r.key in SIDE) and r.event not in B.EV_SLOTS:
            raise ValueError(tr('Drag, release and chord events cannot change devices'))
    km,i=B.resolve(context,r)
    a=dict(kind='pme' if r.pm else 'native',name=r.name,source=r.source,
           map=[r.km,r.space,r.region],op=r.op)
    if r.pm:
        pm=B.pme_menu(B.find_pme(context),r.pm)
        if not pm or pm.open_mode!=r.event: raise ValueError(tr(STALE))
        a.update(menu=r.pm,sig=[pm.km_name,pm.mode,pm.open_mode],
                 before=dict(key=r.key,mask=r.mask,maps=pm.km_name))
        _pm_ref(context,a,a['before'])
        if how not in ('move','remove','remove_all'): raise ValueError(tr('Restore this menu in PME'))
        if r.maps and B.pme_maps(pm)!=r.maps: raise ValueError(tr(STALE))
        if r.shared_menu:
            if r.km not in r.maps: raise ValueError(tr(STALE))
            a['shared']=True
            if how=='move': check_shared_target(context,r,key,mask)
            if how=='remove':
                if any(n not in context.window_manager.keyconfigs.user.keymaps for n in r.maps):
                    raise ValueError(tr('Some scopes are not loaded. Cannot split this menu.'))
                a['after']=dict(a['before'],maps='; '.join(n for n in r.maps if n!=r.km))
                return a
        elif how=='remove_all': raise ValueError(tr(STALE))
        a['after']=dict(a['before'],key=key if how=='move' else 'NONE',mask=mask if how=='move' else r.mask)
    else:
        a.update(id=i.id,sig=_fingerprint(i),before=_native(i))
        a['after']=dict(a['before'])
        if how=='move': a['after'].update(key=key,mask=mask)
        elif how in ('remove','enable'): a['after']['active']=how=='enable'
        elif how=='reset':
            d=_default(context,a)
            if not d or not r.modified or d['key'] in PROTECTED:
                raise ValueError(tr('Default entry is ambiguous. No changes made.'))
            a['after']=d
        else: raise ValueError(tr('Unknown operation'))
    return a

def route(context,code,plan):
    old=router.records(context).get(code)
    if plan and router.validate(plan)!=code: raise ValueError(tr(STALE))
    if old==plan: return []
    return [dict(kind='route',code=code,name=B.title((plan or old)['key'],(plan or old)['mask']),
                 before=old,after=copy.deepcopy(plan))]

def pause(context,flag):
    return dict(kind='paused',before=bool(B.prefs(context).paused),after=flag,name=tr('All overrides'))

def identity(a):
    t=a['kind']
    if t=='route': return ('route',a['code'])
    if t=='paused': return ('paused',)
    if t=='pme': return ('pme',a['menu'])
    return ('native',*a['map'],a['id'],encode(a['sig']))

def _scope(a):
    if a['kind']=='route': return a['code'].split(':')[0]
    if a['kind']=='paused' or a.get('shared'): return '*'
    km=a['map'][0]
    return next((m for m,(k,_) in B.MODES.items() if k==km),'*')

def watched(items):
    for a in items:
        # One PME menu can go from several scopes to one within a single session.
        m='*' if a['kind']=='pme' else _scope(a)
        for b in (a['before'],a['after']):
            if isinstance(b,dict) and b['key']!='NONE':
                yield B.uid(m,b['key'],b['mask'])

def guards(context,ids):
    # A guard includes only the affected combinations. Never restore a stale hotkey
    # if another add-on has registered a new competing entry since the edit.
    if not ids: return {}
    bykey={}
    groups={}
    for uid in ids:
        mode,key,mask=uid.split(':')
        allowed=None if mode=='*' else {B.MODES[mode][0],*B.SHARED}
        groups[uid]=[]
        bykey.setdefault(key,[]).append((uid,int(mask),allowed))
    for km in context.window_manager.keyconfigs.user.keymaps:
        if km.is_modal: continue
        for i in km.keymap_items:
            if i.type not in bykey or i.idname==B.ROUTE: continue
            for uid,mask,allowed in bykey[i.type]:
                if allowed and km.name not in allowed and not km.name.startswith('3D View Tool:'): continue
                if i.any or all(getattr(i,k) in (-1,int(v)) for k,v in B.mod_args(mask).items()):
                    groups[uid].append(encode([km.name,_fingerprint(i),_native(i)]))
    return {uid:hashlib.sha256(encode(sorted(v)).encode()).hexdigest() for uid,v in groups.items()}

def _check(context,a,plans,paused):
    t,b,c=a['kind'],a['before'],a['after']
    if t=='route':
        if plans.get(a['code'])!=b: raise ValueError(tr(STALE))
        if c is not None and router.validate(c)!=a['code']: raise ValueError(tr(STALE))
    elif t=='paused':
        if paused!=b or type(c)!=bool: raise ValueError(tr(STALE))
    elif t in ('native','pme'):
        for v in (b,c):
            if v['key'] in PROTECTED or not 0<=v['mask']<=15: raise ValueError(tr('Protected mouse action or combination'))
            if v['key']=='NONE' and t=='pme': continue
            if v['key']!=b['key'] and not router.eligible(v['key']): raise ValueError(tr('Reserved key cannot be changed'))
        if t=='pme':
            pm=_pm_ref(context,a,b)
            if len(B.pme_maps(pm))>1 and not a.get('shared'):
                raise ValueError(tr('Legacy record lacks scope checks. PME menu kept.'))
        else:
            if (a['map'][0] in B.SHARED and a['source']==B.NATIVE
                and (b['key'] in SIDE or c['key'] in SIDE)):
                raise ValueError(tr('Shared mouse shortcut. Use a mode override.'))
            km,i=_native_ref(context,a,b)
            if c!=b and any(x.id!=i.id and x.idname==i.idname and _native(x)==c and
                            _fingerprint(x)==a['sig'] for x in km.keymap_items):
                raise ValueError(tr('Identical entry exists. Nothing overwritten.'))
    else: raise ValueError(tr('Unrecognized record'))

def _set_pm(pm,value):
    # Remove the entry before assigning modifiers so PME never registers a
    # transient intermediate chord.
    if 'maps' in value and pm.km_name!=value['maps']:
        pm.km_name=value['maps']
        if pm.km_name!=value['maps']: raise ValueError(tr('PME scopes changed. Edit canceled.'))
    if pm.key==value['key'] and B.mods(pm)==value['mask']: return
    if pm.key!='NONE': pm.key='NONE'
    for k,v in B.mod_args(value['mask']).items(): setattr(pm,k,v)
    if value['key']!='NONE': pm.key=value['key']

def _write_native(context,a,km,i,c):
    if i.is_user_modified and not i.is_user_defined and _default(context,a)==c:
        km.restore_item_to_default(i)
        return
    if i.type!=c['key']: i.type=c['key']
    if B.mods(i)!=c['mask']:
        for k,v in B.mod_args(c['mask']).items(): setattr(i,k,int(v))
    if bool(i.active)!=c['active']: i.active=c['active']

def _apply(context,items,*,before_write=None):
    p=B.prefs(context)
    kc=context.window_manager.keyconfigs
    original,paused=router.records(context),bool(p.paused)
    plans,flag=dict(original),paused
    for a in items:
        _check(context,a,original,paused)
        if a['kind']=='route':
            if a['after'] is None: plans.pop(a['code'],None)
            else: plans[a['code']]=a['after']
        elif a['kind']=='paused': flag=a['after']
    update_routes=plans!=original or flag!=paused
    if update_routes:
        router.linked(plans)
    natives=[(a,*_native_ref(context,a,a['before'])) for a in items if a['kind']=='native']
    menus=[(a,_pm_ref(context,a,a['before'])) for a in items if a['kind']=='pme']
    if before_write: before_write()
    changed=[]
    updating=False
    try:
        for a,km,i in natives:
            changed.append((a,km,i))
            _write_native(context,a,km,i,a['after'])
        if natives:
            kc.update()
            changed=None
        for a,pm in menus: _set_pm(pm,a['after'])
        if menus: kc.update()
        if update_routes:
            updating=True
            router._install(context,{} if flag else plans)
            p.paused=flag
            if not flag:
                for uid,plan in plans.items():
                    if paused or original.get(uid)!=plan:
                        why=router.priority(context,plan)
                        if why: raise ValueError(why)
            p.routes=encode(plans)
        for a in items: _check(context,invert(a),plans,flag)
        context.preferences.is_dirty=True
    except Exception:
        if updating:
            router._install(context,{} if paused else original)
            p.paused=paused
            p.routes=encode(original)
        for a,pm in menus:
            _set_pm(pm,a['before'])
        if changed is None:
            changed=[(a,*_native_ref(context,a,a['after'])) for a,_,_ in natives]
        for a,km,i in reversed(changed): _write_native(context,a,km,i,a['before'])
        kc.update()
        raise

def invert(a):
    return dict(a,before=a['after'],after=a['before'])

def reverse(e):
    return dict(e,items=[invert(a) for a in reversed(e['items'])],start=e['end'],end=e['start'])

def _with_scopes(a):
    # Older PME entries stored unchanged scopes only in the menu signature.
    if a['kind']!='pme' or ('maps' in a['before'] and 'maps' in a['after']): return a
    maps=a['sig'][0]
    return dict(a,before={'maps':maps,**a['before']},after={'maps':maps,**a['after']})

def merge(opening,entry):
    # Combine only continuous chains. A later external edit blocks session rewind.
    e=copy.deepcopy(opening or dict(items=[],start={},end={}))
    if e.get('broken'): return e
    for k,val in entry['start'].items():
        if k in e['end'] and e['end'][k]!=val: return {'broken':True,'items':[]}
        e['start'].setdefault(k,val)
    e['end'].update(entry['end'])
    for delta in entry['items']:
        delta=_with_scopes(delta)
        first=next((d for d in e['items'] if identity(d)==identity(delta)),None)
        if first:
            if first['kind']=='pme': first.update(_with_scopes(first))
            if first['after']!=delta['before']: return {'broken':True,'items':[]}
            first['after']=delta['after']
            if delta.get('shared'): first['shared']=True
        else: e['items'].append(dict(delta))
    e['items']=[a for a in e['items'] if a['before']!=a['after']]
    return e if e['items'] else None

def desc(a):
    def label(v):
        if a['kind']=='paused': return tr('Paused') if v else tr('Enabled')
        if a['kind']=='route':
            return ' / '.join(NAMES[k]+' '+B.display_name(v['actions'][k]) for k in B.SLOTS if k in v['actions']) if v else tr('Original binding')
        if v['key']=='NONE': return tr('Unbound')
        if 'maps' in v and a['before'].get('maps')!=a['after'].get('maps'):
            scopes=tr(', ').join(B.map_title(n.strip()) for n in v['maps'].split(';'))
            if any(a['before'][k]!=a['after'][k] for k in ('key','mask')):
                return B.title(v['key'],v['mask'])+' · '+scopes
            return scopes
        return B.title(v['key'],v['mask'])+(tr(' (disabled)') if not v.get('active',True) else '')
    return label(a['before'])+' → '+label(a['after'])

def record(context,label,items,session=None,operation='',expected=None):
    if not items: return
    if len(set(identity(a) for a in items))!=len(items):
        raise ValueError(tr('Duplicate settings prevent a safe restore'))
    p=B.prefs(context)
    if not p: raise ValueError(tr('Enable the extension first'))
    history=stacks(context)
    ids=set(watched(items))
    start=guards(context,expected['start'] if expected else ids)
    if expected and start!=expected['start']: raise ValueError(tr(STALE))
    # Validate old fingerprints as recorded, then start the new edit with full PME coverage.
    if expected and not ids.issubset(start) and any(a['kind']=='pme' for a in items):
        start=guards(context,ids)
    entry=dict(v=1,when=time.strftime('%Y-%m-%d %H:%M:%S'),label=label,
               items=[_with_scopes(a) for a in items],start=start,done=False)
    # Keep the last good backup in its slot until the new transaction is complete.
    pending=None
    def stage():
        nonlocal pending
        pending=folder(True)/f'keyvista-{os.getpid()}.pending'
        _save(pending,entry)
    applied=False
    dirty=context.preferences.is_dirty
    try:
        _apply(context,entry['items'],before_write=stage)
        applied=True
        entry['end']=guards(context,start)
        entry['done']=True
        if operation=='undo':
            history['future'].append(history['past'].pop())
        elif operation=='redo':
            history['past'].append(history['future'].pop())
        else:
            history['past']=(history['past']+[entry])[-LIMIT:]
            history['future']=[]
        _save(_slot(),entry)
        p.journal=encode(history)
    except Exception:
        if applied:
            _apply(context,[invert(a) for a in reversed(entry['items'])])
            context.preferences.is_dirty=dirty
        raise
    finally:
        if pending:
            try: pending.unlink(missing_ok=True)
            except OSError: pass
    if session is not None: session.opening=merge(session.opening,entry)
    context.preferences.is_dirty=True

def revisit(context,session,op,selected=None):
    h=stacks(context)
    if op=='undo': e=reverse(h['past'][-1])
    elif op=='redo': e=h['future'][-1]
    else: e=reverse(selected)
    label={'undo':tr('Undo'),'redo':tr('Redo'),'rewind':tr('Restore session'),'restore':tr('Restore one change')}[op]
    record(context,label+' · '+e.get('label',tr('Session changes')),e['items'],session,
           operation=op,expected=e)
