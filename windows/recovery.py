"""Optional one-slot local draft. No lookup or automatic retry on launch."""
from pathlib import Path
import os
import tempfile


class Slot:
    def __init__(self,root=Path(__file__).resolve().parent/".runtime"):
        self.path = root/"last.dpapi"

    def save(self,value):
        import win32crypt
        data = win32crypt.CryptProtectData(value.encode("utf-8"),"Zero draft",None,None,None,1)
        self.path.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.path.parent,delete=False) as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name,self.path)

    def read(self):
        import win32crypt
        if self.path.exists():
            return win32crypt.CryptUnprotectData(self.path.read_bytes(),None,None,None,1)[1].decode("utf-8")
        return ""
