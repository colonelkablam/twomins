"""macOS-only touches, through the Objective-C runtime (ctypes: no extra packages).

Every function is a silent no-op on other systems, and on a Mac if anything goes wrong.
Call them only after QApplication exists (Qt's Cocoa plugin loads AppKit).
"""
from __future__ import annotations

import ctypes
import ctypes.util
import sys

IS_MAC = sys.platform == "darwin"
_ACCESSORY = 1   # NSApplicationActivationPolicyAccessory: no Dock icon, windows still work


def _msg(restype, *argtypes):
    """A typed objc_msgSend (arm64 needs exact types, not variadic calls)."""
    objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
    addr = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
    return ctypes.CFUNCTYPE(restype, ctypes.c_void_p, ctypes.c_void_p, *argtypes)(addr), objc


def _nsapp_call(selector: bytes, restype, argtype, value) -> None:
    get, objc = _msg(ctypes.c_void_p)
    objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p
    objc.objc_getClass.argtypes = objc.sel_registerName.argtypes = [ctypes.c_char_p]
    app = get(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
    if app:
        call, _ = _msg(restype, argtype)
        call(app, objc.sel_registerName(selector), value)


def hide_dock_icon() -> None:
    """twomins lives in the menu bar; without this every popup shows a "Python" Dock icon."""
    if IS_MAC:
        try:
            _nsapp_call(b"setActivationPolicy:", ctypes.c_bool, ctypes.c_long, _ACCESSORY)
        except Exception:  # noqa: BLE001 - cosmetic, never worth a crash
            pass


def activate() -> None:
    """Bring the app to the front so its window gets the keyboard (Qt alone may not)."""
    if IS_MAC:
        try:
            _nsapp_call(b"activateIgnoringOtherApps:", None, ctypes.c_bool, True)
        except Exception:  # noqa: BLE001
            pass
