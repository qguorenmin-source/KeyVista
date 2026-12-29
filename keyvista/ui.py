"""Native Blender entry points. There is no global opener shortcut."""
from .i18n import tr
import bpy
from bpy.props import IntProperty,StringProperty
from . import bindings as B

class KEYVISTA_AP_preferences(bpy.types.AddonPreferences):
    bl_idname=__package__
    frame_pct: IntProperty(translation_context='KeyVista',name='Map size (%)',description='Percentage of available space, 0 for auto',default=0,min=0,max=100,options={'HIDDEN'})
    key_zoom: IntProperty(translation_context='KeyVista',name='Keyboard zoom',description='Scale the main keyboard and numpad only',default=100,min=60,max=250,subtype='PERCENTAGE')
    journal: StringProperty(default='',options={'HIDDEN'})
    detailed: bpy.props.BoolProperty(translation_context='KeyVista',name='Show actions and combination counts on keys',default=True)
    routes: StringProperty(default='{}',options={'HIDDEN'})
    paused: bpy.props.BoolProperty(translation_context='KeyVista',name='Overrides paused',default=False,options={'HIDDEN'})
    hold_ms: IntProperty(translation_context='KeyVista',name='Default hold time (ms)',default=300,min=80,max=1500)
    double_ms: IntProperty(translation_context='KeyVista',name='Default double interval (ms)',default=220,min=80,max=1500)
    def draw(self,context):
        col=self.layout.column()
        col.label(text=tr('3D View → N sidebar → KeyVista → Open Keymap'))
        col.label(text=tr('Defaults apply to new overrides. Adjust timing per key.'))
        col.prop(self,'detailed')
        col.prop(self,'key_zoom',slider=True)
        col.label(text=tr('Drag the lower-right corner to resize the map.'))
        col.label(text=tr('Changes are backed up locally. Restore them in History.'))
        row=col.row()
        row.prop(self,'hold_ms')
        row.prop(self,'double_ms')
        col.operator('keyvista.toggle',text=tr('Resume overrides') if self.paused else tr('Pause overrides'),icon='PLAY' if self.paused else 'PAUSE')
        col.operator('keyvista.release_all',icon='LOOP_BACK')

def menu(self,context):
    self.layout.separator()
    self.layout.operator("keyvista.open",text=tr('Keymap  ·  KeyVista'),icon='EVENT_K')

class KEYVISTA_PT_panel(bpy.types.Panel):
    bl_translation_context='KeyVista'
    bl_label='KeyVista Keymap'
    bl_idname='KEYVISTA_PT_panel'
    bl_space_type='VIEW_3D'
    bl_region_type='UI'
    bl_category='KeyVista'

    def draw(self,context):
        from . import router, availability as V
        layout=self.layout
        layout.use_property_decorate=False
        col=layout.column(align=True)
        col.scale_y=1.45
        col.operator('keyvista.open',text=tr('Open Keymap'),icon='EVENT_K')
        mode=context.mode if context.mode in B.MODES else 'OBJECT'
        col.operator('keyvista.open',text=tr('Mouse & Side Buttons'),icon='MOUSE_MMB').focus=B.uid(mode,B.SIDE[0],0)
        p=B.prefs(context)
        if not p: return
        layout.label(text=tr('Current · ')+B.MODES.get(context.mode,('',tr('Preview')))[1])
        try: records=router.records(context)
        except ValueError: records={}
        if router._last_error:
            layout.label(text=router._last_error,icon='ERROR')
        if records or p.paused:
            layout.operator('keyvista.toggle',text=tr('Resume overrides') if p.paused else tr('Pause overrides'),icon='PLAY' if p.paused else 'PAUSE')
        if records:
            box=layout.box()
            box.label(text=(tr('Paused now') if p.paused else tr('Managed'))+tr(' {} combinations').format(len(records)),icon='KEYINGSET')
            for code,plan in sorted(records.items()):
                mode=plan.get('mode')
                if mode not in B.MODES: continue
                row=box.row(align=True)
                missing=any(V.check(context,a,poll=False).missing for a in plan['actions'].values())
                warn=missing or (not p.paused and router.priority(context,plan))
                row.label(text=B.MODES[mode][1]+'   '+B.title(plan['key'],plan['mask'])+(tr(' · Missing actions') if missing else ''),
                          icon='ERROR' if warn else 'DOT')
                op=row.operator('keyvista.open',text='',icon='GREASEPENCIL')
                op.focus=code
                row.operator('keyvista.release_all',text='',icon='LOOP_BACK').code=code
            if len(records)>1: layout.operator('keyvista.release_all',icon='LOOP_BACK')
        if context.preferences.is_dirty and not context.preferences.use_preferences_save:
            layout.operator('wm.save_userpref',text=tr('Save Blender Preferences'),icon='FILE_TICK')
        layout.separator()
        layout.label(text=tr('With hold enabled, tap fires on release.'))
        layout.label(text=tr('Only a double binding delays the tap.'))
