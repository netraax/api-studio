"""Windows DPAPI, current-user scope. No plaintext fallback."""
import ctypes
import os
from ctypes import wintypes

class Blob(ctypes.Structure):
    _fields_ = [("cbData",wintypes.DWORD),("pbData",ctypes.POINTER(ctypes.c_ubyte))]

def _transform(data, decrypt=False):
    if os.name != "nt":
        raise RuntimeError("Le coffre nécessite Windows (DPAPI). Aucun stockage en clair.")
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)))
    target = Blob()
    crypt = ctypes.WinDLL("crypt32",use_last_error=True)
    kernel = ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    func = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    func.argtypes = [ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    func.restype = wintypes.BOOL
    try:
        if not func(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target)):
            raise RuntimeError("Impossible d’accéder au coffre Windows.")
        return ctypes.string_at(target.pbData,target.cbData)
    finally:
        ctypes.memset(buf,0,len(buf))
        if target.pbData:
            ctypes.memset(target.pbData,0,target.cbData)
            kernel.LocalFree(ctypes.cast(target.pbData,ctypes.c_void_p))

def seal(secret):
    return _transform(secret.encode("utf-8"))

def unseal(blob):
    return _transform(blob,True).decode("utf-8")
