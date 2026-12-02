from pathlib import Path
DEMO = Path(__file__).resolve().parent.parent / "app" / "demo"


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert "Content-Security-Policy" in r.headers and r.headers["X-Frame-Options"] == "DENY"


def test_signup_rules(client):
    r = client.post("/api/auth/signup", json={"email": "bad", "password": "x", "accept_terms": True})
    assert r.status_code == 422
    r = client.post("/api/auth/signup", json={"email": "a@b.co", "password": "short1", "accept_terms": True})
    assert r.status_code == 422 and "10 characters" in r.json()["detail"]
    r = client.post("/api/auth/signup", json={"email": "a@b.co", "password": "Sturdy-pass-2026", "accept_terms": False})
    assert r.status_code == 422


def test_auth_required_and_csrf(client, user):
    r = client.get("/api/jobs")
    assert r.status_code == 200
    csrf = client.headers.pop("X-CSRF-Token")
    r = client.post("/api/jobs/demo")
    assert r.status_code == 403
    client.headers["X-CSRF-Token"] = csrf
    client.cookies.clear()
    assert client.get("/api/jobs").status_code == 401


def test_cross_site_blocked(client, user):
    r = client.post("/api/jobs/demo", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_login_lockout(client, user):
    client.cookies.clear()
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": user, "password": "wrong-password-1"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": user, "password": "Sturdy-pass-2026"})
    assert r.status_code == 423


def test_full_demo_flow(client, user):
    r = client.post("/api/jobs/demo")
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    job = client.get(f"/api/jobs/{jid}").json()
    by_src = {m["source"]: m for m in job["matches"]}
    assert by_src["CUST_NM"]["target"] == "full_name"
    assert by_src["BIRTH_DT"]["target"] == "date_of_birth"
    assert by_src["FILLER_09"]["target"] is None
    # export is blocked while decisions are pending
    assert client.get(f"/api/jobs/{jid}/export/sql").status_code == 409
    job = client.post(f"/api/jobs/{jid}/accept-confident", json={"min_score": 0.85}).json()
    job = client.post(f"/api/jobs/{jid}/reject-unmatched").json()
    for m in job["matches"]:
        if m["decision"] == "pending":
            job = client.patch(f"/api/jobs/{jid}/matches/{m['id']}", json={"decision": "accepted"}).json()
    assert job["counts"]["pending"] == 0
    job = client.post(f"/api/jobs/{jid}/validate").json()
    v = job["validation"]
    assert v["load_error"] is None, v
    assert all(c["ok"] for c in v["columns"]), [c for c in v["columns"] if not c["ok"]]
    assert v["passed"], [t for t in v["tests"] if not t["passed"]]
    for fmt in ("sql", "json", "dbt"):
        r = client.get(f"/api/jobs/{jid}/export/{fmt}")
        assert r.status_code == 200 and len(r.content) > 100
    sql = client.get(f"/api/jobs/{jid}/export/sql").text
    assert "INSERT INTO" in sql and "strptime" in sql
    # remap a column and make sure the mapping stays one-to-one
    m = next(x for x in job["matches"] if x["source"] == "TEL_NO_2")
    job = client.patch(f"/api/jobs/{jid}/matches/{m['id']}", json={"remap": True, "target": "phone_number"}).json()
    targets = [x["target"] for x in job["matches"] if x["target"]]
    assert len(targets) == len(set(targets))
    assert job["validation"] is None
    audit = client.get("/api/audit").json()
    assert any(a["action"] == "export.sql" for a in audit)


def test_upload_and_isolation(client, user):
    files = {"source": ("legacy.csv", (DEMO / "legacy_crm_customers.csv").read_bytes(), "text/csv"),
             "target": ("new.csv", (DEMO / "platform_customers.csv").read_bytes(), "text/csv")}
    r = client.post("/api/jobs", data={"name": "My job"}, files=files)
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    bad = {"source": ("x.exe", b"MZ\x00\x00binary", "application/octet-stream"), "target": files["target"]}
    assert client.post("/api/jobs", files=bad).status_code == 422
    # another user cannot see this job
    import uuid
    client.cookies.clear()
    r = client.post("/api/auth/signup", json={"email": f"o{uuid.uuid4().hex[:6]}@example.com", "password": "Another-pass-2026", "accept_terms": True})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    assert client.get(f"/api/jobs/{jid}").status_code == 404


def test_data_encrypted_at_rest(client, user):
    from app.db import SessionLocal
    from app.models import Dataset
    jid = client.post("/api/jobs/demo").json()["id"]
    with SessionLocal() as db:
        ds = db.query(Dataset).filter(Dataset.job_id == jid).first()
        assert b"CUST_NM" not in ds.ciphertext and len(ds.ciphertext) > 1000


def test_delete_account(client, user):
    client.post("/api/jobs/demo")
    r = client.request("DELETE", "/api/auth/account", json={"password": "Sturdy-pass-2026"})
    assert r.status_code == 200
    assert client.get("/api/jobs").status_code == 401


def test_messy_csvs(client, user):
    src = "Kunden-Nr;NAME;Geb.Datum;Notiz\n".encode() + "\n".join(
        f"{1000+i};{n};{d};café {i}" for i, (n, d) in enumerate([("ANNA SMITH", "01.02.1990"), ("BOB LEE", "15.03.1985"), ("CARL O'NEIL", "28.11.1979")] * 10)
    ).encode("cp1252")
    tgt = b"customer_id,full_name,birth_date,name,name\n" + b"\n".join(
        f"{1000+i},Anna Smith,1990-02-01,x,y".encode() for i in range(30))
    r = client.post("/api/jobs", files={"source": ("legacy;export.csv", src, "text/csv"), "target": ("new.csv", tgt, "text/csv")})
    assert r.status_code == 200, r.text
    job = client.get(f"/api/jobs/{r.json()['id']}").json()
    names = [c["name"] for c in job["target_columns"]]
    assert "name_2" in names  # duplicate header renamed
    # header only / empty uploads are refused with a clear message
    r = client.post("/api/jobs", files={"source": ("a.csv", b"a,b\n", "text/csv"), "target": ("b.csv", tgt, "text/csv")})
    assert r.status_code == 422 and "no data rows" in r.json()["detail"]


def test_demo_account(client):
    client.cookies.clear()
    r = client.post("/api/auth/demo")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["demo"] is True and body["job_id"]
    client.headers["X-CSRF-Token"] = body["csrf"]
    job = client.get(f"/api/jobs/{body['job_id']}").json()
    assert job["counts"]["columns"] == 19
    assert client.get("/api/auth/session").json()["demo"] is True
    # guests older than 24 h are removed by the retention job
    from datetime import datetime, timedelta, timezone
    from app.db import SessionLocal
    from app.main import cleanup
    from app.models import User
    with SessionLocal() as db:
        u = db.query(User).filter(User.email == body["email"]).one()
        u.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
        db.commit()
    assert cleanup()["demo_accounts"] >= 1
    assert client.get("/api/jobs").status_code == 401
