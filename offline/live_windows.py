"""Windows live dictation output. No clipboard operations during a hold."""
import ctypes as C
from ctypes import wintypes as W
from keyboard._winkeyboard import INPUT, KEYBDINPUT, SendInput


class GuiInfo(C.Structure):
    _fields_ = [('size', W.DWORD), ('flags', W.DWORD),
                ('active', W.HWND), ('focus', W.HWND), ('capture', W.HWND),
                ('menu', W.HWND), ('move', W.HWND), ('caret', W.HWND),
                ('rect', W.RECT)]


def target():
    info = GuiInfo()
    info.size = C.sizeof(info)
    if C.windll.user32.GetGUIThreadInfo(0, C.byref(info)) and info.focus:
        return info.active, info.focus
    return None


def insert(text, destination):
    if not destination or target()!=destination:
        return False
    # Send the entire batch atomically so held modifiers don't turn letters
    # into application commands. Only restore modifiers that were down.
    keys = []
    def add(vk, scan, flags):
        item = INPUT()
        item.type = 1
        item.union.ki = KEYBDINPUT(vk,scan,flags,0,None)
        keys.append(item)
    encoded = text.encode('utf-16-le')
    units = (C.c_ushort*(len(encoded)//2)).from_buffer_copy(encoded)
    user = C.windll.user32
    held = [vk for vk in (0xa4,0xa5,0xa0,0xa1,0xa2,0xa3,0x5b,0x5c)
            if user.GetAsyncKeyState(vk)&0x8000]
    extended = (0xa5,0xa3,0x5b,0x5c)
    for vk in held:
        add(vk,0,2 | int(vk in extended))
    for unit in units:
        add(0,unit,4)
        add(0,unit,6)
    for vk in reversed(held):
        add(vk,0,int(vk in extended))
    batch = (INPUT*len(keys))(*keys)
    return target()==destination and SendInput(len(batch),batch,C.sizeof(INPUT))==len(batch)
