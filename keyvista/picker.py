"""Choice lists for Blender's own searchable pop-up, including IME input."""
from .i18n import tr, LocalizedMap
import bpy
from . import bindings as B
from .gestures import NAMES

FILTERS=LocalizedMap({'all':'All states','busy':'Bound','empty':'Free','conflict':'Conflict','multi':'Gestures','own':'Managed','inactive':'Missing actions','changed':'Modified','hold':'Has hold','double':'Has double'})
def native_choices(context,session):
    result=[]
    seen=set()
    def add(caption,detail,act):
        sig=(act['op'],str(act['props']))
        if sig not in seen:
            seen.add(sig)
            result.append((caption,detail,act))
    p=B.find_pme(context)
    for pm in getattr(p,'pie_menus',()):
        if pm.enabled and not B.pme_mouse(pm) and pm.mode in {'PMENU','RMENU','DIALOG','MENU','SCRIPT','PANEL','MACRO'}:
            add('PME   ·   '+pm.name,tr('Open the menu directly without its original timer'),B.pme_action(pm))
    # Preserve the operator's typed properties for menu entries and keymap presets.
    for key,rows in session.db.items():
        for r in rows:
            for slot,a in r.actions.items():
                if a['op'] in (B.NURBS,B.PME) or a['op'].startswith('keyvista.'): continue
                if a['props']:
                    label=f"{a['name']}   ·   {B.title(key,r.mask)}  /  {r.scope}   ·   {a['source']}   {a['op']}"
                    add(label,str(a['props']),a)
    names=B.addon_names(context)
    for mod in dir(bpy.ops):
        if mod.startswith('_') or mod in {'keyvista','pme','preferences','extensions','script'}: continue
        for name in dir(getattr(bpy.ops,mod)):
            if name.startswith('_'): continue
            op=mod+'.'+name
            if (op in {B.NURBS,B.PME,'nemo_kit.key','wm.call_menu','wm.call_menu_pie',
                       'wm.call_panel','wm.tool_set_by_id','wm.python_file_run','wm.quit_blender',
                       'wm.read_factory_settings','wm.read_homefile','wm.revert_mainfile'}
                or op.startswith(('wm.context_', 'wm.pme_', 'wm.operator_pie_enum'))):
                continue
            try:
                rna=B.operator_path(op).get_rna_type()
                typ=bpy.types.Operator.bl_rna_get_subclass_py(rna.identifier)
                if 'INTERNAL' in getattr(typ,'bl_options',set()): continue
                source=B.source_for(op,{},names)
                label=B.pretty(op,{},rna.name)
                if not label: continue
                en=('  '+rna.name) if label!=rna.name else ''
                add(f'{label}{en}   ·   {source}   {op}',rna.description or op,
                    B.action(op,{},label,source))
            except (AttributeError,RuntimeError,KeyError,TypeError,ValueError): continue
    return result

def choices(kind,context,s):
    if kind=='mode':
        return [(lab+(tr('  ·  Current') if mode==context.mode else '')+'    '+km,km,mode)
                for mode,(km,lab) in B.MODES.items()]
    if kind=='source':
        sources={x.source for rows in s.db.values() for x in rows}
        sources.update(a['source'] for p in s.plans.values() for a in p['actions'].values())
        return [(tr('All sources'),'',None)]+[(v,'',v) for v in sorted(sources)]
    if kind=='status':
        return [(v,'',k) for k,v in FILTERS.items()]
    if kind=='locate':
        out=[]
        for key,rows in s.db.items():
            for r in rows:
                lab=f'{r.name}   ·   {B.title(r.mouse_mod)+"+" if r.mouse_mod else ""}{B.title(key,r.mask)}  /  {r.desc}   ·   {r.source}   {r.op}'
                out.append((lab+(tr('  [disabled]') if not r.enabled else ''),r.scope,(key,r.mask,True)))
        for plan in s.plans.values():
            if plan['mode']!=s.mode: continue
            key,mask=plan['key'],plan['mask']
            for slot,a in plan['actions'].items():
                out.insert(0,(tr('{}   ·   {}  /  {}   ·   Managed   {}').format(B.display_name(a), B.title(key, mask), NAMES[slot], a['op']),a['source'],(key,mask,False)))
        return out
    return native_choices(context,s)
