import pytest
from fastapi.testclient import TestClient

from partner_bot.api import create_app


@pytest.fixture
def api(cfg, repo):
    return TestClient(create_app(cfg, repo))


def body(**kw):
    d = {"service": "diag", "date": "2026-12-07", "time": "19:00", "name": "Андрей", "phone": "+375291234567", "car": "VW Passat 2012"}
    d.update(kw)
    return d


def test_health_and_config(api, raw):
    assert api.get("/api/health").json()["ok"]
    assert api.get("/api/config").json() == raw


def test_slots_and_days(api):
    r = api.get("/api/slots", params={"service": "diag", "date": "2026-12-07"}).json()
    assert r["slots"][0] == {"time": "13:00", "post": "p1"}
    days = api.get("/api/days", params={"service": "body"}).json()["days"]
    assert len(days) == 7 and days[6]["free"] == 0  # воскресенье: кузовной пост выходной
    assert api.get("/api/slots", params={"service": "nope", "date": "2026-12-07"}).status_code == 404


def test_book_until_posts_are_full(api):
    r1 = api.post("/api/bookings", json=body())
    assert r1.status_code == 201 and r1.json()["post"] == "p1"
    r2 = api.post("/api/bookings", json=body(name="Ольга"))
    assert r2.json()["post"] == "p2"
    assert api.post("/api/bookings", json=body(name="Игорь")).status_code == 409
    times = [s["time"] for s in api.get("/api/slots", params={"service": "diag", "date": "2026-12-07"}).json()["slots"]]
    assert "19:00" not in times


def test_validation_and_lead_time(api):
    assert api.post("/api/bookings", json=body(time="7pm")).status_code == 422
    assert api.post("/api/bookings", json=body(time="12:30")).status_code == 409  # меньше часа до начала


def test_status_late_and_cancel(api):
    code = api.post("/api/bookings", json=body()).json()["code"]
    api.post("/api/bookings", json=body(time="20:00", name="B"))  # тот же пост p1
    st = api.get(f"/api/bookings/{code}").json()
    assert st["stage"] is None and st["start"].endswith("19:00")
    r = api.post(f"/api/bookings/{code}/late", json={"minutes": 15}).json()
    assert r["booking"]["start"].endswith("19:15")
    assert r["changes"] == [{"id": 2, "from": "20:00", "to": "20:00", "post": "p2"}]
    assert api.post(f"/api/bookings/{code}/cancel").json()["ok"]
    assert api.get("/api/bookings/XXXXX").status_code == 404
