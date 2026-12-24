import hashlib
import os
from pathlib import Path
from uuid import uuid4

import pytest
from desktop_scenarios import sandbox_publication


@pytest.mark.qgis_package
@pytest.mark.qgis_desktop
@pytest.mark.skipif(
    not os.getenv("QTILES_SANDBOX_CONNECT_ZIP"), reason="Live sandbox disabled"
)
def test_sandbox(
    installed_plugin, qgis_profile, qgis_desktop, record_property
):
    path = Path(os.environ["QTILES_SANDBOX_CONNECT_ZIP"]).resolve()

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest in {
        "3c5efcbf218756f63bce87b01785acb8acee9d7cd8c4dd8af0bcf74582368e8f",
        "e151c108e532dae6d18ea9deacb52b35a4e16ffe4e9c28032d8aea957c69c2bc",
        "f20916dab0582cc573aa2a063f3307cf6f231903483a942c73dc69f845abf9aa",
        "889df325e775e5e515efd4c60e42d9f3ae2d3d2ef27ce953b0b4f2afc98d7daf",
        "2d5ad115adee0daf8c986da1b984eeef9502e3dc3363dd40b4b15cc5257a0fac",
    }, "Expected official NextGIS Connect 4.2.1–4.2.5 ZIP"
    qgis_profile.install_zip(
        path,
        sha256=digest,
    )
    if os.getenv("QTILES_SANDBOX_PUBLISH") != "1":
        qgis_desktop.run(sandbox_publication)
        return
    import requests

    api = "https://sandbox.nextgis.com/api/resource/"
    name = f"QTiles-check-{uuid4().hex}"
    group = {
        "cls": "resource_group",
        "parent": {"id": 0},
        "display_name": name,
    }
    response = requests.post(
        api,
        json={"resource": group, "resource_group": {}},
        timeout=15,
        allow_redirects=False,
    )
    response.raise_for_status()
    group_id = response.json()["id"]
    assert type(group_id) is int and group_id > 0
    url = f"{api}{group_id}"
    try:
        record_property("resource_group", group_id)
        print(f"Sandbox: {name}, group {group_id}", flush=True)
        with qgis_desktop.session(timeout=120) as session:
            session.run(sandbox_publication, group_id, name)
    finally:
        response = requests.get(api, params={"parent": group_id}, timeout=15)
        response.raise_for_status()
        children = response.json()
        assert isinstance(children, list)
        expected = {
            "tileset": name,
            "wmsserver_service": name + " — WMS",
            "webmap": name + " — Web map",
        }
        found = set()
        for item in children:
            resource = item["resource"]
            assert resource["parent"]["id"] == group_id
            kind = resource["cls"]
            assert (
                kind not in found
                and resource["display_name"] == expected[kind]
            )
            found.add(kind)
            record_property(kind, resource["id"])
            print(f"Sandbox: {kind} {resource['id']}", flush=True)
        assert (
            requests.get(url, timeout=15).json()["resource"]["display_name"]
            == name
        )
        requests.delete(
            url, timeout=20, allow_redirects=False
        ).raise_for_status()
        assert requests.get(url, timeout=15).status_code == 404
        print(f"Sandbox: group {group_id} removed", flush=True)
    assert found == set(expected)
