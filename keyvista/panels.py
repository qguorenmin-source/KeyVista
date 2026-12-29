"""Inspection, conflict and history views inside the existing overlay."""
from .i18n import tr
from . import bindings as B, catalog as C, history as H
from .editing import scope
from .gestures import SLOTS,NAMES,HOLD,DOUBLE,TAP,PROTECTED
X=895

def toolbar(c):
    from . import paint as p
    s=c.s
    query=s.query
    tip=tr('Highlight by action, add-on, hold, double or conflict')
    if query:
        c.button(28,566,205,33,query+'  ·  '+str(len(s.hits_by_key))+tr(' keys'),('highlight',),'primary',tip,13)
        c.button(238,566,33,33,'×',('clear_search',),'normal',tr('Clear keywords'),18)
    else: c.button(28,566,243,33,tr('Filter by name, add-on, gesture'),('highlight',),'normal',tip,13)
    c.button(280,566,100,33,tr('Changes'),('only_changed',),'violet' if s.status=='changed' else 'normal',tr('Show edited bindings, overrides and moved keys'),13)
    c.button(389,566,104,33,tr('Compact') if s.detailed else tr('Details'),('compact',),'normal',tr('Toggle labels and gesture markers'),13)
    c.button(502,566,116,33,tr('History'),('history',),'normal',tr('View changes and restore individual entries'),13)
    for i,(tag,k,label) in enumerate((('undo','past',tr('Undo')),('redo','future',tr('Redo')))):
        x=627+i*111
        steps=s.log[k]
        if steps:
            c.button(x,566,104,33,label+'  '+str(len(steps)),(tag,),'normal',label+' · '+steps[-1]['label'],13)
        else:
            c.rect(x,566,104,33,p.PANEL,7)
            c.text(label,x,582,104,13,p.SUB,'C')

def hover(c,key):
    from . import paint as p
    s=c.s
    mask=s.hits_by_key.get(key,s.preview_mask)
    info=s.index.get(key,{}).get(mask)
    c.text(B.title(key,mask),X,121,235,20,p.BRAND)
    c.badge(1143,109,90,tr('Preview key'))
    c.text(tr('Click to lock or move away for ')+B.title(s.key,s.mask),X,155,335,13,p.MUTED)
    rows=s.filtered(key,mask)
    acts=info.actions if info else {}
    for i,slot in enumerate(SLOTS):
        y=181+i*86
        conflict=info and info.state=='conflict' and slot in info.conflicts
        c.rect(X,y,338,77,p.SHADES['conflict'] if conflict else p.LIGHT,8)
        c.text(NAMES[slot],X+13,y+21,82,13,p.MUTED)
        if conflict:
            text=' / '.join(dict.fromkeys(r.source for r in rows if r.enabled and slot in r.actions))
            c.text(tr('Conflicting'),X+126,y+21,195,13,p.DANGER,'R')
        elif slot in acts:
            text=B.display_name(acts[slot])
            c.text(acts[slot]['source'],X+100,y+21,219,12,p.BLUE,'R')
        else: text=tr('Unassigned')
        c.text(text,X+13,y+50,311,16,p.FG if slot in acts else p.SUB)
    group=[v for v in s.index.get(key,{}).values() if v.active and v.mask!=mask]
    c.text(tr('Other combos   {}').format(len(group)),X,466,325,14,p.MUTED)
    for i,v in enumerate(group[:3]):
        c.text(B.title(key,v.mask),X,497+i*30,145,13,p.BLUE)
        c.text(v.label or v.hint,X+146,497+i*30,187,13,p.FG,'R')
    if not group: c.text(tr('No other combos'),X,503,320,13,p.SUB)

def history(c):
    from . import paint as p
    s=c.s
    page=s.page
    if page=='summary':
        e=s.inspected
        c.text(e['label'],X,121,245,17)
        c.button(1154,103,78,34,tr('Back'),('back_page',s.return_page))
        c.text(e['when']+'   ·   '+str(len(e['items']))+tr(' items'),X,158,330,13,p.MUTED)
        for i,a in enumerate(e['items'][s.scroll:s.scroll+4]):
            y=180+83*i
            c.rect(X,y,338,76,p.LIGHT,8)
            c.text(a['name'],X+11,y+18,232,15)
            c.text(scope(a),X+245,y+18,82,12,p.BLUE,'R')
            c.text(H.desc(a),X+11,y+49,316,13,p.MUTED)
            c.hit(X,y,338,75,('noop',),a.get('source','KeyVista')+'  ·  '+H.desc(a))
        c.button(X,536,338,43,tr('Restore prior bindings'),('restore',),'primary',tr('Restore this change only. Stops if related entries changed.'))
        return
    backup=page=='backups'
    entries=s.backup_list if backup else s.log['past'][::-1]
    c.button(X,102,112,35,tr('Edit history'),('history',),'normal' if backup else 'primary')
    c.button(X+120,102,112,35,tr('Backups'),('backups',),'primary' if backup else 'normal')
    c.button(1154,102,79,35,tr('Back'),('back',))
    c.text((tr('Local backups') if backup else tr('Applied'))+tr('  {} / 50   ·   Click for details, scroll for more').format(len(entries)),X,158,338,13,p.MUTED)
    for i,e in enumerate(entries[s.scroll:s.scroll+5]):
        y=180+67*i
        text=H.desc(e['items'][0]) if len(e['items'])==1 else str(len(e['items']))+tr(' linked changes · Details')
        hot=c.hit(X,y,338,60,('history_detail',i+s.scroll),e['when']+'   '+text)
        c.rect(X,y,338,60,p.EDGE if hot else p.LIGHT,8)
        c.text(e['label'],X+10,y+18,224,14)
        c.text(e['when'][5:16],X+231,y+18,97,12,p.SUB,'R')
        c.text(text,X+10,y+42,315,13,p.MUTED)
    if not entries: c.text(tr('Your changes will appear here'),X,320,338,15,p.SUB,'C')
    if s.opening:
        c.button(X,537,338,42,tr('Restore session start'),('rewind',),'violet',tr("Restore only this session's key changes without Blender Undo"))
    else:
        c.text(tr('No net changes in this session'),X,550,336,14,p.MUTED,'C')
        c.text(tr('Only affected bindings and overrides'),X,575,336,12,p.SUB,'C')

def priority(c):
    from . import paint as p, assignment as A
    s=c.s
    q=s.quick
    chord,slot=q.chord,q.slot
    rows=q.visible()
    title=chord.title+(tr(' · Restrictions') if q.show_limits else (tr(' · Keep action') if q.moving else tr(' · Priority')))
    c.text(title,X,118,253,18)
    c.button(1154,103,79,33,tr('Back'),('back',))
    for i,k in enumerate(SLOTS):
        choices=chord.options[k]
        label=NAMES[k]+'  '+str(len(choices))+('  !' if k in chord.pending else '')
        xx=X+115*i
        if q.moving and k!=slot:
            c.text(label,xx,166,106,13,p.SUB,'C')
        else:
            c.button(xx,149,107,34,label,('priority_tab',k),'primary' if k==slot and not q.show_limits else 'normal',size=13)
    if not rows:
        c.text(tr('No candidates for this gesture'),X,309,338,15,p.MUTED,'C')
    current=chord.actions.get(slot)
    for j,v in enumerate(rows[s.scroll:s.scroll+5]):
        idx=j+s.scroll
        y=192+j*63
        if q.show_limits:
            r,reason,blocks=v
            c.rect(X,y,338,59,p.LIGHT,8)
            c.text(r.name if r else chord.title,X+10,y+17,226,14)
            c.text(tr('Blocked') if blocks else tr('Keep source'),X+232,y+17,96,12,p.DANGER if blocks else p.GOLD,'R')
            c.text((r.source+'  ·  ' if r else '')+reason,X+10,y+41,318,12,p.MUTED)
            c.hit(X,y,338,59,('noop',),(r.op+'  ·  '+r.scope+'  ·  ' if r else '')+reason)
            continue
        a=v.action
        active=A.same(current,a)
        mark=active and (chord.old or q.chosen)
        c.rect(X,y,338,59,p.SHADES['addon'] if mark else p.LIGHT,8)
        c.text(B.display_name(a),X+11,y+13,211,14,p.BRAND if mark else p.FG)
        detail=v.source+'  ·  '+(v.row.scope if v.row else tr('Active override'))
        if slot==HOLD and v.row and v.row.ms: detail+='  '+str(v.row.ms)+' ms'
        c.text(detail,X+11,y+31,215,12,p.MUTED)
        params='  '.join(str(k)+'='+str(val) for k,val in a['props'].items() if k not in {'pie_menu_name','invoke_mode'})
        text=a['op']+('  ·  '+params if params else '')
        state=v.status
        cond=(state.reason or state.condition) if state else B.CONDITION_HINTS.get(a['op'])
        if state and not state.usable: cond=state.label+' · '+state.reason
        elif active and chord.old and not s.paused and not s.bad.get(chord.code):
            cond=(tr('Conditional · ')+cond) if cond else tr('Active')
        elif cond: cond=tr('Conditional · ')+cond
        c.text(cond or params or a['op'],X+11,y+47,215,11,p.DANGER if state and state.missing else (p.GOLD if cond else p.SUB))
        c.hit(X,y,225,59,('noop',),B.display_name(a)+'  ·  '+text)
        if not q.moving and not (state and state.missing):
            c.button(X+233,y+32,95,23,tr('Rebind'),('priority_move',idx),'dark',tr('Pick a new key or gesture'),12)
        label=tr('Chosen') if mark and q.chosen else (tr('Preferred') if mark else tr('Prefer'))
        if state and state.missing:
            c.text(tr('Missing'),X+234,y+17,91,13,p.DANGER,'C')
        elif chord.blocked:
            c.button(X+233,y+4,95,25,tr('Limits'),('limits',),'danger',tr('Why this combination cannot be overridden'),12)
        else:
            c.button(X+233,y+(16 if q.moving else 4),95,25,label,('prefer',idx),
                     'primary' if mark else 'line',tr('Prefer for this gesture only after confirmation'),13)
    hint=tr('Choose an action for each remaining gesture') if q.moving else tr('Prefer one action. Other bindings stay in place.')
    if q.show_limits: hint=tr('These entries stay in the original keymap')
    elif chord.blocked: hint=tr('Special events · Check limitations and sources')
    elif chord.limits: hint=tr('Special entries retain their own context')
    elif any(v.action['op'] in B.CONDITION_HINTS for v in rows): hint=tr('Unavailable taps fall back to original bindings')
    if len(rows)>5: hint=tr('Rows {}–{} / {} · Scroll').format(s.scroll + 1, min(len(rows), s.scroll + 5), len(rows))
    c.text(hint,X,524,337,13,p.MUTED)
    c.button(X,549,105,39,tr('Sources'),('raw',),'normal',tr('Manage original bindings'))
    if chord.limits:
        c.button(X+113,549,102,39,tr('Candidates') if q.show_limits else tr('Limits {}').format(len(chord.limits)),('limits',),'danger' if chord.blocked else 'violet',tr('Inspect conditions, sources and limitations'))
    start=223 if chord.limits else 113
    if chord.blocked or q.show_limits:
        c.button(X+start,549,338-start,39,tr('Back'),('back',),'normal')
    else:
        c.button(X+start,549,338-start,39,tr('Confirm choice'),('assign_review',),'primary' if q.chosen else 'normal',tr('Review affected bindings before applying'))

def capture(c):
    from . import paint as p
    s=c.s
    row=s.rows[s.move_index] if s.move_index>=0 else None
    acts=row.actions if row else s.plan['actions']
    act=acts.get(s.from_slot)
    title=B.display_name(act) if act else row.name
    if act and row and sum(r.enabled and r.actions.get(s.from_slot,{}).get('name')==title for r in s.rows)>1:
        params=', '.join(str(v) for k,v in act['props'].items() if k!='invoke_mode')
        if params: title+=' · '+params
    c.text(tr('Rebind & gestures'),X,120,335,21,p.BRAND)
    c.text(title,X,167,338,18)
    c.text((act['source'] if act else row.source)+'   ·   '+B.title(s.key,s.mask)+'   ·   '+
           (NAMES[s.from_slot] if act else row.desc),X,196,338,13,p.MUTED)
    if row and len(acts)>1:
        c.text(tr('Action to move'),X,236,106,13,p.MUTED)
        for i,k in enumerate(acts):
            c.button(X+110+i*116,218,109,34,NAMES[k],('from_gesture',k),'line' if k==s.from_slot else 'dark',B.display_name(acts[k]),13)
    else:
        c.text(tr('Change the gesture, key or both'),X,236,338,13,p.MUTED)
    c.text(tr('Gesture'),X,277,205,14)
    if act:
        slots=(None,*SLOTS) if row and not row.protected else SLOTS
        w=(338+6)/len(slots)
        for i,k in enumerate(slots):
            c.button(X+i*w,296,w-6,36,NAMES[k] if k else (tr('Full') if row.shared_menu else tr('Keep')),('trigger',k),'primary' if s.to_slot==k else 'normal',
                     tr('Move the binding with its original event') if not k else tr('Set for the current mode')+NAMES[k],13)
    else:
        c.text(tr('Keep this event and change the key only'),X,314,338,14,p.MUTED)
    c.rect(X,351,338,55,p.LIGHT,8)
    c.text(B.title('…',s.preview_mask),X+12,378,314,22,p.BRAND,'C')
    c.text(tr('Click a key or press a new combination'),X,431,338,14,p.MUTED)
    if s.to_slot:
        c.button(X,459,338,42,tr('Keep ')+B.title(s.key,s.mask)+tr('  ·  Use ')+NAMES[s.to_slot],('same_key',),'primary',tr('Change only this gesture in the current mode'))
        c.text(tr('Preview a mode override before applying'),X,524,338,12,p.MUTED)
    else:
        msg=tr('All scopes · ')+row.all_scopes if row and row.shared_menu else (tr('Keep moves both tap and hold') if len(acts)>1 else tr('Move the source binding with its original event'))
        c.text(msg,X,478,337,13,p.MUTED)
        c.text(tr('Lock Shift, Ctrl or Alt first if needed'),X,507,337,13,p.MUTED)
    c.button(X,549,338,39,tr('Cancel rebind'),('cancel_confirm',))

def conflict(c):
    from . import paint as p
    s=c.s
    key,mask,target,other=s.proposal
    r=s.rows[s.move_index]
    c.text(tr('Check target'),X,120,200,20)
    c.button(1154,103,79,34,tr('Cancel'),('back_page','raw'))
    c.text(B.title(r.key,r.mask)+'   →   '+B.title(key,mask)+'    ·    '+r.name,X,157,335,15,p.BRAND)
    c.text(tr('Scope   ')+r.scope+'  /  '+r.desc,X,184,337,13,p.MUTED)
    c.text(tr('Target {}   ·   Other scopes {}   ·   Scroll').format(len(target), len(other)),X,211,337,13,p.MUTED)
    for i,t in enumerate(target[s.scroll:s.scroll+3]):
        y=230+i*53
        kind=C.classify(r,t)
        st={tr('Direct conflict'):'conflict',tr('Combine gestures'):'multi'}.get(kind,'multi')
        c.rect(X,y,338,48,p.SHADES[st],7)
        c.text(t.name,X+10,y+15,226,14)
        c.text(t.source+'  ·  '+t.scope+'  ·  '+t.desc,X+10,y+34,315,12,p.MUTED)
        c.text(kind,X+239,y+15,89,12,p.ACC[st],'R')
        c.hit(X,y,338,48,('noop',),t.op+' · '+t.name+' · '+t.scope)
    if s.clash_plan: note=tr('Target managed. Edit it or choose another key.')
    elif s.shared_move: note=tr('Source spans modes. Other scopes stay intact.')
    else: note=tr('No bulk replacements or removals')
    c.text(note,X,404,338,13,p.GOLD if s.shared_move or s.clash_plan else p.MUTED)
    if s.alt_mask is not None:
        c.button(X,426,338,37,tr('Use free combo   ')+B.title(key,s.alt_mask),('alternative',),'primary',tr('Checks this scope only. Confirmation follows.'))
    if len(target)==1 and C.can_swap(s,r,target[0]):
        c.button(X,473,163,39,tr('Swap'),('swap',),'normal',tr('Two unique bindings in the same mode with the same event only'))
    elif target and not s.shared_move and not s.clash_plan and all(C.classify(r,t)==tr('Combine gestures') for t in target):
        c.button(X,473,163,39,tr('Combine'),('different',),'violet',tr('Detect tap and double together. Trial and confirmation use the same settings.'))
    else:
        c.text(tr('Cannot swap directly'),X,493,162,13,p.SUB,'C')
    c.button(X+173,473,165,39,tr('Pick again'),('retarget',),'normal')
    if r.actions:
        c.button(X,525,163,42,tr('Override by mode'),('use_plan',),'violet',tr('Copy into a draft without changing the source or target'))
    c.button(X+173,525,165,42,tr('Unbind source menu') if r.pm else tr('Disable source only'),('remove',s.move_index),'danger',tr('Keep existing target actions'))
    c.text(tr('Confirmation required before changes'),X,587,338,12,p.SUB,'C')

def outside(c):
    from . import paint as p
    s=c.s
    c.text(B.title(s.key,s.mask)+tr('  ·  Other scopes'),X,121,243,17)
    c.button(1154,103,79,34,tr('Back'),('back',))
    c.text(tr('{} elsewhere · Not conflicts here · Scroll').format(len(s.outside)),X,157,332,13,p.MUTED)
    for i,(km,op,event) in enumerate(s.outside[s.scroll:s.scroll+6]):
        y=178+i*69
        c.rect(X,y,338,62,p.LIGHT,8)
        c.text(km,X+11,y+18,247,14)
        c.text(event,X+260,y+18,67,12,p.BLUE,'R')
        c.text(op,X+11,y+43,314,12,p.MUTED)
        c.hit(X,y,338,62,('noop',),km+'  ·  '+op+'  ·  '+event)
