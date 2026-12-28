#!/usr/bin/env python3
"""Download the Freedoom Phase 1 IWAD used as the base for the styled Doom demo."""
import os, sys, urllib.request, zipfile

URL = "https://github.com/freedoom/freedoom/releases/download/v0.13.0/freedoom-0.13.0.zip"
root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cache = os.path.join(root, ".cache")
os.makedirs(cache, exist_ok=True)
dest = sys.argv[1] if len(sys.argv) > 1 else os.path.join(cache, "freedoom1.wad")
zip_path = os.path.join(cache, "freedoom-0.13.0.zip")
if not os.path.exists(zip_path):
    print("downloading", URL)
    urllib.request.urlretrieve(URL, zip_path)
with zipfile.ZipFile(zip_path) as z:
    with z.open("freedoom-0.13.0/freedoom1.wad") as src, open(dest, "wb") as out:
        out.write(src.read())
print("wrote", dest)
