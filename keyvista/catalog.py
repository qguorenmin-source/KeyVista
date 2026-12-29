"""Data derived on refresh only. All records are detached from live RNA."""
from .i18n import tr
from collections import defaultdict
from dataclasses import dataclass
from . import bindings as B, history
from .gestures import TAP,HOLD,DOUBLE,SLOTS,NAMES,PROTECTED,SIDE

MASKS=sorted(range(16),key=lambda m:(m.bit_count(),m))

@dataclass
class Info:
    mask:int
    state:str
    actions:dict
    conflicts:set
    sources:set
    label:str
    hint:str
    search:str
    managed:bool
    modified:bool
    risk:bool
    active:bool
    missing:bool=False

def modified_keys(session):
    changed={}
    for entry in session.log['past']:
        for a in entry['items']:
            root=history.identity(a)
            if root not in changed: changed[root]=dict(a)
            else: changed[root]['after']=a['after']
    result=set()
    for a in changed.values():
        if a['before']==a['after'] or history._scope(a) not in ('*',session.mode): continue
        for v in (a['before'],a['after']):
            if isinstance(v,dict) and v['key']!='NONE': result.add((v['key'],v['mask']))
    return result

def index(session):
    modified=modified_keys(session)
    keys=set(session.db)|{k for k,m in modified}
    keys.update(p['key'] for p in session.plans.values() if p['mode']==session.mode)
    result={}
    for key in keys:
        group=result[key]={}
        for mask in MASKS:
            uid=B.uid(session.mode,key,mask)
            plan=session.plans.get(uid)
            rows=session.filtered(key,mask)
            changed=bool(plan or (key,mask) in modified or any(r.modified or r.custom for r in rows))
            if not rows and not plan and not changed: continue
            raw=[r for r in rows if r.enabled]
            acts,owners,conflicts=B.summarize(raw)
            sources={r.source for r in raw}
            risk=bool(raw and any(r.conditional or r.wild or not r.actions for r in raw))
            missing=False
            if plan:
                health=session.health.get(uid,{})
                inactive=any(not v.usable for v in health.values())
                missing=any(v.missing for v in health.values())
                risk=risk or inactive
                acts=plan['actions']
                sources.update(a['source'] for a in acts.values())
                st='conflict' if session.bad.get(uid) and not session.paused else 'own'
            elif key in PROTECTED:
                st='addon' if any(r.source!=B.NATIVE for r in raw) else ('native' if raw else 'empty')
            elif conflicts: st='conflict'
            elif len(acts)>1: st='multi'
            elif not raw: st='empty'
            elif any(x.source!=B.NATIVE for x in raw): st='addon'
            else: st='native'
            label=''
            if key in PROTECTED:
                hint='     '.join(r.desc+'  '+r.name for r in raw)
                label=' / '.join(dict.fromkeys(
                    r.name+(tr(' Menu') if r.op=='wm.call_menu' and not r.name.endswith(tr(' Menu')) else '')
                    for r in sorted(raw,key=lambda r:r.event=='CLICK_DRAG')))
            elif acts:
                hint='     '.join(NAMES[slot]+'  '+B.display_name(acts[slot]) for slot in SLOTS if slot in acts)
                first=next(k for k in SLOTS if k in acts)
                label=B.display_name(acts[first])
                if key in SIDE and first!=TAP: label=NAMES[first]+'  '+label
            elif raw: label=raw[0].name; hint=label+' · '+raw[0].source
            else: hint=tr('Disabled') if rows else tr('Moved'); label=''
            if uid in session.links:
                target=session.links[uid]
                hint=tr('Muted · Moved to ')+B.title(target['key'],target['mask'])
                label=tr('Muted')
                st='own'
            if plan and inactive:
                hint=' / '.join(NAMES[k]+' · '+v.label for k,v in health.items() if not v.usable)+'  ·  '+hint
                if not session.paused: st='conflict'
            tokens=[B.title(key,mask),key,hint,*sources,'PME' if any(r.pm for r in raw) else '',
                    tr('conflict') if st=='conflict' else '', tr('Managed') if plan else '',
                    tr('edited modified') if changed else '', tr('potential conditional') if risk else '']
            for r in raw: tokens.extend((r.name,r.op,r.desc,r.source))
            for slot,act in acts.items():
                tokens.extend((NAMES[slot],slot,B.display_name(act),act['name'],act['op'],act['source']))
                if act['op'] in B.LABELS:
                    tokens.append(B.LABELS.data[act['op']])
                if act['op']==B.PME: tokens.append('PME')
            group[mask]=Info(mask,st,acts,conflicts,sources,label,hint,' '.join(tokens).casefold(),
                             bool(plan),changed,risk,bool(raw or plan),missing)
    return result

def extra_maps(context,mode):
    # Non-modal maps outside the viewport are evidence of reuse, never a list to edit.
    main=set(B.relevant(context,mode))
    other=defaultdict(list)
    for km in context.window_manager.keyconfigs.user.keymaps:
        if km.name in main or km.is_modal or km.name=='Screen Editing': continue
        for i in km.keymap_items:
            if (not i.active or i.type=='NONE' or i.key_modifier!='NONE' or
                i.value=='NOTHING' or getattr(i,'hyper',0)==1): continue
            wild=sum(bit for k,bit in B.MOD_BITS.items() if i.any or getattr(i,k)==-1)
            key=B.pointer_key(i.type,context.preferences.inputs.invert_zoom_wheel)
            other[key].append((B.mods(i),wild,km.name,i.idname,B.EVENT_NAMES.get(i.value,i.value)))
    return other

def elsewhere(s,key,mask):
    return [r[2:] for r in s.external.get(key,()) if (r[0]&~r[1])==(mask&~r[1])]

def accept(s,info):
    if s.source and s.source not in info.sources: return False
    if s.status=='changed' and not info.modified: return False
    if s.status=='own' and not info.managed: return False
    if s.status=='inactive' and not info.missing: return False
    if s.status in (DOUBLE,HOLD) and s.status not in info.actions: return False
    if s.status=='busy' and not info.active: return False
    if s.status not in ('all','changed','busy','inactive','own',HOLD,DOUBLE) and s.status!=info.state: return False
    return all(word in info.search for word in s.query.casefold().split())

def match(s):
    exact=s.preview_mask
    all_masks=not exact and (s.query or s.source or s.status in ('changed','own','inactive','conflict',DOUBLE,HOLD))
    hits={}
    for k,group in s.index.items():
        keys=group if all_masks else [exact]
        for m in keys:
            if m in group and accept(s,group[m]):
                hits[k]=m
                break
    return hits

def classify(src,dst):
    if dst.wild or src.conditional or dst.conditional or not src.actions or not dst.actions:
        return tr('Conditional')
    if set(src.actions)&set(dst.actions): return tr('Direct conflict')
    if not (src.wrapper or dst.wrapper) and set(src.actions)|set(dst.actions)=={TAP,DOUBLE}:
        return tr('Combine gestures')
    return tr('May intercept')

def can_swap(s,src,dst):
    # Only a one-to-one exchange may change both entries. No wildcard/multi-tool fallthrough.
    same=(src.km,src.space,src.region)==(dst.km,dst.space,dst.region)
    if not same or src.km!=B.MODES[s.mode][0]: return False
    if src.event!=dst.event or src.event not in ('PRESS','CLICK','DOUBLE_CLICK'): return False
    for r in (src,dst):
        if r.pm or r.wrapper or r.protected or r.wild or r.conditional or not r.actions: return False
        if B.uid(s.mode,r.key,r.mask) in s.plans: return False
        if sum(a.enabled for a in s.filtered(r.key,r.mask))!=1: return False
    return True

def recommend(s,key,mask):
    options=sorted(MASKS,key=lambda m:((m^mask).bit_count(),m.bit_count(),m))
    for m in options:
        if m&8 or m==mask: continue
        if not any(r.enabled for r in s.filtered(key,m)) and B.uid(s.mode,key,m) not in s.plans:
            if s.rows[s.move_index].km in B.SHARED and elsewhere(s,key,m): continue
            return m
    return None
