"""Per-mode temporary overlays. Never patch or disable the underlying keymaps."""
from .i18n import tr
import json
import time
import traceback
import bpy
from bpy.props import StringProperty
from . import bindings as B, availability as V
from .gestures import Gesture, TAP, HOLD, DOUBLE, CANCEL, SLOTS, SIDE, PROTECTED

_added=[]
_live={}
_links={}
_timers={}
_last_error=''
_generation=0
_session_settings=None
_preview=None

def preview(context,plan,area):
    """A temporary addon item, scoped at dispatch to the originating 3D view."""
    global _preview
    if _preview: raise ValueError(tr('Another draft is in use'))
    code=validate(plan)
    if code in _links: raise ValueError(tr('Key muted. Release the target override first.'))
    if B.prefs(context).paused: raise ValueError(tr('Resume overrides to try the draft'))
    if context.mode!=plan['mode']:
        raise ValueError(tr('Switch to ')+B.MODES[plan['mode']][1]+tr(' to try this draft'))
    if not context.window_manager.keyconfigs.addon:
        raise ValueError(tr('No add-on keymap available'))
    configs=context.window_manager.keyconfigs
    _preview=dict(code=code,plan=plan,area=area,window=context.window.as_pointer(),
                  added=None,configs=configs)
    try:
        if code not in _live:
            km=configs.addon.keymaps.new(name=B.MODES[plan['mode']][0],space_type='EMPTY')
            i=km.keymap_items.new(B.ROUTE,plan['key'],'PRESS',**B.mod_args(plan['mask']))
            _preview['added']=(km,i)
            i.properties.code=code
            configs.update()
        why=priority(context,plan)
        if why: raise ValueError(why)
    except Exception:
        end_preview()
        raise

def end_preview():
    global _preview
    old,_preview=_preview,None
    if old and old['added']:
        try:
            km,i=old['added']
            km.keymap_items.remove(i)
            old['configs'].update()
        except (ReferenceError,RuntimeError,ValueError): pass

def records(context):
    p=B.prefs(context)
    if p is None or not p.routes: return {}
    data=json.loads(p.routes)
    if not isinstance(data,dict):
        raise ValueError(tr('Invalid override data'))
    return data

def validate(plan):
    if plan.get('mode') not in B.MODES:
        raise ValueError(tr('Unsupported mode'))
    key=plan.get('key','')
    if not eligible(key):
        raise ValueError(tr('Cannot override this key'))
    if type(plan['mask'])!=int or not 0<=plan['mask']<=15:
        raise ValueError(tr('Invalid modifiers'))
    for limit in ('hold_ms','double_ms'):
        if type(plan[limit])!=int or not 80<=plan[limit]<=1500:
            raise ValueError(tr('Timing must be 80–1500 ms'))
    actions=plan['actions']
    if not actions: raise ValueError(tr('Choose at least one action'))
    for slot,act in actions.items():
        op=act['op']
        if (slot not in SLOTS or op.count('.')!=1 or op.startswith('keyvista.')
            or op==B.NURBS or op=='nemo_kit.key' or not isinstance(act['props'],dict)):
            raise ValueError(tr('Cannot route another shortcut dispatcher as an action'))
        if op==B.PME and act['props'].get('invoke_mode')!='RELEASE':
            raise ValueError(tr('PME menus require direct invocation'))
    return B.uid(plan['mode'],key,plan['mask'])

def eligible(key):
    if key in SIDE: return True
    if key in PROTECTED: return False
    if key in B.MOD_KEYS or key in ('ESC','APP','HYPER','NONE'): return False
    return key in bpy.types.Event.bl_rna.properties['type'].enum_items and (
        (len(key)==1 and key.isalpha()) or key in B.KEY_NAMES or
        key.startswith('NUMPAD_') or (key.startswith('F') and key[1:].isdigit()))

def _uninstall():
    global _generation
    _generation+=1
    end_preview()
    for km,i in reversed(_added):
        try: km.keymap_items.remove(i)
        except (ReferenceError,RuntimeError,ValueError): pass
    _added.clear()
    _live.clear()
    _links.clear()

def linked(plans):
    """An opt-in move masks only a matching source while the target is live."""
    out={}
    for target,plan in plans.items():
        src=plan.get('mute_source')
        if not src: continue
        code=B.uid(plan['mode'],src['key'],src['mask'])
        if (code in plans or code in out or not eligible(src['key']) or src['mask'] not in range(16)
            or src['km']!=B.MODES[plan['mode']][0]):
            raise ValueError(tr('The source is linked to another override. Release it first.'))
        out[code]=(target,src)
    return out

def preview_for(context,code):
    if (_preview and _preview['code']==code and context.area and context.window
        and context.area.as_pointer()==_preview['area']
        and context.window.as_pointer()==_preview['window']):
        return _preview['plan']
    return None

def dispatch_plan(context,plan,states=None,rows=None):
    """Resolve only the gestures that can handle this press, without editing the plan."""
    if defer_to_context(context,plan) or V.mouse_held(context,plan): return None
    if states is None: states=V.inspect(context,plan)
    return V.effective(context,plan,states,rows)

def link_matches(context,plan,src,rows=None,*,active=None):
    if plan.get('mute_source')!=src: return False
    if active is None: active=dispatch_plan(context,plan)
    # A substitute tap is not the original gesture, even if it calls the same operator.
    if not active or not any(active['actions'].get(k) is a and a['op']==src['op'] and a['props']==src['props']
                             for k,a in plan['actions'].items()): return False
    if rows is None:
        db=B.scan(context,plan['mode'],src['key'])
        rows=[r for r in db.get(src['key'],()) if r.matches(src['mask'])]
    rows=[r for r in rows if r.enabled]
    if len(rows)!=1: return False
    r=rows[0]
    return bool(not (r.wild or r.mouse_mod or r.conditional or r.shared_menu)
                and (r.km,r.op,r.prop_sig,r.event)==(src['km'],src['op'],src['sig'],src['event']))

def _mute(context,event,code):
    target,src=_links[code]
    p=preview_for(context,target) or _live.get(target)
    if (not p or context.mode!=p['mode'] or not context.area or context.area.type!='VIEW_3D'
        or not context.region or context.region.type!='WINDOW' or event.type!=src['key']
        or B.mods(event)!=src['mask'] or event.value not in {'PRESS','DOUBLE_CLICK'}): return False
    try:
        return not priority(context,p) and link_matches(context,p,src)
    except (KeyError,AttributeError,RuntimeError,ValueError,ReferenceError): return False

def _install(context, plans):
    _uninstall()
    configs=context.window_manager.keyconfigs
    kc=configs.addon
    if not kc: raise ValueError(tr('No add-on keymap available'))
    for code,plan in plans.items():
        if code!=validate(plan): raise ValueError(tr('Override record mismatch'))
        mode=plan['mode']
        km=kc.keymaps.new(name=B.MODES[mode][0],space_type='EMPTY')
        # The merged user keymap prepends newly appended addon entries.
        i=km.keymap_items.new(B.ROUTE,plan['key'],'PRESS',**B.mod_args(plan['mask']))
        _added.append((km,i))
        i.properties.code=code
        _live[code]=plan
    for code,(target,src) in linked(plans).items():
        km=kc.keymaps.new(name=src['km'],space_type='EMPTY')
        i=km.keymap_items.new(B.ROUTE,src['key'],'PRESS',**B.mod_args(src['mask']))
        _added.append((km,i))
        i.properties.code=code
        _links[code]=(target,src)
    configs.update()

def priority(context,plan):
    """Check the effective order after Blender has merged the map."""
    if not plan: return ''
    if getattr(B.prefs(context),'paused',False): return tr('Paused · Original bindings active')
    mode,key,mask=plan['mode'],plan['key'],plan['mask']
    code=B.uid(mode,key,mask)
    km=context.window_manager.keyconfigs.user.keymaps.get(B.MODES[mode][0])
    if km:
        for i in km.keymap_items:
            if not i.active or i.type!=key or i.value not in {'PRESS','ANY'} or i.key_modifier!='NONE': continue
            if not i.any and (any(getattr(i,k) not in (-1,int(v)) for k,v in B.mod_args(mask).items())
                              or getattr(i,'hyper',0)==1): continue
            if i.idname==B.ROUTE and i.properties.code==code: return ''
            return tr('First handler is ')+i.idname+tr('. Check the original binding first.')
    return tr('Override not found. Apply again.')

def commit(context,code,plan):
    from . import history
    history.record(context,tr('Override · ')+code,history.route(context,code,plan))

def toggle(context):
    from . import history
    flag=not B.prefs(context).paused
    history.record(context,tr('Pause overrides') if flag else tr('Resume overrides'),[history.pause(context,flag)])

def startup():
    global _last_error,_session_settings
    try:
        p=B.prefs(bpy.context)
        if bpy.context.window_manager and p:
            if _session_settings and not p.is_property_set('routes'):
                p.routes,p.hold_ms,p.double_ms,p.paused,p.journal,p.detailed,p.frame_pct,p.key_zoom=_session_settings
            _session_settings=None
            stored=records(bpy.context)
            if stored and not p.paused: _install(bpy.context,stored)
        _last_error=''
    except Exception as exc:
        _uninstall()
        _last_error=str(exc)
        traceback.print_exc()
    return None

def register():
    if not bpy.app.background:
        # One startup pass, after extension preferences exist. No idle polling.
        bpy.app.timers.register(startup,first_interval=0.6,persistent=True)

def cleanup_timers():
    for wm,t in list(_timers.values()):
        try: wm.event_timer_remove(t)
        except (ReferenceError,RuntimeError,ValueError): pass
    _timers.clear()

def unregister():
    global _session_settings
    # User Preferences discards the addon record on disable. Keep plain values
    # only, so re-enabling during this session can recover them without files.
    if not bpy.app.background:
        p=B.prefs(bpy.context)
        if p:
            _session_settings=(p.routes,p.hold_ms,p.double_ms,p.paused,p.journal,p.detailed,p.frame_pct,p.key_zoom)
    if bpy.app.timers.is_registered(startup): bpy.app.timers.unregister(startup)
    cleanup_timers()
    _uninstall()

def defer_to_context(context,plan):
    # Only forward to Blender. Do not run specialized operators ourselves.
    for name in plan.get('context_only',()):
        if name not in B.CONTEXT_ONLY: continue
        if name=='nemo_kit.key':
            region=getattr(context.space_data,'region_3d',None)
            if context.scene.get('ak_compo') and getattr(region,'view_perspective','')=='CAMERA':
                return True
        else:
            try:
                if B.operator_path(name).poll(): return True
            except (KeyError,AttributeError,RuntimeError,ReferenceError):
                continue
    return False

def perform(act,axis=None):
    op=B.operator_path(act['op'])
    if not op.poll(): return {'PASS_THROUGH'}
    props=dict(act['props'])
    if axis: props['constraint_axis']=axis
    # Restore flag enums serialized as arrays.
    if props:
        fields=op.get_rna_type().properties
        for k,v in tuple(props.items()):
            if isinstance(v,list) and getattr(fields.get(k),'is_enum_flag',False):
                props[k]=set(v)
    return op('INVOKE_DEFAULT',**props)

class KEYVISTA_OT_route(bpy.types.Operator):
    """Execute the selected binding in this mode only"""
    bl_idname=B.ROUTE
    bl_translation_context='KeyVista'
    bl_label='KeyVista Shortcut'
    bl_options={'INTERNAL'}
    code: StringProperty(options={'SKIP_SAVE'})

    def _stop(self):
        pair=_timers.pop(id(self),None)
        if pair:
            try: pair[0].event_timer_remove(pair[1])
            except (ValueError,RuntimeError,ReferenceError): pass

    def cancel(self,context):
        self._stop()

    def _fire(self,slot,forward=False,event=None,immediate=False):
        self._stop()
        act=self._plan['actions'].get(slot)
        axis=None
        if act:
            # A new modal transform cannot re-read the event that launched it.
            if (forward and event and event.type in {'X','Y','Z'} and
                not (event.alt or event.ctrl or event.oskey) and
                act['op'] in {'transform.resize','transform.translate','transform.rotate'}
                and not any(act['props'].get('constraint_axis',()))):
                axis=tuple((k==event.type)!=bool(event.shift) for k in 'XYZ')
                forward=False
            try:
                result=perform(act,axis)
                if immediate and 'PASS_THROUGH' in result: return {'PASS_THROUGH'}
            except Exception as exc:
                self.report({'WARNING'}, 'KeyVista · '+str(exc)[:180])
                if immediate: return {'PASS_THROUGH'}
        return {'FINISHED','PASS_THROUGH'} if forward else {'FINISHED'}

    def invoke(self,context,event):
        if self.code in _links:
            return {'FINISHED'} if _mute(context,event,self.code) else {'PASS_THROUGH'}
        draft=preview_for(context,self.code)
        self._is_preview=draft is not None
        p=draft or _live.get(self.code)
        if (not p or context.mode!=p['mode'] or context.area is None
            or context.area.type!='VIEW_3D' or context.region is None or context.region.type!='WINDOW'
            or event.type!=p['key'] or event.value not in {'PRESS','DOUBLE_CLICK'}
            or B.mods(event)!=p['mask']):
            return {'PASS_THROUGH'}
        # Only active gestures participate in timing. Never persist a fallback.
        self._source_plan=p
        p=dispatch_plan(context,p)
        if not p: return {'PASS_THROUGH'}
        if event.is_repeat: return {'CANCELLED'}
        self._plan=p
        self._gen=_generation
        self._area=context.area.as_pointer()
        actions=p['actions']
        if HOLD not in actions and DOUBLE not in actions:
            return self._fire(TAP,immediate=True)
        self._state=Gesture(p['key'],time.monotonic(),
                            p['hold_ms'] if HOLD in actions else 0,
                            p['double_ms'] if DOUBLE in actions else 0)
        wm=context.window_manager
        try:
            self._timer=wm.event_timer_add(0.012,window=context.window)
            _timers[id(self)]=(wm,self._timer)
            wm.modal_handler_add(self)
        except Exception:
            self._stop()
            raise
        return {'RUNNING_MODAL'}

    def modal(self,context,event):
        try:
            if (self._gen!=_generation or context.mode!=self._plan['mode'] or
                (self._is_preview and (not _preview or _preview['plan'] is not self._source_plan)) or
                not context.area or context.area.as_pointer()!=self._area):
                self._stop()
                return {'CANCELLED','PASS_THROUGH'}
            slot,forward=self._state.feed(event.type,event.value,time.monotonic(),
                                          event.is_repeat,B.mods(event)==self._plan['mask'])
            if slot==CANCEL:
                self._stop()
                return {'CANCELLED','PASS_THROUGH'} if forward else {'CANCELLED'}
            if slot:
                return self._fire(slot,forward,event)
            if forward or event.type in {'MOUSEMOVE','INBETWEEN_MOUSEMOVE','TIMER'}:
                return {'PASS_THROUGH'}
            return {'RUNNING_MODAL'}
        except Exception as exc:
            self._stop()
            self.report({'WARNING'},str(exc)[:140])
            return {'CANCELLED'}
