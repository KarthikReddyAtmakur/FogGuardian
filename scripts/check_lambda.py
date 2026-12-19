"""Check Python 3.12 arm64 packages locally. Do not load Linux binaries on macOS."""

import hashlib
import shutil
import ssl
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from scripts.package import scan, secrets

PARSERS = {
    "cryptography/hazmat/primitives/serialization/ssh.py": "b01d1b8c833108619e39c1714eb178ad159d65a463f7d95c89dd36b8b5f9f9fd",
    "google/auth/crypt/_python_rsa.py": "0c4e278b328eeb28ddeff1b12cd3dd9f627ec44b35b832bbc34cc837fa148e0f",
    "google/auth/transport/_mtls_helper.py": "6cf1563394bf3c7bf35632d06d85b32687626b4dc1c75e180bfca4ad0a808726",
    "google/oauth2/gdch_credentials.py": "4f7e683b459554b37cb7927d6520fe4e1419b08747e548336f86fa371de776e8",
}

with tempfile.TemporaryDirectory(dir=".") as folder:
    root = Path(folder)
    target = root / "bundle"
    cmd = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "-q",
        "--no-compile",
        "--no-deps",
        "--only-binary=:all:",
        "--target",
        str(target),
        "--implementation",
        "cp",
        "--python-version",
        "3.12",
        "--abi",
        "cp312",
        "-r",
        "backend/requirements.txt",
    ]
    for version in range(34, 16, -1):
        cmd.extend(["--platform", f"manylinux_2_{version}_aarch64"])
    cmd.extend(["--platform", "manylinux2014_aarch64"])
    subprocess.run(cmd, check=True)
    files = {
        f: f.relative_to(target)
        for f in target.rglob("*")
        if f.is_file()
        and not {"examples", "tests"}.intersection(f.relative_to(target).parts)
        and f.name != "examples-1.json"
    }
    files.update(
        {f: f.relative_to("backend") for f in Path("backend/app").glob("*.py")}
    )
    native = [p for p in files if p.name.endswith(".so")]
    assert native
    for p in native:
        with p.open("rb") as f:
            header = f.read(20)
        assert (
            header.startswith(b"\x7fELF")
            and int.from_bytes(header[18:20], "little") == 183
        )
    path = root / "arm64.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for f, name in files.items():
            data = f.read_bytes()
            if str(name) in {"certifi/cacert.pem", "botocore/cacert.pem"}:
                # Runtime TLS trust roots. Never allow arbitrary PEMs or private keys.
                assert b"PRIVATE KEY" not in data
                assert ssl.create_default_context(cafile=str(f)).cert_store_stats()[
                    "x509_ca"
                ]
                scan("public-ca-bundle.txt", data)
            elif str(name) in PARSERS:
                # Exact SDK sources include literal PEM header syntax.
                # Any dependency update requires a new review.
                if hashlib.sha256(data).hexdigest() != PARSERS[str(name)] or any(
                    v in data for v in secrets
                ):
                    raise ValueError("Review updated certificate parser")
            else:
                scan(str(name), data)
            z.write(f, name)
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert {"app/main.py", "app/monitor.py", "mangum/__init__.py"}.issubset(
            z.namelist()
        )
    size = sum(f.stat().st_size for f in files)
    assert size < 250 * 1024 * 1024
    print(
        "cp312 arm64 validated libraries",
        len(native),
        "unpacked bytes",
        size,
        "compressed bytes",
        path.stat().st_size,
    )

    if sys.argv[1:] == ["--prepare"]:
        output = Path(".aws-sam/checked")
        output.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, output / "function.zip")
        template = Path("infrastructure/template.yaml").read_text()
        assert template.count("CodeUri: ../backend/") == 2
        (output / "template.yaml").write_text(
            template.replace("CodeUri: ../backend/", "CodeUri: function.zip")
        )
