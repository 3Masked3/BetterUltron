"""Single-purpose child for a Windows-approved close request."""

import ctypes
import hashlib
import sys
from ctypes import wintypes


def close_verified_window(window, pid, title_digest):
    user = ctypes.WinDLL('user32', use_last_error=True)
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowThreadProcessId.restype = wintypes.DWORD
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user.PostMessageW.restype = wintypes.BOOL
    actual_pid = wintypes.DWORD()
    title = ctypes.create_unicode_buffer(256)
    if not user.GetWindowTextW(window, title, len(title)):
        return False
    user.GetWindowThreadProcessId(window, ctypes.byref(actual_pid))
    if actual_pid.value != pid or hashlib.sha256(title.value.encode('utf-8')).hexdigest() != title_digest:
        return False
    return bool(user.PostMessageW(window, 0x0010, 0, 0))


if __name__ == '__main__':
    if len(sys.argv) != 4 or not sys.argv[1].isdecimal() or not sys.argv[2].isdecimal():
        raise SystemExit(2)
    raise SystemExit(0 if close_verified_window(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]) else 1)
