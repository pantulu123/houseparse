import threading

import httpx
import pytest
import yaml
from fastapi import HTTPException

from flats.api import control
from flats.config import Config, load_config


def pc_transport():
    return httpx.MockTransport(lambda req: httpx.Response(200, json={"result": {"latitude": 51.51, "longitude": -0.146}}))


def test_write_settings_roundtrip(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("max_rent_pcm: 1000\ncrawl:\n  min_delay_seconds: 5\n")
    body = control.SettingsIn(
        max_rent_pcm=4000, min_bedrooms=2, min_bathrooms=2, exclude_unfurnished=True,
        search_polygon=[[-0.2, 51.5], [-0.1, 51.5], [-0.1, 51.52], [-0.2, 51.5]],
        destinations=[control.DestinationIn(name="Office", postcode="W1J 6BD", max_minutes_door_to_door=30)])
    control.write_settings(path, body, Config(), transport=pc_transport())
    cfg = load_config(path)
    assert cfg.max_rent_pcm == 4000 and cfg.crawl.min_delay_seconds == 5        # other sections preserved
    assert len(cfg.search_area.polygon) == 3                                        # closing point dropped
    d = cfg.commute_destinations[0]
    assert (d.lat, d.lon, d.postcode, d.max_minutes_door_to_door) == (51.51, -0.146, "W1J 6BD", 30)
    assert "elizabeth-line" in d.modes
    assert yaml.safe_load(path.read_text())["exclude_unfurnished"] is True


def test_bad_postcode_rejected(tmp_path):
    with pytest.raises(HTTPException):
        control.geocode_postcode("not a postcode")
    body = control.SettingsIn(destinations=[control.DestinationIn(name="X")])
    with pytest.raises(HTTPException):
        control.write_settings(tmp_path / "c.yaml", body, Config())


def test_env_key_written(tmp_path):
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nTFL_APP_KEY=old\n")
    control.write_env_key(env, "TFL_APP_KEY", "abc123abc123abc123")
    assert env.read_text() == "OTHER=1\nTFL_APP_KEY=abc123abc123abc123\n"


def test_job_runs_once_at_a_time():
    gate = threading.Event()

    def fake(crawl, path):
        gate.wait(2)
        control.JOB.state = "done"

    snap = control.start_job(True, run=fake)
    assert snap["state"] == "running" and snap["kind"] == "crawl+enrich"
    with pytest.raises(HTTPException):
        control.start_job(True, run=fake)
    gate.set()
    for _ in range(100):
        if control.JOB.state != "running":
            break
        threading.Event().wait(0.02)
    assert control.JOB.state == "done"
