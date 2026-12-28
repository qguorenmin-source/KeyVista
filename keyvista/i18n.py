"""Language follows Blender. Never translate IDs, menu names or stored data."""
from collections.abc import Mapping

import bpy

from .zh_cn import MESSAGES, RNA_STRINGS


def is_chinese():
    return bpy.app.translations.locale in {'zh_CN', 'zh_HANS', 'zh_Hans', 'zh'}


def tr(message):
    """Resolve KeyVista-owned UI strings only, including custom GPU text."""
    return MESSAGES.get(message, message) if is_chinese() else message


class LocalizedMap(Mapping):
    """Read labels at access time so changing language needs no re-registration."""
    def __init__(self, data):
        self.data = data

    def __len__(self):
        return len(self.data)

    def __iter__(self):
        return iter(self.data)

    def __getitem__(self, key):
        value = self.data[key]
        if isinstance(value, tuple):
            # The mode keymap name must remain in Blender's original language.
            return value[0], tr(value[1])
        return tr(value)


def register():
    labels = {('KeyVista', key): MESSAGES[key] for key in RNA_STRINGS}
    bpy.app.translations.register(__package__, {'zh_HANS': labels, 'zh_CN': labels})


def unregister():
    bpy.app.translations.unregister(__package__)
