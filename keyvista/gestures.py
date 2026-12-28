"""Pure state machine. Input times are monotonic seconds, never persisted."""
from .i18n import LocalizedMap
from dataclasses import dataclass

TAP, DOUBLE, HOLD = "tap", "double", "hold"
SLOTS = (TAP, DOUBLE, HOLD)
NAMES = LocalizedMap({TAP: 'Tap', HOLD: 'Hold', DOUBLE: 'Double', "other": 'Other'})
CANCEL = "cancel"
SIDE = tuple(f"BUTTON{i}MOUSE" for i in range(4,8))
PRIMARY = ("LEFTMOUSE","MIDDLEMOUSE","RIGHTMOUSE")
WHEEL = ("WHEELUPMOUSE","WHEELDOWNMOUSE","WHEELLEFTMOUSE","WHEELRIGHTMOUSE")
PROTECTED = PRIMARY + WHEEL + ("WHEELINMOUSE","WHEELOUTMOUSE")
POINTER = PROTECTED + ("TRACKPADPAN","TRACKPADZOOM","MOUSEROTATE","MOUSESMARTZOOM","PEN","ERASER")

@dataclass
class Gesture:
    # Only create this state for keys with hold or double-tap bindings.
    key: str
    start: float
    hold_ms: int
    double_ms: int
    waiting: bool = False
    released: float = 0.0

    def feed(self, key, value, now, repeat=False, same_mods=True):
        """Return (action, pass_current_event). None keeps waiting."""
        if key in {"ESC", "WINDOW_DEACTIVATE"}:
            return CANCEL, key == "WINDOW_DEACTIVATE"
        timer = key == "TIMER"
        own = key == self.key
        down = value in {"PRESS", "DOUBLE_CLICK"}
        if self.key in SIDE and not own:
            # Never convert a concurrent click, viewport drag or zoom into a
            # side-button tap. Yield the original event to Blender unmodified.
            if key in POINTER or key in SIDE:
                return CANCEL, True
            if key in {"LEFT_SHIFT","RIGHT_SHIFT","LEFT_CTRL","RIGHT_CTRL",
                       "LEFT_ALT","RIGHT_ALT","OSKEY","HYPER"}:
                return None, True
            if down and not repeat and not timer and key not in {"MOUSEMOVE","INBETWEEN_MOUSEMOVE"}:
                return CANCEL, True
        if self.waiting:
            if now - self.released >= self.double_ms / 1000:
                return TAP, not timer
            if own and down and not repeat and same_mods:
                return DOUBLE, False
            if down and not repeat and not timer:
                return TAP, True
            return None, False
        # Like NURBS Proto, a release always wins over a queued timer tick.
        if own:
            if value == "RELEASE":
                if not self.double_ms:
                    return TAP, False
                self.waiting, self.released = True, now
            return None, False
        if timer:
            if self.hold_ms and now - self.start >= self.hold_ms / 1000:
                return HOLD, False
        elif down and not repeat and key not in {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}:
            return TAP, True
        return None, False
