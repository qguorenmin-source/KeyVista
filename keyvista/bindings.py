"""Read the merged keyconfig. Nothing here changes a keymap during a scan."""
from .i18n import tr, LocalizedMap
from dataclasses import dataclass
import json
import sys
import bpy
from .gestures import TAP, HOLD, DOUBLE, SLOTS, SIDE, PRIMARY, WHEEL, PROTECTED

MODES = LocalizedMap({
    'OBJECT': ('Object Mode', 'Object'),
    'EDIT_MESH': ('Mesh', 'Mesh Edit'),
    'EDIT_CURVE': ('Curve', 'Curve Edit'),
    'EDIT_LATTICE': ('Lattice', 'Lattice Edit'),
    'EDIT_ARMATURE': ('Armature', 'Armature Edit'),
    'POSE': ('Pose', 'Pose'),
    'SCULPT': ('Sculpt', 'Sculpt'),
    'PAINT_WEIGHT': ('Weight Paint', 'Weight Paint'),
    'PAINT_VERTEX': ('Vertex Paint', 'Vertex Paint'),
    'PAINT_TEXTURE': ('Image Paint', 'Texture Paint'),
    'EDIT_METABALL': ('Metaball', 'Metaball Edit'),
    'EDIT_CURVES': ('Curves', 'Curves Edit'),
})
SHARED = ("Object Non-modal", "3D View Generic", "3D View", "Frames",
          "Window", "Screen", "Screen Editing")
SHARED_LABELS = LocalizedMap({"3D View": '3D View (shared)', "3D View Generic": '3D View (shared)',
             "Object Non-modal": 'Mode switching', "Window": 'All windows', "Screen": 'Global',
             "Frames": 'Frames', "Screen Editing": 'Screen editing', "User Interface": 'Interface'})
MOD_BITS = {'shift': 1, 'ctrl': 2, 'alt': 4, 'oskey': 8}
MOD_KEYS = {'LEFT_SHIFT': 1, 'RIGHT_SHIFT': 1, 'LEFT_CTRL': 2, 'RIGHT_CTRL': 2,
            'LEFT_ALT': 4, 'RIGHT_ALT': 4, 'OSKEY': 8}
PME = 'wm.pme_user_pie_menu_call'
NURBS = 'nproto.transform_hold'
ROUTE = 'keyvista.route'
NATIVE = 'Blender'
SOURCES = {'nurbs_modeling':'NURBS Proto', 'pie_menu_editor':'Pie Menu Editor',
           'nemo_kit':'Nemo Kit', 'better_experie':'Better Experience'}
LABELS = LocalizedMap({'view3d.rotate':'Orbit View', 'view3d.move':'Pan View', 'view3d.zoom':'Zoom View',
          'view3d.view_pan':'Pan View', 'view3d.select':'Select', 'view3d.cursor3d':'Set Cursor',
          'view3d.select_box':'Box Select', 'transform.resize':'Scale', 'transform.rotate':'Rotate', 'transform.translate':'Move',
          'object.select_all':'Select All', 'mesh.select_all':'Select All', 'nproto.scale':'Scale by Points',
          'nproto.move':'Move by Points', 'nproto.rotate':'Rotate by Points', 'nproto.move_pivot':'Move Pivot',
          'nproto.align_parts':'Align Parts', 'ed.undo':'Undo', 'ed.redo':'Redo',
          'object.delete':'Delete Object', 'wm.search_menu':'Menu Search', 'object.mode_set':'Toggle Mode',
          'view3d.view_selected':'Frame Selected', 'view3d.view_all':'Frame All',
          'object.duplicate_move':'Duplicate and Move', 'wm.save_mainfile':'Save File'})
NP_ACTIONS = {
    'SCALE': ('transform.resize', {}, 'nproto.scale'),
    'MOVE': ('transform.translate', {}, 'nproto.move'),
    'ROTATE': ('transform.rotate', {}, 'nproto.rotate'),
    'PIVOT': ('wm.call_menu_pie', {'name':'VIEW3D_MT_pivot_pie'}, 'nproto.move_pivot'),
    'ALIGN': ('object.select_all', {'action':'SELECT'}, 'nproto.align_parts'),
}
NATIVE_MODS = ('bl_operators', 'bl_ui', 'bpy', 'bpy_types', '_bpy', 'bl_internal')
# Operators with a concrete callable action and a known input context.
# The actual object's eligibility is decided when the key is pressed.
CONDITION_HINTS=LocalizedMap({
    'nproto.tab_edit':'NURBS objects only',
    'ho.armature_mode_pie':'Armatures only',
    'nemo_kit.flow':'Compositing camera only',
    'nemo_kit.frames':'Drawing context only',
})
# Keep specialized, non-routable shortcuts in the native event chain.
CONTEXT_ONLY=LocalizedMap({
    'nemo_kit.key':'Compositing camera view only',
    'nproto.remove_edges_key':'Selected NURBS edges only',
    'nproto.delete_faces_key':'Selected NURBS faces only',
    'nproto.remove_faces_key':'Selected NURBS faces only',
})
EV_SLOTS = {'PRESS': TAP, 'CLICK': TAP, 'DOUBLE_CLICK': DOUBLE, 'HOLD': HOLD}
EVENT_NAMES = LocalizedMap({'PRESS':'Press', 'CLICK':'Tap', 'HOLD':'Hold', 'DOUBLE_CLICK':'Double',
               'RELEASE':'Release', 'ANY':'Any', 'CLICK_DRAG':'Drag', 'TWEAK':'Drag',
               'CHORDS':'Chord', 'NOTHING':'No event'})
KEY_NAMES = {'ACCENT_GRAVE':'`', 'SEMI_COLON':';', 'QUOTE':"'", 'MINUS':'-', 'EQUAL':'=',
             'BACK_SLASH':'\\', 'COMMA':',', 'PERIOD':'.', 'SLASH':'/', 'SPACE':'Space',
             'LEFT_BRACKET':'[', 'RIGHT_BRACKET':']', 'BACK_SPACE':'Backspace',
             'RET':'Enter', 'CAPSLOCK':'Caps', 'DEL':'Del', 'INSERT':'Ins', 'HOME':'Home',
             'END':'End','PAGE_UP':'PgUp', 'PAGE_DOWN':'PgDn', 'ESC':'Esc', 'TAB':'Tab',
             'LEFT_ARROW':'←','RIGHT_ARROW':'→','UP_ARROW':'↑','DOWN_ARROW':'↓',
             'NUMPAD_PLUS':'+','NUMPAD_MINUS':'-','NUMPAD_ASTERIX':'*','NUMPAD_SLASH':'/',
             'NUMPAD_PERIOD':'.','NUMPAD_ENTER':'Enter'}
KEY_NAMES.update({s:str(i) for i,s in enumerate('ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE'.split())})
KEY_NAMES.update(dict(zip(SIDE,('M4','M5','M6','M7'))))
KEY_NAMES.update(dict(zip(PRIMARY+WHEEL,('Left Click','Middle Click','Right Click','Wheel Up','Wheel Down','Wheel Left','Wheel Right'))))

def device(key):
    if key in SIDE or key in PROTECTED: return 'mouse'
    return 'pad' if key.startswith('NUMPAD_') else 'keys'

def pointer_key(event,invert):
    # WHEELIN/OUT are logical zoom directions, not extra physical buttons.
    if event in ('WHEELINMOUSE','WHEELOUTMOUSE'):
        return WHEEL[int((event=='WHEELOUTMOUSE') != bool(invert))]
    return event

def title(key, mask=0):
    lab = KEY_NAMES.get(key, key.removeprefix("NUMPAD_"))
    if key in PROTECTED: lab=tr(lab)
    if key.startswith('NUMPAD_'):
        lab = 'Num ' + lab
    return ''.join(t+'+' for f,t in ((2,'Ctrl'),(1,'Shift'),(4,'Alt'),(8,'Win')) if mask & f) + lab

def mods(obj):
    return sum(b for k,b in MOD_BITS.items() if getattr(obj,k,0)==1)

def mod_args(mask):
    return {k:bool(mask & b) for k,b in MOD_BITS.items()}

def uid(mode,key,mask):
    return f'{mode}:{key}:{mask}'

def prefs(context):
    addon=context.preferences.addons.get(__package__)
    return getattr(addon,'preferences',None)

def addon_prefs(context,suffix):
    for item in context.preferences.addons:
        if item.module.rsplit('.',1)[-1].lower()==suffix:
            obj=getattr(item,'preferences',None)
            if obj is not None:
                return obj
    return None

def find_pme(context):
    p=addon_prefs(context, 'pie_menu_editor')
    if p is None:
        p=next((a.preferences for a in context.preferences.addons
                if 'pie_menu' in a.module and hasattr(a.preferences,'pie_menus')),None)
    return p

def pme_menu(p,name):
    if p is not None and hasattr(p,'pie_menus'):
        return p.pie_menus.get(name)
    return None

def pme_maps(pm):
    if pm is None: return ()
    split=getattr(pm,'split_keymap',None)
    names=split() if callable(split) else getattr(pm,'km_name','').split(';')
    return tuple(dict.fromkeys(n.strip() for n in names if n.strip()))

def map_title(km):
    return SHARED_LABELS.get(km,next((v for k,v in MODES.values() if k==km),km))

def pme_mouse(pm):
    k=getattr(pm,'key_mod','NONE')
    return k if k in (*PRIMARY,*SIDE) else ''

def mouse_down(pm,key):
    # PME registers mouse chords as plain keys. Use its own live modifier
    # state, or conservatively yield the event on unsupported PME versions.
    package=type(pm).__module__.rpartition('.')[0]
    helper=sys.modules.get(package+'.keymap_helper')
    check=getattr(helper,'is_key_pressed',None)
    if not callable(check): return True
    try: return bool(check(key))
    except (AttributeError,ReferenceError,RuntimeError): return True

def addon_names(context):
    names={}
    for item in context.preferences.addons:
        module=item.module
        leaf=module.rsplit('.',1)[-1]
        info=getattr(sys.modules.get(module),'bl_info',{}) or {}
        names[module]=SOURCES.get(leaf.lower()) or info.get('name') or leaf
    return names

def operator_path(op):
    mod, _, item=op.partition('.')
    return getattr(getattr(bpy.ops,mod),item)

def source_for(op, props, names):
    if op==PME: return 'Pie Menu Editor'
    if op.startswith('nproto.'): return 'NURBS Proto'
    if op.startswith('keyvista.'): return 'KeyVista'
    try:
        if op.startswith('wm.call_') and props.get('name'):
            typ=getattr(bpy.types,props['name'],None)
        else:
            mod,fn=op.split('.')
            typ=bpy.types.Operator.bl_rna_get_subclass_py(mod.upper()+'_OT_'+fn)
        module=getattr(typ,'__module__','')
        if not module or module.split('.')[0] in NATIVE_MODS:
            return NATIVE
        path='.'.join(module.split('.')[:3]) if module.startswith('bl_ext.') else module.split('.')[0]
        return names.get(path) or path.rsplit('.',1)[-1]
    except (ValueError,TypeError,AttributeError,RuntimeError):
        return tr('Unknown source')

def translated(s):
    return bpy.app.translations.pgettext_iface(s, "Operator")

def pretty(op,props,name):
    if op==PME: return props.get('pie_menu_name',name)
    if op=='nemo_kit.key':
        return tr('Compositing · ')+props.get('op',name).split('.')[-1]
    if op in ('object.select_all','mesh.select_all'):
        return {'DESELECT':tr('Deselect All'),'INVERT':tr('Invert'),'TOGGLE':tr('Select / Deselect')}.get(props.get('action'),tr('All'))
    if op.startswith('wm.context_') and props.get('data_path'):
        cmd={'space_data.show_region_toolbar':tr('Toolbar'),'space_data.show_region_ui':tr('Sidebar'),
             'tool_settings.use_proportional_edit_objects':tr('Proportional Editing'),
             'tool_settings.use_proportional_edit':tr('Proportional Editing'),
             'tool_settings.use_snap':tr('Snapping')}.get(props['data_path'])
        if cmd: return cmd
    if op.startswith('wm.call_') and props.get('name'):
        if props['name']=='SCREEN_MT_user_menu': return tr('Quick Favorites')
        menu=getattr(bpy.types,props['name'],None)
        lab=getattr(menu,'bl_label','') or props['name']
        return {'View':tr('View'),'Orientation':tr('Orientation'),'Pivot Point':tr('Pivot Point'),'Shading':tr('Shading'),
                'Snapping':tr('Snapping'),'Rename Active Item':tr('Rename'),'File':tr('File'),
                'OBJECT_MT_move_to_collection':tr('Move to Collection')}.get(lab,translated(lab))
    if op.startswith('wm.tool_set_by_id') and props.get('name'):
        return {'builtin.select_box':tr('Select Box'),'builtin.move':tr('Move Tool'),'builtin.rotate':tr('Rotate Tool')}.get(props['name'],tr('Tool · ')+props['name'])
    return LABELS.get(op) or translated(name or op)

def action(op,props=None,label='',source=NATIVE):
    props=props or {}
    return {'op':op,'props':props,'name':label or pretty(op,props,op),'source':source}

def display_name(act):
    """Localize our short labels without rewriting a stored route or a user menu."""
    op=act['op']
    name=act['name']
    if op not in LABELS or not name or ' · ' in name:
        return name
    return pretty(op,act['props'],name)


def pme_action(menu):
    return action(PME,{'pie_menu_name':menu.name,'invoke_mode':'RELEASE'},menu.name,'Pie Menu Editor')

def typed_props(obj):
    result={}
    if obj is None:
        return result
    for k in obj.keys():
        v=getattr(obj,k,None)
        if isinstance(v,(bool,int,float,str)):
            result[k]=v
        elif isinstance(v,set):
            result[k]=sorted(v)
        elif isinstance(v,bpy.types.OperatorProperties):
            sub=typed_props(v)
            if sub: result[k]=sub
        elif v is not None:
            try: result[k]=list(v)
            except TypeError: raise ValueError(tr('Cannot safely copy this property'))
    json.dumps(result,allow_nan=False)
    return result

@dataclass
class Binding:
    km: str
    space: str
    region: str
    item_id: int
    op: str
    key: str
    mask: int
    wild: int
    event: str
    enabled: bool
    source: str
    name: str
    actions: dict
    desc: str=''
    pm: str=''
    ms: int=0
    wrapper: bool=False
    conditional: bool=False
    modified: bool=False
    prop_sig: str=''
    custom: bool=False
    maps: tuple=()
    mouse_mod: str=''
    pm_condition: bool=False

    @property
    def shared_menu(self):
        return bool(self.pm and len(self.maps)>1)

    @property
    def all_scopes(self):
        return tr(', ').join(map_title(n) for n in self.maps) if self.maps else self.scope

    def matches(self,mask):
        return (mask & ~self.wild)==(self.mask & ~self.wild)
    @property
    def protected(self):
        # Editing a generic 3D View binding would affect other modes as well.
        return bool(self.mouse_mod) or self.key in PROTECTED or (self.key in SIDE and self.source==NATIVE and self.km in SHARED)
    @property
    def scope(self):
        return SHARED_LABELS.get(self.km, next((v for k,v in MODES.values() if k==self.km),self.km))

def relevant(context,mode):
    priority=[MODES[mode][0],*SHARED]
    if mode==context.mode:
        try:
            tool=context.workspace.tools.from_space_view3d_mode(mode,create=False)
            if tool:
                suffix=tool.idname.split('.')[-1].replace('_',' ').lower()
                prefix={'OBJECT':'Object','EDIT_MESH':'Edit Mesh','EDIT_CURVE':'Edit Curve',
                        'POSE':'Pose','SCULPT':'Sculpt'}.get(mode, '')
                if prefix:
                    for m in context.window_manager.keyconfigs.user.keymaps:
                        if (m.name.startswith('3D View Tool: '+prefix+', ') and
                            m.name.split(', ')[-1].lower()==suffix):
                            priority.insert(0,m.name)
        except (TypeError,RuntimeError,AttributeError):
            pass
    return priority

def signature(item):
    # Keyconfig rebuilds can change ID property addresses. Keep values, never pointers.
    def plain(x):
        if hasattr(x,'items'): return {k:plain(v) for k,v in x.items()}
        if hasattr(x,'to_list'): return x.to_list()
        if isinstance(x,set): return sorted(x)
        if isinstance(x,bpy.types.ID): return [x.bl_rna.identifier,x.name_full]
        return x
    try: return json.dumps(plain(item.properties),sort_keys=True,ensure_ascii=False) if item.properties else ''
    except (AttributeError,RuntimeError,TypeError,ValueError): return str(item.idname)

def scan(context,mode,only_key=None):
    """Freeze display data only. Re-resolve the actual RNA item on every edit."""
    priority=relevant(context,mode)
    kc=context.window_manager.keyconfigs.user
    maps=sorted((m for m in kc.keymaps if m.name in priority and not m.is_modal),
                key=lambda m:priority.index(m.name))
    pme=find_pme(context)
    np=addon_prefs(context,'nurbs_modeling')
    names=addon_names(context)
    invert=context.preferences.inputs.invert_zoom_wheel
    db={}
    for km in maps:
        for i in km.keymap_items:
            if only_key and pointer_key(i.type,invert)!=only_key: continue
            mouse=i.type in SIDE or i.type in PROTECTED
            if (not (i.map_type=='KEYBOARD' or mouse) or i.type=='NONE' or i.value=='NOTHING'
                or i.key_modifier!='NONE' or i.idname==ROUTE or getattr(i,'hyper',0)==1):
                continue
            if mouse and km.name=='Screen Editing': continue  # area borders, not the viewport
            op=i.idname
            if not op: continue
            wild=sum(bit for f,bit in MOD_BITS.items() if i.any or getattr(i,f)==-1)
            safe=True
            try: props=typed_props(i.properties)
            except (TypeError,RuntimeError,AttributeError,ValueError):
                safe=False
                props={}
            src=source_for(op,props,names)
            label=pretty(op,props,i.name)
            item=Binding(km.name,km.space_type,km.region_type,i.id,op,i.type,mods(i),wild,
                         i.value,i.active,src,label,{},modified=i.is_user_modified and not i.is_user_defined,
                         prop_sig=signature(i),custom=bool(i.is_user_defined and i.id>0))
            item.conditional=op in {'nemo_kit.key','view3d.view_center_camera','view3d.view_center_lock',
                                    'file.cancel','render.view_cancel','nproto.delete_faces_key',
                                    'nproto.remove_edges_key','nproto.remove_faces_key','nproto.tab_edit'
                                    } or km.name.startswith('3D View Tool:')
            if op==PME:
                item.pm=props.get('pie_menu_name','')
                pm=pme_menu(pme,item.pm)
                if pm:
                    item.maps=pme_maps(pm)
                    item.mouse_mod=pme_mouse(pm)
                    item.pm_condition=getattr(pm,'poll_cmd','return True').strip()!='return True'
                    item.event=pm.open_mode
                    item.ms=int(getattr(pme,'hold_time',200)) if pm.open_mode=='HOLD' else 0
                    item.enabled=item.enabled and pm.enabled
                    if item.mouse_mod:
                        item.conditional=True
                    elif item.event in EV_SLOTS:
                        item.actions[EV_SLOTS[item.event]]=pme_action(pm)
                    item.wrapper=pm.open_mode in {'HOLD','TWEAK','CHORDS'}
            elif op==NURBS:
                spec=NP_ACTIONS.get(props.get('kind','MOVE'))
                if spec:
                    tap,kw,hold=spec
                    item.actions[TAP]=action(tap,kw)
                    item.name=item.actions[TAP]['name']
                    if getattr(np,'hold_transform',True):
                        item.ms=int(getattr(np,'hold_ms',300))
                        item.actions[HOLD]=action(hold,source='NURBS Proto')
                        item.name+=' / '+item.actions[HOLD]['name']
                        item.wrapper=True
            elif safe and (not item.conditional or op=='nproto.tab_edit') and i.value in EV_SLOTS and not op.startswith('keyvista.'):
                item.actions[EV_SLOTS[i.value]]=action(op,props,label,src)
            item.desc=(tr('Tap / Hold') if op==NURBS and item.wrapper else EVENT_NAMES.get(item.event,item.event))
            if item.ms: item.desc+=f' {item.ms} ms'
            if item.wild: item.desc+=tr(' · Wildcard')
            if item.mouse_mod: item.desc=title(item.mouse_mod)+' + '+title(item.key,item.mask)
            elif item.conditional or item.pm_condition: item.desc+=tr(' · Conditional')
            db.setdefault(pointer_key(i.type,invert),[]).append(item)
    return db

def mouse_chords(rows):
    return sorted({r.pm for r in rows if r.enabled and r.mouse_mod})

def summarize(rows):
    chosen={}
    owners={}
    conflicts=set()
    for it in rows:
        if not it.enabled or it.conditional: continue
        for slot,act in it.actions.items():
            if slot in chosen:
                previous=owners[slot]
                if (chosen[slot]['op'],chosen[slot]['props'])!=(act['op'],act['props']):
                    conflicts.add(slot)
                elif previous.wrapper and it.wrapper:
                    conflicts.add(slot)
            else:
                chosen[slot],owners[slot]=act,it
    if TAP in owners and any(i.enabled and i.op=='nproto.tab_edit' and TAP in i.actions for i in rows):
        conflicts.add(TAP)
    if HOLD in owners and owners[HOLD].op==PME and any(x.enabled and x.op==NURBS for x in rows):
        conflicts.add(HOLD)
    return chosen,owners,conflicts

def resolve(context,item):
    for m in context.window_manager.keyconfigs.user.keymaps:
        if (m.name,m.space_type,m.region_type)!=(item.km,item.space,item.region): continue
        i=m.keymap_items.from_id(item.item_id)
        if (i and i.idname==item.op and i.type==item.key and mods(i)==item.mask
            and (item.pm or i.value==item.event) and signature(i)==item.prop_sig and i.active==item.enabled):
            return m,i
    raise ValueError(tr('Keymap changed. Refresh and try again.'))
