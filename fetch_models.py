"""Restore exactly the model archives shipped in the original 2.1 ZIP."""
from pathlib import Path
from urllib.request import urlopen
import hashlib, shutil
SOURCE_URL="https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/"
root=Path(__file__).resolve().parent
for line in (root/"model-sha256.txt").read_text().splitlines():
    expected, name=line.split(maxsplit=1)
    path=root/name
    path.parent.mkdir(parents=True,exist_ok=True)
    def digest(p):
        with p.open("rb") as f:
            return hashlib.file_digest(f,"sha256").hexdigest()
    if path.is_file() and digest(path)==expected:
        continue
    tmp=path.with_suffix(".tmp")
    try:
        with urlopen(SOURCE_URL+path.name, timeout=180) as response, tmp.open("wb") as out:
            shutil.copyfileobj(response,out)
        if digest(tmp)!=expected:
            raise RuntimeError(f"SHA256 mismatch: {name}")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
