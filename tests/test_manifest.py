"""The manifest Home Assistant and HACS read."""

import json
from pathlib import Path

ROOT = Path(__file__).parents[1]
COMPONENT = ROOT / "custom_components/backup_power"


def _manifest() -> dict:
    return json.loads((COMPONENT / "manifest.json").read_text())


def test_manifest_domain_and_version():
    manifest = _manifest()
    assert manifest["domain"] == "backup_power"
    assert manifest["version"] == "0.4.11"
    assert manifest["config_flow"] is True
    assert manifest["integration_type"] == "service"
    assert manifest["iot_class"] == "cloud_polling"


def test_manifest_dependencies():
    manifest = _manifest()
    assert manifest["dependencies"] == ["frontend", "http"]
    assert manifest["after_dependencies"] == ["recorder", "logbook", "mobile_app", "persistent_notification", "mqtt"]


def test_hacs_json():
    hacs = json.loads((ROOT / "hacs.json").read_text())
    assert hacs == {"name": "Backup power", "render_readme": True, "homeassistant": "2025.6.0"}


def test_services_have_translations():
    import yaml

    services = yaml.safe_load((COMPONENT / "services.yaml").read_text())
    strings = json.loads((COMPONENT / "strings.json").read_text())
    en = json.loads((COMPONENT / "translations/en.json").read_text())
    assert en == strings
    for name, spec in services.items():
        tr = strings["services"][name]
        assert tr["name"] and tr["description"]
        for field in (spec or {}).get("fields", {}):
            assert tr["fields"][field]["name"] and tr["fields"][field]["description"]
