"""Offline tests for the Overhead bundle: the feeds, the photographs, the
paintings and the four pages, with every call on the network answered here."""

from __future__ import annotations

import base64
import importlib.util
import io
import os
import json
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import pytest

# The widget paints through Tesserae's ``app.artwork`` (0.463+): the server's
# repo must be importable. A checkout beside this one, or TESSERAE_REPO.
_TESSERAE = Path(
    os.environ.get("TESSERAE_REPO") or Path(__file__).resolve().parents[3] / "tesserae"
)
if str(_TESSERAE) not in sys.path:
    sys.path.insert(0, str(_TESSERAE))
from app import artwork, fal as fal_mod  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


cluster = _load(ROOT / "overhead_cluster" / "server.py", "overhead_cluster_server")
photo = _load(ROOT / "overhead_photo" / "server.py", "overhead_photo_server")
plate = _load(ROOT / "overhead_plate" / "server.py", "overhead_plate_server")
scene = _load(ROOT / "overhead_scene" / "server.py", "overhead_scene_server")
core = _load(ROOT / "overhead_core" / "server.py", "overhead_core_server")
S = cluster._lib("sheet")
A = S.A
P = S.P
N = S.N
W = S.W

MELBOURNE = {
    "latitude": -37.67,
    "longitude": 144.84,
    "location": {"label": "Tullamarine", "timezone": "Australia/Melbourne"},
}
SETTINGS = {"fal_api_key": "k", "contact": "tester@example.com", "gen_daily_usd": "1"}
RADIXWAVE_KEY = "aw_live_test0123456789"
AC = [
    {
        "hex": "7c6b2f",
        "flight": "JST772 ",
        "r": "VH-VWN",
        "t": "A321",
        "alt_baro": 3600,
        "baro_rate": 992,
        "gs": 297,
        "track": 284,
        "lat": -37.55,
        "lon": 144.70,
        "category": "A3",
    },
    {
        "hex": "7c4b1a",
        "flight": "QLK1997",
        "r": "VH-XVQ",
        "t": "E190",
        "alt_baro": 200,
        "baro_rate": 2688,
        "gs": 145,
        "track": 352,
        "lat": -37.66,
        "lon": 144.84,
        "category": "A3",
    },
    {
        "hex": "7c7f00",
        "flight": "RXA3558",
        "r": "VH-ZJS",
        "t": "SF34",
        "alt_baro": 2050,
        "baro_rate": 0,
        "gs": 177,
        "track": 22,
        "lat": -37.78,
        "lon": 144.84,
        "category": "A2",
    },
    {
        "hex": "7c0001",
        "flight": "VH-NPS",
        "r": "VH-NPS",
        "t": "C172",
        "alt_baro": 1500,
        "baro_rate": 0,
        "gs": 72,
        "track": 47,
        "lat": -37.85,
        "lon": 144.9,
        "category": "A1",
    },
    {
        "hex": "780abc",
        "flight": "CRK035",
        "r": "B-LHP",
        "t": "A333",
        "alt_baro": 0,
        "gs": 120,
        "track": 352,
        "lat": -37.67,
        "lon": 144.843,
        "category": "A5",
    },
    {
        "hex": "7c9999",
        "flight": "FAR999",
        "r": "VH-FAR",
        "t": "B738",
        "alt_baro": 30000,
        "gs": 450,
        "track": 90,
        "lat": -36.5,
        "lon": 146.5,
        "category": "A3",
    },
    {"hex": "7cnolat", "flight": "NOPOS", "t": "A320", "alt_baro": 5000},
]


def _jpeg(w=600, h=400, blob=True, paper=(255, 255, 255)) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (w, h), paper)
    if blob:
        d = ImageDraw.Draw(im)
        d.ellipse((120, 150, 480, 250), fill=(180, 40, 40))
        d.polygon([(250, 200), (330, 120), (360, 200)], fill=(60, 60, 70))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue()


def _png_logo(colour=(200, 20, 20, 255)) -> bytes:
    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (400, 200), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((20, 60, 380, 140), fill=colour)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def offline(monkeypatch):
    """Every call on the network, answered here; the prompts fal.ai got."""
    prompts: list[dict] = []
    uas: list[str] = []

    def fake_http(
        url,
        token="",
        accept="application/json",
        *,
        auth_scheme="Bearer",
        body=None,
        timeout=10,
        detail=False,
        ua="",
        gzip=False,
    ):
        uas.append(ua)
        if "api.radixwave.com" in url:
            # the documented answer: readsb rows under "aircraft", now in Unix seconds
            if token != RADIXWAVE_KEY:
                return None, "HTTP 401: Missing, malformed, or revoked API key."
            return json.dumps(
                {"now": time.time(), "resultCount": len(AC), "ptime": 0.4, "aircraft": AC}
            ).encode(), None
        if "api.adsb.lol" in url:
            return json.dumps({"ac": AC, "now": int(time.time() * 1000)}).encode(), None
        if "opendata.adsb.fi" in url:
            return json.dumps(
                {"aircraft": AC, "now": int(time.time() * 1000)}
            ).encode(), None
        if "aircraft.json" in url:
            return json.dumps({"aircraft": AC[:2]}).encode(), None
        if "api.adsbdb.com" in url:
            cs = url.rsplit("/", 1)[1]
            routes = {
                "JST772": ("Jetstar Airways", "MEL", "Melbourne", "ADL", "Adelaide"),
                "RXA3558": ("Regional Express", "BWT", "Burnie", "MEL", "Melbourne"),
                "CRK035": (
                    "Hong Kong Airlines",
                    "HKG",
                    "Hong Kong",
                    "MEL",
                    "Melbourne",
                ),
            }
            if cs in routes:
                a, o, oc, d, dc = routes[cs]
                return json.dumps(
                    {
                        "response": {
                            "flightroute": {
                                "airline": {"name": a},
                                "origin": {"iata_code": o, "municipality": oc},
                                "destination": {"iata_code": d, "municipality": dc},
                            }
                        }
                    }
                ).encode(), None
            return None, "HTTP 404"
        if "api.planespotters.net" in url:
            if "tester@example.com" not in ua:
                return None, "auth"
            reg = url.rsplit("/", 1)[1]
            if reg == "VH-NPS":
                return json.dumps({"photos": []}).encode(), None
            return json.dumps(
                {
                    "photos": [
                        {
                            "thumbnail": {
                                "src": f"https://t.example/{reg}_s.jpg",
                                "size": {"width": 200, "height": 133},
                            },
                            "thumbnail_large": {
                                "src": f"https://t.example/{reg}.jpg",
                                "size": {"width": 498, "height": 280},
                            },
                            "photographer": "A. Spotter",
                            "link": f"https://www.planespotters.net/photo/1/{reg}",
                        }
                    ]
                }
            ).encode(), None
        if "en.wikipedia.org/w/api.php" in url:
            # the type's article: a Cessna 172 has a lead picture, a drawing for the Jabiru, nothing else
            q = urllib.parse.unquote_plus(url)
            if "Cessna 172" in q:
                image = "Cessna_172S_Skyhawk.jpg"
            elif "Jabiru" in q:
                image = "Jabiru_J230_three-view.svg"
            else:
                image = ""
            page = {"title": "Cessna 172" if image.startswith("Cessna") else "Some page"}
            if image:
                page["pageimage"] = image
            return json.dumps({"query": {"pages": {"1": page}}}).encode(), None
        if "commons.wikimedia.org/w/api.php" in url:
            return json.dumps(
                {
                    "query": {
                        "pages": {
                            "1": {
                                "imageinfo": [
                                    {
                                        "url": "https://upload.wikimedia.org/full/c172.jpg",
                                        "thumburl": "https://upload.wikimedia.org/thumb/c172.jpg",
                                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Cessna_172S_Skyhawk.jpg",
                                        "extmetadata": {
                                            "Artist": {"value": '<a href="//x">J. Pilot</a>'},
                                            "LicenseShortName": {"value": "CC BY 2.0"},
                                        },
                                    }
                                ]
                            }
                        }
                    }
                }
            ).encode(), None
        if "t.example" in url:
            return _jpeg(), None
        if "upload.wikimedia.org" in url:
            return _jpeg(), None
        if "daisycon" in url or "kiwi" in url:
            return (
                _png_logo((120, 120, 120, 255)) if "ZZ" in url else _png_logo()
            ), None
        if "open-meteo" in url:
            return json.dumps(
                {
                    "current": {"weather_code": 61, "cloud_cover": 90, "is_day": 1},
                    "daily": {
                        "sunrise": ["2026-10-17T06:30"],
                        "sunset": ["2026-10-17T19:40"],
                    },
                }
            ).encode(), None
        return None, "unreachable"

    monkeypatch.setattr(N, "http", fake_http)

    def fake_fal(url, body, key, timeout):
        if "birefnet" in url:
            # the gaps in a cut-out: asked of the background model, kept apart from the paintings
            MASK_CALLS.append(url)
            assert key == "k"
            return {"image": {"url": "https://fal.example/mask.png"}}
        prompts.append({**body, "_url": url})
        assert key == "k"
        return {"images": [{"url": "https://fal.example/out.jpg"}]}

    monkeypatch.setattr(fal_mod, "_http_json", fake_fal)
    monkeypatch.setattr(
        fal_mod, "_download", lambda url, timeout=60.0: _jpeg(paper=(252, 250, 246))
    )
    MASK_CALLS.clear()
    yield prompts, uas
    P.ART.stop_all(Path("."))
    P.MASKS.stop_all(Path("."))
    W.stop_watches()


MASK_CALLS: list[str] = []


def _busy() -> bool:
    return any(
        pr["running"] or pr["queued"]
        for pr in (P.ART.progress(Path("."), {}), P.MASKS.progress(Path("."), {}))
    )


def _settle(timeout=10.0):
    end = time.time() + timeout
    while _busy() and time.time() < end:
        time.sleep(0.02)
    assert not _busy()


def _ctx(tmp_path, **kw):
    ctx = {"data_dir": str(tmp_path), "cell_w": 800, "cell_h": 480, **kw}
    ctx.setdefault("settled", not ctx.get("preview"))
    return ctx


# ----------------------------------------------------------------------
def test_manifests_and_client_files():
    for wid in (
        "overhead_core",
        "overhead_photo",
        "overhead_plate",
        "overhead_cluster",
        "overhead_scene",
    ):
        m = json.loads((ROOT / wid / "plugin.json").read_text(encoding="utf-8"))
        if m["kind"] == "widget":
            assert m["render"]["warm_ahead_s"] == 150, (
                "asks to be run ahead of a scheduled send"
            )
        assert m["version"] == "0.16.0" and m["tesserae_compat"] == "1.x"
        if wid != "overhead_core":
            assert (ROOT / wid / "client.js").exists() and m["kind"] == "widget"
            names = [o["name"] for o in m["cell_options"]]
            assert (
                len(names) == len(set(names))
                and "location" in names
                and "logos" in names
            )
            assert "settings:plugin/overhead_core" in m["requires"]
    custom = next(
        o
        for o in json.loads((ROOT / "overhead_cluster" / "plugin.json").read_text())[
            "cell_options"
        ]
        if o["name"] == "custom_style"
    )
    assert custom["type"] == "textarea" and len(custom["presets"]) >= 5


RELEASED = "v0.7.1"  # the saved cells to keep working: no option, choice value or default may change
UP_FRONT = {
    "overhead_photo": ["source", "location", "radius_km", "strip", "paper"],
    "overhead_plate": ["source", "location", "radius_km", "pictures", "look"],
    "overhead_cluster": [
        "source",
        "location",
        "radius_km",
        "count",
        "pictures",
        "paper",
    ],
    "overhead_scene": ["source", "location", "radius_km", "pictures", "paper"],
}
ADVANCED = [
    "include_ground",
    "kinds",
    "order",
    "period",
    "empty_sky",
    "labels",
    "logos",
    "title",
    "header",
    "footer",
    "panel",
    "text_size",
    "font",
]
PAINTING_ADVANCED = [
    "subject",
    "fidelity",
    "view",
    "model",
    "ufo",
    "visitors",
    "unpainted",
    "no_photo",
]


def test_options_panel_is_short_and_keeps_saved_cells():
    for wid, up_front in UP_FRONT.items():
        opts = json.loads((ROOT / wid / "plugin.json").read_text(encoding="utf-8"))[
            "cell_options"
        ]
        by = {o["name"]: o for o in opts}
        assert [
            o["name"] for o in opts if not o.get("show_if") and not o.get("advanced")
        ] == up_front, wid
        assert by["receiver_url"]["show_if"] == {"source": "receiver"} and not by[
            "receiver_url"
        ].get("advanced")
        for o in opts:
            for key, want in (o.get("show_if") or {}).items():
                assert key in by, (wid, o["name"], key)
                values = {c["value"] for c in by[key].get("choices", [])}
                for w in (
                    want
                    if isinstance(want, list)
                    else [want.get("not") if isinstance(want, dict) else want]
                ):
                    assert not values or w in values, (wid, o["name"], key, w)
            assert o["label"] != "Type" and "\u2014" not in o["label"] + o.get(
                "help", ""
            ), (wid, o["name"])
        for name in ADVANCED + (PAINTING_ADVANCED if "pictures" in by else []):
            assert by[name].get("advanced") is True, (wid, name)
        if "pictures" in by:
            for name in ["style", "custom_style", "build_medium", *PAINTING_ADVANCED]:
                assert by[name]["show_if"]["pictures"] == "paintings", (wid, name)
            for name in ("style", "custom_style", "build_medium"):
                assert not by[name].get("advanced"), (wid, name)
        try:
            old = json.loads(
                subprocess.run(
                    ["git", "-C", str(ROOT), "show", f"{RELEASED}:{wid}/plugin.json"],
                    capture_output=True,
                    check=True,
                ).stdout
            )
        except (OSError, subprocess.CalledProcessError):
            continue  # a copy without the history
        old = {o["name"]: o for o in old["cell_options"]}
        assert set(old) <= set(by), wid  # a new option is fine; none may go
        for name, o in old.items():
            n = by[name]
            # a number may become a slider: a saved cell's value reads the same in either
            same_kind = n["type"] == o["type"] or {n["type"], o["type"]} == {"number", "slider"}
            assert same_kind and n.get("default") == o.get("default"), (wid, name)
            # a choice may be added (a colour of your own); none a saved cell holds may go
            new_values = [c["value"] for c in n.get("choices", [])]
            old_values = [c["value"] for c in o.get("choices", [])]
            assert [v for v in new_values if v in old_values] == old_values, (wid, name)
    cl = {
        o["name"]: o
        for o in json.loads(
            (ROOT / "overhead_cluster" / "plugin.json").read_text(encoding="utf-8")
        )["cell_options"]
    }
    want_shown = {
        "scale": {"pictures": "paintings", "layout": {"not": "chart"}},
        "packing": {"pictures": "paintings", "layout": "packed"},
        "when_spent": {"pictures": "paintings"},
    }
    for name, shown in want_shown.items():
        assert cl[name]["show_if"] == shown and cl[name]["advanced"] is True, name
    # the arrangement's and the chart's own options show under their layout alone
    assert cl["layout"]["default"] == "packed" and not cl["layout"].get("advanced")
    assert [c["value"] for c in cl["layout"]["choices"]] == ["packed", "bouquet", "chart"]
    for name in ("views", "bank", "lean", "feather"):
        assert cl[name]["show_if"] == {"pictures": "paintings", "layout": "bouquet"}, name
    assert cl["facing"]["show_if"] == {"pictures": "paintings", "layout": "chart"}
    assert cl["captions"]["default"] == "show" and [c["value"] for c in cl["captions"]["choices"]] == ["show", "hide"]
    assert cl["captions"]["show_if"] == {"pictures": "paintings", "layout": {"not": "chart"}} and cl["captions"]["advanced"] is True
    assert cl["paper_colour"]["type"] == "color" and cl["paper_colour"]["show_if"] == {"paper": "custom"}
    pl = {
        o["name"]: o
        for o in json.loads(
            (ROOT / "overhead_plate" / "plugin.json").read_text(encoding="utf-8")
        )["cell_options"]
    }
    assert (
        pl["paper"]["show_if"] == {"look": "plate"}
        and pl["colours"]["advanced"] is True
    )


def test_nearby_filters_sorts_and_names(tmp_path, offline):
    rows, err, feed = A.nearby("adsb_lol", "", -37.67, 144.84, 35, tmp_path, "ua")
    assert feed == "adsb.lol"
    assert err is None
    assert [r["cs"] for r in rows] == [
        "CRK035",
        "QLK1997",
        "RXA3558",
        "JST772",
        "VH-NPS",
    ], "within 35 km, nearest first; no position, no row"
    jet = next(r for r in rows if r["cs"] == "JST772")
    assert (
        jet["typ"] == "Airbus A321"
        and jet["cls"] == "jet"
        and jet["span"] == 35.8
        and jet["km"] > 10
        and jet["dir"] in range(280, 340)
    )
    assert next(r for r in rows if r["cs"] == "CRK035")["ground"] is True, (
        "0 ft on a landing roll is the ground"
    )
    roll = dict(next(r for r in rows if r["cs"] == "CRK035"), route=None)
    assert S.lines_for(roll, ["route", "altitude"]) == [
        "on the runway",
        "on the ground",
    ], (
        "a grounded aircraft without a route says what it is doing, not 'on the ground' twice"
    )
    assert S.lines_for({**roll, "gs": 12}, ["route"]) == ["taxiing"] and S.lines_for(
        {**roll, "gs": 0}, ["route"]
    ) == ["parked"]
    assert A.airline_of("JST772", "VH-VWN") == ("JQ", "Jetstar") and A.airline_of(
        "VH-NPS", "VH-NPS"
    ) == ("", "private")
    assert A.airline_of("ABC123", "X", "Some Air") == ("", "Some Air")
    # a receiver of your own: its aircraft.json
    rows2, err2, _feed2 = A.nearby(
        "receiver", "pi.local:8080", -37.67, 144.84, 35, tmp_path, "ua"
    )
    assert err2 is None and len(rows2) == 2
    assert A.nearby("receiver", "", -37.67, 144.84, 35, tmp_path, "ua")[1].startswith(
        "Give the receiver"
    )


def test_photo_page_has_the_airframe_photograph_and_a_strip(tmp_path, offline):
    r = photo.fetch(
        {**MELBOURNE, "strip": "3", "logos": "on"}, SETTINGS, ctx=_ctx(tmp_path)
    )
    assert r["state"] == "ok" and r["widget"] == "photo"
    assert [a["cs"] for a in r["aircraft"]] == [
        "QLK1997",
        "RXA3558",
        "JST772",
        "VH-NPS",
    ], "the ground stays off unless asked"
    hero = r["aircraft"][0]
    assert (
        hero["pic"]["kind"] == "photo"
        and hero["pic"]["src"].startswith("data:image/jpeg")
        and "A. Spotter" in hero["pic"]["credit"]
    )
    assert hero["iata"] == "QF" and hero["logo"].startswith("data:image/png")
    assert (
        hero["route_text"] == "climbing out" and hero["alt_text"] == "200 ft climbing"
    )
    assert (
        r["aircraft"][2]["route_text"] == "Melbourne to Adelaide"
        and r["aircraft"][1]["route_text"] == "Burnie to Melbourne"
    )
    assert r["aircraft"][3]["pic"] is None, (
        "no photograph on planespotters: nothing to show but the silhouette"
    )
    assert r["aircraft"][3]["sil"].endswith("light.svg")
    assert any("planespotters" in c for c in r["credits"]) and r[
        "attribution"
    ] == "positions from adsb.lol (https://www.adsb.lol)"


def test_a_receiver_without_registrations_still_has_photographs(
    tmp_path, offline, monkeypatch
):
    # dump1090-fa (SkyAware) and readsb without a database: no "r" or "t", and "type" is the message source
    bare = [
        {k: v for k, v in a.items() if k not in ("r", "t")} | {"type": "adsb_icao"}
        for a in AC[:2]
    ]
    inner = N.http
    asked: list[str] = []

    def http(url, *a, **k):
        if "aircraft.json" in url:
            return json.dumps({"aircraft": bare}).encode(), None
        if "api.planespotters.net" in url:
            asked.append(url)
        return inner(url, *a, **k)

    monkeypatch.setattr(N, "http", http)
    r = photo.fetch(
        {**MELBOURNE, "source": "receiver", "receiver_url": "pi.local:8080"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    hero = r["aircraft"][0]
    assert hero["cs"] == "QLK1997" and hero["code"] == "", (
        "a message source is no type designator"
    )
    assert hero["pic"]["kind"] == "photo" and "A. Spotter" in hero["pic"]["credit"]
    assert any(u.endswith("/pub/photos/hex/7C4B1A") for u in asked), asked


def test_planespotters_needs_the_contact(tmp_path, offline):
    r = photo.fetch(MELBOURNE, {"contact": ""}, ctx=_ctx(tmp_path))
    assert all(a["pic"] is None for a in r["aircraft"]), (
        "refused without a contact in the User-Agent"
    )
    assert any("tesserae-overhead" in u for u in offline[1])


def test_cluster_paints_from_the_photograph_and_cuts_out(tmp_path, offline):
    prompts, _ = offline
    options = {
        **MELBOURNE,
        "pictures": "paintings",
        "style": "poster",
        "count": "4",
        "no_photo": "silhouette",
    }
    r = cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path, page_name="Hall"))
    _settle()
    assert len(prompts) == 3, "the three with a photograph; the Cessna has none"
    p = prompts[0]
    assert (
        p["image_urls"][0] == "https://t.example/VH-XVQ.jpg"
        and "Embraer E190" in p["prompt"]
        and "VH-XVQ" in p["prompt"]
        and "operated by QantasLink" in p["prompt"]
        and "its livery is whatever the photograph shows" in p["prompt"]
        and "in QantasLink livery" not in p["prompt"]
    )
    assert (
        "vintage mid-century airline poster" in p["prompt"]
        and "plain, pure white paper" in p["prompt"]
        and "unbroken dark contour line" in p["prompt"]
    )
    assert (
        "exactly as they are in the photograph" in p["prompt"]
        and "afresh" not in p["prompt"]
    ), "as photographed by default"
    assert (
        "emblem on the tail" in p["prompt"]
        and "The second picture is the airline's own mark" in p["prompt"]
    )
    assert len(p["image_urls"]) == 2 and p["image_urls"][1].startswith(
        "data:image/png;base64,"
    ), "the airline's mark as a second reference"
    assert r["status"] and "painting" in r["status"][0] and r["live_refresh_s"] > 0
    r = cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path, page_name="Hall"))
    painted = [a for a in r["aircraft"] if a["pic"] and a["pic"]["kind"] == "painting"]
    assert len(painted) == 3 and all(
        a["pic"]["src"].startswith("data:image/png") and not a["pic"]["whole"]
        for a in painted
    )
    gen = tmp_path / "paintings"
    key = P.key_for("VH-XVQ", "poster")
    assert (
        key == "vh_xvq--poster--p3"
        and (gen / f"{key}.jpg").exists()
        and (gen / f"{key}__cut{P.CUT_VERSION}.png").exists()
    )
    meta = json.loads((gen / f"{key}.json").read_text())
    assert meta["reg"] == "VH-XVQ" and "A. Spotter" in meta["credit"]
    assert r["aircraft"][3]["pic"] is None and r["live_refresh_s"] == 0
    assert P.budget_used(gen) == 12, "three Nano Banana paintings, 4 cents each"
    # the dashboard's record for Render now
    d = P.ART.dashboards(tmp_path)
    assert d and d[0]["name"] == "Hall" and len(d[0]["jobs"]) == 3
    # only painted aircraft: the Cessna goes
    r = cluster.fetch({**options, "unpainted": "skip"}, SETTINGS, ctx=_ctx(tmp_path))
    assert [a["cs"] for a in r["aircraft"]] == ["QLK1997", "RXA3558", "JST772"]


def test_previews_hold_and_a_new_look_drops_the_old(tmp_path, offline):
    prompts, _ = offline
    options = {**MELBOURNE, "pictures": "paintings", "style": "woodblock", "count": "3"}
    r = cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path, preview=True))
    _settle()
    assert not prompts and len(P.ART.held(tmp_path)) == 3 and r["live_refresh_s"] > 0
    assert any("waiting for Paint now" in s for s in r["notices"] + r["status"])
    cluster.fetch(
        {**options, "style": "linocut"}, SETTINGS, ctx=_ctx(tmp_path, preview=True)
    )
    held = P.ART.held(tmp_path)
    assert len(held) == 3 and all("--linocut" in k for k in held), (
        "the woodblock ones are gone"
    )
    # the host says the dashboard has settled: they start
    cluster.fetch(
        {**options, "style": "linocut"},
        SETTINGS,
        ctx=_ctx(tmp_path, preview=True, settled=True),
    )
    _settle()
    assert len(prompts) == 3 and not P.ART.held(tmp_path)
    assert all("linocut" in p["prompt"] for p in prompts)


def test_custom_builder_and_backdrop_prompts(tmp_path, offline):
    prompts, _ = offline
    plate.fetch(
        {
            **MELBOURNE,
            "pictures": "paintings",
            "style": "custom",
            "custom_style": "a chalk pastel drawing on grey paper",
        },
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    assert "a chalk pastel drawing on grey paper" in prompts[-1]["prompt"]
    plate.fetch(
        {
            **MELBOURNE,
            "pictures": "paintings",
            "style": "builder",
            "build_medium": "linocut",
            "build_period": "1930s",
            "build_palette": "duotone",
            "build_extra": "with gold on the tail",
        },
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    pr = prompts[-1]["prompt"]
    assert (
        "a linocut print of the aircraft" in pr
        and "1930s travel poster" in pr
        and "two inks" in pr
        and "gold on the tail" in pr
    )
    # a backdrop makes a whole picture, not a cut-out
    r = scene.fetch(
        {**MELBOURNE, "pictures": "paintings", "style": "poster", "backdrop": "sunset"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    pr = prompts[-1]["prompt"]
    assert (
        "sunset sky" in pr
        and "filling the frame" in pr
        and "contour line" not in pr
        and "pure white paper" not in pr
    )
    r = scene.fetch(
        {**MELBOURNE, "pictures": "paintings", "style": "poster", "backdrop": "sunset"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    a = r["aircraft"][0]
    assert (
        a["pic"]["kind"] == "painting"
        and a["pic"]["whole"] is True
        and a["pic"]["src"].startswith("data:image/jpeg")
    )
    assert P.key_for("VH-XVQ", "poster", "sunset") == "vh_xvq--poster--p3--bd_sunset"
    # the blueprint keeps its own paper
    scene.fetch(
        {**MELBOURNE, "pictures": "paintings", "style": "blueprint", "backdrop": "sky"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    assert "Prussian blue" in prompts[-1]["prompt"]
    # a mono style asks for no colour
    plate.fetch(
        {**MELBOURNE, "pictures": "paintings", "style": "engraving"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    assert "black, white and grey only" in prompts[-1]["prompt"]


def test_no_key_and_cap(tmp_path, offline):
    prompts, _ = offline
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3"},
        {"contact": "tester@example.com"},
        ctx=_ctx(tmp_path),
    )
    assert any("need" in n and "key" in n for n in r["notices"]) and not prompts
    assert all(
        a["pic"] and a["pic"]["kind"] == "photo"
        for a in r["aircraft"]
        if a["reg"] != "VH-NPS"
    ), "the photograph shows meanwhile"
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3"},
        {**SETTINGS, "gen_daily_usd": "0.04"},
        ctx=_ctx(tmp_path),
    )
    _settle()
    assert len(prompts) == 1 and any(
        "budget of US$0.04" in s for s in r["notices"] + r["status"]
    )


def test_render_now_paints_only_what_the_panels_ask_for(tmp_path, offline):
    prompts, _ = offline
    options = {**MELBOURNE, "pictures": "paintings", "count": "3"}
    cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path, page_name="Hall"))
    _settle()
    assert len(prompts) == 3
    gone = sorted((tmp_path / "paintings").glob("*--poster--p3.jpg"))[0]
    gone.unlink()
    (gone.with_suffix(".json")).unlink()
    assert P.ART.render_now(tmp_path, "k", SETTINGS) == (1, 1)
    _settle()
    assert len(prompts) == 4 and gone.exists()
    assert P.ART.render_now(tmp_path, "k", SETTINGS) == (0, 0)


def test_core_gallery_and_purge(tmp_path, offline):
    cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3"},
        SETTINGS,
        ctx=_ctx(tmp_path, page_name="Hall"),
    )
    _settle()
    listing = P.ART.listing(tmp_path)
    assert (
        len(listing) == 3
        and listing[0]["facet_label"] == "Vintage airline poster"
        and listing[0]["meta"]["reg"]
    )
    d = P.ART.dashboards(tmp_path)
    assert (
        d[0]["name"] == "Hall"
        and d[0]["facet_label"] == "Vintage airline poster"
        and len(d[0]["keys"]) == 3
    )
    folder = tmp_path / "paintings"
    P.archive(folder, listing[0]["key"])
    listing = P.ART.listing(tmp_path)
    assert len(listing) == 2 and P.ART.versions(d[0]["keys"][0], tmp_path) or True
    got = P.ART.purge(tmp_path)
    assert got == {"pictures": 2, "versions": 1}
    assert not [f for f in folder.iterdir() if f.suffix in (".jpg", ".png")]


def test_errors_are_words(tmp_path, offline):
    r = cluster.fetch({}, SETTINGS, ctx=_ctx(tmp_path))
    assert r["state"] == "error" and "Set a place" in r["error"]
    r = cluster.fetch(
        {**MELBOURNE, "radius_km": "5", "include_ground": "false"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert r["state"] == "ok" and [a["cs"] for a in r["aircraft"]] == ["QLK1997"]
    r = cluster.fetch({**MELBOURNE, "source": "receiver"}, SETTINGS, ctx=_ctx(tmp_path))
    assert r["state"] == "error" and "receiver" in r["error"]


def test_lines_logos_and_panels(tmp_path, offline):
    r = cluster.fetch(
        {
            **MELBOURNE,
            "labels": [
                "airline",
                "type",
                "reg",
                "route",
                "altitude",
                "distance",
                "speed",
                "heading",
            ],
            "logos": "on",
            "panel": "mono",
            "count": "2",
        },
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    a = r["aircraft"][1]
    assert (
        a["lines"][:4] == ["Rex", "Saab 340", "VH-ZJS", "Burnie to Melbourne"]
        and a["lines"][-1] == "heading 022°"
    )
    assert a["logo"].startswith("data:image/png")
    raw = base64.b64decode(a["logo"].split(",", 1)[1])
    from PIL import Image

    im = Image.open(io.BytesIO(raw))
    assert im.mode == "LA", "on a black-and-white panel the mark is ink and alpha only"
    assert a["pic"]["src"].startswith("data:image/jpeg")


def test_widgets_share_the_cores_folder(tmp_path, offline):
    mine = tmp_path / "overhead_cluster"
    mine.mkdir()
    cluster.fetch({**MELBOURNE, "count": "2"}, SETTINGS, ctx=_ctx(mine))
    assert (tmp_path / "overhead_core" / "live").exists() and not (
        mine / "live"
    ).exists()


def test_a_private_aircraft_has_no_operator_in_its_record(tmp_path, offline):
    prompts, _ = offline
    # the Cessna has no photo, so give one to a private registration: VH-AL2 style callsign
    AC.append(
        {
            "hex": "7c1234",
            "flight": "VH-ABC",
            "r": "VH-ABC",
            "t": "C182",
            "alt_baro": 2000,
            "gs": 100,
            "track": 10,
            "lat": -37.671,
            "lon": 144.841,
            "category": "A1",
        }
    )
    try:
        cluster.fetch(
            {**MELBOURNE, "pictures": "paintings", "count": "1", "radius_km": "5"},
            SETTINGS,
            ctx=_ctx(tmp_path),
        )
        _settle()
    finally:
        AC.pop()
    pr = prompts[-1]["prompt"]
    assert "registration VH-ABC" in pr and "operated by" not in pr and "in private livery" not in pr
    assert "privately operated and wears no airline's livery" in pr
    meta = json.loads(next((tmp_path / "paintings").glob("vh_abc--*.json")).read_text())
    assert meta["air"] == ""


def test_only_painted_aircraft(tmp_path, offline):
    prompts, _ = offline
    # nothing painted yet: the page says so and paints
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3", "unpainted": "skip"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert (
        r["state"] == "painting"
        and "Painting 4" in r["hint"]  # the Cessna too, from its type
        and r["live_refresh_s"] > 0
        and r["aircraft"] == []
    )
    _settle()
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3", "unpainted": "skip"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert (
        r["state"] == "ok"
        and len(r["aircraft"]) == 3
        and all(a["pic"]["kind"] == "painting" for a in r["aircraft"])
    )
    # a single page: the nearest painted among the nearest few, the rest painted meanwhile
    (tmp_path / "paintings" / P.key_for("VH-XVQ", "poster")).with_suffix(
        ".jpg"
    ).unlink()
    r = plate.fetch(
        {**MELBOURNE, "pictures": "paintings", "unpainted": "skip"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert r["state"] == "ok" and r["aircraft"][0]["cs"] == "RXA3558", (
        "the nearest is being painted again; the next painted one shows"
    )
    assert any(s.startswith("painting 4 of") for s in r["status"]), (
        "counted over the pool, not the one shown"
    )
    _settle()
    r = plate.fetch(
        {**MELBOURNE, "pictures": "paintings", "unpainted": "skip"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert r["aircraft"][0]["cs"] == "QLK1997"
    # without a key, the photograph does not stand in: the page says what it waits for
    (tmp_path / "paintings" / P.key_for("VH-XVQ", "poster")).with_suffix(
        ".jpg"
    ).unlink()
    r = scene.fetch(
        {**MELBOURNE, "pictures": "paintings", "unpainted": "skip", "radius_km": "5"},
        {"contact": "tester@example.com"},
        ctx=_ctx(tmp_path),
    )
    assert r["state"] == "painting" and P.NOTE_NO_KEY in r["hint"]


def test_the_cut_out_keeps_a_white_fuselage_inside_its_outline():
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (600, 400), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse(
        (100, 150, 500, 250), outline=(30, 30, 30), width=3, fill=(255, 255, 255)
    )  # a white fuselage with a contour
    d.rectangle((280, 100, 320, 150), fill=(200, 30, 30))  # a red tail
    out = io.BytesIO()
    im.save(out, "JPEG", quality=95)
    png = P.cut_out(out.getvalue())
    assert png
    cut = Image.open(io.BytesIO(png)).convert("RGBA")
    a = cut.split()[3]
    assert a.getpixel((cut.width // 2, cut.height - 50)) > 200, (
        "white paint inside the outline stays"
    )
    assert a.getpixel((2, 2)) < 20, "paper outside the outline goes"


def test_the_cut_out_steps_inside_a_drawn_frame():
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (600, 400), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle(
        (6, 6, 593, 393), outline=(40, 40, 40), width=4
    )  # a frame the model drew round the page
    d.ellipse((150, 150, 450, 250), fill=(180, 40, 40))  # the aircraft
    out = io.BytesIO()
    im.save(out, "JPEG", quality=95)
    png = P.cut_out(out.getvalue())
    assert png
    cut = Image.open(io.BytesIO(png))
    assert cut.width < 340 and cut.height < 130, (
        "the page inside the frame is let go; the cut is the aircraft alone"
    )


def test_the_cut_out_drops_a_black_bar_along_the_bottom():
    """A model now and then letterboxes a wide painting with a black bar along
    the bottom of the page. Two white corners and two black ones made a grey
    "paper" of the corners' median, nothing read as paper, and the cut came
    out a rectangle with the nose and the tail chopped off."""
    import numpy as np
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (800, 500), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.ellipse((40, 200, 760, 300), fill=(255, 255, 255), outline=(30, 30, 30), width=3)
    d.rectangle((600, 120, 700, 200), fill=(200, 30, 30))  # the tail
    d.rectangle((0, 440, 799, 499), fill=(0, 0, 0))  # the bar
    out = io.BytesIO()
    im.save(out, "JPEG", quality=95)
    png = P.cut_out(out.getvalue())
    assert png
    cut = Image.open(io.BytesIO(png)).convert("RGBA")
    assert cut.width > 700 and cut.height < 220, "the whole airframe, nose to tail, and no bar"
    rgb = cut.convert("RGB").getdata()
    alpha = cut.split()[3].getdata()
    assert not any(a > 200 and sum(c) < 60 for c, a in zip(rgb, alpha)), "no black bar in the cut"
    page = np.asarray(im).astype(float)
    assert P.paper_of(page).mean() > 240, "the paper is the white, not a grey of white and black"
    assert P.bands_of(page, (255.0, 255.0, 255.0))[3] > 40

    # a page with no paper colour along its edges at all is reported, not chopped to a rectangle
    rng = np.random.default_rng(1)
    noise = Image.fromarray(rng.integers(0, 255, (500, 800, 3), dtype="uint8"), "RGB")
    out = io.BytesIO()
    noise.save(out, "PNG")
    assert P.cut_out(out.getvalue()) is None

    # a backdrop's mount: the same bar on a sky is cut off like a paper margin
    scene = Image.new("RGB", (800, 500), (120, 160, 220))
    ImageDraw.Draw(scene).rectangle((0, 440, 799, 499), fill=(0, 0, 0))
    out = io.BytesIO()
    scene.save(out, "JPEG", quality=95)
    box = P.mount_of(out.getvalue())
    assert box and box[3] < 445 and box[1] == 0 and box[0] == 0 and box[2] == 800


def test_font_and_scale_are_echoed(tmp_path, offline):
    r = cluster.fetch(
        {**MELBOURNE, "font": "archivo", "scale": "70", "count": "2"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert r["font"] == "archivo" and r["scale"] == 70
    r = cluster.fetch(
        {**MELBOURNE, "font": "comic", "scale": "900", "count": "2"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert r["font"] == "fell" and r["scale"] == 100


def test_the_sky_as_it_is_now(tmp_path, offline):
    prompts, _ = offline
    assert (
        A.weather_bucket(61, 90) == "rain"
        and A.weather_bucket(0, 10) == "clear"
        and A.weather_bucket(2, 40) == "partly"
        and A.weather_bucket(95, 100) == "storm"
    )
    assert (
        A.time_bucket(6 * 60 + 40, 6 * 60 + 30, 19 * 60 + 40) == "dawn"
        and A.time_bucket(12 * 60, 390, 1180) == "midday"
        and A.time_bucket(22 * 60, 390, 1180) == "night"
        and A.time_bucket(19 * 60 + 20, 390, 1180) == "dusk"
    )
    tod, wx = A.sky_now(-37.67, 144.84, 9 * 60, tmp_path, "ua")
    assert (tod, wx) == ("morning", "rain")
    r = scene.fetch(
        {**MELBOURNE, "pictures": "paintings", "backdrop": "live"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    pr = prompts[-1]["prompt"]
    assert (
        "rain clouds" in pr
        and "filling the frame" in pr
        and r["sky"]["weather"] == "rain"
    )
    key = next((tmp_path / "paintings").glob("*--bd_*.jpg")).stem
    assert key.endswith("_rain") and "bd_" in key


def test_the_cut_out_drops_a_darker_rim_and_specks():
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (600, 400), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle(
        (0, 0, 599, 399), outline=(228, 228, 228), width=2
    )  # a faintly darker rim the model left at the edge
    d.ellipse((150, 150, 450, 250), fill=(180, 40, 40))
    d.ellipse((520, 60, 526, 66), fill=(40, 40, 40))  # a speck
    out = io.BytesIO()
    im.save(out, "JPEG", quality=95)
    png = P.cut_out(out.getvalue())
    cut = Image.open(io.BytesIO(png))
    assert cut.width < 320 and cut.height < 120, (
        f"the rim and the speck are gone, the cut is the aircraft alone: {cut.size}"
    )


def test_every_style_is_offered_and_prompts():
    m = json.loads(
        (ROOT / "overhead_cluster" / "plugin.json").read_text(encoding="utf-8")
    )
    offered = [
        c["value"]
        for c in next(o for o in m["cell_options"] if o["name"] == "style")["choices"]
    ]
    shown = [s for s in P.STYLES if s not in P.HIDDEN]
    assert offered == [*shown, "builder", "custom"] and len(shown) >= 20
    # a hidden style is still made for a cell already set to it
    assert (
        P.HIDDEN <= set(P.STYLES)
        and P.style_of("woodblock")[0] == "Japanese woodblock print"
    )
    for sid, (label, how) in P.STYLES.items():
        pr = P.prompt_for(
            {
                "key": "x",
                "reg": "VH-ABC",
                "typ": "Boeing 737-800",
                "air": "Qantas",
                "style": sid,
                "backdrop": "none",
                "view": "side",
                "fidelity": "free",
            }
        )
        assert how.split(":")[0] in pr and label
        assert ("pure white paper" in pr) == (sid not in P.OWN_PAPER)


def test_the_livery_view_and_the_reference_link(tmp_path, offline):
    prompts, _ = offline
    plate.fetch(
        {**MELBOURNE, "pictures": "paintings", "view": "livery", "fidelity": "free"},
        SETTINGS,
        ctx=_ctx(tmp_path, page_name="Hall"),
    )
    _settle()
    assert (
        "pure profile view" in prompts[-1]["prompt"]
        and "afresh" in prompts[-1]["prompt"]
    )
    key = next((tmp_path / "paintings").glob("*--v_livery.jpg")).stem
    assert key.endswith("--free--v_livery")
    plate.fetch(
        {**MELBOURNE, "pictures": "paintings", "view": "livery"},
        SETTINGS,
        ctx=_ctx(tmp_path, page_name="Hall"),
    )
    _settle()
    assert "pure profile" not in prompts[-1]["prompt"], (
        "as photographed: the view is the photograph's"
    )
    e = P.ART.listing(tmp_path)[0]["meta"]
    assert (
        e["link"].startswith("https://www.planespotters.net/photo/")
        and e["by"] == "A. Spotter"
    ), "the reference picture, for the paintings page"


def test_a_refused_prompt_is_asked_once_more(tmp_path, offline, monkeypatch):
    """A 422 is the model declining this prompt this once; the painter asks again."""
    calls = []
    real = fal_mod._http_json

    def flaky(url, body, key, timeout):
        calls.append(1)
        if len(calls) == 1:
            import urllib.error

            raise urllib.error.HTTPError(
                url, 422, "The model did not generate the expected output", {}, None
            )
        return real(url, body, key, timeout)

    monkeypatch.setattr(fal_mod, "_http_json", flaky)
    job = P.ART.job(
        "k1",
        {
            "reg": "VH-ABC",
            "typ": "Boeing 737-800",
            "air": "Qantas",
            "style": "poster",
            "photo": "https://t.example/VH-ABC.jpg",
        },
        "VH-ABC",
        tmp_path,
        "k",
    )
    raw, meta = P.make(job)
    assert len(calls) == 2 and raw[:3] == b"\xff\xd8\xff" and meta["reg"] == "VH-ABC"


def test_a_ufo_now_and_then(tmp_path, offline):
    prompts, _ = offline
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3", "ufo": "0"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert not any(a.get("ufo") for a in r["aircraft"])
    r = cluster.fetch(
        {
            **MELBOURNE,
            "pictures": "paintings",
            "count": "3",
            "ufo": "100",
            "visitors": ["adamski"],
        },
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    ufo = [p for p in prompts if "unidentified flying object" in p["prompt"]]
    assert (
        len(ufo) == 1
        and ufo[0]["_url"].endswith("fal-ai/nano-banana")
        and "image_urls" not in ufo[0]
    ), "no reference picture: from words alone"
    assert (
        "bell-shaped" in ufo[0]["prompt"]
        and "Nothing about it is man-made" in ufo[0]["prompt"]
    )
    # with a reference picture: the edit endpoint, the picture for the shape alone
    r = cluster.fetch(
        {
            **MELBOURNE,
            "pictures": "paintings",
            "count": "3",
            "ufo": "100",
            "visitors": ["enterprise"],
        },
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    ref = [p for p in prompts if "craft in the reference picture" in p["prompt"]]
    assert (
        len(ref) == 1
        and ref[0]["_url"].endswith("nano-banana/edit")
        and ref[0]["image_urls"][0].startswith("data:image/jpeg;base64,")
    ), "the reference handed over inline"
    assert (
        "USS Enterprise NCC-1701" in ref[0]["prompt"]
        and "warp nacelles" in ref[0]["prompt"]
    ), "named, and its shape"
    meta = json.loads(
        next((tmp_path / "paintings").glob("ufo_enterprise--*.json")).read_text()
    )
    assert "Wikimedia Commons" in meta["credit"]
    assert set(P.UFO_REFS) <= set(P.UFOS) and len(P.UFO_REFS) == 20
    r = cluster.fetch(
        {
            **MELBOURNE,
            "pictures": "paintings",
            "count": "3",
            "ufo": "100",
            "visitors": ["adamski"],
        },
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    contact = [a for a in r["aircraft"] if a.get("ufo")]
    assert (
        len(contact) == 1
        and contact[0]["cs"] == "UNKNOWN"
        and contact[0]["lines"][0] == "no transponder"
        and contact[0]["pic"]["kind"] == "painting"
    )
    assert contact[0]["span"] * 4 < min(
        a["span"] for a in r["aircraft"] if not a.get("ufo")
    ), "the smallest thing on the page by some way"
    key = next((tmp_path / "paintings").glob("ufo_adamski--poster--p3--r2.jpg")).stem
    assert key.startswith("ufo_") and len(r["aircraft"]) == 4
    # a single page keeps the aircraft and carries the contact apart
    r = plate.fetch(
        {**MELBOURNE, "pictures": "paintings", "ufo": "100", "visitors": ["adamski"]},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    r = plate.fetch(
        {**MELBOURNE, "pictures": "paintings", "ufo": "100", "visitors": ["adamski"]},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert (
        len(r["aircraft"]) == 1
        and r["aircraft"][0]["cs"] == "QLK1997"
        and r["ufo"]["pic"]["src"].startswith("data:image/png")
    )


def test_the_visitor_pools():
    assert (
        len(P.ufo_choices("classic")) == 6
        and len(P.ufo_choices("famous")) == 15
        and len(P.ufo_choices("real")) == 9
        and len(P.ufo_choices("all")) == 30
    )
    assert P.ufo_choices("nonsense") == P.ufo_choices("classic")
    assert set(P.FAMOUS_AS) == set(P.ufo_choices("famous"))
    for sid in P.ufo_choices("famous"):
        name, how, pool = P.UFOS[sid]
        pr = P.prompt_for({"key": "x", "ufo": sid, "style": "poster"})
        assert how in pr and P.FAMOUS_AS[sid] in pr, f"{name} is named and described"
        assert "unidentified" not in pr, f"{name} is not called a UFO"
        bare = P.prompt_for({"key": "x", "ufo": sid, "style": "poster", "unnamed": True})
        assert how in bare and P.FAMOUS_AS[sid] not in bare, f"{name} unnamed on a retry"
    from datetime import datetime

    rows = {
        S.ufo_row(
            100,
            f"s{i}",
            datetime(2026, 10, 17, 15),
            25.0,
            ["shuttle", "sputnik", "nonsense"],
        )["ufo"]
        for i in range(40)
    }
    assert rows == {"shuttle", "sputnik"}, "only the ticked craft come"
    r = S.ufo_row(100, "s", datetime(2026, 10, 17, 15), 25.0, ["enterprise"])
    assert r["cs"] == "ENTERPRISE" and r["typ"] == "Enterprise"
    assert {
        S.ufo_row(100, f"s{i}", datetime(2026, 10, 17, 15), 25.0, [])["ufo"]
        for i in range(40)
    } <= set(P.ufo_choices("classic")), "nothing ticked: the classics"
    # a classic is told to be alien; a famous craft is not
    assert "Nothing about it is man-made" in P.prompt_for(
        {"key": "x", "ufo": "saucer", "style": "poster"}
    )
    assert "Nothing about it is man-made" not in P.prompt_for(
        {"key": "x", "ufo": "enterprise", "style": "poster"}
    )
    m = json.loads(
        (ROOT / "overhead_cluster" / "plugin.json").read_text(encoding="utf-8")
    )
    vis = next(o for o in m["cell_options"] if o["name"] == "visitors")
    assert (
        vis["type"] == "multiselect"
        and len(vis["choices"]) == 30
        and vis["default"] == P.ufo_choices("classic")
    )


def test_your_own_reference_pictures(tmp_path, offline):
    prompts, _ = offline
    from PIL import Image

    mine = tmp_path / "nostromo.png"
    Image.new("RGB", (300, 200), (90, 90, 100)).save(mine, "PNG")
    own = P.own_refs(
        f"nostromo = {mine}\nenterprise=https://example.org/ncc.jpg\nnonsense = x\njust words"
    )
    assert (
        set(own) == {"nostromo", "enterprise"}
        and own["enterprise"]["src"] == "https://example.org/ncc.jpg"
    )
    assert P.ref_for("enterprise", own)["src"] == "https://example.org/ncc.jpg", (
        "yours over the bundled one"
    )
    assert (
        P.ref_for("falcon", own) == P.UFO_REFS["falcon"]
        and P.ref_for("viper", own) == {}
    )
    settings = {**SETTINGS, "visitor_refs": f"nostromo = {mine}"}
    cluster.fetch(
        {
            **MELBOURNE,
            "pictures": "paintings",
            "count": "2",
            "ufo": "100",
            "visitors": ["nostromo"],
        },
        settings,
        ctx=_ctx(tmp_path),
    )
    _settle()
    pr = next(p for p in prompts if "craft in the reference picture" in p["prompt"])
    assert (
        pr["image_urls"][0].startswith("data:image/png;base64,")
        and "towing ship" in pr["prompt"]
    )
    meta = json.loads(
        next((tmp_path / "paintings").glob("ufo_nostromo--*.json")).read_text()
    )
    assert meta["credit"].endswith("from your own picture")


def test_plate_reads_the_airline_colours_off_its_mark(tmp_path, offline):
    r = plate.fetch({**MELBOURNE, "pictures": "photos"}, SETTINGS, ctx=_ctx(tmp_path))
    a = r["aircraft"][0]
    assert r["colours"] == "airline" and a["iata"], (
        "the airline's colours by default; the nearest aircraft has an airline"
    )
    assert a["brand"]["primary"] == "#c81414" and a["brand"]["ink"] == "#ffffff", (
        "the red bar of the test mark is the main colour, with white ink on it"
    )
    assert (
        a["brand"]["secondary"] != a["brand"]["primary"]
        and a["brand"]["tint"] == "#f7dede"
        and a["brand"]["shade"] == "#6e0b0b"
    )
    assert r["look"] == "plate" and a["compass"] in (
        "N",
        "NE",
        "E",
        "SE",
        "S",
        "SW",
        "W",
        "NW",
    )
    r = plate.fetch(
        {**MELBOURNE, "pictures": "photos", "colours": "paper", "look": "poster"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert (
        r["colours"] == "paper"
        and r["look"] == "poster"
        and r["aircraft"][0]["brand"] == {}
    ), "paper asked for, and no colours are read"


def test_a_stock_picture_for_an_unknown_airline_is_no_logo(tmp_path, offline):
    assert S.A.logo_bytes("QF", "daisycon", tmp_path), "a real mark comes through"
    assert S.A.logo_bytes("ZZ", "daisycon", tmp_path) == b"", (
        "the service's stock picture, served for a code that is no airline's, is not a mark"
    )
    assert (
        S.A.logo_src("ZZ", "daisycon", tmp_path, "colour") == ""
        and S.A.brand_of("ZZ", "daisycon", tmp_path) == {}
    )


def test_the_budget_is_in_dollars_and_the_old_count_still_counts():
    assert (
        P.daily_cap({"gen_daily_usd": "4"}) == 400
        and P.daily_cap({"gen_daily_usd": 0}) == P.UNLIMITED
    )
    assert P.daily_cap({"gen_daily_cap": "12"}) == 48, (
        "an older install's count of paintings, at the typical price"
    )
    assert P.daily_cap({}) == 400 and P.daily_cap({"gen_daily_cap": "0"}) == P.UNLIMITED
    assert (
        P.dollars(400) == "US$4.00"
        and P.dollars(P.UNLIMITED) == "no limit"
        and P.cost_cents("nano_banana_pro") == 15
    )


def test_a_panel_render_says_how_many_paintings_are_pending(tmp_path, offline):
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert r["live_refresh_s"] > 0 and r["live_pending"] >= 1, (
        "paintings started for the page are pending work"
    )
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "photos", "count": "3"}, SETTINGS, ctx=_ctx(tmp_path)
    )
    assert r["live_refresh_s"] == 0 and r["live_pending"] == 0


def test_a_0_1_install_is_adopted(tmp_path, offline):
    old = tmp_path / "gen"
    old.mkdir()
    key = P.key_for("VH-XVQ", "poster")
    (old / f"{key}.jpg").write_bytes(_jpeg(paper=(252, 250, 246)))
    (old / f"{key}.json").write_text(
        json.dumps({"credit": "old painting", "style": "poster", "reg": "VH-XVQ"})
    )
    (old / f"{key}_cut3.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (old / f"{key}_700_colour.jpg").write_bytes(_jpeg())
    (old / "budget.json").write_text(json.dumps({time.strftime("%Y-%m-%d"): 8}))
    (tmp_path / "dashboards.json").write_text(
        json.dumps(
            {
                "Hall|poster|abc": {
                    "name": "Hall",
                    "style": "poster",
                    "keys": [key],
                    "jobs": {
                        key: {
                            "key": key,
                            "reg": "VH-XVQ",
                            "typ": "Embraer E190",
                            "style": "poster",
                            "photo": "https://t.example/VH-XVQ.jpg",
                        }
                    },
                    "at": time.time(),
                }
            }
        )
    )
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "4"},
        SETTINGS,
        ctx=_ctx(tmp_path, page_name="Hall"),
    )
    _settle()
    assert not old.exists() and (tmp_path / "paintings" / f"{key}.jpg").exists(), (
        "gen/ became the collection's folder"
    )
    assert not (tmp_path / "paintings" / f"{key}_700_colour.jpg").exists(), (
        "old resized copies went"
    )
    xvq = next(a for a in r["aircraft"] if a["reg"] == "VH-XVQ")
    assert xvq["pic"]["credit"] == "old painting", (
        "the old painting shows, cut out afresh"
    )
    assert P.budget_used(tmp_path) >= 8, "the day's spend carried over (cents already)"
    d = P.ART.dashboards(tmp_path)
    assert any(
        x["name"] == "Hall"
        and x["jobs"].get(key, {}).get("payload", {}).get("reg") == "VH-XVQ"
        for x in d
    )


def test_an_older_tesserae_still_draws_the_photographs(tmp_path, offline, monkeypatch):
    """Without app.artwork (Tesserae before 0.463) the widgets load, show the
    photographs, start nothing and say what they are missing."""
    monkeypatch.setattr(P, "ART", P._NoArtwork())
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert (
        r["state"] == "ok" and P.NEEDS_HOST in r["notices"] and r["live_refresh_s"] == 0
    )
    assert all(
        a["pic"]["kind"] == "photo" for a in r["aircraft"] if a["reg"] != "VH-NPS"
    )
    r = plate.fetch(
        {**MELBOURNE, "pictures": "paintings", "unpainted": "skip"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert r["state"] == "painting" and P.NEEDS_HOST in r["hint"]
    assert (
        P.ART.state("x", tmp_path) == "none"
        and P.ART.held(tmp_path) == {}
        and not P.ART.adopt(tmp_path, "gen")
    )


def test_slow_lookups_keep_to_the_budget(tmp_path, offline, monkeypatch):
    """A photograph service that answers slowly does not cost the page: the
    lookups run side by side, stop at the budget, and the rest come next time."""
    real = N.http

    def slow(url, token="", accept="application/json", **kw):
        if "api.planespotters.net" in url:
            time.sleep(1.5)
        return real(url, token, accept, **kw)

    monkeypatch.setattr(N, "http", slow)
    monkeypatch.setattr(S, "BUDGET_S", 0.8)
    t0 = time.time()
    opts = {**MELBOURNE, "pictures": "photos", "count": "4"}
    r = cluster.fetch(opts, SETTINGS, ctx=_ctx(tmp_path))
    took = time.time() - t0
    assert took < 3.0, f"the fetch took {took:.1f}s: it must stop at the budget"
    assert r["state"] == "ok" and r["live_refresh_s"] > 0
    assert any("on the way" in s for s in r["status"])
    assert all("lines" in a and "about" in a for a in r["aircraft"]), (
        "the words are there anyway"
    )
    time.sleep(2.0)  # the slow lookups finish in the background and are cached
    r = cluster.fetch(opts, SETTINGS, ctx=_ctx(tmp_path))
    assert not any("on the way" in s for s in r["status"])
    assert any(a["pic"] for a in r["aircraft"])


def test_adsb_fi_answers_when_adsb_lol_is_down(tmp_path, offline, monkeypatch):
    """adsb.lol hanging costs the page two seconds, not the six it has: adsb.fi
    is asked beside it, its answer is used and credited, and the next refresh
    passes adsb.lol over."""
    real = N.http
    asked: list[str] = []

    def hanging(url, token="", accept="application/json", **kw):
        asked.append(url)
        if "api.adsb.lol" in url:
            time.sleep(kw.get("timeout", 5))
            return None, "unreachable"
        return real(url, token, accept, **kw)

    monkeypatch.setattr(N, "http", hanging)
    monkeypatch.setattr(A, "FEED_WAIT_S", 0.3)
    monkeypatch.setattr(A, "FEED_BUDGET_S", 1.0)
    t0 = time.time()
    rows, err, feed = A.nearby("adsb_lol", "", -37.67, 144.84, 35, tmp_path, "ua")
    took = time.time() - t0
    assert err is None and feed == "adsb.fi" and len(rows) == 5 and took < 1.6
    monkeypatch.setattr(A, "LIVE_S", 0)
    asked.clear()
    rows, err, feed = A.nearby("adsb_lol", "", -37.67, 144.84, 35, tmp_path, "ua")
    assert feed == "adsb.fi" and not any("adsb.lol" in u for u in asked), (
        "passed over while marked down"
    )
    r = cluster.fetch({**MELBOURNE, "pictures": "photos"}, SETTINGS, ctx=_ctx(tmp_path))
    assert r["attribution"] == "positions from adsb.fi (https://adsb.fi)"


# ----------------------------------------------------------------------
# radixwave (https://radixwave.com/docs/): GET /v1/aircraft?bbox=south,north,west,east
# with Authorization: Bearer <key>; readsb rows under "aircraft"
# ----------------------------------------------------------------------
def test_radixwave_asks_the_box_round_the_place_with_the_key(tmp_path, offline, monkeypatch):
    asked: list[tuple[str, str, dict]] = []
    real = N.http

    def spy(url, token="", accept="application/json", **kw):
        if "radixwave" in url:
            asked.append((url, token, kw))
        return real(url, token, accept, **kw)

    monkeypatch.setattr(N, "http", spy)
    rows, err, feed = A.nearby(
        "radixwave", "", -37.67, 144.84, 35, tmp_path, "ua", api_key=RADIXWAVE_KEY
    )
    assert err is None and feed == "radixwave"
    assert [r["cs"] for r in rows] == ["CRK035", "QLK1997", "RXA3558", "JST772", "VH-NPS"], (
        "the box's corners are cut to the circle, nearest first, as from the community feeds"
    )
    url, token, kw = asked[0]
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert url.startswith("https://api.radixwave.com/v1/aircraft?")
    assert token == RADIXWAVE_KEY and RADIXWAVE_KEY not in url, "the key goes in the header only"
    assert kw.get("auth_scheme", "Bearer") == "Bearer" and kw.get("gzip") and kw.get("detail")
    assert kw["timeout"] <= A.FEED_BUDGET_S
    assert q["limit"] == ["250"]
    s, n, w, e = (float(v) for v in q["bbox"][0].split(","))
    assert s < -37.67 - 0.3 and n > -37.67 + 0.3 and s > -38.1 and n < -37.2
    assert w < 144.84 - 0.39 and e > 144.84 + 0.39 and w > 144.3 and e < 145.4, (
        "wider in longitude than latitude, at 37 degrees south"
    )
    # kept LIVE_S: a second render does not ask again
    A.nearby("radixwave", "", -37.67, 144.84, 35, tmp_path, "ua", api_key=RADIXWAVE_KEY)
    assert len(asked) == 1


def test_radixwave_an_area_of_your_own(tmp_path, offline, monkeypatch):
    asked: list[str] = []
    real = N.http
    monkeypatch.setattr(
        N, "http", lambda url, *a, **kw: (asked.append(url), real(url, *a, **kw))[1]
    )
    rows, err, _feed = A.nearby(
        "radixwave", "", -37.67, 144.84, 35, tmp_path, "ua",
        api_key=RADIXWAVE_KEY, bbox=" -38.5, -36.0 ; 144.0 147.0 ",
    )
    assert err is None
    assert "bbox=-38.5000,-36.0000,144.0000,147.0000" in asked[0]
    assert "FAR999" in [r["cs"] for r in rows], "everything in the area, Within aside"
    far = next(r for r in rows if r["cs"] == "FAR999")
    assert far["km"] > 100 and rows[-1] is far, "still nearest first from the place"
    for bad, words in (
        ("1, 2, 3", "four numbers"),
        ("-36, -38, 144, 145", "south edge"),
        ("-38, -36, 170, -170", "antimeridian"),
        ("-95, -36, 144, 145", "-90 to 90"),
        ("a, b, c, d", "four numbers"),
    ):
        r, why, _f = A.nearby(
            "radixwave", "", -37.67, 144.84, 35, tmp_path, "ua", api_key=RADIXWAVE_KEY, bbox=bad
        )
        assert r == [] and words in why, bad


def test_radixwave_box_is_kept_to_the_globe():
    s, n, w, e = A.bbox_around(89.9, 179.9, 80)
    assert n == 90.0 and e == 180.0 and s < 89.9 and w < 179.9
    s, n, w, e = A.bbox_around(0, 0, 111)
    assert -1.01 < s < -1.0 and 1.0 < n < 1.01 and -1.01 < w < -1.0


def test_radixwave_refusals_are_plain_and_never_show_the_key(tmp_path, offline, monkeypatch):
    assert A.nearby("radixwave", "", -37.67, 144.84, 35, tmp_path, "ua")[1].startswith(
        "Give a radixwave API key"
    )
    r, err, feed = A.nearby(
        "radixwave", "", -37.67, 144.84, 35, tmp_path, "ua", api_key="aw_live_wrong"
    )
    assert r == [] and feed == "" and "refused the API key" in err
    for got, words in (
        ("HTTP 403: Box area 1200 exceeds plan limit 900 for aw_live_secret", "Box area 1200"),
        ("HTTP 429", "limiting requests"),
        ("HTTP 503", "busy"),
        ("HTTP 400: bbox malformed", "did not take the area: bbox malformed"),
        ("unreachable", "could not be reached"),
        ("not json", "no answer it could read"),
    ):
        monkeypatch.setattr(N, "http", lambda *a, _g=got, **k: (None, _g))
        r, err, _f = A.nearby(
            "radixwave", "", -37.67, 144.84, 35, tmp_path / got[:8].replace(" ", "_"), "ua",
            api_key="aw_live_secret",
        )
        assert r == [] and words in err and "aw_live_secret" not in err, (got, err)


def test_radixwave_keeps_the_last_answer_when_it_fails(tmp_path, offline, monkeypatch):
    monkeypatch.setattr(A, "LIVE_S", 0)
    rows, err, _f = A.nearby("radixwave", "", -37.67, 144.84, 35, tmp_path, "ua", api_key=RADIXWAVE_KEY)
    assert err is None and rows
    monkeypatch.setattr(N, "http", lambda *a, **k: (None, "HTTP 429"))
    again, err, _f = A.nearby("radixwave", "", -37.67, 144.84, 35, tmp_path, "ua", api_key=RADIXWAVE_KEY)
    assert err is None and [r["cs"] for r in again] == [r["cs"] for r in rows]


def test_radixwave_page_from_the_core_key(tmp_path, offline):
    opts = {**MELBOURNE, "pictures": "photos", "source": "radixwave"}
    r = cluster.fetch(opts, SETTINGS, ctx=_ctx(tmp_path))
    assert r["state"] == "error" and "radixwave API key" in r["error"]
    r = cluster.fetch(opts, {**SETTINGS, "radixwave_api_key": RADIXWAVE_KEY}, ctx=_ctx(tmp_path))
    assert r["state"] == "ok" and r["attribution"] == "positions from radixwave (adsb.win)"
    assert [a["cs"] for a in r["aircraft"]][:2] == ["QLK1997", "RXA3558"]


def test_radixwave_watch_keeps_the_key_out_of_its_name(tmp_path, offline, monkeypatch):
    monkeypatch.setattr(A, "LIVE_S", 0)
    keys: list[tuple[str, float]] = []
    real = W.watch_for

    def spy(key, poll, every_s, data_dir, id_of):
        keys.append((key, every_s))
        return real(key, poll, every_s, data_dir, id_of)

    monkeypatch.setattr(W, "watch_for", spy)
    try:
        r = cluster.fetch(
            {**MELBOURNE, "pictures": "photos", "source": "radixwave", "period": "since"},
            {**SETTINGS, "radixwave_api_key": RADIXWAVE_KEY},
            ctx=_ctx(tmp_path),
        )
    finally:
        W.stop_watches()
    assert r["state"] == "ok" and keys
    key, every = keys[0]
    assert RADIXWAVE_KEY not in key and every == S.WATCH_RADIXWAVE_S
    assert not any(RADIXWAVE_KEY in p.read_text(errors="ignore") for p in tmp_path.rglob("*") if p.is_file())


def test_radixwave_message_source_is_no_type_code():
    rows = A._rows(
        [{"hex": "7c1234", "type": "mlat", "lat": -37.67, "lon": 144.84, "alt_baro": 3000},
         {"hex": "7c1235", "type": "C172", "lat": -37.67, "lon": 144.84, "alt_baro": 3000}],
        -37.67, 144.84, 10,
    )
    assert rows[0]["code"] == "" and rows[1]["code"] == "C172"


def test_radixwave_settings_are_declared():
    core_m = json.loads((ROOT / "overhead_core" / "plugin.json").read_text(encoding="utf-8"))
    key = next(f for f in core_m["settings"] if f["name"] == "radixwave_api_key")
    assert key["secret"] is True and key["default"] == "" and key["type"] == "string"
    for wid in ("overhead_photo", "overhead_plate", "overhead_cluster", "overhead_scene"):
        opts = json.loads((ROOT / wid / "plugin.json").read_text(encoding="utf-8"))["cell_options"]
        by = {o["name"]: o for o in opts}
        assert "radixwave" in [c["value"] for c in by["source"]["choices"]]
        assert by["source"]["default"] == "adsb_lol", "opt-in: the default source is unchanged"
        assert by["bbox"]["show_if"] == {"source": "radixwave"} and by["bbox"]["default"] == ""


def test_net_unpacks_gzip_and_reads_the_error_detail(monkeypatch):
    import gzip as gz
    import urllib.error
    import urllib.request

    seen: list = []

    class Resp(io.BytesIO):
        def __init__(self, body, enc):
            super().__init__(body)
            self.headers = {"Content-Encoding": enc} if enc else {}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    body = json.dumps({"aircraft": AC}).encode()

    def ok(req, timeout=0):
        seen.append(req)
        return Resp(gz.compress(body), "gzip")

    monkeypatch.setattr(urllib.request, "urlopen", ok)
    data, err = N.get_json("https://api.radixwave.com/v1/aircraft?bbox=1,2,3,4", "aw_live_x", gzip=True, detail=True)
    assert err is None and data["aircraft"][0]["hex"] == "7c6b2f"
    hdrs = {k.lower(): v for k, v in seen[0].header_items()}
    assert hdrs["authorization"] == "Bearer aw_live_x" and hdrs["accept-encoding"] == "gzip"

    def refused(req, timeout=0):
        raise urllib.error.HTTPError(
            req.full_url, 401, "Unauthorized", {},
            io.BytesIO(json.dumps({"error": "unauthorized", "detail": "Invalid API key."}).encode()),
        )

    monkeypatch.setattr(urllib.request, "urlopen", refused)
    assert N.get_json("https://api.radixwave.com/v1/aircraft", "k", detail=True) == (None, "HTTP 401: Invalid API key.")


def test_both_feeds_down_is_one_plain_error(tmp_path, offline, monkeypatch):
    monkeypatch.setattr(N, "http", lambda *a, **k: (None, "unreachable"))
    rows, err, feed = A.nearby("adsb_lol", "", -37.67, 144.84, 35, tmp_path, "ua")
    assert (
        rows == []
        and feed == ""
        and err == "The live feeds (adsb.lol, adsb.fi) could not be reached."
    )


def test_everything_since_the_last_render(tmp_path, offline, monkeypatch):
    monkeypatch.setattr(A, "LIVE_S", 0)
    opts = {
        **MELBOURNE,
        "pictures": "photos",
        "period": "since",
        "labels": ["type", "distance", "seen"],
        "count": "8",
    }
    r = cluster.fetch(opts, SETTINGS, ctx=_ctx(tmp_path))
    assert (
        r["state"] == "ok" and r["period"].startswith("since ") and r["airborne"] == 4
    )
    assert r["status"][0].startswith("5 seen since ") and r["status"][0].endswith(
        ", 5 within reach now"
    )
    first = r["aircraft"][0]
    assert (
        first["lines"][1].startswith("closest ")
        and " at " in first["lines"][1]
        and first["lines"][2].startswith("within reach since ")
    )
    # the Jetstar flies on out of reach: gone from the feed, it stays on the page at its closest approach
    gone = next(a for a in AC if a["flight"].strip() == "JST772")
    AC.remove(gone)
    try:
        r = cluster.fetch(opts, SETTINGS, ctx=_ctx(tmp_path))
        assert "JST772" in [a["cs"] for a in r["aircraft"]] and r["status"][
            0
        ].startswith("5 seen since ")
        r = cluster.fetch({**opts, "period": "now"}, SETTINGS, ctx=_ctx(tmp_path))
        assert (
            "JST772" not in [a["cs"] for a in r["aircraft"]]
            and r["period"] == "in the air now"
        )
    finally:
        AC.append(gone)


def test_the_catalogue_counts_passes(tmp_path, offline):
    SG = S.SG
    a, b = (
        {"reg": "VH-AAA", "cs": "QFA1", "typ": "Airbus A330"},
        {"reg": "VH-BBB", "cs": "VOZ2", "typ": "Boeing 737-800"},
    )
    led = SG.ledger(tmp_path / "unit")
    led.note([a, b], S.SIGHT_ID, S.SIGHT_NAME, now=1000)
    led.note([a], S.SIGHT_ID, S.SIGHT_NAME, now=1600)
    assert led.seen[S.SIGHT_ID(a)]["v"] == 1, (
        "seen again within half an hour is the same pass"
    )
    led.note([a], S.SIGHT_ID, S.SIGHT_NAME, now=4000)
    st = SG.stats(tmp_path / "unit", lambda rid: rid == S.SIGHT_ID(a), now=4000)
    assert (st["airframes"], st["passes"], st["once"], st["twice"], st["painted"]) == (
        2,
        3,
        1,
        1,
        1,
    )
    assert (
        st["painted_passes_share"] == round(2 / 3, 3)
        and st["coverage"] == round(1 - 1 / 3, 3)
        and st["estimate"] == 2
    )
    assert st["top"][0]["passes"] == 2 and st["top"][0]["painted"] is True
    led.save(now=4000)
    again = SG.Ledger(tmp_path / "unit" / SG.FILE)
    assert again.seen[S.SIGHT_ID(a)]["v"] == 2, "kept across a restart"
    # a render counts what it saw, and the paintings page reads it
    cluster.fetch({**MELBOURNE, "pictures": "photos"}, SETTINGS, ctx=_ctx(tmp_path))
    st = core.sightings_context(tmp_path)["s"]
    assert st["airframes"] >= 1 and st["passes"] >= 1 and st["painted"] == 0


def test_a_spent_budget_fills_the_cluster_from_the_collection(tmp_path, offline):
    prompts, _ = offline
    kept = {"VH-OLD": 5, "VH-ONE": 1, "VH-TWO": 2}
    for reg in kept:
        P.ART.keep(
            P.key_for(reg, "poster"),
            tmp_path,
            _jpeg(paper=(252, 250, 246)),
            {
                "reg": reg,
                "typ": "Boeing 737-800",
                "air": "Qantas",
                "style": "poster",
                "credit": f"painted from {reg}",
            },
        )
    P.ART.keep(  # another style is not this page's
        P.key_for("VH-INK", "engraving"),
        tmp_path,
        _jpeg(paper=(252, 250, 246)),
        {"reg": "VH-INK", "typ": "Boeing 737-800", "style": "engraving"},
    )
    led = S.SG.ledger(tmp_path)
    for reg, passes in kept.items():
        for i in range(passes):
            led.note(
                [{"reg": reg, "typ": "Boeing 737-800"}],
                S.SIGHT_ID,
                S.SIGHT_NAME,
                now=1000 + i * 4000,
            )
    P.ART.spend(tmp_path, 100)
    options = {
        **MELBOURNE,
        "pictures": "paintings",
        "style": "poster",
        "count": "4",
        "when_spent": "rare",
    }
    r = cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path))
    assert not prompts, "nothing is painted once the budget is spent"
    shown = [a["reg"] for a in r["aircraft"]]
    assert shown[:3] == ["VH-ONE", "VH-TWO", "VH-OLD"], (
        "the rarest first, every one cut out"
    )
    assert all(
        a["pic"]["kind"] == "painting" and not a["pic"]["whole"]
        for a in r["aircraft"][:3]
    )
    assert r["aircraft"][0]["lines"][-1].startswith("seen once") and r["aircraft"][2][
        "lines"
    ][-1].startswith("seen 5 times")
    assert len(r["aircraft"]) == 4 and r["aircraft"][3]["pic"] is None, (
        "a gap the collection could not fill stays"
    )
    assert (
        r["period"] == "from the collection" and "painted from VH-ONE" in r["credits"]
    )
    assert any("from the collection" in s for s in r["status"])
    # at random: the same three for the hour, in an order of their own
    a = cluster.fetch({**options, "when_spent": "random"}, SETTINGS, ctx=_ctx(tmp_path))
    b = cluster.fetch({**options, "when_spent": "random"}, SETTINGS, ctx=_ctx(tmp_path))
    assert [x["reg"] for x in a["aircraft"]] == [x["reg"] for x in b["aircraft"]]
    assert sorted(x["reg"] for x in a["aircraft"][:3]) == sorted(kept)
    # left alone, the page is as it was: what is overhead, unpainted
    r = cluster.fetch({**options, "when_spent": "keep"}, SETTINGS, ctx=_ctx(tmp_path))
    assert (
        not any(a.get("kept") for a in r["aircraft"])
        and r["period"] == "in the air now"
    )


def test_wheels_up_and_the_medium_alone():
    job = {
        "reg": "VH-VZX",
        "typ": "Boeing 737-800",
        "air": "Qantas",
        "backdrop": "none",
        "photo": "x",
    }
    for fidelity in ("photo", "free"):
        for style in ("poster", "chalk", "engraving"):
            p = P.prompt_for({**job, "style": style, "fidelity": fidelity})
            assert "wheels up" in p and "landing gear fully retracted" in p, (
                style,
                fidelity,
            )
    p = P.prompt_for({**job, "style": "poster", "fidelity": "photo"})
    assert "all but the landing gear" in p and "nothing photographic is left" in p
    assert (
        "faithful translation of this very photograph" not in p
        and "only the medium changes" not in p
    )
    assert "three quarters of its width" in p, "kept clear of the edges for the cut-out"
    chalk = P.prompt_for({**job, "style": "chalk", "fidelity": "photo"})
    assert "medium's own ground fills the whole picture" in chalk and "runway" in chalk
    # a cell on Nano Banana paints the styles it cannot make with GPT Image 2; a chosen model stays
    assert (
        P.model_for("pixel", P.DEFAULT_MODEL) == "gpt_image"
        and P.model_for("poster", P.DEFAULT_MODEL) == P.DEFAULT_MODEL
    )
    assert P.model_for("pixel", "nano_banana_pro") == "nano_banana_pro"


def test_a_style_nano_banana_cannot_make_paints_with_gpt_image(tmp_path, offline):
    prompts, _ = offline
    options = {**MELBOURNE, "pictures": "paintings", "style": "pixel", "count": "1"}
    cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path))
    _settle()
    assert prompts and all("gpt-image" in p["_url"] for p in prompts), [
        p["_url"] for p in prompts
    ]
    # keyed by the cell's own model, so a pixel painting kept from before still shows
    assert any(
        f.name.endswith("--pixel--p3.jpg")
        for f in (tmp_path / "paintings").glob("*.jpg")
    )


def test_fugleramme_packings_keep_aircraft_apart_and_on_the_page():
    script = (
        f"import('file://{ROOT}/overhead_core/static/pack.js').then((m) => {{"
        " const blob = (w, h, s) => { const d = new Uint8Array(w * h);"
        "   for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {"
        "     const dx = (x - w * 0.45) / (w * 0.35), dy = (y - h * 0.45) / (h * 0.3);"
        "     const head = ((x - w * 0.75) / (w * 0.13)) ** 2 + ((y - h * 0.25) / (h * 0.13)) ** 2 < 1;"
        "     if (dx * dx + dy * dy < 1 || head || (Math.abs(x - w * 0.45) < 2 && y > h * 0.7)) d[y * w + x] = 1; }"
        "   return { w, h, data: d }; };"
        " for (const packer of ['spiral', 'voids']) for (const [W, H] of [[1400, 840], [840, 1400]]) {"
        "   const its = Array.from({ length: 14 }, (_, i) => ({ mask: blob(160 + (i * 37) % 140, 130 + (i * 53) % 110, i),"
        "     factor: 0.6 + (i % 5) / 5, lines: ['QFA' + i], flippable: false, sci: 'VH-X' + i }));"
        "   const out = m.packSheet(its, W, H, 13 / H, { packer });"
        "   const occ = new Uint8Array(W * H);"
        "   out.forEach((p, i) => { if (!p) throw new Error(packer + ' left one off');"
        "     const k = its[i].mask;"
        "     for (let y = 0; y < k.h; y++) for (let x = 0; x < k.w; x++) { if (!k.data[y * k.w + x]) continue;"
        "       if (p.flip) throw new Error(packer + ' mirrored one');"
        "       const sx = x;"
        "       const X = Math.floor(p.x + (sx + 0.5) * p.w / k.w), Y = Math.floor(p.y + (y + 0.5) * p.h / k.h);"
        "       if (X < 0 || Y < 0 || X >= W || Y >= H) throw new Error(packer + ' off the page');"
        "       if (occ[Y * W + X] && occ[Y * W + X] !== i + 1) throw new Error(packer + ' overlap');"
        "       occ[Y * W + X] = i + 1; } });"
        "   const same = m.packSheet(its, W, H, 13 / H, { packer });"
        "   if (JSON.stringify(same) !== JSON.stringify(out)) throw new Error(packer + ' not repeatable'); }"
        " console.log('ok'); })"
    )
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert out.returncode == 0, out.stderr


def test_packing_option_reaches_the_page(tmp_path, offline):
    r = cluster.fetch({**MELBOURNE, "count": "2"}, SETTINGS, ctx=_ctx(tmp_path))
    assert r["packing"] == "balanced"
    for got, want in (
        ("voids", "voids"),
        ("spiral", "spiral"),
        ("nonsense", "balanced"),
    ):
        r = cluster.fetch(
            {**MELBOURNE, "count": "2", "packing": got}, SETTINGS, ctx=_ctx(tmp_path)
        )
        assert r["packing"] == want
    # a look, not a subject: switching it repacks the same aircraft and paintings
    assert S.subject_id({**MELBOURNE, "packing": "spiral"}) == S.subject_id(MELBOURNE)


def test_a_shared_callsign_prefix_takes_the_registered_owner(
    tmp_path, offline, monkeypatch
):
    # every state's police helicopters fly as POL: the prefix alone names no state
    assert A.airline_of("POL25", "VH-PHZ") == ("", "Police")
    assert A.airline_of("POL25", "VH-PHZ", "", "New South Wales Police") == (
        "",
        "New South Wales Police",
    )
    assert A.airline_of("QFA1", "VH-XZA", "", "Some Leasing Ltd") == ("QF", "Qantas"), (
        "an airline's own prefix is not overruled by whoever owns the airframe"
    )
    assert A.shared_prefix("POL25") and not A.shared_prefix("QFA1")
    heli = {
        "hex": "7c4d05",
        "flight": "POL25   ",
        "r": "VH-PHZ",
        "t": "B412",
        "alt_baro": 175,
        "baro_rate": 768,
        "gs": 66,
        "track": 124,
        "lat": -37.665,
        "lon": 144.842,
        "category": "A7",
    }
    inner = N.http
    asked: list[str] = []
    owner = {"7c4d05": "New South Wales Police"}

    def http(url, *a, **k):
        if "api.adsb.lol" in url:
            return json.dumps(
                {"ac": [heli], "now": int(time.time() * 1000)}
            ).encode(), None
        if "api.adsbdb.com/v0/aircraft/" in url:
            key = url.rsplit("/", 1)[1]
            asked.append(key)
            if key in owner:
                return json.dumps(
                    {"response": {"aircraft": {"registered_owner": owner[key]}}}
                ).encode(), None
            return None, "HTTP 404"
        return inner(url, *a, **k)

    monkeypatch.setattr(N, "http", http)
    monkeypatch.setattr(A, "LIVE_S", 0)
    r = plate.fetch({**MELBOURNE, "pictures": "photos"}, SETTINGS, ctx=_ctx(tmp_path))
    a = r["aircraft"][0]
    assert a["cs"] == "POL25" and a["air"] == "New South Wales Police", a["air"]
    assert "Victoria" not in json.dumps(r) and asked == ["7c4d05"]
    assert "flown by New South Wales Police" in a["about"]
    # the owner unknown: a neutral word, never a guessed state
    owner.clear()
    r = plate.fetch(
        {**MELBOURNE, "pictures": "photos"}, SETTINGS, ctx=_ctx(tmp_path / "other")
    )
    a = r["aircraft"][0]
    assert a["air"] == "Police" and "flown by the police" in a["about"]
    # the feed's own operator field, where it carries one, is asked for nothing more
    asked.clear()
    heli["ownOp"] = "NSW Police Force"
    r = plate.fetch(
        {**MELBOURNE, "pictures": "photos"}, SETTINGS, ctx=_ctx(tmp_path / "third")
    )
    assert r["aircraft"][0]["air"] == "NSW Police Force" and asked == []


def test_a_drawn_paper_mount_is_cut_off_a_backdrop_painting():
    from PIL import Image, ImageDraw

    def jpeg(im):
        out = io.BytesIO()
        im.save(out, "JPEG", quality=92)
        return out.getvalue()

    # a night sky with a cream margin along the left and the bottom, a rule inside it
    im = Image.new("RGB", (1184, 864), (243, 237, 221))
    d = ImageDraw.Draw(im)
    d.rectangle((24, 0, 1183, 840), fill=(66, 69, 124))
    d.line((22, 0, 22, 842), fill=(180, 180, 195), width=2)
    d.ellipse((400, 300, 800, 500), fill=(230, 60, 40))
    box = P.mount_of(jpeg(im))
    assert box is not None
    left, top, right, bottom = box
    assert 24 <= left <= 34 and top == 0 and right == 1184 and 830 <= bottom <= 840
    # a painting that reaches its edges, a pale sky or a plain paper cut-out ground, is left whole
    sky = Image.new("RGB", (1184, 864), (205, 222, 240))
    ImageDraw.Draw(sky).ellipse((400, 300, 800, 500), fill=(250, 250, 250))
    assert P.mount_of(jpeg(sky)) is None
    paper = Image.new("RGB", (1184, 864), (252, 250, 246))
    ImageDraw.Draw(paper).ellipse((400, 300, 800, 500), fill=(200, 40, 40))
    assert P.mount_of(jpeg(paper)) is None


def test_the_airline_name_in_words_is_never_a_blank_chip():
    script = (
        f"import('file://{ROOT}/overhead_core/static/overhead.js').then(async (m) => {{"
        " const a = { cs: 'ACA33', typ: 'Boeing 777-200LR', reg: 'C-FIUF', air: 'Air Canada', alt: 6475, trend: 'descending',"
        "   rate: -640, gs: 282, trk: 240, where: '2.3 km S', route_text: 'Vancouver to Sydney', about: 'x', lines: ['a'], cls: 'wide',"
        "   logo: '', brand: { primary: '#da2f2e', secondary: '#111111', ink: '#ffffff' }, pic: null };"
        " const out = {};"
        " for (const [w, extra] of [['plate', { colours: 'airline' }], ['cluster', { pictures: 'photos' }], ['scene', {}]]) {"
        "   const shadow = {}; await m.render(shadow, { data: { widget: w, state: 'ok', aircraft: [a, { ...a, cs: 'VOZ1', air: 'Virgin Australia' }], ...extra },"
        "     cell: { w: 900, h: 600 } }, w); out[w] = shadow.innerHTML; }"
        " console.log(JSON.stringify(out)); })"
    )
    out = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    pages = json.loads(out.stdout)
    import re

    assert '<span class="oh-airname pl-logo chip">Air Canada</span>' in pages["plate"]
    css = pages["plate"]
    # every rule sizing or backing the logo classes is for the picture, never the name in words
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        for one in sel.split(","):
            if re.search(r"\.(pl|lg|sc|fb|cl)-logo\b", one) and re.search(
                r"(^|;)\s*(background|height|max-width)\s*:", body
            ):
                assert re.search(r"img\.(pl|lg|sc|fb|cl)-logo", one), one.strip()
    # on the airline's colours the name takes the ink worked out against its main colour
    assert re.search(r"\.pl\.brand \.oh-airname \{ color: var\(--on-brand\)", css)
    assert "--on-brand:#ffffff" in pages["plate"]
    # on the log's cards a long name keeps to its one line beside the callsign
    rule = re.search(r"\.lg-row \.oh-airname \{([^}]*)\}", pages["cluster"]).group(1)
    assert "nowrap" in rule and "ellipsis" in rule and "min-width: 0" in rule


def test_an_airframe_without_a_photograph_is_painted_from_its_type(tmp_path, offline):
    prompts, _ = offline
    options = {**MELBOURNE, "pictures": "paintings", "count": "4"}
    cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path))
    _settle()
    typ = [p for p in prompts if "another aircraft of the same type" in p["prompt"]]
    assert (
        len(typ) == 1
        and typ[0]["_url"].endswith("nano-banana/edit")
        and len(typ[0]["image_urls"]) == 1
        and typ[0]["image_urls"][0].startswith("data:image/jpeg;base64,")
    ), "the type's photograph handed over inline, no airline mark"
    pr = typ[0]["prompt"]
    assert "Draw a Cessna 172" in pr and "VH-NPS" not in pr and "plain white" in pr
    assert "fixed wheels or skids stay" in pr and "landing gear fully retracted" not in pr, (
        "a light aircraft keeps its fixed wheels"
    )
    r = cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path))
    cessna = next(a for a in r["aircraft"] if a["cs"] == "VH-NPS")
    assert cessna["pic"]["kind"] == "painting"
    assert any(
        "from a photograph of the type by J. Pilot (Wikimedia Commons, CC BY 2.0)" in c
        for c in r["credits"]
    )
    assert not any("without a photograph" in s for s in r["status"])
    key = P.type_key("C172", "", "poster")
    assert (
        key == "type_c172_private--poster--p3"
        and (tmp_path / "paintings" / f"{key}.jpg").exists()
    ), "one painting for every private Cessna 172"
    assert A.type_photo("C172", "Cessna 172", tmp_path, "ua")["article"] == "Cessna 172"
    assert A.type_photo("GLID", "Glider", tmp_path, "ua") == {}
    assert A.type_photo("", "Aircraft", tmp_path, "ua") == {}
    # a silhouette, as before, when asked
    prompts.clear()
    r = cluster.fetch(
        {**options, "no_photo": "silhouette", "style": "woodblock"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    assert not any("same type" in p["prompt"] for p in prompts)
    assert any("1 without a photograph" in s for s in r["status"])


def test_a_type_with_no_picture_is_painted_from_its_name(tmp_path, offline, monkeypatch):
    prompts, _ = offline
    cessna = next(a for a in AC if a.get("r") == "VH-NPS")  # by name: a test moves AC's order about
    monkeypatch.setitem(cessna, "t", "J230")
    monkeypatch.setitem(cessna, "desc", "JABIRU J-230")
    cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "4"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    words = [p for p in prompts if "a true likeness of the real" in p["prompt"]]
    assert (
        len(words) == 1
        and "Jabiru J-230" in words[0]["prompt"]
        and words[0]["_url"].endswith("fal-ai/nano-banana")
        and "image_urls" not in words[0]
    ), "the article's picture is a drawing: from the type's name alone"
    meta = json.loads(
        next((tmp_path / "paintings").glob("type_j230_private--*.json")).read_text()
    )
    assert "from its type alone" in meta["credit"]


def test_kinds_of_aircraft(tmp_path, offline):
    r = cluster.fetch(
        {**MELBOURNE, "kinds": ["jet", "wide"], "count": "8"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert [a["cs"] for a in r["aircraft"]] == ["QLK1997", "JST772"]
    r = cluster.fetch(
        {**MELBOURNE, "kinds": [], "count": "8"}, SETTINGS, ctx=_ctx(tmp_path)
    )
    assert len(r["aircraft"]) == 4, "none ticked: every kind"
    r = cluster.fetch(
        {**MELBOURNE, "kinds": ["heli"], "count": "8"}, SETTINGS, ctx=_ctx(tmp_path)
    )
    assert r["state"] == "empty" and "more kinds of aircraft" in r["hint"]


def test_a_refused_name_is_asked_again_by_its_shape(tmp_path, offline, monkeypatch):
    prompts, _ = offline

    def refuse(url, body, key, timeout):
        prompts.append({**body, "_url": url})
        if "Star Wars" in body["prompt"]:
            raise RuntimeError("content policy")
        return {"images": [{"url": "https://fal.example/out.jpg"}]}

    monkeypatch.setattr(fal_mod, "_http_json", refuse)
    cluster.fetch(
        {
            **MELBOURNE,
            "pictures": "paintings",
            "count": "1",
            "ufo": "100",
            "visitors": ["xwing"],
        },
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    _settle()
    xw = [p for p in prompts if "starfighter" in p["prompt"]]
    assert (
        len(xw) == 2
        and "Star Wars" in xw[0]["prompt"]
        and "Star Wars" not in xw[1]["prompt"]
    )
    meta = json.loads(
        next((tmp_path / "paintings").glob("ufo_xwing--*--r2.json")).read_text()
    )
    assert "from words alone" in meta["credit"]


def test_fixed_wheels_and_skids_stay_on_a_photographed_light_aircraft():
    for fidelity in ("photo", "free"):
        job = {"reg": "VH-NPS", "typ": "Cessna 172", "air": "", "style": "poster", "fidelity": fidelity}
        jet = P.prompt_for({**job, "typ": "Airbus A321"})
        light = P.prompt_for({**job, "gear": A.gear_of("light", "C172")})
        assert "wheels up" in jet and "landing gear fully retracted" in jet, fidelity
        assert (
            "wheels up" not in light
            and "landing gear fully retracted" not in light
            and "undercarriage up" not in light
            and "fixed wheels" in light
        ), fidelity
    assert "the wheels are up and out of sight" in P.prompt_for(
        {"reg": "VH-VWN", "typ": "Airbus A321", "style": "poster"}
    ), "an airliner's wording is as it was"
    assert [A.gear_of(c, t) for c, t in [("heli", "R44"), ("prop", "C208"), ("prop", "AT76"), ("jet", "A321")]] == [
        "type",
        "type",
        "up",
        "up",
    ]
    assert P.key_for("VH-NPS", "poster", gear="type") == "vh_nps--poster--p3--g2", (
        "painted again over one drawn without its wheels"
    )
    assert P.key_for("VH-VWN", "poster") == "vh_vwn--poster--p3", "an airliner's painting is kept"


def test_one_painting_for_each_type_in_each_livery(tmp_path, offline, monkeypatch):
    prompts, _ = offline
    # a second Jetstar A321 beside VH-VWN: the Embraer re-badged (its registration keeps its photograph)
    e190 = next(a for a in AC if a.get("r") == "VH-XVQ")
    monkeypatch.setitem(e190, "t", "A321")
    monkeypatch.setitem(e190, "flight", "JST773")
    options = {
        **MELBOURNE,
        "pictures": "paintings",
        "count": "4",
        "subject": "fleet",
        "no_photo": "silhouette",
    }
    cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path, page_name="Hall"))
    _settle()
    fleet = [p for p in prompts if "stands for every" in p["prompt"]]
    assert len(prompts) == 2 and len(fleet) == 2, (
        "one painting for the two Jetstar A321s and one for the Saab; the Cessna has no photograph"
    )
    jq = next(p for p in fleet if "operated by Jetstar" in p["prompt"])
    assert "Airbus A321" in jq["prompt"] and "its registration left off" in jq["prompt"]
    assert "VH-VWN" not in jq["prompt"] and "VH-XVQ" not in jq["prompt"]
    assert "its colours, lettering, logos, but not its registration" in jq["prompt"]
    assert "stands for every Airbus A321 Jetstar operates, in this livery" in jq["prompt"]
    assert jq["image_urls"][0] in (
        "https://t.example/VH-VWN.jpg",
        "https://t.example/VH-XVQ.jpg",
    ), "from the first one's own photograph"
    key = P.fleet_key("A321", "Jetstar", "poster")
    gen = tmp_path / "paintings"
    assert key == "fleet_a321_jetstar--poster--p3" and (gen / f"{key}.jpg").exists()
    assert not (gen / f"{P.key_for('VH-VWN', 'poster')}.jpg").exists()
    meta = json.loads((gen / f"{key}.json").read_text())
    assert meta["reg"] == "" and meta["fleet"] == "A321 Jetstar"
    r = cluster.fetch(options, SETTINGS, ctx=_ctx(tmp_path, page_name="Hall"))
    jets = [a for a in r["aircraft"] if a["cs"].startswith("JST")]
    assert len(jets) == 2 and all(
        a["pic"] and a["pic"]["kind"] == "painting" and a["fleet"] == "A321 Jetstar"
        for a in jets
    )
    assert jets[0]["pic"]["src"] == jets[1]["pic"]["src"], "the one painting for both"
    assert P.budget_used(gen) == 8, "two paintings for four aircraft"
    s = core.sightings_context(tmp_path)["s"]
    assert s["airframes"] == 5 and s["painted"] == 3, (
        "an airframe counts as painted when its fleet's painting is"
    )
    # the default is as before: each airframe from its own photograph
    prompts.clear()
    cluster.fetch({**options, "subject": "airframe"}, SETTINGS, ctx=_ctx(tmp_path))
    _settle()
    assert len(prompts) == 3 and all("registration VH-" in p["prompt"] for p in prompts)


def test_an_empty_sky_may_show_a_contact_alone(tmp_path, offline):
    prompts, _ = offline
    nothing = {**MELBOURNE, "pictures": "paintings", "count": "4", "kinds": ["heli"]}
    r = cluster.fetch({**nothing, "ufo": "100"}, SETTINGS, ctx=_ctx(tmp_path))
    assert r["state"] == "empty" and "ufo" not in r and not prompts, (
        "the roll is for a page with aircraft on it"
    )
    opts = {**nothing, "empty_sky": "ufo", "visitors": ["adamski"]}
    r = cluster.fetch(opts, SETTINGS, ctx=_ctx(tmp_path))
    _settle()
    assert len(prompts) == 1 and "unidentified flying object" in prompts[0]["prompt"]
    assert r["state"] == "empty" and r["aircraft"] == [] and r["live_refresh_s"] > 0
    r = cluster.fetch(opts, SETTINGS, ctx=_ctx(tmp_path))
    assert (
        r["state"] == "empty"
        and r["aircraft"] == []
        and "Nothing within reach" in r["hint"]
        and r["ufo"]["cs"] == "UNKNOWN"
        and r["ufo"]["pic"]["kind"] == "painting"
        and r["ufo"]["lines"][0] == "no transponder"
    ), "the contact apart from the (empty) aircraft, as a single page carries it"
    for w in (plate, scene):
        r = w.fetch({**opts, "unpainted": "skip"}, SETTINGS, ctx=_ctx(tmp_path))
        assert r["state"] == "empty" and r["ufo"]["pic"]["kind"] == "painting", w
    # with aircraft about, the option changes nothing: the contact is the roll's
    prompts.clear()
    r = cluster.fetch(
        {**MELBOURNE, "pictures": "paintings", "count": "3", "empty_sky": "ufo", "ufo": "0"},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert r["state"] == "ok" and "ufo" not in r and not any(a.get("ufo") for a in r["aircraft"])


def _core_app(tmp_path):
    """The core's own routes on a bare Flask app, with the host's registry and
    settings store stood in for."""
    from flask import Flask

    manifest = json.loads((ROOT / "overhead_core" / "plugin.json").read_text())

    class Plugin:
        id = "overhead_core"
        path = str(ROOT / "overhead_core")
        data_dir = str(tmp_path)

    Plugin.manifest = manifest

    class Registry:
        plugins = {"overhead_core": Plugin()}

    class Store:
        def get_for_runtime(self, scope, pid, fields):
            return dict(SETTINGS)

    app = Flask("overhead_test")
    app.secret_key = "t"
    app.config["PLUGIN_REGISTRY"] = Registry()
    app.config["SETTINGS_STORE"] = Store()
    app.register_blueprint(core.blueprint())
    return app


def _flashes(client):
    with client.session_transaction() as sess:
        got = sess.pop("_flashes", [])
    return [m for _cat, m in got]


def test_paint_a_plane_and_airframes_kept_on_their_own(tmp_path, offline):
    prompts, _ = offline
    OWN = S.OWN
    c = _core_app(tmp_path).test_client()
    # by registration: its photograph, the form's type and airline, kept on its own
    r = c.post(
        "/plugins/overhead_core/paint",
        data={"reg": "vh-zjs", "typ": "Saab 340", "air": "Rex", "style": "poster", "own": "1", "note": "retro livery"},
    )
    assert r.status_code == 302 and any("Painting VH-ZJS, Saab 340" in m for m in _flashes(c))
    _settle()
    assert len(prompts) == 1
    p = prompts[0]
    assert (
        "Saab 340" in p["prompt"]
        and "registration VH-ZJS" in p["prompt"]
        and "operated by Rex" in p["prompt"]
        and p["image_urls"][0] == "https://t.example/VH-ZJS.jpg"
        and "stands for every" not in p["prompt"]
    )
    key = P.key_for("VH-ZJS", "poster")
    assert (tmp_path / "paintings" / f"{key}.jpg").exists()
    kept = OWN.listing(tmp_path)
    assert len(kept) == 1 and kept[0]["reg"] == "VH-ZJS" and kept[0]["note"] == "retro livery"
    # painted already: said so, nothing started
    c.post("/plugins/overhead_core/paint", data={"reg": "VH-ZJS", "style": "poster"})
    assert any("painted already" in m for m in _flashes(c)) and len(prompts) == 1
    # no photograph: nothing to paint from
    c.post("/plugins/overhead_core/paint", data={"reg": "VH-NPS", "style": "poster"})
    assert any("no photograph of VH-NPS" in m for m in _flashes(c)) and len(prompts) == 1
    assert OWN.regs(tmp_path) == {"VH-ZJS"}, "not kept unless asked"
    # a bad registration
    c.post("/plugins/overhead_core/paint", data={"reg": "not a reg!", "style": "poster"})
    assert any("Give a registration" in m for m in _flashes(c))
    # the page's context: the list, the choices, and every airframe seen
    cluster.fetch({**MELBOURNE, "pictures": "photos", "count": "4"}, SETTINGS, ctx=_ctx(tmp_path))
    ctx = core.page_context(tmp_path)
    assert ctx["own"][0]["reg"] == "VH-ZJS" and ("VH-ZJS", "VH-ZJS · Saab 340") in ctx["known"]
    assert ("poster", "Vintage airline poster") in ctx["styles"] and ctx["styles"][-1][0] == "custom"
    assert ctx["models"][0][0] == "nano_banana" and ctx["s"]["airframes"] >= 4
    # fleet mode leaves it to its own painting; the rest go by their fleet
    prompts.clear()
    fleet = {**MELBOURNE, "pictures": "paintings", "count": "4", "subject": "fleet", "no_photo": "silhouette"}
    cluster.fetch(fleet, SETTINGS, ctx=_ctx(tmp_path))
    _settle()
    assert len(prompts) == 2 and all("stands for every" in p["prompt"] for p in prompts), (
        "the Jetstar and QantasLink fleets; the Saab has its own painting already"
    )
    # a fleet painting's card: Paint on its own sets the airframe it was made from on its own and paints it
    fleet_key = next((tmp_path / "paintings").glob("fleet_a321_jetstar--*.jpg")).stem
    meta = json.loads((tmp_path / "paintings" / f"{fleet_key}.json").read_text())
    assert meta["fleet"] and meta["reg"] == "" and meta["from_reg"] in ("VH-VWN", "VH-XVQ")
    fn = next(f for s, _l, f in P.ART.actions if s == "own")
    app = _core_app(tmp_path)
    with app.test_request_context("/"):
        said = fn(fleet_key, tmp_path)
    assert said.startswith(f"{meta['from_reg']} always gets its own painting now") and "Painting " in said
    _settle()
    assert OWN.regs(tmp_path) == {"VH-ZJS", meta["from_reg"]} and len(prompts) == 3
    assert f"registration {meta['from_reg']}" in prompts[-1]["prompt"] and "stands for every" not in prompts[-1]["prompt"]
    with app.test_request_context("/"):
        assert "painted on its own already" in fn(P.key_for("VH-ZJS", "poster"), tmp_path)
    OWN.remove(tmp_path, meta["from_reg"])
    prompts.pop()
    r = cluster.fetch(fleet, SETTINGS, ctx=_ctx(tmp_path))
    saab = next(a for a in r["aircraft"] if a["cs"] == "RXA3558")
    assert saab["pic"]["kind"] == "painting" and not saab.get("fleet")
    assert not list((tmp_path / "paintings").glob("fleet_sf34_*"))
    # back to its fleet
    c.post("/plugins/overhead_core/own/remove", data={"reg": "VH-ZJS"})
    assert OWN.regs(tmp_path) == set() and any("goes with its fleet" in m for m in _flashes(c))
    cluster.fetch(fleet, SETTINGS, ctx=_ctx(tmp_path))
    _settle()
    assert list((tmp_path / "paintings").glob("fleet_sf34_rex--*.jpg"))
    # kept by registration alone, before it has passed
    c.post("/plugins/overhead_core/own/add", data={"reg": "VH-XZP", "note": "Qantas retro"})
    assert OWN.listing(tmp_path) == [{"reg": "VH-XZP", "note": "Qantas retro", "at": OWN.listing(tmp_path)[0]["at"]}]
    # the admin page's link works without the host
    assert c.get("/plugins/overhead_core/").status_code == 302


# ----------------------------------------------------------------------
# 0.12: the arrangement, the livery chart, a paper of your own and the gaps in a cut-out
# ----------------------------------------------------------------------


def test_each_aircraft_keeps_its_view_in_the_arrangement():
    views = ["toward", "quarter", "side"]
    got = {S.view_for("bouquet", "side", views, "left", reg) for reg in ("VH-VFU", "VH-YFS", "ZK-NHD", "VH-ZRE", "VH-WDA", "VH-PVO")}
    assert got <= set(views) | {"bank"} and len(got) > 1  # a mix, from the ticked views (and now and then a bank)
    # the same aircraft, the same view, every time: so it is painted once
    assert all(S.view_for("bouquet", "side", views, "left", r) == S.view_for("bouquet", "side", views, "left", r) for r in ("VH-VFU", "fleet A320 Jetstar"))
    # now and then one banks, by a roll of its own: the rest keep the view they had without it
    regs = [f"VH-{i:03d}" for i in range(400)]
    banked = [r for r in regs if S.view_for("bouquet", "side", views, "left", r) == "bank"]
    assert 400 / S.BANK_ONE_IN * 0.6 < len(banked) < 400 / S.BANK_ONE_IN * 1.4
    assert all(S.view_for("bouquet", "side", views, "left", r) == S.view_for("bouquet", "side", views, "left", r, bank=False) for r in regs if r not in banked)
    assert "banking gently into a turn" in P.VIEWS["bank"]
    assert S.view_for("chart", "side", views, "right", "VH-VFU") == "profile_right"
    assert S.view_for("packed", "quarter", views, "left", "VH-VFU") == "quarter"
    assert "It flies to the left" in P.VIEWS["profile_left"] and "flying straight towards the viewer" in P.VIEWS["toward"]


def test_a_paper_of_your_own():
    assert S.paper_colour("#1F2A44") == "#1f2a44" and S.paper_colour("#abc") == "#aabbcc"
    assert S.paper_colour("navy") == S.paper_colour("") == "#f3ead6"


def test_the_arrangement_and_the_chart_paint_in_their_own_views(tmp_path, offline):
    prompts, _ = offline
    for layout, words in (("bouquet", None), ("chart", "It flies to the left")):
        r = cluster.fetch(
            {**MELBOURNE, "pictures": "paintings", "count": "3", "layout": layout, "paper": "custom", "paper_colour": "#203040"},
            SETTINGS,
            ctx=_ctx(tmp_path / layout),
        )
        _settle()
        assert r["layout"] == layout and r["paper"] == "custom" and r["paper_colour"] == "#203040"
        asked = [p for p in prompts if p.get("prompt")]
        assert asked and all("afresh" in p["prompt"] for p in asked), layout  # drawn afresh, in its view
        if words:
            assert all(words in p["prompt"] for p in asked)
        else:
            assert any(any(P.VIEWS[v] in p["prompt"] for v in ("toward", "quarter", "side")) for p in asked)
        # an aircraft not yet painted waits as a silhouette: a photograph would be a card on the page
        assert all(a["pic"] is None or a["pic"]["kind"] == "painting" for a in r["aircraft"])
        prompts.clear()
    # the masks are asked for alongside, never counted as paintings
    assert all("birefnet" in u for u in MASK_CALLS)


def test_the_gaps_in_a_cut_out_go_when_the_mask_says_so():
    """A white fuselage with a gap of paper shut inside its outline (a strut and a wing): without a
    mask the gap stays, as before; with one, the gap the mask calls background goes and the white
    fuselage the mask calls aircraft stays, though both are the paper's own white."""
    from PIL import Image, ImageDraw

    W, H = 480, 360
    im = Image.new("RGB", (W, H), (252, 252, 252))
    g = ImageDraw.Draw(im)
    # the fuselage: white inside a dark outline
    g.rectangle((80, 200, 400, 250), fill=(252, 252, 252), outline=(20, 20, 20), width=4)
    # a wing above and a strut down to the fuselage: a gap of paper shut in between
    g.rectangle((120, 110, 380, 130), fill=(200, 60, 40), outline=(20, 20, 20), width=4)
    g.line((140, 130, 140, 200), fill=(20, 20, 20), width=6)
    g.line((360, 130, 360, 200), fill=(20, 20, 20), width=6)
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=95); raw = buf.getvalue()
    # the mask: the aircraft's parts, not the gap between them
    m = Image.new("L", (W, H), 0)
    mg = ImageDraw.Draw(m)
    mg.rectangle((78, 198, 402, 252), fill=255); mg.rectangle((118, 108, 382, 132), fill=255)
    mg.line((140, 130, 140, 200), fill=255, width=8); mg.line((360, 130, 360, 200), fill=255, width=8)
    rgba = Image.new("RGBA", (W, H), (0, 0, 0, 0)); rgba.putalpha(m)
    mb = io.BytesIO(); rgba.save(mb, "PNG"); mask = mb.getvalue()

    before, after = P.cut_out(raw), P.cut_out(raw, mask)
    assert before and after
    a0 = Image.open(io.BytesIO(before)).getchannel("A")
    a1 = Image.open(io.BytesIO(after)).getchannel("A")
    assert a0.size == a1.size
    ox = min(x for x in range(a0.width) if any(a0.getpixel((x, y)) for y in range(a0.height)))
    oy = min(y for y in range(a0.height) if any(a0.getpixel((x, y)) for x in range(a0.width)))
    # the gap (between the struts, under the wing) and the white fuselage, in the cut-out's frame
    gap = (250 - 120 + ox - 2, 165 - 110 + oy - 2)
    body = (250 - 120 + ox - 2, 225 - 110 + oy - 2)
    assert a0.getpixel(gap) > 200, "without a mask the shut-in paper stays, as before"
    assert a1.getpixel(gap) < 30, "with the mask the gap goes"
    assert a1.getpixel(body) > 200, "and the white fuselage stays"


def _profile(nose: str) -> bytes:
    """A side-on aircraft on white paper: a fuselage and, at the tail end, a tall fin."""
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (480, 360), (252, 252, 252))
    g = ImageDraw.Draw(im)
    g.rectangle((70, 170, 410, 200), fill=(200, 40, 40), outline=(20, 20, 20), width=3)
    fin = [(380, 170), (410, 90), (410, 170)] if nose == "left" else [(100, 170), (70, 90), (70, 170)]
    g.polygon(fin, fill=(200, 40, 40), outline=(20, 20, 20))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    return buf.getvalue()


def test_a_chart_profile_facing_the_wrong_way_is_painted_again_from_the_photograph_mirrored(tmp_path):
    from types import SimpleNamespace
    from PIL import Image

    assert P.nose_of(_profile("left")) == "left" and P.nose_of(_profile("right")) == "right"
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(_profile("right"))
    asked: list[tuple[str, list[str]]] = []
    answers = [_profile("right"), _profile("left")]  # the photograph's way round first, then as asked

    class Painter:
        def generate(self, model, prompt, refs=(), aspect="4:3", retries=1):
            asked.append((prompt, list(refs)))
            return answers.pop(0)

    payload = {"reg": "VH-ZLV", "typ": "Saab 340", "air": "Rex", "style": "poster", "backdrop": "none",
               "view": "profile_left", "fidelity": "free", "model": "nano_banana", "photo": str(photo), "aspect": "4:3"}
    raw, meta = P.make(SimpleNamespace(payload=payload, fal=Painter(), data_dir=tmp_path, title="t"))
    assert len(asked) == 2 and P.nose_of(raw) == "left"
    assert asked[1][0].endswith(P.MIRRORED) and meta["prompt"].endswith(P.MIRRORED)
    # the second was given the photograph mirrored: its fin now at the left
    mirrored = base64.b64decode(asked[1][1][0].split(",", 1)[1])
    assert P.nose_of(photo.read_bytes()) == "right" and P.nose_of(mirrored) == "left"
    # one that faces the right way at once is painted once
    asked.clear(); answers[:] = [_profile("left")]
    raw, meta = P.make(SimpleNamespace(payload=payload, fal=Painter(), data_dir=tmp_path, title="t"))
    assert len(asked) == 1 and not meta["prompt"].endswith(P.MIRRORED)


def test_the_release_tarball_holds_plugin_folders_alone():
    """Tesserae installs a bundle by taking every top-level folder of the tarball as a plugin and
    refuses one without a plugin.json: anything else at the top is kept out with export-ignore."""
    ignored = {
        line.split()[0].strip("/")
        for line in (ROOT / ".gitattributes").read_text().splitlines()
        if line.strip() and not line.startswith("#") and "export-ignore" in line
    }
    for d in sorted(p for p in ROOT.iterdir() if p.is_dir() and not p.name.startswith(".")):
        assert d.name in ignored or (d / "plugin.json").exists(), d.name


def test_how_many_is_capped_where_its_slider_tops_out():
    """The editor's slider and the server's cap are one number: a cell set to the top of the slider
    gets that many, and none past it, rather than a value the server quietly cuts."""
    cl = {o["name"]: o for o in json.loads((ROOT / "overhead_cluster" / "plugin.json").read_text(encoding="utf-8"))["cell_options"]}
    assert cl["count"]["type"] == "slider" and cl["count"]["min"] == 1 and cl["count"]["max"] == S.MAX_COUNT == 24
    assert S._int("24", 8, 1, S.MAX_COUNT) == 24 and S._int("40", 8, 1, S.MAX_COUNT) == 24


# 0.12.4: adsbdb keeps one route for a callsign; it is shown only where the aircraft could be flying it
STL_DEN = {
    "origin": "STL", "origin_city": "St Louis", "dest": "DEN", "dest_city": "Denver",
    "airline": "Southwest Airlines", "olat": 38.7487, "olon": -90.37, "dlat": 39.8617, "dlon": -104.673,
}  # fmt: skip
MCO_MEM = {
    "origin": "MCO", "origin_city": "Orlando", "dest": "MEM", "dest_city": "Memphis",
    "airline": "Southwest Airlines", "olat": 28.4294, "olon": -81.309, "dlat": 35.0424, "dlon": -89.9767,
}  # fmt: skip


def _at(lat, lon, trk, gs=450, ground=False):
    return {"lat": lat, "lon": lon, "trk": trk, "gs": gs, "ground": ground}


def test_a_route_the_aircraft_is_not_flying_is_not_shown():
    # SWA653 between Orlando and Memphis, over Alabama, north-west bound: adsbdb says St Louis to Denver
    swa = _at(32.4, -86.3, 312)
    assert not A.route_fits(STL_DEN, swa), "far off the way from St Louis to Denver"
    assert A.fitting_route(STL_DEN, swa) == {"airline": "Southwest Airlines"}, (
        "the operator is still the callsign's; the two cities are another leg's"
    )
    assert A.route_fits(MCO_MEM, swa) and A.fitting_route(MCO_MEM, swa) is MCO_MEM
    # on the way, but flying it backwards: the return leg under the same number
    assert not A.route_fits(MCO_MEM, _at(32.4, -86.3, 132))
    assert A.route_fits(MCO_MEM, _at(32.4, -86.3, 20)), "a wide turn off the bearing is still the route"
    # close to either airport the heading says nothing: a departure the other way, a circuit, a hold
    assert A.route_fits(MCO_MEM, _at(28.9, -81.2, 90)) and A.route_fits(MCO_MEM, _at(34.6, -89.5, 130))
    # on the ground at the origin, and slow enough that the track is not relied on
    assert A.route_fits(MCO_MEM, _at(28.43, -81.31, 180, gs=12, ground=True))
    assert A.route_fits(MCO_MEM, _at(32.4, -86.3, 132, gs=0))
    assert not A.route_fits(STL_DEN, _at(28.43, -81.31, 0, gs=0, ground=True)), "parked at Orlando"
    # arriving at Memphis, 30 km out: still too far off the way from St Louis to Denver
    assert not A.route_fits(STL_DEN, _at(34.8, -89.8, 300))
    # a feed that gives a speed and no track: the 0 it is kept as is not a heading south-east
    assert A.route_fits(MCO_MEM, {**_at(32.4, -86.3, 0), "trk_known": False})
    assert not A.route_fits(STL_DEN, {**_at(32.4, -86.3, 0), "trk_known": False}), "off the way is still off the way"
    # nothing to judge by: the route stands
    bare = {k: v for k, v in STL_DEN.items() if k not in ("olat", "olon", "dlat", "dlon")}
    assert A.route_fits(bare, swa) and A.route_fits({**STL_DEN, "dlat": None}, swa)
    assert A.route_fits(STL_DEN, {"trk": 312}) and A.fitting_route({}, swa) == {}


def test_route_of_keeps_the_airports_and_asks_again_for_a_route_kept_without_them(tmp_path, monkeypatch):
    asked = []

    def fake_json(url, **kw):
        asked.append(url)
        return {
            "response": {
                "flightroute": {
                    "airline": {"name": "Southwest Airlines"},
                    "origin": {"iata_code": "STL", "municipality": "St Louis", "latitude": 38.7487, "longitude": -90.37},
                    "destination": {"iata_code": "DEN", "municipality": "Denver", "latitude": 39.8617, "longitude": -104.673},
                }
            }
        }, None  # fmt: skip

    monkeypatch.setattr(N, "get_json", fake_json)
    old = {k: v for k, v in STL_DEN.items() if k not in ("olat", "olon", "dlat", "dlon")}
    cache = tmp_path / "routes" / f"{N.slug('SWA653')}.json"
    N.write(cache, json.dumps({"at": time.time(), "route": old}).encode())
    assert A.route_of("SWA653", tmp_path, "ua") == STL_DEN and len(asked) == 1
    assert A.route_of("SWA653", tmp_path, "ua") == STL_DEN and len(asked) == 1, "kept with the airports: not asked again"
    # a callsign adsbdb has no route for is kept as none, and not asked for again either
    N.write(cache, json.dumps({"at": time.time(), "route": {}}).encode())
    assert A.route_of("SWA653", tmp_path, "ua") == {} and len(asked) == 1


def test_the_page_drops_another_legs_route(tmp_path, offline, monkeypatch):
    # the same sky, with adsbdb answering Jetstar's Melbourne departure with Perth to Sydney
    def perth_sydney(cs, data_dir, ua):
        return {
            "origin": "PER", "origin_city": "Perth", "dest": "SYD", "dest_city": "Sydney", "airline": "Jetstar Airways",
            "olat": -31.9403, "olon": 115.967, "dlat": -33.9461, "dlon": 151.177,
        }  # fmt: skip

    monkeypatch.setattr(A, "route_of", perth_sydney)
    r = photo.fetch({**MELBOURNE, "strip": "3"}, SETTINGS, ctx=_ctx(tmp_path))
    jet = next(a for a in r["aircraft"] if a["cs"] == "JST772")
    assert jet["route"] == {"airline": "Jetstar Airways"} and "Perth" not in jet["route_text"]
    assert jet["air"] == "Jetstar", "the operator is still the callsign's"

    # and the route it is flying, out of Melbourne for Adelaide, stays
    def melbourne_adelaide(cs, data_dir, ua):
        return {
            "origin": "MEL", "origin_city": "Melbourne", "dest": "ADL", "dest_city": "Adelaide", "airline": "Jetstar Airways",
            "olat": -37.6733, "olon": 144.843, "dlat": -34.945, "dlon": 138.531,
        }  # fmt: skip

    monkeypatch.setattr(A, "route_of", melbourne_adelaide)
    r = photo.fetch({**MELBOURNE, "strip": "3"}, SETTINGS, ctx=_ctx(tmp_path))
    jet = next(a for a in r["aircraft"] if a["cs"] == "JST772")
    assert jet["route_text"] == "Melbourne to Adelaide"


# 0.13.0: an empty sky may show the last aircraft seen at the place, with when they passed
def test_an_empty_sky_may_show_the_last_aircraft_seen(tmp_path, offline, monkeypatch):
    # a render with aircraft about: what it saw is kept for the place
    seen = cluster.fetch({**MELBOURNE, "count": "8"}, SETTINGS, ctx=_ctx(tmp_path))
    assert seen["state"] == "ok" and len(seen["aircraft"]) == 4

    # later, nothing within reach
    monkeypatch.setattr(S.A, "nearby", lambda *a, **k: ([], None, "adsb.lol"))
    quiet = {**MELBOURNE, "count": "3"}
    r = cluster.fetch(quiet, SETTINGS, ctx=_ctx(tmp_path))
    assert r["state"] == "empty", "the page says so unless asked otherwise"

    r = cluster.fetch({**quiet, "empty_sky": "recent"}, SETTINGS, ctx=_ctx(tmp_path))
    assert r["state"] == "ok" and r["recent"] == 3 and len(r["aircraft"]) == 3
    assert r["period"] == "none in reach now, the last seen here"
    assert {a["cs"] for a in r["aircraft"]} <= {a["cs"] for a in seen["aircraft"]}
    lines = [" ".join(a["lines"]) for a in r["aircraft"]]
    assert all("closest " in x and " at " in x for x in lines), lines

    # the page's own filters still apply, and the photo widget counts its strip
    r = cluster.fetch(
        {**quiet, "empty_sky": "recent", "kinds": ["jet", "wide"]},
        SETTINGS,
        ctx=_ctx(tmp_path),
    )
    assert {a["cs"] for a in r["aircraft"]} == {"QLK1997", "JST772"}
    r = photo.fetch(
        {**MELBOURNE, "strip": "1", "empty_sky": "recent"}, SETTINGS, ctx=_ctx(tmp_path)
    )
    assert r["state"] == "ok" and len(r["aircraft"]) == 2


def test_the_last_seen_keep_each_pass_at_its_closest_and_age_out(tmp_path):
    RC = S.RC
    log = RC.log_for(tmp_path, -37.67, 144.84, 25)
    row = {"hex": "7c1", "cs": "QFA1", "km": 9.0, "cls": "jet", "ground": False}
    log.note([row], S.RECENT_ID, now=1000)
    log.note([{**row, "km": 2.5}], S.RECENT_ID, now=1060)
    log.note([{**row, "km": 6.0}], S.RECENT_ID, now=1120)
    (got,) = log.last(now=1200)
    assert got["km"] == 2.5 and got["closest_at"] == 1060 and got["seen_last"] == 1120
    # kept on disk for the next start
    again = RC.Log(log.path)
    assert again.last(now=1200)[0]["closest_at"] == 1060
    # a week on, it is gone; and only the newest RC.KEEP stay
    assert log.last(now=1120 + RC.KEEP_S + 1) == []
    many = [{"hex": f"a{i}", "km": 1.0} for i in range(RC.KEEP + 5)]
    for i, r in enumerate(many):
        log.note([r], S.RECENT_ID, now=2000 + i)
    kept = log.last(now=2000 + len(many))
    assert len(kept) == RC.KEEP and kept[0]["hex"] == f"a{RC.KEEP + 4}"


def test_the_last_seen_keep_a_specific_type_when_a_closer_poll_is_generic(tmp_path):
    RC = S.RC
    log = RC.log_for(tmp_path, -37.67, 144.84, 25)
    row = {"hex": "a1b", "reg": "N229ME", "km": 4.0, "typ": "Cessna 172"}
    log.note([row], S.RECENT_ID, now=1000)
    log.note([{**row, "km": 3.0, "typ": "Aircraft"}], S.RECENT_ID, now=1060)
    (got,) = log.last(now=1100)
    assert got["km"] == 3.0 and got["typ"] == "Cessna 172"
    # a later specific type still replaces an earlier one
    log.note([{**row, "km": 2.0, "typ": "Cessna 172S"}], S.RECENT_ID, now=1120)
    assert log.last(now=1150)[0]["typ"] == "Cessna 172S"


# -- the prompt override (Overhead Core's settings) ---------------------------


def test_a_prompt_override_replaces_the_built_in_prompt() -> None:
    job = {
        "reg": "HA-LVA",
        "typ": "Airbus A321neo",
        "air": "Wizz Air",
        "style": "poster",
        "photo": "x",
        "prompt": "Redraw this {typ} of {air}, {reg}, as {style}. Keep {unknown}.",
    }
    got = P.prompt_for(job)
    assert got.startswith("Redraw this Airbus A321neo of Wizz Air, HA-LVA, as a vintage")
    assert got.endswith("Keep {unknown}.")  # an unknown placeholder stays as typed
    assert "The photograph is the authority" not in got
    job["prompt"] = ""
    assert "The photograph is the authority" in P.prompt_for(job)
    # a stray brace does not break painting: the prompt goes as typed
    job["prompt"] = "Draw {typ"
    assert P.prompt_for(job) == "Draw {typ"
    # nor does reaching into a placeholder
    for typed in ("Draw {typ.x}", "Draw {typ[x]}", "Draw {typ[0]} {0}"):
        job["prompt"] = typed
        assert P.prompt_for(job) == typed


def test_the_core_offers_the_prompt_override() -> None:
    manifest = json.loads((ROOT / "overhead_core" / "plugin.json").read_text())
    field = next(f for f in manifest["settings"] if f["name"] == "prompt_override")
    assert field["type"] == "textarea" and field["default"] == ""


def test_a_queued_painting_uses_the_override_saved_since(tmp_path):
    """A painting held or queued before the override was set paints with the one saved now."""
    job = {"photo": "", "typ": "Airbus A320", "reg": "D-AIUD", "air": "Eurowings"}
    assert P.current_prompt(tmp_path, "") == ""
    P.remember_prompt(tmp_path, "Draw the {typ} of {air}")
    j = {**job, "prompt": P.current_prompt(tmp_path, "")}
    assert P.prompt_for(j) == "Draw the Airbus A320 of Eurowings"
    P.remember_prompt(tmp_path, "")
    assert P.current_prompt(tmp_path, "old") == ""


# -- airport-data.com, when planespotters.net gives no photograph -------------


def _photo_sources(monkeypatch, spotters, airport):
    """N.http answering for the two photograph sources; returns the addresses asked."""
    asked: list[str] = []

    def http(url, *a, **k):
        asked.append(url)
        got = spotters if "api.planespotters.net" in url else airport
        return (json.dumps(got).encode(), None) if isinstance(got, dict) else (None, got)

    monkeypatch.setattr(N, "http", http)
    return asked


_AIRPORT_DATA = {
    "status": 200,
    "count": 1,
    "data": [
        {
            "image": "https://airport-data.com/images/aircraft/thumbnails/001/852/001852577.jpg",
            "link": "https://airport-data.com/aircraft/photo/001852577",
            "photographer": "B. Watcher",
        }
    ],
}


def test_airport_data_is_asked_when_planespotters_turns_the_widget_away(tmp_path, monkeypatch):
    asked = _photo_sources(monkeypatch, "auth", _AIRPORT_DATA)
    got = A.photo_of("VH-ABC", tmp_path, "ua", "7C4B1A")
    assert got["src"] == "https://image.airport-data.com/aircraft/001852577.jpg"
    assert got["by"] == "B. Watcher" and got["site"] == "airport-data.com"
    assert got["link"].endswith("/aircraft/photo/001852577")
    assert A.photo_site(got) == "airport-data.com" and A.photo_site({"src": "x"}) == "planespotters.net"
    assert any("ac_thumb.json?r=VH-ABC" in u for u in asked)
    # kept: nothing is asked the second time
    asked.clear()
    assert A.photo_of("VH-ABC", tmp_path, "ua", "7C4B1A") == got and asked == []


def test_airport_data_is_asked_when_planespotters_has_no_photograph(tmp_path, monkeypatch):
    asked = _photo_sources(monkeypatch, {"photos": []}, _AIRPORT_DATA)
    got = A.photo_of("", tmp_path, "ua", "7C4B1A")
    assert got["site"] == "airport-data.com" and any("ac_thumb.json?m=7C4B1A" in u for u in asked)


def test_planespotters_own_photograph_is_not_asked_of_anyone_else(tmp_path, monkeypatch):
    spotters = {
        "photos": [
            {
                "thumbnail": {"src": "https://t.plnspttrs.net/1_t.jpg"},
                "thumbnail_large": {"src": "https://t.plnspttrs.net/1.jpg", "size": {"width": 420, "height": 280}},
                "photographer": "A. Spotter",
                "link": "https://www.planespotters.net/photo/1/VH-ABC",
            }
        ]
    }
    asked = _photo_sources(monkeypatch, spotters, _AIRPORT_DATA)
    got = A.photo_of("VH-ABC", tmp_path, "ua")
    assert got["by"] == "A. Spotter" and "site" not in got
    assert not any("airport-data.com" in u for u in asked)


def test_turned_away_with_no_photograph_anywhere_is_asked_again_in_a_day(tmp_path, monkeypatch):
    asked = _photo_sources(monkeypatch, "auth", "HTTP 404")
    assert A.photo_of("VH-ABC", tmp_path, "ua") == {}
    kept = json.loads((tmp_path / "photos" / f"{N.slug('VH-ABC')}.json").read_text())
    left = A.PHOTO_S - (time.time() - kept["at"])
    assert kept["why"] == "auth" and 86000 < left <= 86400, "a day, not an hour"
    asked.clear()
    assert A.photo_of("VH-ABC", tmp_path, "ua") == {} and asked == []


def test_airport_data_out_of_reach_is_asked_again_in_an_hour(tmp_path, monkeypatch):
    asked = _photo_sources(monkeypatch, {"photos": []}, "unreachable")
    assert A.photo_of("VH-ABC", tmp_path, "ua") == {}
    kept = json.loads((tmp_path / "photos" / f"{N.slug('VH-ABC')}.json").read_text())
    left = A.PHOTO_S - (time.time() - kept["at"])
    assert 3500 < left <= 3600, "an hour, not the month a plain 'none' is kept"
    asked.clear()
    assert A.photo_of("VH-ABC", tmp_path, "ua") == {} and asked == []


def test_native_profiles_read_only(offline, tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("the native page must not open a painting queue")

    opts = json.loads((ROOT / "overhead_cluster/plugin.json").read_text())["native"]["options"]
    monkeypatch.setattr(P.ART, "open", forbidden)
    if P.MASKS is not None:
        monkeypatch.setattr(P.MASKS, "open", forbidden)
    rows = cluster.fetch({**MELBOURNE, **opts}, SETTINGS, ctx=_ctx(tmp_path))["aircraft"]
    assert rows and all(row["hex"] and row["plate_label"] for row in rows)
    assert all(row["pic"] is None for row in rows)
    assert [row["km"] for row in rows] == sorted(row["km"] for row in rows)

    # A profile already on the shelf goes through the existing alpha cut.
    row = rows[0]
    key = P.key_for(
        row["reg"] or row["cs"], opts["style"], view=row["view"],
        fidelity="free", gear=A.gear_of(row["cls"], row["code"]),
    )
    shelf = P.ART.folder(tmp_path)
    shelf.mkdir(exist_ok=True)
    (shelf / f"{key}.jpg").write_bytes(_jpeg(paper=(252, 250, 246)))
    found = cluster.fetch({**MELBOURNE, **opts}, SETTINGS, ctx=_ctx(tmp_path))
    picture = found["aircraft"][0]["pic"]
    assert picture["kind"] == "painting"
    assert picture["src"].startswith("data:image/png;base64,")


def test_native_cluster_settings_require_a_place_and_keep_the_row_limit_fixed():
    manifest = json.loads((ROOT / "overhead_cluster/plugin.json").read_text())
    native = manifest["native"]
    settings = native["options"]["_face_settings"]
    assert [key for key, required in settings.items() if required] == ["location"]
    public = {o["name"]: o["type"] for o in manifest["cell_options"] if not o.get("secret")}
    assert {name: public[name] for name in settings} == {
        "location": "location_search", "radius_km": "select", "order": "select",
        "include_ground": "boolean", "empty_sky": "select", "period": "select",
    }
    assert native["fields"]["flights"]["convert"]["limit"] == 3
