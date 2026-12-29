"""Resolve each gesture independently; build one reversible edit per affected chord."""
from .i18n import tr
from copy import deepcopy
from dataclasses import dataclass
from . import bindings as B, history as H, router, availability as V
from .gestures import TAP,HOLD,DOUBLE,SLOTS,NAMES,PROTECTED

def same(a,b):
    return bool(a and b and a['op']==b['op'] and a['props']==b['props'])

def limitation(r):
    """Explain a row without making it a prerequisite for inspecting its key."""
    if r.mouse_mod: return r.desc+tr(' · Handled by PME'),False
    if r.wild: return tr('Wildcard modifier'),True
    if r.km.startswith('3D View Tool:'): return tr('Active tool only'),True
    if r.event in {'CLICK_DRAG','CHORDS','TWEAK','RELEASE','ANY'}:
        return r.desc+tr(' event'),True
    if r.op in B.CONTEXT_ONLY: return B.CONTEXT_ONLY[r.op],False
    if r.op in {'view3d.view_center_camera','view3d.view_center_lock'}:
        return tr('View centering only'),False
    if r.op==B.PME and not r.pm and r.prop_sig in {'{}',''} and r.event=='PRESS':
        return tr('Missing PME menu name'),False
    if r.conditional and r.op not in B.CONDITION_HINTS: return tr('Context cannot be reproduced safely'),True
    if not r.actions: return tr('Unknown operator arguments'),True
    return '',False

def restrictions(key,rows):
    issues=[]
    if key in PROTECTED or not router.eligible(key):
        issues.append((None,tr('Protected key'),True))
    for r in rows:
        if not r.enabled: continue
        why,blocks=limitation(r)
        if why: issues.append((r,why,blocks))
    return issues

def guard(key,rows,plan=None):
    passthrough=set()
    for r,reason,blocks in restrictions(key,rows):
        if blocks:
            who=r.source+' · '+r.name if r else B.title(key)
            raise ValueError(who+' · '+reason+tr('. Check Sources first.'))
        if r and r.op in B.CONTEXT_ONLY: passthrough.add(r.op)
    if plan is not None:
        mouse=B.mouse_chords(rows)
        if mouse: plan['mouse_chords']=mouse
        else: plan.pop('mouse_chords',None)
        link=plan.get('mute_source')
        if link and not any(a['op']==link['op'] and a['props']==link['props'] for a in plan['actions'].values()):
            plan.pop('mute_source')
        if passthrough: plan['context_only']=sorted(passthrough)
        else: plan.pop('context_only',None)

@dataclass
class Candidate:
    index:int
    action:dict
    row:object=None
    status:object=None
    @property
    def source(self):
        if self.row and self.row.op==B.NURBS and self.action['source']==B.NATIVE:
            return tr('Via NURBS Proto')
        return self.action['source']

class Chord:
    def __init__(self,s,p,key,mask):
        self.code=B.uid(s.mode,key,mask)
        self.title=B.title(key,mask)
        self.rows=s.filtered(key,mask)
        self.limits=restrictions(key,self.rows)
        self.blocked=any(blocks for _,_,blocks in self.limits)
        self.old=s.plans.get(self.code)
        self.options={k:[] for k in SLOTS}
        self.pending=set()
        acts,owners,_=B.summarize(self.rows)
        hold=owners.get(HOLD)
        ms=(hold.ms if hold else 0) or p.hold_ms
        self.plan=deepcopy(self.old or dict(mode=s.mode,key=key,mask=mask,actions=acts,
                        double_ms=p.double_ms,hold_ms=max(80,min(1500,ms))))
        self.actions=self.plan['actions']
        for idx,row in enumerate(self.rows):
            if not row.enabled or limitation(row)[0]: continue
            for slot,action in row.actions.items():
                options=self.options[slot]
                duplicate=next((n for n,v in enumerate(options) if same(v.action,action)),None)
                if duplicate is None:
                    options.append(Candidate(idx,action,row))
                elif row.op==action['op'] and options[duplicate].row.op!=action['op']:
                    # A wrapper forwarding Blender's own tap is the same action.
                    options[duplicate]=Candidate(idx,action,row)
        for slot,choices in self.options.items():
            # Disambiguate parameterized variants also in confirmation and history.
            labels=[v.action['name'] for v in choices]
            for v in choices:
                if labels.count(v.action['name'])>1:
                    args=', '.join(str(val) for k,val in v.action['props'].items() if k!='invoke_mode')
                    v.action=dict(v.action,name=v.action['name']+' · '+(args or v.action['op']))
            if self.old:
                act=self.actions.get(slot)
                if act and not any(same(act,v.action) for v in choices):
                    choices.insert(0,Candidate(-1,act))
            elif self.divided(slot):
                self.pending.add(slot)
                self.actions.pop(slot,None)

    def divided(self,slot):
        values=self.options[slot]
        return any(not same(c.action,values[0].action) for c in values[1:])

    def assign(self,slot,action,ms=0):
        keep=same(action,self.actions.get(slot)) and self.old
        self.actions[slot]=deepcopy(action)
        self.pending.discard(slot)
        if slot==HOLD and ms and not keep:
            self.plan['hold_ms']=max(80,min(1500,ms))

    def choose(self,slot,index):
        v=self.options[slot][index]
        self.assign(slot,v.action,v.row.ms if v.row else 0)

    def remove(self,slot,action):
        if self.old and not same(self.actions.get(slot),action): return
        self.actions.pop(slot,None)
        self.pending.discard(slot)
        remaining=[o for o in self.options[slot] if not same(o.action,action)]
        self.options[slot]=remaining
        if self.divided(slot): self.pending.add(slot)
        elif remaining: self.choose(slot,0)

    def time_hint(self):
        if DOUBLE in self.actions:
            return (tr('Tap delay ') if TAP in self.actions else tr('Double interval '))+str(self.plan['double_ms'])+' ms'
        if HOLD in self.actions: return tr('Hold ')+str(self.plan['hold_ms'])+' ms'
        return tr('Tap on press')

    def changes(self,context):
        return H.route(context,self.code,self.plan if self.actions else None)

class Decision:
    def __init__(self,s,context):
        self.mode=s.mode
        self.source=self.target=Chord(s,B.prefs(context),s.key,s.mask)
        self.slot=next((k for k in SLOTS if k in s.conflicts),TAP)
        self.chord=self.source
        self.moving=False
        self.copy_only=False
        self.link=None
        self.keys=[s.key]
        self.replacements=[]
        self.source_hint=''
        self.chosen=False
        self.show_limits=False

    def inspect(self,context):
        for slot,options in self.chord.options.items():
            for item in options:
                item.status=V.check(context,item.action,poll=context.mode==self.mode)

    def visible(self):
        return self.chord.limits if self.show_limits else self.chord.options[self.slot]

    def unresolved(self):
        for chord in self.chords():
            for slot in SLOTS:
                if slot in chord.pending: return chord,slot

    def chords(self):
        if self.copy_only: return [self.target]
        return [self.source] if self.source is self.target else [self.source,self.target]

    def focus_next(self):
        pair=self.unresolved()
        if pair: self.chord,self.slot=pair
        return bool(pair)

    def relocate(self,s,context,key,mask):
        self.moving=True
        guard(s.key,self.source.rows)
        src,dest=s.from_slot,s.to_slot
        row=s.rows[s.move_index] if s.move_index>=0 else None
        action=(row.actions if row else s.plan['actions'])[src]
        action=next((v.action for v in self.source.options[src] if same(v.action,action)),action)
        origin=self.source
        if key!=s.key or mask!=s.mask:
            self.target=Chord(s,B.prefs(context),key,mask)
            guard(key,self.target.rows)
            self.keys.append(key)
        to=self.target
        self.description=origin.title+' '+NAMES[src]+'  →  '+to.title+' '+NAMES[dest]
        self.action=action
        self.source_hint=tr('Current mode only · Sources kept')
        if to is not origin and row:
            # A raw binding is never rewritten as a side effect of a gesture edit.
            self.copy_only=True
            self.source_hint=tr('Keep source ')+origin.title+tr(' · Override target only')
            if (not origin.old and not row.protected and not row.conditional and not row.shared_menu
                and row.km==B.MODES[s.mode][0] and row.op==action['op'] and not row.wild
                and len(row.actions)==1 and sum(r.enabled for r in origin.rows)==1
                and not to.plan.get('mute_source') and origin.code not in router.linked(s.plans)):
                self.link=dict(key=s.key,mask=s.mask,km=row.km,op=row.op,sig=row.prop_sig,
                               event=row.event,props=deepcopy(action['props']))
        elif to is not origin or dest!=src:
            origin.remove(src,action)
            if to is not origin:
                self.source_hint=tr('Update override, keep underlying keys')
        prior=to.actions.get(dest)
        if prior and not same(prior,action): self.replacements=[prior['name']]
        if dest in to.pending:
            self.replacements=list(dict.fromkeys(o.action['name'] for o in to.options[dest] if not same(o.action,action)))
        ms=0
        if src==HOLD and dest==HOLD:
            ms=row.ms if row else s.plan['hold_ms']
        if src==DOUBLE and dest==DOUBLE and not row:
            to.plan['double_ms']=s.plan['double_ms']
        to.assign(dest,action,ms)
        self.chosen=True

    def edits(self,context):
        if self.unresolved(): raise ValueError(tr('Pick a winner for each conflicting gesture'))
        edits=[]
        for chord in self.chords():
            guard(chord.plan['key'],chord.rows,chord.plan)
            edits.extend(chord.changes(context))
        proposed=router.records(context)
        for e in edits:
            if e['after'] is None: proposed.pop(e['code'],None)
            else: proposed[e['code']]=e['after']
        router.linked(proposed)
        if not edits: raise ValueError(tr('Already preferred'))
        return edits

    def review(self,s,context):
        s.check_live(context,self.keys)
        if self.focus_next():
            self.inspect(context)
            s.page='priority'
            s.scroll=0
            s.note=tr('Choose the ')+self.chord.title+tr(' · ')+NAMES[self.slot]+tr(' action')
            return
        if not self.chosen: raise ValueError(tr('Click Prefer on a candidate first'))
        self.edits(context)
        to=self.target
        scope=B.MODES[self.mode][1]
        state=tr('Paused · Resume to activate') if s.paused else to.time_hint()
        if self.moving:
            if self.link:
                self.source_hint=(tr('Mute ')+self.source.title+tr(' · Restored on pause or release')
                                  if to.plan.get('mute_source') else tr('Keep source ')+self.source.title+tr(' · Override target only'))
            lines=[self.description+'  ·  '+self.action['name'],
                   scope+'  /  '+self.source_hint,
                   (tr('Replaces ')+NAMES[s.to_slot]+' · '+' / '.join(self.replacements)) if self.replacements else tr('Keep other gestures and source entries'),
                   state+tr('  ·  Undo in History')]
            title=tr('Change gesture?')
        else:
            lines=[scope+'  ·  '+to.title+'  ·  '+state]
            for slot in SLOTS:
                a=to.actions.get(slot)
                if a: lines.append(NAMES[slot]+'    '+B.display_name(a)+'  ·  '+a['source'])
            if to.plan.get('context_only'):
                lines.append(tr('Special contexts keep their native behavior.'))
            elif any(a['op'] in B.CONDITION_HINTS or a['op']==B.PME for a in to.actions.values()):
                lines.append(tr('Unavailable taps fall back. Other gestures stay assigned.'))
            else: lines.append(tr('Only this combination changes. Release to restore.'))
            title=tr('Set priority?')
        s.confirm=(title,lines,('assign_commit',))

    def commit(self,s,context):
        if s.mode!=self.mode or s.code!=self.source.code: raise ValueError(tr(H.STALE))
        s.check_live(context,self.keys)
        label=tr('Rebind · ')+self.description if self.moving else tr('Priority · ')+self.target.title
        H.record(context,label,self.edits(context),s)
        s.page='main'
        s.scroll=0
        s.quick=None
        s.key=self.target.plan['key']
        s.sticky,s.physical=self.target.plan['mask'],0
        s.device=B.device(s.key)
        s.refresh(context)
        s.note=(tr('Saved · Resume to activate') if s.paused else tr('Applied · ')+label+tr('  ·  Undo available'))

def commands(s,context,tag,arg):
    if tag=='priority':
        s.check_live(context,[s.key])
        s.quick=Decision(s,context)
        s.quick.inspect(context)
        if arg: s.quick.slot=arg[0]
        s.page='priority'
        s.scroll=0
        s.sticky,s.physical=s.mask,0
    elif tag=='link_source':
        q=s.quick
        if not q or not q.link or not s.confirm or s.confirm[2]!=('assign_commit',): return True
        if q.target.plan.pop('mute_source',None) is None: q.target.plan['mute_source']=q.link
        q.review(s,context)
    elif tag=='limits':
        s.quick.show_limits=not s.quick.show_limits
        s.scroll=0
    elif tag=='priority_tab':
        s.quick.show_limits=False
        if not s.quick.moving:
            s.quick.slot=arg[0]
            s.scroll=0
    elif tag=='prefer':
        q=s.quick
        guard(q.chord.plan['key'],q.chord.rows)
        v=q.chord.options[q.slot][arg[0]]
        if v.status and v.status.missing: raise ValueError(v.status.reason+tr('. Choose another action.'))
        q.chord.choose(q.slot,arg[0])
        q.chosen=True
        q.review(s,context)
    elif tag=='assign_review': s.quick.review(s,context)
    elif tag=='assign_commit': s.quick.commit(s,context)
    elif tag=='priority_move':
        q=s.quick
        v=q.chord.options[q.slot][arg[0]]
        s.change_start(context,v.index,q.slot)
    elif tag=='managed_move':
        s.change_start(context,-1,arg[0])
    else: return False
    return True
