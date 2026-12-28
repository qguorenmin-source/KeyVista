'KeyVista • Visual shortcut manager for Blender 5.2+'
import bpy
from bpy.app.handlers import persistent
from . import operators, router, ui, i18n

classes=(ui.KEYVISTA_AP_preferences,router.KEYVISTA_OT_route,
         operators.KEYVISTA_OT_find,operators.KEYVISTA_OT_filter_keys,operators.KEYVISTA_OT_toggle,operators.KEYVISTA_OT_release_all,
         operators.KEYVISTA_OT_open,ui.KEYVISTA_PT_panel)

@persistent
def _before_load(_):
    operators.close_all()
    router.cleanup_timers()

def register():
    i18n.register()
    registered=[]
    menu_added=False
    try:
        for cls in classes:
            bpy.utils.register_class(cls)
            registered.append(cls)
        bpy.types.VIEW3D_MT_view.append(ui.menu)
        menu_added=True
        bpy.app.handlers.load_pre.append(_before_load)
        router.register()
    except Exception:
        router.unregister()
        if _before_load in bpy.app.handlers.load_pre: bpy.app.handlers.load_pre.remove(_before_load)
        if menu_added: bpy.types.VIEW3D_MT_view.remove(ui.menu)
        for cls in reversed(registered): bpy.utils.unregister_class(cls)
        i18n.unregister()
        raise

def unregister():
    operators.close_all()
    router.unregister()
    if _before_load in bpy.app.handlers.load_pre: bpy.app.handlers.load_pre.remove(_before_load)
    bpy.types.VIEW3D_MT_view.remove(ui.menu)
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
    i18n.unregister()
