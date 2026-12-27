"""Windows için global klavye kısayolu yöneticisi (Win32 RegisterHotKey)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import sys
from typing import Callable, Dict, Tuple

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

SPECIAL_KEYS: Dict[str, int] = {
    "SPACE": 0x20,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "TAB": 0x09,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "PRINTSCREEN": 0x2C,
    "PRTSC": 0x2C,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
}


def parse_hotkey(shortcut: str) -> Tuple[int, int]:
    """'Ctrl+Shift+S' gibi bir kısayolu Win32 (modifiers, vk_code) ikilisine çevirir."""
    if not shortcut or not shortcut.strip():
        raise ValueError("Kısayol boş olamaz.")

    parts = [p.strip().upper() for p in shortcut.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"Geçersiz kısayol: {shortcut}")

    modifiers = 0
    vk_code = 0

    for part in parts:
        if part in ("CTRL", "CONTROL"):
            modifiers |= MOD_CONTROL
        elif part == "SHIFT":
            modifiers |= MOD_SHIFT
        elif part == "ALT":
            modifiers |= MOD_ALT
        elif part in ("WIN", "META", "SUPER"):
            modifiers |= MOD_WIN
        elif part in SPECIAL_KEYS:
            vk_code = SPECIAL_KEYS[part]
        elif len(part) == 1 and ("A" <= part <= "Z" or "0" <= part <= "9"):
            vk_code = ord(part)
        else:
            raise ValueError(f"Desteklenmeyen tuş: '{part}' ({shortcut})")

    if vk_code == 0:
        raise ValueError(f"Kısayolda ana tuş (ör. S, F, F9) belirtilmelidir: {shortcut}")
    if modifiers == 0 and vk_code not in SPECIAL_KEYS.values():
        raise ValueError(f"Global kısayolda en az bir yardımcı tuş (Ctrl/Alt/Shift) olmalı: {shortcut}")

    return modifiers | MOD_NOREPEAT, vk_code


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    """Qt olay döngüsünde WM_HOTKEY mesajlarını yakalar."""

    def __init__(self, on_hotkey_id: Callable[[int], None]) -> None:
        super().__init__()
        self._on_hotkey_id = on_hotkey_id

    def nativeEventFilter(self, eventType: bytes, message: object) -> Tuple[bool, int]:
        if sys.platform == "win32" and eventType == b"windows_generic_MSG":
            try:
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    self._on_hotkey_id(int(msg.wParam))
                    return True, 0
            except Exception:
                pass
        return False, 0


class GlobalHotkeyManager(QObject):
    """Birden fazla global Windows kısayolunu kaydeder ve Qt sinyali yayar."""

    hotkey_triggered = Signal(str)  # action_name

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._registered: Dict[int, str] = {}
        self._next_id = 1
        self._filter = _WinHotkeyEventFilter(self._handle_hotkey_id)
        self._installed = False

    def install(self, app: object) -> None:
        """QApplication olay döngüsüne native event filter ekler."""
        if not self._installed and hasattr(app, "installNativeEventFilter"):
            app.installNativeEventFilter(self._filter)
            self._installed = True

    def register(self, action_name: str, shortcut: str) -> Tuple[bool, str]:
        """Belirtilen kısayolu global olarak kaydeder."""
        if sys.platform != "win32":
            return False, "Global kısayollar yalnızca Windows'ta desteklenir."

        try:
            modifiers, vk_code = parse_hotkey(shortcut)
        except ValueError as exc:
            return False, str(exc)

        hotkey_id = self._next_id
        self._next_id += 1

        user32 = ctypes.windll.user32
        ok = user32.RegisterHotKey(None, hotkey_id, modifiers, vk_code)
        if not ok:
            err = ctypes.GetLastError()
            return (
                False,
                f"'{shortcut}' kısayolu kaydedilemedi (başka bir uygulama kullanıyor olabilir, kod: {err}).",
            )

        self._registered[hotkey_id] = action_name
        return True, ""

    def unregister_all(self) -> None:
        """Kayıtlı tüm global kısayolları serbest bırakır."""
        if sys.platform != "win32":
            self._registered.clear()
            return

        user32 = ctypes.windll.user32
        for hotkey_id in list(self._registered.keys()):
            user32.UnregisterHotKey(None, hotkey_id)
        self._registered.clear()

    def _handle_hotkey_id(self, hotkey_id: int) -> None:
        action_name = self._registered.get(hotkey_id)
        if action_name:
            self.hotkey_triggered.emit(action_name)
