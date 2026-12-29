"""Pass the viewport back to Blender without giving up the current editing session."""
from .i18n import tr
from copy import deepcopy
import gpu
from . import bindings as B, router, assignment
from .gestures import HOLD

def possible(s):
    if s.recording: return False
    if s.confirm:
        action=s.confirm[2]
        if action[0]=='change' and action[2]=='move':
            row=s.rows[action[1]]
            return bool(row.actions and row.enabled and not row.wild and not row.conditional
                        and not row.shared_menu and row.event=='PRESS' and not row.wrapper)
        return action[0] in {'assign_commit','commit'}
    return s.page!='priority'

def target_only(s):
    if not s.confirm or not s.confirm[2]: return False
    tag=s.confirm[2][0]
    return tag=='change' or (tag=='assign_commit' and s.quick.source is not s.quick.target)

def enter(s,context):
    if not possible(s): raise ValueError(tr('Finish the current selection first'))
    preview=None
    if s.confirm and s.confirm[2][0]=='assign_commit':
        s.check_live(context,s.quick.keys)
        preview=s.quick.target.plan
    elif s.confirm and s.confirm[2][0]=='change':
        _,idx,_,key,mask=s.confirm[2]
        s.check_live(context,[s.key,key])
        row=s.rows[idx]
        chord=assignment.Chord(s,B.prefs(context),key,mask)
        assignment.guard(key,chord.rows,chord.plan)
        if chord.pending or chord.old: raise ValueError(tr('Target changed. Review it again.'))
        for slot,act in row.actions.items():
            chord.assign(slot,act,row.ms if slot==HOLD else 0)
        preview=chord.plan
    elif s.draft:
        s.check_live(context,[s.key])
        previous=s.confirm
        try: s.review(context)
        finally: s.confirm=previous
        preview=s.draft
    if preview:
        router.preview(context,deepcopy(preview),s.area)
    s.stop_sample()
    s.trial='draft' if preview else 'live'
    s.trial_title=B.title(preview['key'],preview['mask']) if preview else B.title(s.key,s.mask)
    s.trial_release=True
    s.trial_box=None
    s.sticky,s.physical=s.mask,0
    s.mx=s.my=-1
    s.note=''

def leave(s):
    if s.trial=='draft': router.end_preview()
    s.trial=None
    s.trial_box=None
    s.mx=s.my=-1
    s.block_hover=True
    s.note=tr('Back · Draft not applied') if s.draft or s.confirm else tr('Back to KeyVista')
    s.redraw()

def handle(s,context,e):
    if s.failed: return 'exit'
    if not context.screen or not any(a.as_pointer()==s.area and a.type=='VIEW_3D' for a in context.screen.areas):
        return 'exit'
    if s.trial=='draft' and not router._preview:
        leave(s)
        s.note=tr('Override changed. Trial stopped.')
        return 'pass'
    # Do not capture any key, including Esc, or any viewport navigation.
    if e.type!='LEFTMOUSE' or not context.window or context.window.as_pointer()!=s.window:
        if e.type=='WINDOW_DEACTIVATE': s.trial_release=False
        return 'pass'
    if e.value=='RELEASE' and s.trial_release:
        s.trial_release=False
        return
    if e.value in {'PRESS','DOUBLE_CLICK'}:
        s.trial_release=False
        if s.trial_box:
            x,y,w,h=s.trial_box
            if x<=e.mouse_x<x+w and y<=e.mouse_y<y+h:
                leave(s)
                return
    return 'pass'

def draw(c):
    from . import paint as p
    s=c.s
    region=c.region
    left,bottom,right,top=c.available
    z=max(.1,min((right-left-12)/334,max(1.,c.scale)))
    c.scale=z
    c.left=(left+right-334*z)*.5
    c.top=top-10*z
    c.mx=c.my=-1
    draft=s.trial=='draft'
    prior=gpu.state.blend_get()
    try:
        gpu.state.blend_set('ALPHA')
        c.rect(-1,-1,336,46,p.EDGE,11)
        c.rect(0,0,334,44,p.BASE,10)
        c.dot(16,22,p.GOLD if draft else p.BRAND,4)
        caption=(tr('Try target') if target_only(s) else tr('Try draft') if draft else tr('Testing'))+'  ·  '+s.trial_title
        c.text(caption,29,22,174,14,p.GOLD if draft else p.FG)
        c.button(209,6,119,32,tr('Back to Map'),('return_map',),'primary',size=14)
        c.flush()
        s.trial_box=(region.x+c.left+209*z,region.y+c.top-38*z,119*z,32*z)
        s.layout=(c.left,c.top,z)
        s.hits=c.hits
    finally:
        gpu.state.blend_set(prior)
