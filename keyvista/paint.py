"""One region-local, resolution-independent drawing surface with matching hit boxes."""
from .i18n import tr, is_chinese
import math
import blf
import gpu
from gpu_extras.batch import batch_for_shader
from . import bindings as B, picker, mouse_view, panels, sizing, trial
from .gestures import SLOTS, NAMES, TAP, DOUBLE, HOLD, SIDE, PROTECTED

W,H=1260,654
def rgb(hex_string,alpha=1.0):
    return (*[int(hex_string[i:i+2],16)/255.0 for i in (0,2,4)],alpha)

BASE=rgb('161921')
PANEL=rgb('1D212C')
LIGHT=rgb('282F3D')
EDGE=rgb('363E50')
KEY=rgb('29303E')
MUTED=rgb('A1ADBF')
SUB=rgb('8592A9')
FG=rgb('F1F4FB')
INK=rgb('111C26')
BRAND=rgb('72E7CF')
DANGER=rgb('FF868C')
GOLD=rgb('F9C873')
OWN=rgb('BDA6FF')
BLUE=rgb('86B9FF')
ACC={'empty':rgb('525D70'),'native':BLUE,'addon':BRAND,'multi':GOLD,'conflict':DANGER,'own':OWN}
SHADES={'empty':rgb('202531'),'native':rgb('273348'),'addon':rgb('213C3C'),
        'multi':rgb('40362B'),'conflict':rgb('4B2A35'),'own':rgb('37314C')}

class Canvas:
    def __init__(self,context,s):
        self.region=context.region
        self.mode=context.mode
        # Blender draws the overlapping N panel, toolbar and headers after POST_PIXEL.
        # Work in the actual unobstructed rectangle, including right-aligned toolbars.
        reg=self.region
        left=bottom=0
        right,top=reg.width,reg.height
        for r in context.area.regions:
            if r.width<6 or r.height<6: continue
            x0,y0=r.x-reg.x,r.y-reg.y
            if r.type in {'TOOLS','UI'}:
                if x0<=0: left=max(left,x0+r.width)
                else: right=min(right,x0)
            if r.type in {'HEADER','TOOL_HEADER','ASSET_SHELF','ASSET_SHELF_HEADER'}:
                if y0>=reg.height/2: top=min(top,y0)
                else: bottom=max(bottom,y0+r.height)
        self.available=(left,bottom,right,top)
        self.scale=sizing.frame(s,min((right-left-24)/W,(top-bottom-22)/H),
                                max(1.12,context.preferences.system.ui_scale*1.18))
        self.left=left+(right-left-W*self.scale)*.5
        self.top=bottom+(top-bottom+H*self.scale)*.5
        self.s=s
        self.hits=[]
        self.peek=None
        self.pos=[]
        self.colors=[]
        self.texts=[]
        self.shader=gpu.shader.from_builtin('SMOOTH_COLOR')
        self.mx=(s.mx-self.left)/self.scale
        self.my=(self.top-s.my)/self.scale

    def flush(self):
        if self.pos:
            batch_for_shader(self.shader,'TRIS',{'pos':self.pos,'color':self.colors}).draw(self.shader)
        self.pos.clear()
        self.colors.clear()
        for label,x,y,w,pixels,col,align in self.texts:
            blf.size(0,pixels)
            length=blf.dimensions(0,label)[0]
            width=w*self.scale
            if length>width:
                lo,hi=0,len(label)
                while lo<hi:
                    mid=(lo+hi+1)//2
                    if blf.dimensions(0,label[:mid]+'…')[0]<=width: lo=mid
                    else: hi=mid-1
                label=label[:lo]+'…'
                length=blf.dimensions(0,label)[0]
            shift={'L':0,'C':.5,'R':1}[align]*(width-length)
            xx=self.left+x*self.scale+shift
            yy=self.top-y*self.scale-pixels*.35
            blf.position(0,round(xx),round(yy),0)
            blf.color(0,*col)
            blf.draw(0,label)
        self.texts.clear()

    def text(self,label,x,y,w=200,size=14,col=FG,align='L'):
        if label:
            self.texts.append((str(label),x,y,w,max(6,round(size*self.scale)),col,align))

    def rect(self,x,y,w,h,c,r=0):
        x=self.left+x*self.scale
        y=self.top-y*self.scale
        w,h=w*self.scale,h*self.scale
        r=min(r*self.scale,w*.5,h*.5)
        if r<1:
            pts=[(x,y),(x+w,y),(x+w,y-h),(x,y),(x+w,y-h),(x,y-h)]
        else:
            rim=[]
            for j,(cx,cy) in enumerate(((x+w-r,y-r),(x+r,y-r),(x+r,y-h+r),(x+w-r,y-h+r))):
                for i in range(5):
                    a=(j+i/4)*math.pi/2
                    rim.append((cx+math.cos(a)*r,cy+math.sin(a)*r))
            pts=[]
            mid=(x+w/2,y-h/2)
            for i,pt in enumerate(rim): pts.extend((mid,rim[i-1],pt))
        self.pos.extend(pts)
        self.colors.extend([c]*len(pts))

    def dot(self,x,y,col,rad=3):
        self.rect(x-rad,y-rad,rad*2,rad*2,col,rad)
    def shape(self,points,color):
        """Fill a convex path (used for mouse button caps and guides)."""
        p=[(self.left+x*self.scale,self.top-y*self.scale) for x,y in points]
        for i in range(1,len(p)-1):
            self.pos.extend((p[0],p[i],p[i+1]))
            self.colors.extend([color]*3)

    def line(self,x1,y1,x2,y2,color,t=1.5):
        length=math.hypot(x2-x1,y2-y1)
        if not length: return
        u,v=(y1-y2)*t/length*.5,(x2-x1)*t/length*.5
        self.shape([(x1+u,y1+v),(x2+u,y2+v),(x2-u,y2-v),(x1-u,y1-v)],color)
    def hit(self,x,y,w,h,action,tip=''):
        self.hits.append((x,y,w,h,action,tip))
        return x<=self.mx<x+w and y<=self.my<y+h

    def button(self,x,y,w,h,label,action,kind='normal',tip='',size=14):
        hot=self.hit(x,y,w,h,action,tip)
        fill,txt={'normal':(LIGHT,FG),'primary':(BRAND,INK),'ghost':(PANEL,MUTED),
                  'danger':(rgb('432934'),DANGER),'violet':(rgb('39314F'),OWN),
                  'dark':(BASE,MUTED),'line':(EDGE,FG)}[kind]
        if hot: fill=tuple(min(1,c+.07) for c in fill[:3])+(1,)
        self.rect(x,y,w,h,fill,7)
        self.text(label,x+6,y+h/2,w-12,size,txt,'C')

    def badge(self,x,y,w,label,fg=BRAND,bg=rgb('203C3A')):
        self.rect(x,y,w,24,bg,6)
        self.text(label,x+4,y+12,w-8,12,fg,'C')

# Row offsets are measured in key widths. The keyboard has a separate keypad page.
def units(spec):
    for item in spec.split():
        key,_,n=item.partition(':')
        yield key,float(n or 1)
ROWS=(
    'ESC _:1 F1 F2 F3 F4 _:.5 F5 F6 F7 F8 _:.5 F9 F10 F11 F12',
    'ACCENT_GRAVE ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE ZERO MINUS EQUAL BACK_SPACE:2',
    'TAB:1.5 Q W E R T Y U I O P LEFT_BRACKET RIGHT_BRACKET BACK_SLASH:1.5',
    'CAPSLOCK:1.75 A S D F G H J K L SEMI_COLON QUOTE RET:2.25',
    'LEFT_SHIFT:2.25 Z X C V B N M COMMA PERIOD SLASH RIGHT_SHIFT:2.75',
    'LEFT_CTRL:1.4 OSKEY:1.3 LEFT_ALT:1.3 SPACE:7 RIGHT_ALT:1.3 OSKEY:1.3 RIGHT_CTRL:1.4')
NAV=('','INSERT HOME PAGE_UP','DEL END PAGE_DOWN','','_:1 UP_ARROW','LEFT_ARROW DOWN_ARROW RIGHT_ARROW')
PAD=('_ NUMPAD_SLASH NUMPAD_ASTERIX NUMPAD_MINUS','NUMPAD_7 NUMPAD_8 NUMPAD_9 NUMPAD_PLUS',
     'NUMPAD_4 NUMPAD_5 NUMPAD_6 _','NUMPAD_1 NUMPAD_2 NUMPAD_3 NUMPAD_ENTER','NUMPAD_0:2 NUMPAD_PERIOD _')
def keycap(c,k,x,y,w,h):
    s=c.s
    bit=B.MOD_KEYS.get(k)
    mod=bool(bit)
    special=(k=='CAPSLOCK')
    selected=(bool(s.preview_mask & bit) if mod else k==s.key and not s.recording)
    st=s.states.get(k,'empty')
    dim=not mod and not s.in_filter(k,st)
    if dim and selected: selected=False
    info=s.index.get(k,{}).get(s.hits_by_key.get(k,s.preview_mask))
    if info and not dim: st=info.state
    tip=B.title(k,s.preview_mask)+'   ·   '+s.hints.get(k,tr('No binding found'))
    if mod: tip=tr('Click to lock a modifier, click again to release')
    if special: tip=tr('Blender does not expose Caps Lock bindings')
    hot=c.hit(x,y,w,h,('key',k),tip) if not special else False
    if hot and not (mod or special or selected or dim): c.peek=k
    if info and not dim: tip=B.title(k,info.mask)+'   ·   '+info.hint
    if hot and c.hits and not special:
        c.hits[-1]=(*c.hits[-1][:-1],tip)
    color=BRAND if selected else (LIGHT if mod else SHADES[st])
    if dim: color=rgb('1E232D')
    if special: color=BASE
    if hot and not selected: color=EDGE
    c.rect(x,y+2,w,h,INK,6)
    c.rect(x,y,w,h,color,6)
    label={1:'Shift',2:'Ctrl',4:'Alt',8:'Win'}.get(bit,B.KEY_NAMES.get(k,k.removeprefix('NUMPAD_')))
    size=16 if len(label)==1 else (12 if len(label)>3 else 13)
    txt=INK if selected else (rgb('505969') if special or dim else (SUB if st=='empty' else FG))
    if mod and not selected: txt=MUTED
    if s.detailed and not mod and not special and not dim:
        group=s.index.get(k,{})
        count=sum(v.active and m!=s.preview_mask for m,v in group.items())
        active=bool(info and info.active)
        sub=INK if selected else (ACC[st] if active else SUB)
        title=info.label if active else ''
        if active and info.mask!=s.preview_mask:
            title=B.title(k,info.mask)
        title=_short_names(is_chinese()).get(title,title)
        badge=''
        if active:
            if st=='conflict': badge='!'
            elif HOLD in info.actions and DOUBLE in info.actions: badge=tr('DH')
            elif HOLD in info.actions: badge=tr('H')
            elif DOUBLE in info.actions: badge=tr('D')
        if not title and not badge:
            c.text(label,x+1,y+h/2-1,w-2,size,txt,'C')
            if count:
                c.text('+'+str(count),x+1,y+h-8,w-2,9,INK if selected else SUB,'C')
        else:
            short=len(label)==1
            available=w-(12 if badge else 0)
            if count and (short or w>65):
                c.text(label,x+3,y+13,available-15,13 if badge else size,txt)
                c.text('+'+str(count),x+available-16,y+13,15,9 if badge else 10,INK if selected else MUTED,'R')
            else:
                c.text(label,x+1,y+13,available-2,size,txt,'C')
            if title:
                c.text(title,x+1,y+h-14,available-2,10 if badge else (11 if w<50 else 12),sub,'C')
            if badge:
                c.rect(x+w-13,y+5,12,h-10,INK,4)
                for j,ch in enumerate(badge):
                    c.text(ch,x+w-13,y+h/2+(j-(len(badge)-1)/2)*14,12,10,ACC[st],'C')
        if info and info.modified:
            c.dot(x+5,y+h-5,INK if selected else OWN,2.1)
    else:
        c.text(label,x+1,y+h/2-1,w-2,size,txt,'C')
    if not mod and not selected and not dim and st!='empty':
        c.rect(x+w/2-6,y+h-6,12,2.5,ACC[st],1.25)

def key_positions(device):
    x=28
    u=44.3
    if device=='keys':
        for j,row in enumerate(ROWS):
            y=160+j*55+(9 if j else 0)
            for offset,spec in ((0,row),(15.5,NAV[j])):
                xx=x+offset*u
                for key,size in units(spec):
                    if key!='_': yield key,xx,y,size*u-4,47
                    xx+=size*u
    else:
        for j,row in enumerate(PAD):
            xx=324
            for key,size in units(row):
                if key!='_': yield key,xx,179+60*j,size*56-5,114 if key in {'NUMPAD_PLUS','NUMPAD_ENTER'} else 54
                xx+=size*56
        for idx,k in enumerate(('LEFT_CTRL','LEFT_SHIFT','LEFT_ALT','OSKEY')):
            yield k,184,179+idx*60,104,54

def keyboard(c):
    s=c.s
    if s.device=='mouse':
        mouse_view.draw(c)
    else:
        keys=list(key_positions(s.device))
        board=sizing.Board(c,{k:pos for k,*pos in keys})
        for key,x,y,w,h in keys:
            if board.box(x,y,w,h): keycap(board,key,x,y,w,h)
        if s.device=='pad':
            board.text(tr('Numpad'),591,267,170,20)
            board.text(tr('Lock modifiers on the left'),591,304,220,14,MUTED)
            board.text(tr('Click again to release'),591,330,200,14,MUTED)
        board.finish()
    c.rect(28,519,814,1,EDGE)
    for i,(k,name) in enumerate((('empty',tr('Free')),('native',tr('Native')),('addon',tr('Add-on')),('multi',tr('Gestures')),('conflict',tr('Conflict')),('own',tr('Managed')))):
        xx=38+i*102
        c.dot(xx,548,ACC[k],4)
        c.text(name,xx+13,548,82,13,MUTED)
    panels.toolbar(c)
    if not s.preview_mask:
        c.text(tr('H Hold   D Double   +n Combos'),645,548,195,12,MUTED,'R')
    if s.preview_mask:
        c.button(680,533,162,30,tr('Clear modifiers'),('clear_mod',),'normal',size=13)

def header(c):
    s=c.s
    c.rect(28,23,38,38,BRAND,10)
    for j in range(2):
        for i in range(3): c.rect(36+i*8,32+j*7,5.5,4.5,INK,1.5)
    c.rect(36,47,21.5,4.5,INK,1.5)
    c.text('KeyVista',78,41,121,24)
    c.text(tr('Keymap'),195,42,122,17,MUTED)
    c.button(342,23,211,38,tr('3D View   /   ')+B.MODES[s.mode][1]+'   ▾',('pick','mode'),'normal',tr('Preview another mode without changing the scene'))
    c.button(566,23,275,38,tr('Find an action or add-on…'),('pick','locate'),'normal',tr('Find keys by action name or operator ID'))
    if trial.possible(s) and not s.confirm:
        c.button(895,24,137,35,tr('Try draft') if s.draft else tr('Try keys'),('try',),'violet',
                 tr('Use Blender now. Click Back to Map to continue editing.'),14)
    else: c.text(tr('Edit keys'),898,42,118,17)
    c.button(1045,24,129,35,tr('Refresh'),('refresh',),'normal',tr('Scan the current keymap again'))
    c.button(1190,24,41,35,'×',('close',),'normal',tr('Close KeyVista'),21)
    c.rect(0,81,W,1,EDGE)
    c.rect(870,82,1,528,EDGE)
    for i,(page,label) in enumerate((('keys',tr('Keys')),('pad',tr('Numpad')),('mouse',tr('Mouse')))):
        cmd=('pad',) if page=='pad' else ('device',page)
        c.button(28+i*84,101,80,34,label,cmd,'primary' if s.device==page else 'normal')
    c.button(297,101,155,34,(s.source or tr('All sources'))+'   ▾',('pick','source'),'normal',size=13)
    c.button(460,101,120,34,picker.FILTERS[s.status]+'   ▾',('pick','status'),'normal',size=13)
    if s.source or s.status!='all' or s.query: c.button(587,101,53,34,tr('Reset'),('reset_filter',),'dark',size=13)
    count=sum(st=='conflict' for st in s.states.values())
    own=sum(1 for plan in s.plans.values() if plan['mode']==s.mode)
    c.text(tr('Conflicts  {}').format(count),645,118,99,13,GOLD if count else SUB,'R')
    c.hit(645,101,99,34,('quick_filter','conflict'),tr('Filter potential conflicts, including other combinations when no modifiers are locked.'))
    c.text(tr('Managed  {}').format(own),747,118,90,13,OWN,'R')
    c.hit(747,101,90,34,('quick_filter','own'),tr('Show overrides for the current mode'))

def detail(c):
    s=c.s
    x=895
    if s.recording: return panels.capture(c)
    if s.page=='priority': return panels.priority(c)
    if s.page in ('history','summary','backups'): return panels.history(c)
    if s.page=='conflict': return panels.conflict(c)
    if s.page=='outside': return panels.outside(c)
    if s.page=='main' and c.peek and not s.block_hover and not s.draft and not s.confirm: return panels.hover(c,c.peek)
    if s.page=='combos':
        c.text(B.title(s.key)+tr('   ·   Combos'),x,120,230,20)
        c.button(1154,102,79,35,tr('Back'),('back',))
        c.text(tr('Click to switch, scroll for more'),x,154,187,13,MUTED)
        if s.outside: c.button(1096,142,137,28,tr('Other scopes  ')+str(len(s.outside)),('outside',),'dark',tr('Inspect other keymaps using this combination'),12)
        for i,(mask,text,managed) in enumerate(s.combinations[s.scroll:s.scroll+6]):
            y=177+i*69
            hot=c.hit(x,y,338,62,('combo',mask),text)
            c.rect(x,y,338,62,EDGE if hot else LIGHT,8)
            c.text(B.title(s.key,mask),x+12,y+18,225,16,BRAND if s.mask==mask else FG)
            c.text(tr('Managed') if managed else tr('Sources'),x+243,y+18,81,12,OWN if managed else MUTED,'R')
            c.text(text,x+12,y+43,314,13,MUTED)
        if not s.combinations: c.text(tr('No bindings for this button in this mode'),x,302,338,15,SUB,'C')
        return
    if s.page=='raw' or s.key in PROTECTED:
        protected=s.key in PROTECTED
        if protected:
            c.text(B.title(s.key,s.mask),x,120,236,19,BRAND)
            c.badge(1145,109,87,tr('Protected'),BLUE,SHADES['native'])
            hint=tr('Scroll here to see more') if len(s.rows)>4 else tr('Keep Blender controls')
            c.text(tr('Total {} entries   ·   ').format(len(s.rows))+hint,x,154,337,13,MUTED)
        else:
            c.text(B.title(s.key,s.mask)+tr('  ·  Sources'),x,120,227,19)
            c.button(1154,102,79,35,tr('Back'),('back',))
            c.text(tr('Total ')+str(len(s.rows))+tr(' entries incl. disabled · Scroll'),x,154,220,13,MUTED)
            if s.conflicts:
                c.button(1124,140,109,29,tr('Priority'),('priority',),'violet',tr('Pick an action for each conflicting gesture'),12)
        if not s.rows: c.text(tr('No source bindings'),x,234,328,16,SUB,'C')
        for j,r in enumerate(s.rows[s.scroll:s.scroll+4]):
            idx=j+s.scroll
            y=176+j*104
            c.rect(x,y,338,97,LIGHT,9)
            c.text(r.name,x+11,y+19,224,15,FG if r.enabled else SUB)
            c.hit(x,y,338,39,('noop',),r.op+'   ·   '+r.scope+'   ·   '+r.source+'   ·   '+r.name)
            c.text(r.desc if r.enabled else tr('Disabled'),x+218,y+19,108,12,BRAND if r.enabled else SUB,'R')
            c.text(r.source+'   ·   '+r.all_scopes,x+11,y+43,318,12,MUTED)
            if r.mouse_mod:
                c.text(r.desc+tr('  ·  PME mouse combo, read only'),x+11,y+73,315,13,GOLD)
                continue
            if r.shared_menu and r.enabled and not protected:
                c.button(x+9,y+60,79,28,tr('Rebind'),('move',idx),'dark',size=13)
                c.button(x+96,y+60,123,28,tr('Unbind here'),('remove',idx),'dark',tr('Remove only the ')+r.scope+tr(' menu shortcut'),12)
                c.button(x+227,y+60,101,28,tr('Unbind all'),('remove_all',idx),'danger',tr('All scopes · ')+r.all_scopes,12)
                continue
            if r.protected:
                c.text(r.op if protected else tr('Shared native binding'),x+11,y+73,315 if protected else 180,13,BLUE)
                if not protected and r.enabled and r.actions and not r.wild:
                    c.button(x+205,y+60,123,28,tr('Change gesture'),('move',idx),'dark',size=12)
                continue
            if r.modified and not r.pm:
                c.button(x+9,y+60,100,28,tr('Default'),('reset',idx),'dark',size=12)
            if r.enabled and not r.wild:
                c.button(x+124,y+60,90,28,tr('Rebind'),('move',idx),'dark',size=13)
            if r.enabled:
                c.button(x+222,y+60,106,28,tr('Unbind') if r.pm else tr('Disable'),('remove',idx),'danger',size=13)
            else:
                c.button(x+222,y+60,106,28,tr('Enabled'),('enable',idx),'dark',size=13)
        return
    editing=s.draft is not None
    own=bool(s.plan)
    chord=B.title(s.key,s.mask)
    c.text(chord,x,121,213,19 if len(chord)>11 else 26,BRAND)
    if editing: c.badge(1116,109,115,tr('Editing'),GOLD,SHADES['multi'])
    elif s.conflicts:
        c.button(1112,102,121,34,tr('Set priority') if own else tr('Conflicts  ›'),('priority',),'violet' if own else 'danger',tr('Choose a preferred action for each gesture'),13)
    elif own and s.warn: c.badge(1116,109,115,tr('Check keys'),GOLD,SHADES['multi'])
    elif own: c.badge(1116,109,115,tr('Paused now') if s.paused else tr('Managed'),OWN,SHADES['own'])
    elif s.code in s.links: c.badge(1116,109,115,tr('Muted'),GOLD,SHADES['multi'])
    else: c.badge(1116,109,115,tr('Original'),BLUE,SHADES['native'])
    c.text(s.message,x,158,335,13,DANGER if s.warn else MUTED)
    current=s.draft or s.plan
    acts=current['actions'] if current else s.actions
    for j,slot in enumerate(SLOTS):
        y=180+100*j
        a=acts.get(slot)
        danger=slot in s.conflicts and not current
        status=s.health.get(s.code,{}).get(slot) if not editing and own else None
        invalid=status and not status.usable
        base=SHADES['conflict'] if danger or (invalid and status.missing) else LIGHT
        c.rect(x,y,338,91,base,9)
        c.text(NAMES[slot],x+14,y+18,53,13,DANGER if danger else MUTED)
        if danger and slot==TAP:
            n=sum(r.enabled and slot in r.actions for r in s.rows)
            c.text(tr('{} options').format(n),x+65,y+18,154,13,DANGER)
        if slot!=TAP:
            ms=current[slot+'_ms'] if current else (s.owners.get(slot).ms if slot in s.owners else 0)
            if editing:
                c.button(x+63,y+6,28,25,'−',('time',slot,-20),'dark',tr('Subtract 20 ms. Shift for 1 ms.'))
                field=s.number and s.number[0]==slot
                val=s.number[1]+'|' if field else f'{ms} ms'
                c.button(x+94,y+6,70,25,val,('number',slot),'primary' if field else 'line',tr('Enter milliseconds and press Enter'),12)
                c.button(x+167,y+6,28,25,'+',('time',slot,20),'dark',tr('Add 20 ms. Shift for 1 ms.'))
            elif danger:
                choices=[r for r in s.rows if r.enabled and slot in r.actions]
                c.text(tr('{} options').format(len(choices)),x+65,y+18,154,13,DANGER)
            elif a and ms: c.text(f'{ms} ms',x+65,y+18,122,13,GOLD)
        if danger:
            choices=[r for r in s.rows if r.enabled and slot in r.actions]
            for i,r in enumerate(choices[:2]):
                label='PME' if r.pm else r.source
                desc=f'{label}  ·  {r.ms} ms' if r.ms else label+'  ·  '+r.actions[slot]['name']
                c.text(desc,x+14,y+45+i*23,222,13,FG if i==0 else MUTED)
        elif a:
            c.text(B.display_name(a),x+14,y+46,222,16)
            second=a['source']
            if not current and slot in s.owners and s.owners[slot].op==B.NURBS and slot==TAP:
                second+=tr('  ·  Via NURBS Proto')
            color=BLUE if a['source']==B.NATIVE else BRAND
            tooltip=B.display_name(a)+'   ·   '+a['source']+'   ·   '+a['op']
            if status:
                if invalid:
                    second=status.label+' · '+status.reason
                    color=DANGER if status.missing else GOLD
                elif s.paused or not s.effective.get(s.code):
                    second=(tr('Paused now') if s.paused else tr('Fallback'))+' · '+second
                    color=GOLD
                elif status.condition:
                    second=tr('Conditional · ')+status.condition
                    color=GOLD
                elif s.mode==c.mode: second=tr('Active · ')+second
                tooltip+='   ·   '+second
            elif not editing and s.code in s.links:
                second=tr('Source · Muted')
                color=GOLD
            c.text(second,x+14,y+71,227,12,color)
            c.hit(x,y+33,241,57,('noop',),tooltip)
        else:
            c.text(tr('Unassigned'),x+14,y+55,148,15,SUB)
        if editing:
            if a: c.button(x+277,y+9,49,26,tr('Clear'),('drop',slot),'danger',size=12)
            c.button(x+249,y+43,77,34,tr('Change') if a else tr('+ Add'),('pick',slot),'dark',size=13)
        elif a and not own:
            pm=[i for i,r in enumerate(s.rows) if r.pm and r.enabled and not r.wild and slot in r.actions]
            if danger and len(pm)==1:
                c.button(x+234,y+9,92,33,tr('Move PME'),('move',pm[0]),'dark',tr('Move just this menu without changing other entries'),12)
                c.button(x+234,y+48,92,33,tr('Choose'),('priority',slot),'violet',tr('View all candidates and choose a preferred action'),12)
            elif danger:
                c.button(x+234,y+9,92,33,tr('Choose'),('priority',slot),'violet',tr('Pick an action for this gesture'),12)
                c.button(x+234,y+48,92,33,tr('View all'),('select_raw',slot),'dark',tr('Inspect or unbind individual entries'),12)
            else:
                c.button(x+249,y+35,77,34,tr('Manage'),('select_raw',slot),'dark',tr('Inspect, edit or unbind source entries'),13)
        elif own and a:
            c.button(x+249,y+8,77,33,tr('Rebind'),('managed_move',slot),'dark',tr('Change gesture or shortcut'),13)
            c.button(x+249,y+48,77,33,tr('Edit'),('edit_slot',slot),'dark',tr('Pick a different action'),13)
        else:
            c.button(x+249,y+35,77,34,tr('Edit') if a else tr('+ Add'),('edit_slot',slot),'dark',tr('Apply to activate this custom action'),13)
    if editing:
        if TAP in acts and (HOLD in acts or DOUBLE in acts):
            c.text(tr('If tap is inactive'),x,503,122,13,MUTED)
            c.button(x+122,485,216,36,tr('Use original key') if s.draft.get('fallback_native') else tr('Keep double / hold'),
                     ('fallback',),'violet',tr('Use a verified underlying tap when possible. Unsafe cases pass through to Blender.'),13)
        else: c.text(tr('Only this mode and combo. Sources stay intact.'),x,503,339,13,MUTED)
        c.button(x,536,110,44,tr('Cancel'),('discard',))
        c.button(x+119,536,219,44,tr('Apply changes') if own else tr('Apply'),('apply',),'primary')
    else:
        label=tr('Sources  ')+str(len(s.rows))
        c.button(x,489,165,36,label+'     ›',('raw',),'normal',tr('View press, release, add-on and disabled entries'))
        c.button(x+173,489,165,36,tr('Combos  ')+str(len(s.combinations)),('combos',),'normal',tr('See modifiers and other scopes for this key'))
        if own:
            c.button(x,536,147,44,tr('Release override'),('release',),'violet')
            c.button(x+157,536,181,44,tr('Edit override'),('edit',),'primary')
        else:
            c.button(x,536,338,44,tr('Assign'),('edit',),'primary',tr('Preview tap, double and hold before applying'))

def dialog(c):
    s=c.s
    heading,lines,action=s.confirm
    c.flush()
    c.hits.clear()
    c.rect(0,0,W,H,rgb('090D17',.72),16)
    link=bool(action and action[0]=='assign_commit' and s.quick and s.quick.link)
    extra=max(0,len(lines)-4)*27+(44 if link else 0)
    x,y=353,195-extra/2
    c.rect(x-1,y-1,556,264+extra,EDGE,14)
    c.rect(x,y,554,262+extra,PANEL,14)
    c.text(heading,x+28,y+39,496,21)
    for i,line in enumerate(lines):
        c.text(line,x+28,y+85+i*27,501,14,FG if i==0 else MUTED)
    y+=extra
    if link:
        enabled=bool(s.quick.target.plan.get('mute_source'))
        c.button(x+25,y+148,504,33,(tr('Selected · Temporarily mute original key') if enabled else tr('Keep original key · Click to mute temporarily')),
                 ('link_source',),'violet' if enabled else 'line',tr('Mute only while the new key is available and the original binding is unchanged.'),13)
    c.button(x+25,y+194,144,44,tr('Cancel'),('cancel_confirm',))
    if action and trial.possible(s):
        test_label=tr('Try target') if trial.target_only(s) else tr('Try draft')
        c.button(x+181,y+194,155,44,test_label,('try',),'violet',tr('Temporary in this viewport only. Source key stays active.'))
        c.button(x+348,y+194,181,44,tr('Confirm'),('ok',),'primary')
    elif action: c.button(x+181,y+194,348,44,tr('Confirm'),('ok',),'primary')
    else: c.text(tr('Press a shortcut  ·  Esc cancels'),x+187,y+216,329,15,BRAND,'C')

def draw(context,s):
    c=Canvas(context,s)
    if s.trial: return trial.draw(c)
    prior=gpu.state.blend_get()
    try:
        gpu.state.blend_set('ALPHA')
        c.rect(-c.left/c.scale,-(c.region.height-c.top)/c.scale,
               c.region.width/c.scale,c.region.height/c.scale,rgb('060A11',.60))
        c.rect(-1,-1,W+2,H+2,EDGE,16)
        c.rect(0,0,W,H,BASE,16)
        c.rect(871,82,W-871,528,PANEL)
        header(c)
        keyboard(c)
        detail(c)
        c.rect(0,610,W,1,EDGE)
        default=(tr('Test only · Side button IDs depend on your driver. Main buttons and wheel are read only.') if s.device=='mouse' else
                 tr('Hover to preview · Click to lock · Ctrl + wheel to zoom · Click modifiers to lock · Purple dot = edited'))
        sizing.footer(c)
        if s.device!='mouse' and s.key_zoom>100:
            default=tr('Ctrl + wheel to zoom · Middle drag to pan · Click % to reset')
        tip=next((item[-1] for item in reversed(c.hits) if item[0]<=c.mx<item[0]+item[2] and item[1]<=c.my<item[1]+item[3]),'')
        c.text(s.note or tip or default,28,631,839 if s.device=='mouse' else 648,13,BRAND if s.note else MUTED)
        if s.confirm and not s.recording: dialog(c)
        c.flush()
        s.hits=c.hits
        s.layout=(c.left,c.top,c.scale)
    finally:
        gpu.state.blend_set(prior)

from functools import lru_cache

@lru_cache(maxsize=2)
def _short_names(chinese):
    compact={tr('Deselect All'):tr('Cancel'),tr('Clear Scale'):tr('Zero'),tr('Scale by Points'):tr('Pts'),tr('Select All'):tr('All'),
                 tr('Select Box'):tr('Box Select'),tr('Quick Favorites'):tr('Fav'),tr('Save File'):tr('Save'),tr('Duplicate and Move'):tr('Copy'),tr('Delete Object'):tr('Delete'),
                 tr('Toggle Mode'):tr('Mode'),tr('Invert Selection'):tr('Invert'),tr('Menu Search'):tr('Find'),tr('Select / Deselect'):tr('All'),
                 tr('Hide Objects'):tr('Hide'),tr('Move to Collection'):tr('Group'),tr('Insert Keyframe'):tr('Key'),tr('Insert Keyframe Menu'):tr('Key menu'),
                 tr('Local View'):tr('Local'),tr('View Axis'):tr('Axis'),tr('Jump to Keyframe'):tr('Jump'),tr('Online Manual'):tr('Help'),
                 tr('Keyframe Jump'):tr('Jump'),tr('Select Hierarchy'):tr('Tree'),tr('Frame All'):tr('Full'),tr('Cancel Animation'):tr('Cancel'),
                 tr('Context Toggle'):tr('Mode'),tr('Show/Hide Render View'):tr('Render'),tr('Adjust Last Operation'):tr('Redo'),tr('Play Animation'):tr('Play Animation'),
                 tr('Toggle Quad View'):tr('Quad'),tr('Perspective/Orthographic'):tr('Persp'),tr('Rotate View'):tr('Orbit')}
    if not chinese:
        compact.update({
            'Scale': 'Scale', 'Box Select': 'Box', 'Select Box': 'Box',
            'Frame Selected': 'Frame', 'Frame All': 'All', 'Circle Select': 'Circle',
            'Zoom View': 'Zoom', 'Quick Favorites': 'Fav', 'Proportional Editing': 'Prop',
            'Sidebar': 'Panel', 'Orientation': 'Axes', 'Pivot Point': 'Pivot',
            'Shading': 'Shade', 'Toolbar': 'Tools', 'Insert Keyframe Menu': 'Keys',
            'View Selected': 'Focus', 'Clear Location': 'Reset', 'Rename': 'Name',
            'Duplicate and Move': 'Copy', 'Render Image': 'Render', 'Toggle Mode': 'Mode',
            'Move to Collection': 'Coll', 'Deselect All': 'None', 'Rotate': 'Rot',
        })
    return compact
