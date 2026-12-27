"""Global klavye kısayol ayrıştırıcı testleri."""

import pytest

from src.hotkey_manager import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, parse_hotkey


def test_parse_valid_hotkeys() -> None:
    mods, vk = parse_hotkey("Ctrl+Shift+S")
    assert mods == (MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT)
    assert vk == ord("S")

    mods2, vk2 = parse_hotkey("ctrl + alt + f9")
    assert mods2 == (MOD_CONTROL | MOD_ALT | MOD_NOREPEAT)
    assert vk2 == 0x78  # F9

    mods3, vk3 = parse_hotkey("PrintScreen")
    assert mods3 == MOD_NOREPEAT
    assert vk3 == 0x2C


def test_parse_invalid_hotkeys() -> None:
    with pytest.raises(ValueError):
        parse_hotkey("")
    with pytest.raises(ValueError):
        parse_hotkey("S")  # Tek başına harf global kısayol olamaz
    with pytest.raises(ValueError):
        parse_hotkey("Ctrl+Shift")  # Ana tuş eksik
    with pytest.raises(ValueError):
        parse_hotkey("Ctrl+UnknownKey")
