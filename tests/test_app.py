"""ElytestTMS — Test Suite. Run: pytest tests/ -v"""
import pytest, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

@pytest.fixture(autouse=True)
def isolate_db(tmp_path, monkeypatch):
    """Each test gets its own temp SQLite file — fully isolated."""
    db_path = str(tmp_path / "test.db")
    monkeypatch.setenv("TMS_DB", db_path)
    monkeypatch.setenv("SECRET_KEY", "test-secret")
    # Reset the module-level DB_PATH and _ready flag
    import db as dbmod
    import app as appmod
    monkeypatch.setattr(dbmod, "DB_PATH", db_path)
    monkeypatch.setattr(appmod, "_ready", False)
    dbmod.init_db()
    # Create seeded.flag so startup() doesn't auto-seed and pollute empty-DB tests
    import pathlib
    pathlib.Path(db_path).parent.joinpath("seeded.flag").touch()
    yield db_path

@pytest.fixture
def client(isolate_db):
    import app as appmod
    appmod.app.config["TESTING"] = True
    with appmod.app.test_client() as c:
        yield c

@pytest.fixture
def seeded_client(client):
    import seed_data
    seed_data.seed()
    return client

# ── Health ───────────────────────────────────────────────────────────────────
class TestHealth:
    def test_health(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json["status"] == "ok"

    def test_index(self, client):
        r = client.get("/")
        assert r.status_code == 200

# ── Devices ──────────────────────────────────────────────────────────────────
class TestDevices:
    def test_empty(self, client):
        assert client.get("/api/devices").json == []

    def test_create(self, client):
        r = client.post("/api/devices", json={"name": "NAP1", "code": "NAP1"})
        assert r.status_code == 200
        assert "id" in r.json

    def test_duplicate_code_fails(self, client):
        client.post("/api/devices", json={"name": "D1", "code": "DUP"})
        r = client.post("/api/devices", json={"name": "D2", "code": "DUP"})
        assert r.status_code == 400

    def test_list_after_create(self, client):
        client.post("/api/devices", json={"name": "NAP1", "code": "NAP1"})
        devices = client.get("/api/devices").json
        assert len(devices) == 1
        assert devices[0]["code"] == "NAP1"

    def test_delete(self, client):
        did = client.post("/api/devices", json={"name": "D", "code": "DEL"}).json["id"]
        assert client.delete(f"/api/devices/{did}").status_code == 200
        assert client.get("/api/devices").json == []

# ── Test Cases ────────────────────────────────────────────────────────────────
class TestTestCases:
    def test_empty(self, client):
        assert client.get("/api/test-cases").json == []

    def test_create(self, client):
        r = client.post("/api/test-cases", json={
            "name": "Power button", "tc_id": "HW-001",
            "area_code": "HW", "priority": "High",
            "steps": "Click power", "expected_result": "Device on"})
        assert r.status_code == 200
        assert "id" in r.json

    def test_missing_name_fails(self, client):
        assert client.post("/api/test-cases", json={"area_code": "HW"}).status_code == 400

    def test_search(self, client):
        client.post("/api/test-cases", json={"name": "Dolby Atmos", "area_code": "AUD"})
        client.post("/api/test-cases", json={"name": "Power button", "area_code": "HW"})
        r = client.get("/api/test-cases?q=dolby")
        assert len(r.json) == 1

    def test_filter_area(self, client):
        client.post("/api/test-cases", json={"name": "A", "area_code": "AUD"})
        client.post("/api/test-cases", json={"name": "B", "area_code": "HW"})
        r = client.get("/api/test-cases?area=AUD")
        assert len(r.json) == 1
        assert r.json[0]["area_code"] == "AUD"

    def test_update(self, client):
        tid = client.post("/api/test-cases", json={"name": "Old", "area_code": "HW"}).json["id"]
        client.put(f"/api/test-cases/{tid}", json={"name": "New"})
        assert client.get("/api/test-cases").json[0]["name"] == "New"

    def test_delete(self, client):
        tid = client.post("/api/test-cases", json={"name": "TC", "area_code": "HW"}).json["id"]
        client.delete(f"/api/test-cases/{tid}")
        assert client.get("/api/test-cases").json == []

# ── Test Runs ─────────────────────────────────────────────────────────────────
class TestRuns:
    def _setup(self, client):
        did = client.post("/api/devices", json={"name": "NAP1", "code": "N"}).json["id"]
        client.post("/api/test-cases", json={"name": "TC1", "area_code": "HW"})
        return did

    def test_create_run(self, client):
        did = self._setup(client)
        r = client.post("/api/runs", json={"device_id": did, "name": "R1", "fw_version": "v1"})
        assert r.status_code == 200
        assert "id" in r.json

    def test_run_creates_results(self, client):
        did = self._setup(client)
        rid = client.post("/api/runs", json={"device_id": did, "name": "R"}).json["id"]
        stats = client.get(f"/api/runs/{rid}").json["stats"]
        assert stats["total"] == 1
        assert stats["not_run"] == 1

    def test_update_result(self, client):
        did = self._setup(client)
        rid = client.post("/api/runs", json={"device_id": did, "name": "R"}).json["id"]
        tc_id = client.get(f"/api/runs/{rid}").json["results"][0]["tc_id"]
        client.post(f"/api/runs/{rid}/result",
                    json={"tc_id": tc_id, "status": "Pass", "tester": "Ash"})
        assert client.get(f"/api/runs/{rid}").json["stats"]["passed"] == 1

    def test_bulk_update(self, client):
        did = self._setup(client)
        client.post("/api/test-cases", json={"name": "TC2", "area_code": "HW"})
        rid = client.post("/api/runs", json={"device_id": did, "name": "R"}).json["id"]
        tc_ids = [r["tc_id"] for r in client.get(f"/api/runs/{rid}").json["results"]]
        client.post(f"/api/runs/{rid}/bulk", json={"tc_ids": tc_ids, "status": "Pass"})
        assert client.get(f"/api/runs/{rid}").json["stats"]["passed"] == 2

    def test_delete_run(self, client):
        did = self._setup(client)
        rid = client.post("/api/runs", json={"device_id": did, "name": "R"}).json["id"]
        client.delete(f"/api/runs/{rid}")
        assert client.get("/api/runs").json == []

# ── Issues ────────────────────────────────────────────────────────────────────
class TestIssues:
    def test_create(self, client):
        r = client.post("/api/issues", json={"title": "DTS bug", "severity": "Major"})
        assert r.status_code == 200
        assert "id" in r.json

    def test_list(self, client):
        client.post("/api/issues", json={"title": "Bug 1"})
        client.post("/api/issues", json={"title": "Bug 2"})
        assert len(client.get("/api/issues").json) == 2

    def test_update_status(self, client):
        iid = client.post("/api/issues", json={"title": "Bug"}).json["id"]
        client.put(f"/api/issues/{iid}", json={"status": "Verified Fixed"})
        assert client.get("/api/issues").json[0]["status"] == "Verified Fixed"

    def test_filter_by_status(self, client):
        client.post("/api/issues", json={"title": "Open"})
        iid = client.post("/api/issues", json={"title": "Fixed"}).json["id"]
        client.put(f"/api/issues/{iid}", json={"status": "Verified Fixed"})
        assert len(client.get("/api/issues?status=Open").json) == 1

    def test_delete(self, client):
        iid = client.post("/api/issues", json={"title": "Bug"}).json["id"]
        client.delete(f"/api/issues/{iid}")
        assert client.get("/api/issues").json == []

# ── Admin ─────────────────────────────────────────────────────────────────────
class TestAdmin:
    def test_dedup(self, client):
        for _ in range(3):
            client.post("/api/test-cases", json={"name": "Dup", "steps": "same", "area_code": "HW"})
        r = client.post("/api/admin/dedup")
        assert r.json["removed"] == 2
        assert r.json["remaining"] == 1

    def test_dedup_different_steps_not_removed(self, client):
        client.post("/api/test-cases", json={"name": "TC", "steps": "step A", "area_code": "HW"})
        client.post("/api/test-cases", json={"name": "TC", "steps": "step B", "area_code": "HW"})
        r = client.post("/api/admin/dedup")
        assert r.json["removed"] == 0  # Different steps = not duplicates

# ── Dashboard ─────────────────────────────────────────────────────────────────
class TestDashboard:
    def test_empty(self, client):
        # First request triggers startup() — with seeded.flag present, no auto-seed
        r = client.get("/api/dashboard")
        assert r.status_code == 200
        assert "total_tcs" in r.json
        assert "devices" in r.json
        assert r.json["total_tcs"] == 0
        assert r.json["devices"] == 0

    def test_with_seed(self, seeded_client):
        r = seeded_client.get("/api/dashboard")
        assert r.json["devices"] == 3  # VID1X1, APANTAC, ARVUS

# ── Seed ──────────────────────────────────────────────────────────────────────
class TestSeed:
    def test_devices(self, seeded_client):
        codes = [d["code"] for d in seeded_client.get("/api/devices").json]
        assert "VID1X1" in codes
        assert "APANTAC" in codes

    def test_areas(self, seeded_client):
        codes = [a["code"] for a in seeded_client.get("/api/areas").json]
        for expected in ["AUD", "HW", "FW", "SPK", "NET"]:
            assert expected in codes
