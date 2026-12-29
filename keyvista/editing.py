"""Edit proposals and scope-aware conflict decisions for the map."""
from .i18n import tr
from . import bindings as B, history as H, router, catalog as C
from .gestures import SLOTS,NAMES
from . import assignment

def scope(a):
    return B.MODES.get(H._scope(a),('',tr('Shared')))[1]
def detail(a):
    return scope(a)+'  ·  '+a['name']+'   '+H.desc(a)

class Editing:
    def check_live(self,context,keys):
        fresh=B.scan(context,self.mode)
        if (any(fresh.get(k,[])!=self.db.get(k,[]) for k in keys)
            or router.records(context)!=self.plans or B.prefs(context).paused!=self.paused):
            raise ValueError(tr(H.STALE))

    def change_start(self,context,index,source=None):
        self.check_live(context,[self.key])
        if index>=0:
            r=self.rows[index]
            if r.mouse_mod: raise ValueError(tr('PME handles this mouse combo'))
            if (r.protected and r.key in B.PROTECTED) or not r.enabled or r.wild:
                raise ValueError(tr('Protected or disabled entry'))
            acts=r.actions
        else:
            if not self.plan: raise ValueError(tr(H.STALE))
            acts=self.plan['actions']
        self.move_index=index
        self.from_slot=source or next((k for k in SLOTS if k in acts),None)
        self.to_slot=self.from_slot if index<0 or self.rows[index].protected or self.rows[index].shared_menu or (source and len(acts)>1) else None
        self.quick=None
        self.sticky,self.physical=self.mask,0
        self.start_capture()

    def start_capture(self):
        self.page='raw'
        self.capture_lock=self.capture_held=0
        self.confirm=(tr('New shortcut'),[],None)
        self.rebuild()

    def propose_move(self,context,key,mask):
        if not router.eligible(key):
            self.note=tr('Reserved for native input. Pick another key.')
            return
        self.confirm=None
        self.device=B.device(self.key)
        self.rebuild()
        if self.to_slot:
            self.page='raw' if self.move_index>=0 else 'main'
            if self.from_slot==self.to_slot and self.key==key and self.mask==mask and self.from_slot not in self.conflicts:
                active=self.plan['actions'].get(self.from_slot) if self.plan else self.actions.get(self.from_slot)
                if self.move_index<0 or assignment.same(active,self.rows[self.move_index].actions[self.from_slot]):
                    self.note=tr('Already assigned to this gesture')
                    return
            self.quick=assignment.Decision(self,context)
            self.quick.relocate(self,context,key,mask)
            self.quick.review(self,context)
            return
        r=self.rows[self.move_index]
        if key==r.key and mask==r.mask: return
        target=[t for t in self.filtered(key,mask) if t.enabled]
        other=C.elsewhere(self,key,mask)
        self.proposal=(key,mask,target,other)
        self.alt_mask=C.recommend(self,key,mask)
        self.clash_plan=self.plans.get(B.uid(self.mode,key,mask))
        self.shared_move=r.km in B.SHARED and bool(other)
        if r.shared_menu:
            H.check_shared_target(context,r,key,mask)
        if target or self.clash_plan or self.shared_move:
            self.page='conflict'
            self.scroll=0
            return
        self.confirm_move()

    def confirm_move(self):
        key,mask,target,other=self.proposal
        r=self.rows[self.move_index]
        lines=[r.name+'    '+B.title(r.key,r.mask)+'  →  '+B.title(key,mask),
               tr('Scope · ')+r.scope+'  /  '+r.source+'  /  '+r.desc,
               tr('Checked · ')+(tr('Other gestures kept') if target else tr('Target free')),
               tr('Other scopes have {} entries that will stay unchanged.').format(len(other))]
        if r.shared_menu:
            self.confirm=(tr('Change all scopes for this PME menu?'),H.shared_lines(r,lines[0]),('change',self.move_index,'move',key,mask))
        else: self.confirm=(tr('Move just this binding?'),lines,('change',self.move_index,'move',key,mask))

    def conflict_cmd(self,context,tag):
        key,mask,target,other=self.proposal
        r=self.rows[self.move_index]
        if tag=='retarget': self.start_capture()
        elif tag=='alternative' and self.alt_mask is not None:
            self.propose_move(context,key,self.alt_mask)
        elif tag=='swap':
            if len(target)!=1 or not C.can_swap(self,r,target[0]): raise ValueError(tr('A one-to-one swap is not possible'))
            t=target[0]
            self.confirm=(tr('Swap these shortcuts?'),[
                r.name+'    '+B.title(r.key,r.mask)+'  →  '+B.title(t.key,t.mask),
                t.name+'    '+B.title(t.key,t.mask)+'  →  '+B.title(r.key,r.mask),
                tr('Scope / ')+r.scope+tr('. Only these two entries will change.'),
                tr('Both changes share a backup and undo step.')],('do_swap',))
        elif tag=='do_swap':
            self.check_live(context,[key,r.key])
            t=target[0]
            if not C.can_swap(self,r,t): raise ValueError(tr(H.STALE))
            edits=[H.edit(context,r,'move',key,mask),H.edit(context,t,'move',r.key,r.mask)]
            H.record(context,tr('Swap · ')+B.title(r.key,r.mask)+' ↔ '+B.title(key,mask),edits,self)
            self.key,self.sticky,self.physical=key,mask,0
            self.device=B.device(key)
            self.page='main'
            self.refresh(context)
            self.note=tr('Swapped · Undo in History')
        elif tag=='different':
            if not target or any(C.classify(r,t)!=tr('Combine gestures') for t in target) or self.clash_plan or self.shared_move:
                raise ValueError(tr('Target has competing bindings. Pick another key.'))
            self.to_slot=self.from_slot
            self.propose_move(context,key,mask)
        elif tag=='use_plan':
            if not r.actions: raise ValueError(tr('Pick a callable action from the list.'))
            self.key=key
            self.sticky,self.physical=mask,0
            self.device=B.device(key)
            self.page='main'
            self.rebuild()
            self.begin(context)
            self.draft['actions'].update(r.actions)
            if r.ms: self.draft['hold_ms']=min(1500,max(80,r.ms))
            self.note=tr('Copied the action. Review the target before applying.')

    def history_cmd(self,context,tag,arg):
        if self.draft or self.recording: self.note=tr('Apply or cancel your edits first'); return
        if tag in ('history','backups'):
            self.page=tag
            self.scroll=0
            self.backup_list=H.backups() if tag=='backups' else []
            return
        if tag=='history_detail':
            entries=self.backup_list if self.page=='backups' else self.log['past'][::-1]
            self.inspected=entries[arg[0]]
            self.return_page=self.page
            self.scroll=0
            self.page='summary'
            return
        if tag=='do_history':
            op,entry=arg
            H.revisit(context,self,op,entry)
            self.page='main'
            self.scroll=0
            self.refresh(context)
            self.note=tr('Done · ')+{'undo':tr('Undo'),'redo':tr('Redo'),'restore':tr('Restore selected change'),'rewind':tr('Restore initial bindings')}[op]
            return
        if tag=='undo': entries=self.log['past']
        elif tag=='redo': entries=self.log['future']
        elif tag=='restore': entries=[self.inspected]
        else: entries=[self.opening] if self.opening else []
        if not entries: self.note=tr('No changes to restore'); return
        entry=entries[-1]
        if entry.get('broken'): raise ValueError(tr('External edits detected. Review each change before restoring.'))
        heading={'undo':tr('Undo last change?'),'redo':tr('Redo last change?'),'restore':tr('Restore the previous bindings?'),'rewind':tr('Restore the start of this session?')}[tag]
        pending=entry if tag=='redo' else H.reverse(entry)
        items=pending['items']
        lines=[tr('Change only {} entries · Keep other keys and scene data').format(len(items))]
        lines.extend(detail(a) for a in items[:2])
        if len(items)>2: lines.append(tr('Plus ')+str(len(items)-2)+tr(' more. External changes cancel the entire operation.'))
        else: lines.append(tr('Restore stops if any affected binding has changed.'))
        self.confirm=(heading,lines,('do_history',tag,entry))

    def special(self,context,tag,arg):
        if assignment.commands(self,context,tag,arg): return True
        if tag in {'history','backups','history_detail','restore','rewind','undo','redo','do_history'}:
            self.history_cmd(context,tag,arg)
        elif tag in {'swap','retarget','alternative','different','use_plan','do_swap'}:
            self.conflict_cmd(context,tag)
        elif tag=='outside':
            self.scroll=0
            self.page='outside'
        elif tag=='compact':
            p=B.prefs(context)
            self.detailed=p.detailed=not self.detailed
            context.preferences.is_dirty=True
        elif tag=='highlight':
            if self.draft: self.note=tr('Apply or cancel your edits first'); return True
            import bpy
            bpy.ops.keyvista.filter_keys('INVOKE_DEFAULT')
        elif tag=='clear_search':
            self.query=''
            self.rebuild()
        elif tag=='quick_filter':
            self.status='all' if self.status==arg[0] else arg[0]
            self.rebuild()
        elif tag=='only_changed':
            self.status='all' if self.status=='changed' else 'changed'
            self.rebuild()
        elif tag=='back_page':
            self.page=arg[0]
            self.scroll=0
        else: return False
        return True

    def page_limit(self):
        if self.page=='priority': return len(self.quick.visible())-5
        if self.page=='combos': return len(self.combinations)-6
        if self.page=='history': return len(self.log['past'])-5
        if self.page=='backups': return len(self.backup_list)-5
        if self.page=='summary': return len(self.inspected['items'])-4
        if self.page=='outside': return len(self.outside)-6
        if self.page=='conflict': return len(self.proposal[2])-3
        return len(self.rows)-4
