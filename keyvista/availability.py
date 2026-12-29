"""Check one gesture at a time. Never save runtime availability in a plan."""
from .i18n import tr
from dataclasses import dataclass
import bpy
from . import bindings as B
from .gestures import TAP

@dataclass(frozen=True)
class State:
    reason:str=''
    condition:str=''
    missing:bool=False

    @property
    def usable(self):
        return not self.reason

    @property
    def label(self):
        if self.missing: return tr('Missing')
        if self.reason: return tr('Unavailable')
        return tr('Context active') if self.condition else tr('Active')

def check(context,act,*,poll=True):
    name=act['op']
    props=act['props']
    hint=B.CONDITION_HINTS.get(name,'')
    try:
        pm=None
        if name==B.PME:
            pm=B.pme_menu(B.find_pme(context),props.get('pie_menu_name',''))
            if not pm or not pm.enabled: return State(tr('PME menu disabled or missing'),missing=True)
            if B.pme_mouse(pm): return State(tr('Requires PME mouse combo'),missing=True)
            if getattr(pm,'poll_cmd','return True').strip()!='return True':
                hint=tr('Uses PME menu conditions')
        if name in {'wm.call_menu','wm.call_menu_pie','wm.call_panel'}:
            target=props.get('name')
            if target and not getattr(bpy.types,target,None): return State(tr('Menu or panel not registered'),missing=True)
        op=B.operator_path(name)
        rna=op.get_rna_type()
    except (AttributeError,KeyError,ReferenceError,RuntimeError,TypeError):
        return State(tr('Operator missing. Check the add-on.'),missing=True)
    if not poll: return State(condition=hint)
    try:
        if not op.poll(): return State(hint or tr('Unavailable here'),hint)
        if pm is not None:
            test=getattr(pm,'poll',None)
            if callable(test):
                cls=bpy.types.Operator.bl_rna_get_subclass_py(rna.identifier)
                if not test(cls,context): return State(tr('PME condition not met'),hint)
                broken=getattr(pm,'has_broken_poll_diagnostic',None)
                if callable(broken) and broken(): return State(tr('PME condition failed'),hint)
            elif hint: return State(tr('Cannot verify PME conditions'),hint)
        if name=='nemo_kit.flow':
            region=getattr(context.space_data,'region_3d',None)
            if not context.scene.get('ak_compo') or getattr(region,'view_perspective','')!='CAMERA':
                return State(hint,hint)
    except Exception:
        # Third-party poll methods can fail after a workspace or add-on change.
        return State(tr('Cannot verify context'),hint)
    return State(condition=hint)

def inspect(context,plan):
    evaluate=context.mode==plan['mode'] and context.area and context.area.type=='VIEW_3D'
    return {slot:check(context,a,poll=bool(evaluate)) for slot,a in plan['actions'].items()}

def mouse_held(context,plan):
    # Older saved plans have no chord metadata. If PME is tracking a physical
    # button, re-check this key against the current maps without rewriting them.
    names=plan.get('mouse_chords')
    cls=bpy.types.Operator.bl_rna_get_subclass_py('PME_OT_mouse_btn_state')
    if getattr(cls,'inst',None) is not None:
        rows=B.scan(context,plan['mode'],plan['key']).get(plan['key'],())
        names=B.mouse_chords(r for r in rows if r.matches(plan['mask']))
    if not names: return False
    prefs=B.find_pme(context)
    for name in names:
        pm=B.pme_menu(prefs,name)
        mod=B.pme_mouse(pm)
        if mod and pm.enabled and B.mouse_down(pm,mod): return True
    return False

def fallback(context,plan,rows):
    """Pick the first verifiable lower tap, never replay drag/release or a wrapper."""
    original=plan['actions'].get(TAP)
    for r in rows:
        if not r.enabled or r.mouse_mod: continue
        if r.wild or r.km.startswith('3D View Tool:') or r.event in {'CLICK_DRAG','TWEAK','CHORDS','RELEASE','ANY'}:
            return False,None
        if r.op in B.CONTEXT_ONLY: continue
        if r.conditional and r.op not in B.CONDITION_HINTS: return False,None
        if not r.actions: return False,None
        a=r.actions.get(TAP)
        if not a or (original and (a['op'],a['props'])==(original['op'],original['props'])): continue
        if check(context,a).usable: return True,a
    return True,None

def effective(context,plan,states,rows=None):
    """Return a temporary dispatch plan or None to let Blender handle PRESS."""
    actions={k:a for k,a in plan['actions'].items() if states[k].usable}
    if not actions: return None
    if TAP in states and TAP not in actions:
        if plan.get('fallback_native'): return None
        if rows is None:
            key=plan['key']
            rows=[r for r in B.scan(context,plan['mode'],key).get(key,()) if r.matches(plan['mask'])]
        ok,tap=fallback(context,plan,rows)
        if not ok: return None
        if tap: actions[TAP]=tap
    if len(actions)==len(states) and all(a is plan['actions'][k] for k,a in actions.items()):
        return plan
    return dict(plan,actions=actions)
