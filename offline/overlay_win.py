"""Non-activating Windows backdrop behind the transparent Tk waveform."""
import ctypes as C
from ctypes import wintypes as W

user = C.windll.user32
gdi = C.windll.gdi32
NO_FOCUS = 0x08000000 | 0x80 | 0x20
gdi.CreateRoundRectRgn.restype = W.HANDLE
user.SetWindowRgn.argtypes = [W.HWND,W.HANDLE,W.BOOL]

def position(root,width,height):
    area=W.RECT()
    if user.SystemParametersInfoW(0x30,0,C.byref(area),0):
        return area.right-width-14,area.bottom-height-12
    return root.winfo_screenwidth()-width-14,root.winfo_screenheight()-height-60


def rounded(hwnd,width,height):
    region=gdi.CreateRoundRectRgn(0,0,width+1,height+1,height,height)
    if region and not user.SetWindowRgn(hwnd,region,True):
        gdi.DeleteObject(W.HANDLE(region))
