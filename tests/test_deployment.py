import zipfile
from pathlib import Path

import yaml

from scripts.hosting_zip import build


def test_manual_hosting_stages_only_public_files(tmp_path):
    config = Path("frontend/js/config.js")
    original = config.read_bytes()
    path = tmp_path / "site.zip"
    build(
        path,
        {
            "FG_DOMAIN": "https://example.auth.us-east-1.amazoncognito.com",
            "FG_API": "https://example.execute-api.us-east-1.amazonaws.com",
            "FG_CLIENT": "examplepublicclient",
        },
    )
    with zipfile.ZipFile(path) as z:
        assert "index.html" in z.namelist()
        assert b"examplepublicclient" in z.read("js/config.js")
        assert not any(
            s.startswith(("backend", ".", "docs", "scripts")) for s in z.namelist()
        )
    assert original == config.read_bytes()


def test_proposed_hosting_security_headers_match():
    tree = yaml.load(
        Path("infrastructure/foundation.yaml").read_text(), Loader=yaml.BaseLoader
    )
    assert yaml.safe_load(
        tree["Resources"]["Site"]["Properties"]["CustomHeaders"]
    ) == yaml.safe_load(Path("customHttp.yml").read_text())
    assert tree["Resources"]["Main"]["Properties"]["EnableAutoBuild"] == "false"


def test_gateway_only_guest_and_preflight_skips_cognito():
    from cfnlint.decode import decode

    template = decode("infrastructure/template.yaml")[0]
    gateway = template["Resources"]["Gateway"]["Properties"]
    assert gateway["Auth"]["DefaultAuthorizer"] == "Cognito"
    extra = gateway["DefinitionBody"]["paths"]["/api/v1/{proxy+}"]
    assert set(extra) == {"options"} and extra["options"]["security"] == []
    paths = gateway["DefinitionBody"]["paths"]
    assert set(paths) == {"/api/v1/guest", "/api/v1/{proxy+}"}
    assert set(paths["/api/v1/guest"]) == {"post"}
    assert paths["/api/v1/guest"]["post"]["security"] == [{"NONE": []}]
    cors = gateway["CorsConfiguration"]
    assert cors["AllowOrigins"] == [{"Ref": "Origin"}]
    assert set(cors["AllowHeaders"]) == {"authorization", "content-type", "x-mode"}
    assert set(cors["AllowMethods"]) == {"GET", "POST", "PATCH", "DELETE", "OPTIONS"}
