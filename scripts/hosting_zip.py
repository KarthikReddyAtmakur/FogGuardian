"""Stage the contents of frontend/ only, for a manual Amplify upload."""

import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from scripts.package import root, scan


def build(dest, public):
    with tempfile.TemporaryDirectory(dir=root) as folder:
        base = Path(folder)
        site = base / "frontend"
        for p in (root / "frontend").rglob("*"):
            if p.is_symlink() or p.name.startswith("."):
                raise ValueError("Unexpected entry in static source")
            if p.is_file():
                rel = p.relative_to(root / "frontend")
                if rel.parts[0] not in ("assets", "css", "js", "vendor", "index.html"):
                    raise ValueError("Review unexpected asset")
                scan(str(rel), p.read_bytes())
                (site / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(p, site / rel)
        # Use the same validator as the optional Amplify build, outside the checkout.
        subprocess.run(
            ["node", str(root / "scripts/hosting.js")],
            cwd=base,
            env={"PATH": os.environ["PATH"], **public},
            check=True,
        )
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for p in sorted(site.rglob("*")):
                if p.is_file():
                    name = p.relative_to(site).as_posix()
                    scan(name, p.read_bytes())
                    z.write(p, name)
        with zipfile.ZipFile(dest) as z:
            assert z.testzip() is None and "index.html" in z.namelist()
            assert public["FG_API"].encode() in z.read("js/config.js")
            print("Static files verified", len(z.namelist()))


if __name__ == "__main__":
    target = root / ".aws-sam"
    target.mkdir(exist_ok=True)
    build(
        target / "site.zip",
        {k: os.environ[k] for k in ("FG_DOMAIN", "FG_API", "FG_CLIENT")},
    )
