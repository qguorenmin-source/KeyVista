"""Keyboard and mouse map. Only confirmed changes reach preferences."""
from .i18n import tr
import copy
import time
import traceback
import bpy
from bpy.props import StringProperty,EnumProperty
from . import bindings as B, picker, router, paint, sizing, trial, history as H, catalog as C
from .editing import Editing
from . import availability as V
from .gestures import SLOTS,HOLD,DOUBLE,TAP,Gesture,SIDE,PROTECTED,WHEEL,NAMES,CANCEL

_session=None
_choices=[]
_values=[]
_kind=''

def close_all():
    global _session
    if _session is not None:
        _session.close()
    _choices.clear()
    _values.clear()

def _items(self,context):
    return _choices

class KEYVISTA_OT_find(bpy.types.Operator):
    'Find by name, add-on or operator ID'
    bl_idname='keyvista.find'
    bl_translation_context='KeyVista'
    bl_label='Find Action'
    bl_options={'INTERNAL'}
    bl_property='result'
    result: EnumProperty(translation_context='KeyVista',items=_items,name='Search',options={'SKIP_SAVE'})

    def invoke(self,context,event):
        if not _choices or not _session: return {'CANCELLED'}
        context.window_manager.invoke_search_popup(self)
        # The search pop-up creates its own operator for execution.
        return {'FINISHED'}

    def execute(self,context):
        if _session and self.result and _values:
            try: _session.choose(context,_kind,_values[int(self.result)])
            except Exception as exc:
                _session.note=tr('No changes · ')+str(exc)
            _session.redraw()
        return {'FINISHED'}

def _filter_update(self,context):
    if _session is not None and _session.filter_open:
        _session.query=self.query.strip()
        _session.rebuild()
        _session.redraw()

class KEYVISTA_OT_filter_keys(bpy.types.Operator):
    'Search by action, add-on, ID, hold, double or conflict. Separate terms with spaces.'
    bl_idname='keyvista.filter_keys'
    bl_translation_context='KeyVista'
    bl_label='Highlight Keys'
    bl_options={'INTERNAL'}
    query:StringProperty(translation_context='KeyVista',name='Keywords',options={'SKIP_SAVE','TEXTEDIT_UPDATE'},update=_filter_update)
    def invoke(self,context,event):
        if not _session: return {'CANCELLED'}
        self._old=_session.query
        _session.filter_open=True
        self.query=self._old
        return context.window_manager.invoke_props_dialog(self,width=390,confirm_text=tr('Keep highlights'))
    def draw(self,context):
        col=self.layout.column()
        col.activate_init=True
        col.prop(self,'query',text='',icon='VIEWZOOM')
        col.label(text=tr('Try an action, add-on, hold, double or conflict'))
        if _session: col.label(text=tr('Matched ')+str(len(_session.hits_by_key))+tr(' keys, including modifier combinations'))
    def execute(self,context):
        if not _session: return {'CANCELLED'}
        _filter_update(self,context)
        _session.filter_open=False
        return {'FINISHED'}
    def cancel(self,context):
        if _session:
            _session.filter_open=False
            _session.query=self._old
            _session.rebuild()
            _session.redraw()

class KEYVISTA_OT_toggle(bpy.types.Operator):
    'Pause or resume overrides in all modes without losing actions or timing'
    bl_idname='keyvista.toggle'
    bl_translation_context='KeyVista'
    bl_label='Pause or Resume Overrides'

    def execute(self,context):
        try:
            flag=not B.prefs(context).paused
            H.record(context,tr('Pause overrides') if flag else tr('Resume overrides'),[H.pause(context,flag)],_session)
            if _session: _session.refresh(context)
        except Exception as exc:
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

class KEYVISTA_OT_release_all(bpy.types.Operator):
    'Remove KeyVista overrides only. Direct source edits will remain.'
    bl_idname='keyvista.release_all'
    bl_translation_context='KeyVista'
    bl_label='Release All Overrides'
    code: StringProperty(default='',options={'SKIP_SAVE'})

    def invoke(self,context,event):
        return context.window_manager.invoke_confirm(self,event,
            title=tr('Release this override?') if self.code else tr('Release all overrides?'),
            message=tr('Remove custom gestures and restore underlying bindings.'),confirm_text=tr('Release override'))

    def execute(self,context):
        try:
            codes=[self.code] if self.code else list(router.records(context))
            edits=[a for code in codes for a in H.route(context,code,None)]
            if not self.code and B.prefs(context).paused: edits.append(H.pause(context,False))
            H.record(context,tr('Release override') if self.code else tr('Release All Overrides'),edits,_session)
            if _session: _session.refresh(context)
        except Exception as exc:
            self.report({'WARNING'},str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}

def _draw():
    s=_session
    if not s or not bpy.context.region or bpy.context.region.as_pointer()!=s.region or s.failed: return
    try: paint.draw(bpy.context,s)
    except Exception:
        traceback.print_exc()
        s.failed=True

class Session(Editing):
    @property
    def note(self):
        return self._note

    @note.setter
    def note(self,value):
        self._note=value
        self.note_time=time.monotonic()

    def __init__(self,context,region,focus):
        self.area=context.area.as_pointer()
        self.region=region.as_pointer()
        self.window=context.window.as_pointer()
        self.draw_handle=None
        self.failed=False
        self.trial=None
        self.layout=None
        sizing.init(self,context)
        self.hits=[]
        self.mx=self.my=-1
        self.block_hover=False
        self.mode=context.mode if context.mode in B.MODES else 'OBJECT'
        self.key='S'
        self.sticky=self.physical=0
        self.source=None
        self.status='all'
        self.query=''
        self.filter_open=False
        self.opening=None
        self.quick=None
        self.backup_list=[]
        self.detailed=getattr(B.prefs(context),'detailed',True)
        self.page='main'
        self.confirm=None
        self.capture_lock=self.capture_held=0
        self.draft=None
        self.scroll=0
        self.number=None
        self.note='' if context.mode in B.MODES else tr('Unsupported mode. Previewing Object Mode.')
        if focus:
            mode,key,mask=focus.split(':')
            if mode in B.MODES:
                self.mode,self.key,self.sticky=mode,key,int(mask)
        self.device=B.device(self.key)
        self.key_memory={'keys':'S','pad':'NUMPAD_5','mouse':SIDE[0]}
        self.key_memory[self.device]=self.key
        self.sample=None
        self.sample_timer=None
        self.sample_label=''
        self.sample_result=''
        self.sample_actions={}
        self.refresh(context)

    def redraw(self):
        if bpy.context.screen:
            for area in bpy.context.screen.areas:
                if area.as_pointer()==self.area: area.tag_redraw()

    def close(self):
        global _session
        if self.trial=='draft': router.end_preview()
        self.trial=None
        self.stop_sample()
        if self.draw_handle is not None:
            try: bpy.types.SpaceView3D.draw_handler_remove(self.draw_handle,'WINDOW')
            except (ValueError,ReferenceError,RuntimeError): pass
            self.draw_handle=None
        if _session is self: _session=None
        self.redraw()

    def refresh(self,context):
        self.db=B.scan(context,self.mode)
        self.external=C.extra_maps(context,self.mode)
        self.log=H.stacks(context)
        self.plans=router.records(context)
        self.paused=getattr(B.prefs(context),'paused',False)
        self.bad={code:router.priority(context,plan) for code,plan in self.plans.items() if plan['mode']==self.mode}
        self.health={}
        self.effective={}
        self.links={}
        for code,p in self.plans.items():
            if p['mode']!=self.mode: continue
            state=V.inspect(context,p)
            self.health[code]=state
            self.effective[code]=None if self.bad.get(code) else V.effective(
                context,p,state,self.filtered(p['key'],p['mask']))
        for origin,(target,src) in router.linked(self.plans).items():
            plan=self.plans[target]
            if plan['mode']!=self.mode or self.bad.get(target): continue
            if (router.link_matches(context,plan,src,self.filtered(src['key'],src['mask']))
                and any(a['op']==src['op'] and a['props']==src['props'] and self.health[target][k].usable
                        for k,a in plan['actions'].items())):
                self.links[origin]=plan
        self.index=C.index(self)
        self.rebuild()

    def filtered(self,key,mask):
        return [r for r in self.db.get(key,[]) if r.matches(mask)]

    def stop_sample(self):
        if self.sample_timer:
            wm,timer=self.sample_timer
            try: wm.event_timer_remove(timer)
            except (ReferenceError,RuntimeError,ValueError): pass
        self.sample_timer=None
        self.sample=None

    def finish_sample(self,slot):
        action=self.sample_actions.get(slot,{})
        self.sample_result=NAMES.get(slot,tr('Cancel'))+'  ·  '+(B.display_name(action) if action else tr('Unassigned'))
        self.stop_sample()

    def preview_event(self,context,event):
        """Dry run on the overlay: use the dispatch clock, never call an operator."""
        key=event.type
        now=time.monotonic()
        down=event.value in {'PRESS','DOUBLE_CLICK'}
        mask=self.sticky|B.mods(event)
        if self.sample:
            g=self.sample
            if key not in (g.key,'TIMER') or (down and mask!=self.sample_mask):
                self.stop_sample()
                self.sample_result=tr('Canceled')
            else:
                slot,_=g.feed(key,event.value,now,event.is_repeat,mask==self.sample_mask)
                if slot: self.finish_sample(slot)
                elif g.waiting: self.sample_result=tr('Waiting for second press…')
                return
        if not down or key not in SIDE: return
        self.sample_label=B.title(key,mask)
        self.sample_mask=mask
        if self.draft:
            if self.key!=key or self.mask!=mask:
                self.sample_result=tr('Different from the draft combination')
                return
        else:
            self.physical=B.mods(event)
            self.device='mouse'
            self.key=key
            self.page='main'
            self.scroll=0
            self.rebuild()
        p=self.draft or self.effective.get(self.code)
        actions=p['actions'] if p else self.actions
        self.sample_actions=actions
        if DOUBLE not in actions and HOLD not in actions:
            self.finish_sample(TAP)
            return
        hold=p['hold_ms'] if p else getattr(self.owners.get(HOLD),'ms',300)
        double=p['double_ms'] if p else context.preferences.inputs.mouse_double_click_time
        self.sample=Gesture(key,now,hold if HOLD in actions else 0,double if DOUBLE in actions else 0)
        self.sample_result=tr('Pressed…')
        wm=context.window_manager
        self.sample_timer=wm,wm.event_timer_add(.02,window=context.window)

    def switch_device(self,device):
        if self.draft:
            self.note=tr('Apply or cancel the draft first')
            return
        self.device=device
        if not self.recording:
            self.page='main'
            self.scroll=0
            self.select(self.key_memory[device])

    @property
    def recording(self):
        return bool(self.confirm and not self.confirm[2])
    @property
    def preview_mask(self):
        return self.capture_lock|self.capture_held if self.recording else self.mask
    def rebuild(self):
        self.mask=self.sticky|self.physical
        compare=self.preview_mask
        self.states={}
        self.sources={}
        self.hints={}
        self.mouse_labels={}
        self.current={}
        self.hits_by_key=C.match(self)
        for key,group in self.index.items():
            info=group.get(compare)
            if not info: continue
            self.current[key]=info
            self.states[key]=info.state
            self.sources[key]=info.sources
            if info.hint: self.hints[key]=info.hint
            if info.label and (key in SIDE or key in PROTECTED): self.mouse_labels[key]=info.label
        self.select(self.key)

    def select(self,key):
        self.key=key
        self.key_memory[B.device(key)]=key
        self.code=B.uid(self.mode,key,self.mask)
        self.plan=self.plans.get(self.code)
        self.rows=self.filtered(key,self.mask)
        self.actions,self.owners,self.conflicts=B.summarize(self.rows)
        self.combinations=[]
        self.outside=C.elsewhere(self,key,self.mask)
        for m,info in self.index.get(key,{}).items():
            if not info.active: continue
            self.combinations.append((m,info.hint,info.managed))
        self.scroll=max(0,min(self.scroll,len(self.rows)-4))
        self.warn=False
        plan=self.draft or self.plan
        if self.draft: self.message=tr('Draft only · Apply to change bindings')
        elif self.bad.get(self.code):
            self.warn=not self.paused
            self.message=self.bad[self.code]
        elif self.code in self.links:
            target=self.links[self.code]
            self.message=tr('Muted · Moved to ')+B.title(target['key'],target['mask'])+tr(' · Release target to restore')
            self.warn=True
        elif plan and any(not v.usable for v in self.health.get(self.code,{}).values()):
            errors=[NAMES[k]+' · '+v.label for k,v in self.health[self.code].items() if not v.usable]
            active=self.effective.get(self.code)
            hint=tr('Use original') if not active else tr('Other gestures active')
            if active and TAP in active['actions'] and TAP in self.health[self.code] and not self.health[self.code][TAP].usable:
                hint=tr('Tap uses ')+B.display_name(active['actions'][TAP])
            self.message=tr(', ').join(errors)+' · '+hint
            self.warn=True
        elif plan and plan.get('mute_source'):
            src=plan['mute_source']
            title=B.title(src['key'],src['mask'])
            self.message=title+(tr(' muted · Release to restore') if B.uid(self.mode,src['key'],src['mask']) in self.links else tr(' changed · Original kept'))
        elif plan:
            self.message=(tr('Tap waits for the double interval') if DOUBLE in plan['actions'] else
                          tr('Tap on release · Hold at threshold') if HOLD in plan['actions'] else tr('Tap fires on press'))
        elif self.conflicts:
            self.message=tr('Pick a priority under Conflicts')
            self.warn=True
        elif any(r.mouse_mod for r in self.rows):
            self.message=tr('Also bound to ')+next(r.desc for r in self.rows if r.mouse_mod)+tr(' · See Sources')
        elif self.rows and not self.actions:
            self.message=tr('See Sources for other events and conditions')
        elif self.rows:
            self.message=tr('Current mode and shared keymaps')
        else: self.message=tr('No regular binding in this mode')

    def in_filter(self,key,st):
        if st=='empty' and self.status=='empty' and not self.query and not self.source: return True
        if self.status=='all' and not self.query and not self.source: return True
        return key in self.hits_by_key

    def jump(self,key):
        if self.query or self.source or self.status in ('changed','own','inactive','conflict',DOUBLE,HOLD):
            match=self.hits_by_key.get(key,self.mask)
            if match!=self.mask:
                self.sticky,self.physical=match,0
                self.key=key
                self.rebuild()
                return
        self.select(key)

    def pick(self,context,kind):
        global _kind,_choices,_values
        items=picker.choices(kind,context,self)
        if not items: self.note=tr('No results'); return
        _kind=kind
        _choices=[(str(i),lab,info,i) for i,(lab,info,v) in enumerate(items)]
        _values=[v for lab,info,v in items]
        bpy.ops.keyvista.find('INVOKE_DEFAULT')

    def choose(self,context,kind,value):
        if kind=='mode':
            self.mode=value
            self.page='main'
            self.refresh(context)
        elif kind=='source':
            self.source=value
            self.rebuild()
        elif kind=='status':
            self.status=value
            self.rebuild()
        elif kind=='locate':
            self.key,self.sticky,raw=value
            self.device=B.device(self.key)
            self.physical=0
            self.status='all'
            self.query=''
            self.source=None
            self.scroll=0
            self.page='raw' if raw else 'main'
            self.rebuild()
        elif self.draft and kind in SLOTS:
            self.draft['actions'][kind]=copy.deepcopy(value)
            self.note=tr('Added to draft · ')+value['name']
            self.select(self.key)

    def begin(self,context):
        if self.key in PROTECTED: raise ValueError(tr('Primary buttons and wheel are read only'))
        if not router.eligible(self.key): raise ValueError(tr('Overrides unavailable for this key'))
        if self.code in self.links: raise ValueError(tr('Key muted. Release the target override first.'))
        p=B.prefs(context)
        if not p: raise ValueError(tr('Install and enable KeyVista first'))
        if self.plan:
            self.draft=copy.deepcopy(self.plan)
        else:
            hold=self.owners.get(HOLD)
            hold_ms=hold.ms if hold and hold.ms else p.hold_ms
            self.draft=dict(mode=self.mode,key=self.key,mask=self.mask,hold_ms=min(1500,max(80,hold_ms)),
                            double_ms=p.double_ms,actions=copy.deepcopy(self.actions))
        self.sticky=self.mask
        self.physical=0
        self.select(self.key)
        if self.conflicts: self.note=tr('Review the suggested actions before applying.')

    def cancel_draft(self):
        self.draft=None
        self.number=None
        self.select(self.key)

    def review(self,context):
        router.validate(self.draft)
        current=[r for r in self.filtered(self.key,self.mask) if r.enabled]
        from . import assignment
        assignment.guard(self.key,current,self.draft)
        router.linked({**self.plans,self.code:self.draft})
        actions=self.draft['actions']
        lines=[B.MODES[self.mode][1]+'    '+B.title(self.key,self.mask)+'    ·    '+str(len(current))+tr(' underlying bindings kept'),
               tr('Only selected actions run. Release to restore originals.')]
        if current: lines.append(tr('Sources   ')+ ' / '.join(dict.fromkeys(r.source for r in current)))
        if DOUBLE in actions and TAP in actions: lines.append(tr('Tap waits {} ms.').format(self.draft['double_ms']))
        elif HOLD in actions: lines.append(tr('Hold {} ms. Release earlier to tap immediately.').format(self.draft['hold_ms']))
        if self.paused: lines[1]=tr('Paused. Resume overrides in the sidebar to activate.')
        if TAP in actions and (HOLD in actions or DOUBLE in actions):
            lines.append(tr('If tap is unavailable, ')+(tr('Use original key') if self.draft.get('fallback_native') else tr('Keep available gestures')))
        self.confirm=(tr('Apply override?'),lines,('commit',))

    def run(self,context,cmd):
        tag,*arg=cmd
        if self.number and tag!='number':
            if not self.finish_number(): return
        if tag=='try':
            trial.enter(self,context)
            return
        if sizing.command(self,context,tag,arg): return
        if tag=='cancel_confirm':
            self.block_hover=True
            self.confirm=None
            self.device=B.device(self.key)
            self.rebuild()
            return
        if self.page=='priority' and tag not in {
                'priority_tab','limits','prefer','link_source','assign_commit','assign_review','priority_move','ok','back','raw','close','exit','noop'}:
            self.note=tr('Confirm priority or go back')
            return
        if tag=='device':
            self.switch_device(arg[0])
            return
        if tag=='pad':
            self.switch_device('keys' if self.device=='pad' else 'pad')
            return
        if self.recording:
            if tag=='trigger':
                self.to_slot=arg[0]
            elif tag=='from_gesture':
                self.from_slot=arg[0]
            elif tag=='same_key':
                self.propose_move(context,self.key,self.mask)
            elif tag=='key':
                if arg[0] in B.MOD_KEYS:
                    self.capture_lock^=B.MOD_KEYS[arg[0]]
                    self.rebuild()
                else: self.propose_move(context,arg[0],self.preview_mask)
            elif tag=='clear_mod':
                self.capture_lock=self.capture_held=0
                self.rebuild()
            return
        if tag=='ok':
            self.block_hover=True
            task=self.confirm[2]
            self.confirm=None
            if task: return self.run(context,task)
            return
        if self.special(context,tag,arg): return
        if tag=='close':
            if self.draft: self.confirm=(tr('Discard pending changes?'),[tr('Your draft will be lost.')],('exit',))
            else: return 'exit'
        elif tag=='exit': return 'exit'
        elif tag=='discard': self.cancel_draft()
        elif tag=='noop': return
        elif tag=='back':
            self.page='main'
            self.quick=None
        elif tag=='combos': self.page='combos'; self.scroll=0
        elif tag=='combo':
            self.page='main'
            self.sticky,self.physical=arg[0],0
            self.scroll=0
            self.rebuild()
        elif tag=='pick':
            if self.draft and arg[0] in {'mode','locate'}: self.note=tr('Apply or cancel the draft first'); return
            self.pick(context,arg[0])
        elif tag=='reset_filter':
            self.source=None
            self.status='all'
            self.query=''
            self.rebuild()
        elif tag=='refresh':
            if self.draft: self.note=tr('Apply or cancel the draft first'); return
            self.refresh(context)
            self.note=tr('Keymap refreshed')
        elif tag in {'key','clear_mod'}:
            if self.draft: self.note=tr('Apply or cancel the draft first'); return
            self.page='main'
            self.scroll=0
            if tag=='clear_mod':
                self.sticky=self.physical=0
                self.rebuild()
            elif arg[0] in B.MOD_KEYS:
                self.sticky^=B.MOD_KEYS[arg[0]]
                self.rebuild()
            else: self.jump(arg[0])
        elif tag in {'raw','select_raw'}:
            self.page='raw'
            self.scroll=0
            if arg and arg[0] in self.owners:
                self.scroll=min(self.rows.index(self.owners[arg[0]]),max(0,len(self.rows)-4))
        elif tag in {'edit','edit_slot'}:
            self.begin(context)
            if tag=='edit_slot': self.pick(context,arg[0])
        elif tag=='fallback':
            if self.draft.get('fallback_native'): self.draft.pop('fallback_native')
            else: self.draft['fallback_native']=True
        elif tag=='drop': self.draft['actions'].pop(arg[0],None)
        elif tag=='number':
            self.number=(arg[0],'')
            self.note=tr('Enter 80–1500 ms. Enter confirms, Esc cancels.')
        elif tag=='time':
            field=arg[0]+'_ms'
            self.draft[field]=max(80,min(1500,self.draft[field]+arg[1]))
        elif tag=='apply': self.review(context)
        elif tag=='release':
            lines=[B.title(self.key,self.mask)+'  ·  '+B.MODES[self.mode][1],
                   tr('Remove this override and restore underlying actions.')]
            src=self.plan.get('mute_source') if self.plan else None
            if src: lines.append(tr('Also unmute {}.').format(B.title(src['key'],src['mask'])))
            self.confirm=(tr('Release override?'),lines,('commit_release',))
        elif tag in {'commit','commit_release'}:
            self.check_live(context,[self.key])
            edits=H.route(context,self.code,None if tag=='commit_release' else self.draft)
            H.record(context,(tr('Release override') if tag=='commit_release' else tr('Edit override') if self.plan else tr('Override'))+' · '+B.title(self.key,self.mask),edits,self)
            self.draft=None
            self.refresh(context)
            self.note=tr('Original bindings restored') if tag=='commit_release' else tr('Applied · ')+B.title(self.key,self.mask)
        elif tag=='move':
            self.change_start(context,arg[0])
        elif tag in {'remove','remove_all','enable','reset'}:
            r=self.rows[arg[0]]
            if r.mouse_mod: raise ValueError(tr('PME manages this combination'))
            if r.shared_menu and tag in {'remove','remove_all'}:
                if tag=='remove_all':
                    title=tr('Unbind this menu in all scopes?')
                    lines=H.shared_lines(r,r.name+'  ·  '+B.title(r.key,r.mask))
                else:
                    title=tr('Unbind menu in {} only?').format(r.scope)
                    lines=[r.name+'  ·  '+B.title(r.key,r.mask),
                           tr('Other unchanged scopes · {}').format(len(r.maps)-1),
                           tr(', ').join(B.map_title(n) for n in r.maps if n!=r.km),
                           tr('Menu contents are preserved. Undo in History.')]
                self.confirm=(title,lines,('change',arg[0],tag,None,0))
                return
            heading={'remove':tr('Unbind PME menu?') if r.pm else tr('Disable shortcut?'),'enable':tr('Enable again?'),'reset':tr('Restore default binding?')}[tag]
            extra=tr('Menu contents stay intact. Reassign via PME or KeyVista.') if r.pm else tr('Direct source edit. Releasing an override will not undo it.')
            text=[r.name+'   ·   '+B.title(r.key,r.mask),tr('Scope · ')+r.scope+'   /   '+r.source,extra]
            if r.op==B.NURBS: text.append(tr('This entry controls tap and hold. Native binding stays.'))
            self.confirm=(heading,text,('change',arg[0],tag,None,0))
        elif tag=='change':
            idx,how,key,mask=arg
            r=self.rows[idx]
            self.check_live(context,[k for k in [r.key,key] if k])
            if how=='move':
                current=[v for v in self.filtered(key,mask) if v.enabled]
                if current or B.uid(self.mode,key,mask) in self.plans:
                    raise ValueError(tr('Target taken. Choose again.'))
                if r.km in B.SHARED and C.elsewhere(self,key,mask): raise ValueError(tr('Already used in a shared scope'))
            action=H.edit(context,r,how,key,mask)
            name={'move':tr('Move binding'),'remove_all':tr('Unbind all'),'enable':tr('Enabled'),'remove':tr('Unbind') if r.pm else tr('Disable'),'reset':tr('Default')}[how]
            H.record(context,name+' · '+r.name,[action],self)
            if how=='move':
                self.key,self.sticky,self.physical=key,mask,0
                self.device=B.device(key)
                self.page='raw'
            self.refresh(context)
            if not self.rows: self.page='main'
            self.note=tr('Updated source · ')+B.title(self.key,self.mask)

    def finish_number(self):
        slot,text=self.number
        if text and not 80<=int(text)<=1500:
            self.note=tr('Enter 80–1500 ms or press Esc.')
            return False
        if text: self.draft[slot+'_ms']=int(text)
        self.number=None
        self.note=''
        return True

    def handle(self,context,event):
        if self.trial: return trial.handle(self,context,event)
        e=event.type
        down=event.value in {'PRESS','DOUBLE_CLICK'}
        if self.failed: return 'exit'
        if e=='WINDOW_DEACTIVATE':
            # Focus changes cancel transient input, never the overlay or its draft.
            if self.sample:
                self.stop_sample()
                self.sample_result=tr('Canceled')
            if self.drag:
                if self.drag[0]=='resize': self.frame_pct=self.drag[3]
                else: self.pan=self.drag[3]
                self.drag=None
                self.note=''
            self.mx=self.my=-1
            if self.capture_held or self.physical:
                if self.confirm or self.draft or self.page in {'conflict','priority'}:
                    self.sticky=self.mask
                self.capture_held=self.physical=0
                self.rebuild()
            return 'pass'
        if e=='TAB' and event.alt: return
        if e.startswith('TIMER'):
            if self.sample and e=='TIMER':
                self.preview_event(context,event)
                if not self.sample: self.redraw()
            return 'pass'
        if e=='INBETWEEN_MOUSEMOVE': return
        if context.area is None or context.area.as_pointer()!=self.area:
            if context.screen and any(a.as_pointer()==self.area and a.type=='VIEW_3D' for a in context.screen.areas):
                return 'pass'
            return 'exit'
        if context.area.type!='VIEW_3D': return 'exit'
        reg=next((r for r in context.area.regions if r.as_pointer()==self.region),None)
        if not reg: return 'exit'
        self.mx,self.my=event.mouse_x-reg.x,event.mouse_y-reg.y
        if sizing.handle(self,context,event): return
        if self.sample and e not in SIDE and e!='MOUSEMOVE' and e not in B.MOD_KEYS:
            self.stop_sample()
            self.sample_result=tr('Canceled')
        if e=='MOUSEMOVE':
            self.block_hover=False
            if self.note and not self.number and time.monotonic()-self.note_time>2.5: self.note=''
            return
        if self.number and down and e!='LEFTMOUSE':
            slot,text=self.number
            if e in {'ESC','RIGHTMOUSE'}: self.number=None; self.note=''
            elif e in {'RET','NUMPAD_ENTER','TAB'}: self.finish_number()
            elif e=='BACK_SPACE': self.number=(slot,text[:-1])
            else:
                v=B.KEY_NAMES.get(e,e.removeprefix('NUMPAD_'))
                if len(v)==1 and v.isdigit() and len(text)<4: self.number=(slot,text+v)
            return
        if down and e in {'ESC','RIGHTMOUSE'}:
            self.note=''
            if self.confirm: self.run(context,('cancel_confirm',))
            elif self.draft: self.cancel_draft()
            elif self.page!='main': self.page='main'; self.scroll=0; self.quick=None
            else: return 'exit'
            return
        if self.recording and e in B.MOD_KEYS:
            b=B.MOD_KEYS[e]
            self.capture_held=(B.mods(event)|b) if down else (B.mods(event)&~b)
            self.rebuild()
            return
        if self.recording and down and router.eligible(e):
            self.propose_move(context,e,self.capture_lock|B.mods(event))
            return
        if self.confirm and down and e in {'RET','NUMPAD_ENTER'}:
            return self.run(context,('ok',))
        if e=='LEFTMOUSE' and down and self.layout:
            ox,oy,scale=self.layout
            px,py=(self.mx-ox)/scale,(oy-self.my)/scale
            for x,y,w,h,act,tip in reversed(self.hits):
                if x<=px<x+w and y<=py<y+h:
                    if self.confirm and not self.recording and act[0] not in {'ok','cancel_confirm','try','link_source'}: return
                    self.note=''
                    if act[0]=='time' and event.shift:
                        act=(*act[:2],1 if act[2]>0 else -1)
                    return self.run(context,act)
            return
        if self.confirm: return
        over_detail=self.layout and self.mx>=self.layout[0]+870*self.layout[2]
        if e in {'WHEELUPMOUSE','WHEELDOWNMOUSE'} and (
                self.page!='main' or (self.key in PROTECTED and over_detail)):
            limit=self.page_limit()
            self.scroll=max(0,min(limit,self.scroll+(1 if e=='WHEELDOWNMOUSE' else -1)))
            return
        if self.page=='priority': return
        if e in SIDE:
            self.preview_event(context,event)
            return
        if self.draft: return
        if e in B.MOD_KEYS:
            if self.page=='conflict': return
            b=B.MOD_KEYS[e]
            self.physical=(B.mods(event)|b) if down else (B.mods(event)&~b)
            self.scroll=0
            self.rebuild()
        elif down and (router.eligible(e) or (self.device=='mouse' and e in ('MIDDLEMOUSE',*WHEEL))):
            self.physical=B.mods(event)
            self.device=B.device(e)
            self.key=e
            self.page='main'
            self.note=''
            self.rebuild()

class KEYVISTA_OT_open(bpy.types.Operator):
    'Inspect shortcuts, test side buttons and assign gestures by mode'
    bl_idname='keyvista.open'
    bl_translation_context='KeyVista'
    bl_label='KeyVista · Open Keymap'
    bl_options={'BLOCKING'}
    focus: StringProperty(default='',options={'SKIP_SAVE'})

    @classmethod
    def poll(cls,context):
        return context.area and context.area.type=='VIEW_3D' and _session is None

    def invoke(self,context,event):
        global _session
        reg=next((r for r in context.area.regions if r.type=='WINDOW'),None)
        if not reg: return {'CANCELLED'}
        try:
            self._s=_session=Session(context,reg,self.focus)
            _session.draw_handle=bpy.types.SpaceView3D.draw_handler_add(_draw,(),'WINDOW','POST_PIXEL')
            context.window_manager.modal_handler_add(self)
            context.area.tag_redraw()
            return {'RUNNING_MODAL'}
        except Exception as exc:
            close_all()
            traceback.print_exc()
            self.report({'ERROR'},str(exc))
            return {'CANCELLED'}

    def modal(self,context,event):
        if not _session or self._s is not _session: return {'CANCELLED'}
        try:
            outcome=self._s.handle(context,event)
            if outcome=='exit':
                close_all()
                return {'FINISHED'}
            if outcome=='pass': return {'PASS_THROUGH'}
        except (ValueError,RuntimeError,KeyError,TypeError,AttributeError,OSError) as exc:
            self._s.note=tr('Could not complete · ')+str(exc)
            if not isinstance(exc,ValueError): traceback.print_exc()
        except Exception:
            close_all()
            traceback.print_exc()
            return {'CANCELLED'}
        if event.type!='INBETWEEN_MOUSEMOVE': self._s.redraw()
        return {'RUNNING_MODAL'}

    def cancel(self,context):
        close_all()
