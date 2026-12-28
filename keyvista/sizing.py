"""Sizing inside the KeyVista overlay. Only display preferences are changed."""
from .i18n import tr
from . import bindings as B

L,T,R,D=24,150,847,505
CX,CY=(L+R)/2,(T+D)/2
MIN_FRAME=45
MIN_KEYS,MAX_KEYS=60,250

def clamp(x,lo,hi):
    return min(hi,max(lo,x))

def init(s,context):
    p=B.prefs(context)
    s.frame_pct=getattr(p,'frame_pct',0)
    s.key_zoom=getattr(p,'key_zoom',100)
    s.pan=(0.,0.)
    s.drag=None
    s.last_focus=None
    s.frame_fit=1.
    s.frame_auto=1.

def frame(s,fit,normal):
    s.frame_fit=max(.05,fit)
    s.frame_auto=min(s.frame_fit,normal)
    return s.frame_fit*max(MIN_FRAME,s.frame_pct)/100 if s.frame_pct else s.frame_auto

def save(s,context,attr):
    p=B.prefs(context)
    if p and getattr(p,attr)!=getattr(s,attr):
        setattr(p,attr,getattr(s,attr))
        context.preferences.is_dirty=True

def pan(s,x,y):
    extra=max(0.,s.key_zoom/100-1)
    dx,dy=(R-L)*extra/2,(D-T)*extra/2
    s.pan=(clamp(x,-dx,dx),clamp(y,-dy,dy))

def zoom(s,context,step,anchor=None):
    pct=clamp(s.key_zoom+step,MIN_KEYS,MAX_KEYS) if step else 100
    ratio=pct/s.key_zoom
    if anchor is None:
        anchor=next(((x+w/2,y+h/2) for x,y,w,h,a,_ in s.hits if a==('key',s.key)),(CX,CY))
    s.key_zoom=pct
    pan(s,s.pan[0]*ratio+(anchor[0]-CX)*(1-ratio),s.pan[1]*ratio+(anchor[1]-CY)*(1-ratio))
    save(s,context,'key_zoom')
    s.note=tr('Keyboard {}%').format(pct) + (tr('  ·  Middle drag to pan, click % to reset') if pct>100 else '')

def command(s,context,tag,arg):
    if tag=='zoom':
        zoom(s,context,arg[0])
    elif tag=='fit':
        s.frame_pct=0 if s.frame_pct==100 else 100
        save(s,context,'frame_pct')
        s.note=tr('Map fitted to viewport') if s.frame_pct else tr('Default size restored')
    elif tag=='resize':
        s.drag=('resize',s.mx,s.my,s.frame_pct,s.layout[2])
    else: return False
    return True

def handle(s,context,event):
    """Only consume drags started on our grip or the enlarged keyboard."""
    if not s.layout: return False
    e=event.type
    if s.drag:
        kind,sx,sy,old,start=s.drag
        button='LEFTMOUSE' if kind=='resize' else 'MIDDLEMOUSE'
        if e in ('ESC','RIGHTMOUSE') and event.value=='PRESS':
            if kind=='resize': s.frame_pct=old
            else: s.pan=old
            s.drag=None
            s.note=''
            return True
        release=e==button and event.value=='RELEASE'
        if e=='MOUSEMOVE' or release:
            dx,dy=s.mx-sx,sy-s.my
            if kind=='resize':
                from .paint import W,H
                delta=2*(dx*W+dy*H)/(W*W+H*H)
                if dx or dy:
                    s.frame_pct=clamp(round(100*(start+delta)/s.frame_fit),MIN_FRAME,100)
                else: s.frame_pct=old
                pct=s.frame_pct or round(100*s.frame_auto/s.frame_fit)
                s.note=tr('Map size {}%  ·  ').format(pct)+(tr('Resized') if release else tr('Release to confirm, Esc cancels'))
                if release: save(s,context,'frame_pct')
            else:
                pan(s,old[0]+dx/start,old[1]+dy/start)
            if release: s.drag=None
            return True
        return e not in B.MOD_KEYS
    if s.device=='mouse' or s.number or (s.confirm and not s.recording): return False
    ox,oy,z=s.layout
    x,y=(s.mx-ox)/z,(oy-s.my)/z
    if not (L<=x<R and T<=y<D): return False
    if event.ctrl and e in {'WHEELUPMOUSE','WHEELDOWNMOUSE'}:
        if event.value!='RELEASE': zoom(s,context,10 if e=='WHEELUPMOUSE' else -10,(x,y))
        return True
    if s.key_zoom>100 and e=='MIDDLEMOUSE' and event.value=='PRESS':
        s.drag=('pan',s.mx,s.my,s.pan,z)
        return True
    return False

class Board:
    """Transform keycaps and their hit targets, clipping both to the same area."""
    def __init__(self,c,positions):
        self.c=c
        self.s=s=c.s
        self.hits=c.hits
        self.peek=None
        self.z=z=s.key_zoom/100
        focus=(s.device,s.key)
        if s.last_focus!=focus:
            s.last_focus=focus
            if s.key in positions and z>1:
                x,y,w,h=positions[s.key]
                px,py=s.pan
                l=CX+(x-CX)*z+px
                t=CY+(y-CY)*z+py
                pan(s,px+clamp(l,L+3,R-w*z-3)-l,py+clamp(t,T+3,D-h*z-3)-t)
        self.dx=CX*(1-z)+s.pan[0]
        self.dy=CY*(1-z)+s.pan[1]

    def box(self,x,y,w,h):
        l=self.dx+x*self.z
        t=self.dy+y*self.z
        r=min(R,l+w*self.z)
        b=min(D,t+h*self.z)
        l,t=max(L,l),max(T,t)
        if l<r and t<b: return (l,t,r-l,b-t)

    def hit(self,x,y,w,h,action,tip=''):
        box=self.box(x,y,w,h)
        return self.c.hit(*box,action,tip) if box else False

    def rect(self,x,y,w,h,col,r=0):
        box=self.box(x,y,w,h)
        if box: self.c.rect(*box,col,r*self.z)

    def dot(self,x,y,col,rad=3):
        self.rect(x-rad,y-rad,rad*2,rad*2,col,rad)

    def text(self,label,x,y,w=200,size=14,col=None,align='L'):
        from . import paint as p
        l=self.dx+x*self.z
        t=self.dy+y*self.z
        width=w*self.z
        size*=self.z
        visible=min(R,l+width)-max(L,l)
        if visible>=min(width-1e-5,size*1.65) and T+size*.6<=t<=D-size*.6:
            self.c.text(label,max(L,l),t,visible,size,col or p.FG,align)

    def finish(self):
        from . import paint as p
        c=self.c
        if not self.s.drag: c.peek=self.peek
        if self.z<=1: return
        px,py=self.s.pan
        w,h=R-L,D-T
        c.rect(L,D+4,w,3,p.LIGHT,1.5)
        c.rect(CX-(w*.5+px)/self.z,D+4,w/self.z,3,p.SUB,1.5)
        c.rect(R+5,T,3,h,p.LIGHT,1.5)
        c.rect(R+5,CY-(h*.5+py)/self.z,3,h/self.z,p.SUB,1.5)

def footer(c):
    from . import paint as p
    s=c.s
    if s.device!='mouse':
        c.text(tr('Zoom'),689,632,43,13,p.MUTED,'R')
        c.button(741,617,32,30,'−',('zoom',-10),'normal',tr('Zoom out · Ctrl + wheel over keys'),17)
        c.button(776,617,64,30,str(s.key_zoom)+'%',('zoom',0),'line' if s.key_zoom!=100 else 'normal',tr('Reset keyboard size and position'),13)
        c.button(843,617,32,30,'+',('zoom',10),'normal',tr('Zoom in · Middle drag to pan'),17)
    c.button(891,617,105,30,tr('Default') if s.frame_pct==100 else tr('Fit view'),('fit',),'normal',tr('Drag the lower-right corner to resize the map'),13)
    c.text(tr('Esc   Back / Close'),1006,632,159,13,p.MUTED,'R')
    active=c.hit(1177,614,83,40,('resize',),tr('Drag this corner to resize KeyVista'))
    color=p.BRAND if active or (s.drag and s.drag[0]=='resize') else p.MUTED
    c.text(tr('Resize'),1174,632,54,12,color,'R')
    for d in (5,11,17):
        c.line(1247-d,643,1247,643-d,color,2)
