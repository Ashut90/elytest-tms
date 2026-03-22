"""ElytestTMS — Database Layer"""
import sqlite3, os
from datetime import datetime

DB_PATH = os.environ.get("TMS_DB", "elyte_tms.db")

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn

def init_db():
    with get_conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS devices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
            description TEXT, created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS test_cases (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tc_id TEXT, area_code TEXT, name TEXT NOT NULL,
            description TEXT, steps TEXT, expected_result TEXT,
            priority TEXT DEFAULT 'High', tags TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS areas (
            code TEXT PRIMARY KEY, name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS testers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE, role TEXT DEFAULT 'SQA',
            active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS test_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            device_id INTEGER NOT NULL, name TEXT NOT NULL,
            fw_version TEXT, created_by TEXT DEFAULT 'Ashutosh Tiwari',
            created_at TEXT DEFAULT (datetime('now')),
            status TEXT DEFAULT 'In Progress', notes TEXT,
            FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS test_results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL, tc_id INTEGER NOT NULL,
            status TEXT DEFAULT 'Not Tested', notes TEXT,
            tester TEXT DEFAULT 'Ashutosh Tiwari',
            executed_at TEXT, jira_key TEXT,
            FOREIGN KEY (run_id) REFERENCES test_runs(id) ON DELETE CASCADE,
            FOREIGN KEY (tc_id) REFERENCES test_cases(id) ON DELETE CASCADE,
            UNIQUE(run_id, tc_id)
        );
        CREATE TABLE IF NOT EXISTS issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tc_id INTEGER, run_id INTEGER,
            title TEXT NOT NULL, description TEXT,
            severity TEXT DEFAULT 'Major', priority TEXT DEFAULT 'High',
            status TEXT DEFAULT 'Open', root_cause TEXT,
            jira_key TEXT, jira_url TEXT,
            created_at TEXT DEFAULT (datetime('now')), resolved_at TEXT,
            FOREIGN KEY (tc_id) REFERENCES test_cases(id),
            FOREIGN KEY (run_id) REFERENCES test_runs(id)
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT,
            updated_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT, message TEXT, user_name TEXT,
            created_at TEXT DEFAULT (datetime('now'))
        );
        """)
    # Safe migrations for existing databases
    for tbl, col, typ in [
        ("issues",     "assignee",          "TEXT"),
        ("issues",     "start_date",        "TEXT"),
        ("issues",     "due_date",          "TEXT"),
        ("issues",     "fw_version_found",  "TEXT"),
        ("issues",     "fw_version_fixed",  "TEXT"),
        ("issues",     "area_code",         "TEXT"),
        ("test_runs",  "release_notes",     "TEXT"),
        ("test_runs",  "sqa_justification", "TEXT"),
    ]:
        try:
            with get_conn() as c:
                c.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {typ}")
        except Exception:
            pass  # column already exists

# ── Settings ───────────────────────────────────────────────────────────────
def get_setting(key, default=""):
    with get_conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return r[0] if r else default

def set_setting(key, value):
    with get_conn() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now')", (key, value))

def get_all_settings():
    with get_conn() as c:
        return {r[0]: r[1] for r in c.execute("SELECT key,value FROM settings")}

# ── Testers ────────────────────────────────────────────────────────────────
def get_testers():
    with get_conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM testers WHERE active=1 ORDER BY name")]

def add_tester(name, role="SQA"):
    with get_conn() as c:
        try:
            c.execute("INSERT INTO testers(name,role) VALUES(?,?)", (name, role))
            return True
        except: return False

def remove_tester(tester_id):
    with get_conn() as c:
        c.execute("UPDATE testers SET active=0 WHERE id=?", (tester_id,))

# ── Areas ──────────────────────────────────────────────────────────────────
def upsert_area(code, name):
    with get_conn() as c:
        c.execute("INSERT INTO areas(code,name) VALUES(?,?) ON CONFLICT(code) DO UPDATE SET name=excluded.name", (code, name))

def get_areas():
    with get_conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM areas ORDER BY code")]

# ── Devices ────────────────────────────────────────────────────────────────
def get_devices():
    with get_conn() as c:
        return [dict(r) for r in c.execute("""
            SELECT d.*, (SELECT COUNT(*) FROM test_runs tr WHERE tr.device_id=d.id) as run_count
            FROM devices d ORDER BY d.id""")]

def create_device(name, code, description=""):
    with get_conn() as c:
        cur = c.execute("INSERT INTO devices(name,code,description) VALUES(?,?,?)", (name, code.upper(), description))
        return cur.lastrowid

def get_device(did):
    with get_conn() as c:
        r = c.execute("SELECT * FROM devices WHERE id=?", (did,)).fetchone()
        return dict(r) if r else None

def update_device(did, name, description):
    with get_conn() as c:
        c.execute("UPDATE devices SET name=?, description=? WHERE id=?", (name, description, did))

def delete_device(did):
    with get_conn() as c:
        c.execute("DELETE FROM devices WHERE id=?", (did,))

# ── Test Cases ─────────────────────────────────────────────────────────────
def get_test_cases(area_code=None, priority=None, search=None):
    sql = "SELECT * FROM test_cases WHERE 1=1"
    params = []
    if area_code: sql += " AND area_code=?"; params.append(area_code)
    if priority:  sql += " AND priority=?";  params.append(priority)
    if search:
        s = f"%{search}%"
        sql += " AND (name LIKE ? OR tc_id LIKE ? OR description LIKE ?)"
        params += [s, s, s]
    sql += " ORDER BY area_code, tc_id, name"
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, params)]

def get_test_case(tc_db_id):
    with get_conn() as c:
        r = c.execute("SELECT * FROM test_cases WHERE id=?", (tc_db_id,)).fetchone()
        return dict(r) if r else None

def create_test_case(tc_id, name, description="", steps="", expected_result="", priority="High", area_code="GEN", tags=""):
    with get_conn() as c:
        cur = c.execute("INSERT INTO test_cases(tc_id,name,description,steps,expected_result,priority,area_code,tags) VALUES(?,?,?,?,?,?,?,?)",
            (tc_id, name, description, steps, expected_result, priority, area_code, tags))
        c.execute("INSERT INTO areas(code,name) VALUES(?,?) ON CONFLICT(code) DO NOTHING", (area_code, area_code))
        return cur.lastrowid

def update_test_case(tc_db_id, **kwargs):
    allowed = {"name","description","steps","expected_result","priority","area_code","tc_id","tags"}
    fields = {k: v for k, v in kwargs.items() if k in allowed}
    if not fields: return
    fields["updated_at"] = datetime.now().isoformat()
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE test_cases SET {sets} WHERE id=?", list(fields.values()) + [tc_db_id])

def delete_test_case(tc_db_id):
    with get_conn() as c:
        c.execute("DELETE FROM test_cases WHERE id=?", (tc_db_id,))

def delete_all_test_cases():
    with get_conn() as c:
        c.execute("DELETE FROM test_cases")

def count_test_cases():
    with get_conn() as c:
        return c.execute("SELECT COUNT(*) FROM test_cases").fetchone()[0]

def tc_exists(tc_id_str, name, steps=""):
    with get_conn() as c:
        if tc_id_str:
            r = c.execute("SELECT id FROM test_cases WHERE tc_id=?", (tc_id_str,)).fetchone()
            if r: return True
        if steps:
            r = c.execute("SELECT id FROM test_cases WHERE LOWER(TRIM(name))=LOWER(TRIM(?)) AND LOWER(TRIM(steps))=LOWER(TRIM(?))", (name, steps)).fetchone()
            return r is not None
        r = c.execute("SELECT id FROM test_cases WHERE LOWER(TRIM(name))=LOWER(TRIM(?))", (name,)).fetchone()
        return r is not None

# ── Test Runs ──────────────────────────────────────────────────────────────
def get_runs(device_id=None):
    sql = """SELECT tr.id, tr.device_id, tr.name, tr.fw_version,
             tr.created_by, tr.created_at, tr.status, tr.notes,
             d.id as did, d.name as device_name, d.code as device_code,
             (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id) as total,
             (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Pass') as passed,
             (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status IN ('Blocked','Fail')) as failed,
             (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Blocked') as blocked,
             (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Not Tested') as not_run
             FROM test_runs tr JOIN devices d ON tr.device_id=d.id WHERE 1=1"""
    params = []
    if device_id: sql += " AND tr.device_id=?"; params.append(device_id)
    sql += " ORDER BY tr.created_at DESC, tr.id DESC"
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, params)]

def get_run(run_id):
    with get_conn() as c:
        r = c.execute("""SELECT tr.*, d.name as device_name, d.code as device_code
                         FROM test_runs tr JOIN devices d ON tr.device_id=d.id WHERE tr.id=?""", (run_id,)).fetchone()
        return dict(r) if r else None

def update_run_meta(run_id, release_notes=None, sqa_justification=None):
    fields, vals = [], []
    if release_notes     is not None: fields.append("release_notes=?");     vals.append(release_notes)
    if sqa_justification is not None: fields.append("sqa_justification=?"); vals.append(sqa_justification)
    if not fields: return
    vals.append(run_id)
    with get_conn() as c:
        c.execute(f"UPDATE test_runs SET {', '.join(fields)} WHERE id=?", vals)

def create_run(device_id, name, fw_version="", created_by="Ashutosh Tiwari", notes=""):
    with get_conn() as c:
        cur = c.execute("INSERT INTO test_runs(device_id,name,fw_version,created_by,notes) VALUES(?,?,?,?,?)",
            (device_id, name, fw_version, created_by, notes))
        run_id = cur.lastrowid
        tcs = c.execute("SELECT id FROM test_cases").fetchall()
        for tc in tcs:
            c.execute("INSERT OR IGNORE INTO test_results(run_id,tc_id,status) VALUES(?,?,'Not Tested')", (run_id, tc[0]))
        log_activity(c, "run_created", f"Run '{name}' (FW:{fw_version}) created", created_by)
        return run_id

def update_run(run_id, **kwargs):
    allowed = {"name","fw_version","status","notes"}
    fields = {k: v for k, v in kwargs.items() if k in allowed}
    if not fields: return
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE test_runs SET {sets} WHERE id=?", list(fields.values()) + [run_id])

def delete_run(run_id):
    with get_conn() as c:
        c.execute("DELETE FROM test_runs WHERE id=?", (run_id,))

# ── Results ────────────────────────────────────────────────────────────────

def sync_run_with_tc_library(run_id):
    """
    Only sync In Progress (active) runs with new TCs.
    Completed/historical runs keep their original TC scope.
    """
    with get_conn() as c:
        run = c.execute("SELECT status FROM test_runs WHERE id=?", (run_id,)).fetchone()
        if not run: return 0
        # Never add TCs to completed or historical runs — they have a fixed scope
        if run[0] in ("Completed", "Archived"):
            return c.execute("SELECT COUNT(*) FROM test_results WHERE run_id=?", (run_id,)).fetchone()[0]
        # Active runs: sync with full library
        c.execute("""
            INSERT OR IGNORE INTO test_results(run_id, tc_id, status)
            SELECT ?, tc.id, 'Not Tested'
            FROM test_cases tc
            WHERE tc.id NOT IN (
                SELECT tc_id FROM test_results WHERE run_id=?
            )
        """, (run_id, run_id))
        return c.execute("SELECT COUNT(*) FROM test_results WHERE run_id=?", (run_id,)).fetchone()[0]

def get_run_results(run_id):
    with get_conn() as c:
        return [dict(r) for r in c.execute("""
            SELECT res.id, res.run_id, res.tc_id, res.status, res.notes, res.tester, res.executed_at,
                   COALESCE(tc.tc_id, '') as tc_ref,
                   COALESCE(tc.name, 'Unknown TC #' || res.tc_id) as name,
                   COALESCE(tc.area_code, 'GEN') as area_code,
                   COALESCE(tc.priority, 'High') as priority,
                   COALESCE(tc.description, '') as description,
                   COALESCE(tc.steps, '') as steps,
                   COALESCE(tc.expected_result, '') as expected_result,
                   COALESCE(tc.tags, '') as tags
            FROM test_results res
            LEFT JOIN test_cases tc ON res.tc_id = tc.id
            WHERE res.run_id=?
            ORDER BY area_code, tc_ref, name""", (run_id,))]

def update_result(run_id, tc_id, status, notes="", tester=""):
    now = datetime.now().isoformat()
    tester = tester or get_setting("default_tester", "Ashutosh Tiwari")
    with get_conn() as c:
        c.execute("""INSERT INTO test_results(run_id,tc_id,status,notes,tester,executed_at)
                     VALUES(?,?,?,?,?,?) ON CONFLICT(run_id,tc_id) DO UPDATE SET
                     status=excluded.status,notes=excluded.notes,tester=excluded.tester,executed_at=excluded.executed_at""",
                  (run_id, tc_id, status, notes, tester, now))
        log_activity(c, "result_updated", f"TC {tc_id} → {status}", tester)

def bulk_update_results(run_id, tc_ids, status, tester=""):
    tester = tester or get_setting("default_tester", "Ashutosh Tiwari")
    now = datetime.now().isoformat()
    with get_conn() as c:
        for tc_id in tc_ids:
            c.execute("""INSERT INTO test_results(run_id,tc_id,status,notes,tester,executed_at)
                         VALUES(?,?,?,'','',?) ON CONFLICT(run_id,tc_id) DO UPDATE SET
                         status=excluded.status,tester=excluded.tester,executed_at=excluded.executed_at""",
                      (run_id, tc_id, status, now))
        log_activity(c, "bulk_update", f"Bulk {status} on {len(tc_ids)} TCs in run {run_id}", tester)

def get_run_stats(run_id):
    with get_conn() as c:
        d = dict(c.execute("""SELECT COUNT(*) as total,
            SUM(CASE WHEN status='Pass' THEN 1 ELSE 0 END) as passed,
            SUM(CASE WHEN status='Pass with Comments' THEN 1 ELSE 0 END) as pwc,
            SUM(CASE WHEN status='Fail' THEN 1 ELSE 0 END) as fail,
            SUM(CASE WHEN status='Blocked' THEN 1 ELSE 0 END) as blocked,
            SUM(CASE WHEN status='Not Tested' THEN 1 ELSE 0 END) as not_run,
            SUM(CASE WHEN status='N/A' THEN 1 ELSE 0 END) as na,
            SUM(CASE WHEN status != 'N/A' THEN 1 ELSE 0 END) as in_scope
            FROM test_results WHERE run_id=?""", (run_id,)).fetchone())
        in_scope = d.get("in_scope") or 0
        executed = (d["passed"] or 0) + (d["pwc"] or 0) + (d["blocked"] or 0) + (d["fail"] or 0)
        scope_base = in_scope if in_scope > 0 else (d["total"] or 1)
        d["pass_rate"]  = round(((d["passed"] or 0) + (d["pwc"] or 0)) / max(executed, 1) * 100, 1)
        d["completion"] = round(executed / max(scope_base, 1) * 100, 1)
        d["executed"]   = executed
        d["failed"]     = (d["blocked"] or 0) + (d["fail"] or 0)  # combined compat alias
        return d

def get_area_stats(run_id):
    with get_conn() as c:
        return [dict(r) for r in c.execute("""
            SELECT tc.area_code,
                COUNT(*) as total,
                SUM(CASE WHEN res.status='Pass' THEN 1 ELSE 0 END) as passed,
                SUM(CASE WHEN res.status='Pass with Comments' THEN 1 ELSE 0 END) as pwc,
                SUM(CASE WHEN res.status='Fail' THEN 1 ELSE 0 END) as fail,
                SUM(CASE WHEN res.status='Blocked' THEN 1 ELSE 0 END) as blocked,
                SUM(CASE WHEN res.status='Not Tested' THEN 1 ELSE 0 END) as not_run,
                SUM(CASE WHEN res.status IN ('Pass','Pass with Comments','Fail','Blocked') THEN 1 ELSE 0 END) as tested
            FROM test_results res JOIN test_cases tc ON res.tc_id=tc.id
            WHERE res.run_id=? GROUP BY tc.area_code ORDER BY tc.area_code""", (run_id,))]

def get_tc_history(tc_db_id):
    with get_conn() as c:
        return [dict(r) for r in c.execute("""
            SELECT res.status, res.notes, res.tester, res.executed_at, res.jira_key,
                   tr.name as run_name, tr.fw_version, tr.created_at as run_date,
                   d.name as device_name, d.code as device_code
            FROM test_results res
            JOIN test_runs tr ON res.run_id=tr.id
            JOIN devices d ON tr.device_id=d.id
            WHERE res.tc_id=? ORDER BY tr.created_at DESC""", (tc_db_id,))]

def get_comparison_matrix(run_ids):
    if not run_ids: return [], []
    ph = ",".join("?" * len(run_ids))
    with get_conn() as c:
        runs = [dict(r) for r in c.execute(
            f"SELECT tr.id, tr.name, tr.fw_version, d.name as device_name, d.code as device_code FROM test_runs tr JOIN devices d ON tr.device_id=d.id WHERE tr.id IN ({ph})", run_ids)]
        rows = c.execute(f"""
            SELECT res.tc_id, res.run_id, res.status,
                   tc.tc_id as tc_ref, tc.name, tc.area_code, tc.priority
            FROM test_results res JOIN test_cases tc ON res.tc_id=tc.id
            WHERE res.run_id IN ({ph}) ORDER BY tc.area_code, tc.tc_id, tc.name""", run_ids).fetchall()
    matrix = {}
    for r in rows:
        if r["tc_id"] not in matrix:
            matrix[r["tc_id"]] = {"tc_ref": r["tc_ref"], "name": r["name"], "area_code": r["area_code"], "priority": r["priority"], "results": {}}
        matrix[r["tc_id"]]["results"][r["run_id"]] = r["status"]
    return list(matrix.values()), runs

def get_trend_data(device_id=None):
    """Return pass rate trend across runs for charting."""
    with get_conn() as c:
        sql = """SELECT tr.id, tr.device_id, tr.name, tr.fw_version, tr.created_at, d.id as did, d.name as device_name, d.code as device_code,
            (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Pass') as passed,
            (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status IN ('Blocked','Fail')) as failed,
            (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Blocked') as blocked,
            (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id) as total
            FROM test_runs tr JOIN devices d ON tr.device_id=d.id WHERE 1=1"""
        params = []
        if device_id: sql += " AND tr.device_id=?"; params.append(device_id)
        sql += " ORDER BY tr.created_at ASC"
        rows = [dict(r) for r in c.execute(sql, params)]
        for r in rows:
            executed = (r["passed"] or 0) + (r["failed"] or 0)
            r["pass_rate"] = round((r["passed"] or 0) / max(executed, 1) * 100, 1)
            # device_id needed for frontend color mapping
            # already in SELECT via tr.device_id — ensure it's exposed
        return rows

# ── Issues ─────────────────────────────────────────────────────────────────
def get_issues(run_id=None, status=None, device_id=None):
    sql = """SELECT i.*, tc.tc_id as tc_ref, tc.name as tc_name,
                    tr.name as run_name, tr.fw_version,
                    d.id as device_id, d.name as device_name, d.code as device_code
             FROM issues i LEFT JOIN test_cases tc ON i.tc_id=tc.id
             LEFT JOIN test_runs tr ON i.run_id=tr.id
             LEFT JOIN devices d ON tr.device_id=d.id WHERE 1=1"""
    params = []
    if run_id:   sql += " AND i.run_id=?";    params.append(run_id)
    if status:   sql += " AND i.status=?";    params.append(status)
    if device_id:sql += " AND tr.device_id=?";params.append(device_id)
    sql += " ORDER BY i.created_at DESC"
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, params)]

def issue_exists(tc_id, run_id, title):
    """Return True if an issue with the same tc_id+run_id already exists (prevents duplicate on re-import)."""
    with get_conn() as c:
        if tc_id and run_id:
            r = c.execute("SELECT id FROM issues WHERE tc_id=? AND run_id=?", (tc_id, run_id)).fetchone()
            if r: return True
        # Fallback: same title in same run
        if run_id:
            r = c.execute("SELECT id FROM issues WHERE run_id=? AND LOWER(TRIM(title))=LOWER(TRIM(?))",
                          (run_id, title)).fetchone()
            if r: return True
    return False

def create_issue(tc_id, run_id, title, description="", severity="Major", priority="High",
                 root_cause="", assignee="", start_date=None, due_date=None,
                 fw_version_found=None, area_code=None):
    # Auto-populate fw_version_found from the linked run if not explicitly supplied
    if not fw_version_found and run_id:
        with get_conn() as c:
            r = c.execute("SELECT fw_version FROM test_runs WHERE id=?", (run_id,)).fetchone()
            if r: fw_version_found = r[0]
    with get_conn() as c:
        cur = c.execute(
            """INSERT INTO issues(tc_id,run_id,title,description,severity,priority,
               root_cause,assignee,start_date,due_date,fw_version_found,area_code)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (tc_id, run_id, title, description, severity, priority,
             root_cause, assignee, start_date, due_date, fw_version_found, area_code))
        iid = cur.lastrowid
        log_activity(c, "issue_created", f"Issue '{title}' logged", "system")
        return iid

def update_issue(issue_id, **kwargs):
    allowed = {"title","description","severity","priority","status","root_cause",
               "jira_key","jira_url","resolved_at","assignee","start_date","due_date",
               "fw_version_found","fw_version_fixed","area_code"}
    fields = {k: v for k, v in kwargs.items() if k in allowed}
    if not fields: return
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE issues SET {sets} WHERE id=?", list(fields.values()) + [issue_id])

def get_issue(iid):
    with get_conn() as c:
        r = c.execute("SELECT * FROM issues WHERE id=?", (iid,)).fetchone()
        return dict(r) if r else None

# ── Activity ───────────────────────────────────────────────────────────────
def log_activity(conn, event_type, message, user_name="system"):
    conn.execute("INSERT INTO activity_log(event_type,message,user_name) VALUES(?,?,?)", (event_type, message, user_name))

def get_recent_activity(limit=30):
    with get_conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM activity_log ORDER BY created_at DESC LIMIT ?", (limit,))]

# ── Dashboard ──────────────────────────────────────────────────────────────
def get_dashboard_stats():
    with get_conn() as c:
        return {
            "devices":     c.execute("SELECT COUNT(*) FROM devices").fetchone()[0],
            "total_tcs":   c.execute("SELECT COUNT(*) FROM test_cases").fetchone()[0],
            "total_runs":  c.execute("SELECT COUNT(*) FROM test_runs").fetchone()[0],
            "open_issues": c.execute("SELECT COUNT(*) FROM issues WHERE status IN ('Open','In Progress','Persistent','Regressed')").fetchone()[0],
            "active_runs": c.execute("SELECT COUNT(*) FROM test_runs WHERE status='In Progress'").fetchone()[0],
            "recent_runs": [dict(r) for r in c.execute("""
                SELECT tr.id, tr.device_id, tr.name, tr.fw_version,
                  tr.created_by, tr.created_at, tr.status,
                  d.name as device_name, d.code as device_code,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id) as total,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Pass') as passed,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status IN ('Blocked','Fail')) as failed,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Not Tested') as not_run
                FROM test_runs tr JOIN devices d ON tr.device_id=d.id
                ORDER BY tr.created_at DESC, tr.id DESC LIMIT 8""")],
        }


# ── Import helpers ─────────────────────────────────────────────────────────
def find_tc_by_name_steps(name, steps=""):
    """Find existing TC by name and steps — used during import to get db id."""
    with get_conn() as c:
        if steps:
            r = c.execute(
                "SELECT * FROM test_cases WHERE LOWER(TRIM(name))=LOWER(TRIM(?)) AND LOWER(TRIM(steps))=LOWER(TRIM(?))",
                (name, steps)).fetchone()
        else:
            r = c.execute(
                "SELECT * FROM test_cases WHERE LOWER(TRIM(name))=LOWER(TRIM(?))",
                (name,)).fetchone()
        return dict(r) if r else None

# Status normalisation map for Excel result values
_STATUS_MAP = {
    "pass":                    "Pass",
    "pass with comment":       "Pass with Comments",
    "pass with comments":      "Pass with Comments",
    "p+c":                     "Pass with Comments",
    "fail":                    "Fail",
    "failed":                  "Fail",
    "block":                   "Blocked",
    "blocked":                 "Blocked",
    "not test":                "Not Tested",
    "not tested":              "Not Tested",
    "not run":                 "Not Tested",
    "n/a":                     "N/A",
    "na":                      "N/A",
    "in progress":             "In Progress",
}

def _normalise_status(raw):
    """Convert raw Excel result string to a valid TMS status."""
    if not raw: return "Not Tested"
    return _STATUS_MAP.get(raw.strip().lower(), "Not Tested")

def import_historical_run(device_id, name, fw_version, tcs, tc_id_map, is_new_run=False):
    """
    Create a completed test run from imported Excel results for ONE fw_version.
    tcs: list of TC dicts, each has 'versions': {fw_ver: {status, notes}}
    Automatically creates Issues for every Fail or Blocked result.
    Returns (run_id, issues_created_count).
    """
    with get_conn() as c:
        # Reuse existing run for same device + fw_version to prevent duplicates on re-import
        existing_run = c.execute(
            "SELECT id FROM test_runs WHERE device_id=? AND fw_version=? AND created_by='Excel Import' LIMIT 1",
            (device_id, fw_version)
        ).fetchone()
        if existing_run:
            run_id = existing_run[0]
        else:
            run_status = "In Progress" if is_new_run else "Completed"
            cur = c.execute(
                "INSERT INTO test_runs(device_id,name,fw_version,created_by,status,notes) "
                "VALUES(?,?,?,'Excel Import',?,'Imported from Excel')",
                (device_id, name, fw_version, run_status))
            run_id = cur.lastrowid

        # Pre-fill any new library TCs as Not Run (safe with INSERT OR IGNORE)
        all_tc_ids = c.execute("SELECT id FROM test_cases").fetchall()
        for tc in all_tc_ids:
            c.execute("INSERT OR IGNORE INTO test_results(run_id,tc_id,status) VALUES(?,?,'Not Tested')",
                      (run_id, tc[0]))

        issues_created = 0
        for tc in tcs:
            name_key = tc.get("name","").strip() + "||" + tc.get("steps","")
            tc_db_id = tc_id_map.get(name_key)
            if not tc_db_id:
                continue

            # Get the result for this specific fw_version
            ver_data = tc.get("versions", {}).get(fw_version)
            if not ver_data:
                # Try without 'v' prefix or with it
                alt = fw_version.lstrip('v') if fw_version.startswith('v') else 'v'+fw_version
                ver_data = tc.get("versions", {}).get(alt)
            if not ver_data:
                continue

            status = ver_data.get("status", "Not Tested")
            notes  = ver_data.get("notes", "")

            c.execute("""
                INSERT INTO test_results(run_id,tc_id,status,notes,tester,executed_at)
                VALUES(?,?,?,?,'Excel Import',datetime('now'))
                ON CONFLICT(run_id,tc_id) DO UPDATE SET
                  status=excluded.status, notes=excluded.notes,
                  tester=excluded.tester, executed_at=excluded.executed_at
            """, (run_id, tc_db_id, status, notes))

            # When TC passes in this version → auto-resolve any open issue for same TC on same device
            if status in ("Pass", "Pass with Comments"):
                c.execute("""
                    UPDATE issues SET status='Verified Fixed', fw_version_fixed=?,
                           resolved_at=datetime('now')
                    WHERE tc_id=? AND status IN ('Open','In Progress','Persistent','Regressed','Known Bug')
                      AND run_id IN (SELECT id FROM test_runs WHERE device_id=?)
                """, (fw_version, tc_db_id, device_id))

            # Auto-create issue for Fail or Blocked — skip if already exists for this TC+device
            if status in ("Fail", "Blocked"):
                tc_id_str = tc.get("tc_id","") or ""
                tc_name   = tc.get("name","")
                remark    = notes or tc.get("remark","") or "Imported from Excel"
                severity  = "Critical" if tc.get("priority")=="Critical" else "Major"
                # Clean title: just the TC name (no status word, no redundant prefix)
                title = f"{tc_id_str + ' — ' if tc_id_str else ''}{tc_name[:80]}"
                # Skip duplicate: same TC already has an open issue for this device
                existing = c.execute("""
                    SELECT id FROM issues WHERE tc_id=?
                    AND run_id IN (SELECT id FROM test_runs WHERE device_id=?)
                    AND status NOT IN ('Verified Fixed', \"Won't Fix\")
                    LIMIT 1
                """, (tc_db_id, device_id)).fetchone()
                if existing:
                    continue
                status_word = "Failed" if status == "Fail" else "Blocked"
                desc  = (
                    f"{status_word} in FW {fw_version}.\n"
                    f"Area: {tc.get('area_code','')}\n"
                    f"Steps: {tc.get('steps','')[:300]}\n"
                    f"Expected: {tc.get('expected_result','')[:200]}\n"
                    f"Remark: {remark}"
                )
                c.execute("""INSERT INTO issues
                    (tc_id,run_id,title,description,severity,priority,status,
                     root_cause,fw_version_found,area_code)
                    VALUES(?,?,?,?,?,?,'Open','Under investigation',?,?)
                """, (tc_db_id, run_id, title, desc, severity, tc.get("priority","High"),
                      fw_version, tc.get("area_code","")))
                issues_created += 1

        log_activity(c, "historical_import",
                     f"Historical run '{name}' (FW:{fw_version}) imported, {issues_created} issues",
                     "Excel Import")
        return run_id, issues_created



def dedup_issues():
    """
    Merge duplicate issues for the same TC on the same device.
    Keeps the oldest issue, updates it with all versions it was found in.
    Returns count of issues removed.
    """
    with get_conn() as c:
        # Find groups of issues with same tc_id + same device
        groups = c.execute("""
            SELECT i.tc_id, d.id as device_id, COUNT(*) as cnt,
                   MIN(i.id) as keep_id,
                   GROUP_CONCAT(i.id, ',') as all_ids,
                   GROUP_CONCAT(tr.fw_version, ', ') as all_versions
            FROM issues i
            JOIN test_runs tr ON i.run_id = tr.id
            JOIN devices d ON tr.device_id = d.id
            WHERE i.tc_id IS NOT NULL
            GROUP BY i.tc_id, d.id
            HAVING COUNT(*) > 1
        """).fetchall()

        removed = 0
        for g in groups:
            keep_id  = g["keep_id"]
            all_ids  = [int(x) for x in g["all_ids"].split(",")]
            versions = g["all_versions"]
            dup_ids  = [x for x in all_ids if x != keep_id]

            # Update the kept issue with all versions found
            c.execute("""UPDATE issues SET
                description = description || '\n\nAlso found in: ' || ?,
                title = REPLACE(title, ' — Fail', '') || ' — found in: ' || ?
                WHERE id = ?""",
                (versions, versions, keep_id))

            # Delete duplicates
            ph = ",".join("?" * len(dup_ids))
            c.execute(f"DELETE FROM issues WHERE id IN ({ph})", dup_ids)
            removed += len(dup_ids)

        return removed


def get_issues_summary():
    """Summary counts per device for badge display."""
    with get_conn() as c:
        rows = c.execute("""
            SELECT d.id as device_id, d.code as device_code,
                   COUNT(*) as total,
                   SUM(CASE WHEN i.status='Open' THEN 1 ELSE 0 END) as open_count
            FROM issues i
            LEFT JOIN test_runs tr ON i.run_id = tr.id
            LEFT JOIN devices d ON tr.device_id = d.id
            GROUP BY d.id
        """).fetchall()
        return [dict(r) for r in rows]

# ── Admin ──────────────────────────────────────────────────────────────────
def remove_duplicate_tcs():
    with get_conn() as c:
        dupes = c.execute("SELECT id FROM test_cases WHERE id NOT IN (SELECT MIN(id) FROM test_cases GROUP BY LOWER(TRIM(name)), LOWER(TRIM(steps)))").fetchall()
        count = len(dupes)
        if count:
            ids = [r[0] for r in dupes]
            c.execute(f"DELETE FROM test_cases WHERE id IN ({','.join('?'*len(ids))})", ids)
        return count

def reset_all_data():
    with get_conn() as c:
        c.executescript("DELETE FROM activity_log; DELETE FROM issues; DELETE FROM test_results; DELETE FROM test_runs; DELETE FROM test_cases; DELETE FROM areas; DELETE FROM devices;")
    import seed_data; seed_data.seed()
    return count_test_cases()

# ── History & Cross-version analysis ──────────────────────────────────────
def get_version_history(device_id=None):
    """
    Returns full history grouped by device.
    Each device has a list of runs (sorted oldest→newest),
    each run has stats + per-area breakdown.
    """
    with get_conn() as c:
        dev_sql = "SELECT * FROM devices"
        params  = []
        if device_id:
            dev_sql += " WHERE id=?"; params.append(device_id)
        devs = [dict(r) for r in c.execute(dev_sql, params)]

        result = []
        for dev in devs:
            runs = [dict(r) for r in c.execute("""
                SELECT tr.id, tr.name, tr.fw_version, tr.created_at, tr.status,
                  tr.created_by,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id) as total,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Pass') as passed,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status IN ('Blocked','Fail')) as failed,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Blocked') as blocked,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Not Tested') as not_run,
                  (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status NOT IN ('Not Tested','N/A')) as executed
                FROM test_runs tr
                WHERE tr.device_id=?
                ORDER BY tr.created_at DESC, tr.id DESC
            """, (dev["id"],))]

            for run in runs:
                ex  = run["executed"] or 0
                pas = run["passed"]   or 0
                run["pass_rate"]     = round(pas / max(ex, 1) * 100, 1)
                run["completion"]    = round(ex  / max(run["total"] or 1, 1) * 100, 1)
                # Issues for this run
                run["open_issues"]   = c.execute(
                    "SELECT COUNT(*) FROM issues WHERE run_id=? AND status='Open'",
                    (run["id"],)).fetchone()[0]
                run["total_issues"]  = c.execute(
                    "SELECT COUNT(*) FROM issues WHERE run_id=?",
                    (run["id"],)).fetchone()[0]

            result.append({
                "device":  dev,
                "runs":    runs,
            })
        return result


def get_tc_version_matrix(device_id=None):
    """
    Returns a matrix: each TC × each run = status.
    Used for the history grid view.
    Optionally filtered by device.
    """
    with get_conn() as c:
        # Get runs
        if device_id:
            runs = [dict(r) for r in c.execute("""
                SELECT tr.id, tr.name, tr.fw_version, tr.created_at,
                       d.name as device_name, d.code as device_code, d.id as device_id
                FROM test_runs tr JOIN devices d ON tr.device_id=d.id
                WHERE tr.device_id=? ORDER BY tr.created_at ASC
            """, (device_id,))]
        else:
            runs = [dict(r) for r in c.execute("""
                SELECT tr.id, tr.name, tr.fw_version, tr.created_at,
                       d.name as device_name, d.code as device_code, d.id as device_id
                FROM test_runs tr JOIN devices d ON tr.device_id=d.id
                ORDER BY d.id, tr.created_at ASC
            """)]

        if not runs:
            return [], []

        run_ids = [r["id"] for r in runs]
        ph = ",".join("?" * len(run_ids))

        # Get all results for these runs
        rows = c.execute(f"""
            SELECT res.run_id, res.tc_id, res.status,
                   tc.tc_id as tc_ref, tc.name as tc_name,
                   tc.area_code, tc.priority
            FROM test_results res
            JOIN test_cases tc ON res.tc_id = tc.id
            WHERE res.run_id IN ({ph})
            ORDER BY tc.area_code, tc.tc_id, tc.name
        """, run_ids).fetchall()

        # Build matrix
        matrix = {}  # tc_db_id → {tc_ref, name, area_code, priority, results:{run_id:status}}
        for r in rows:
            key = r["tc_id"]
            if key not in matrix:
                matrix[key] = {
                    "tc_id":    key,
                    "tc_ref":   r["tc_ref"]  or "",
                    "name":     r["tc_name"] or "",
                    "area_code":r["area_code"] or "GEN",
                    "priority": r["priority"] or "High",
                    "results":  {}
                }
            matrix[key]["results"][r["run_id"]] = r["status"]

        return list(matrix.values()), runs


def get_issue_version_timeline():
    """
    For each issue, determine which FW versions it was open/fixed.
    Returns issues enriched with version timeline.
    """
    with get_conn() as c:
        issues = [dict(r) for r in c.execute("""
            SELECT i.*,
                   tc.tc_id as tc_ref, tc.name as tc_name,
                   tr.name as run_name, tr.fw_version, tr.created_at as run_date,
                   d.name as device_name, d.code as device_code, d.id as device_id
            FROM issues i
            LEFT JOIN test_cases tc ON i.tc_id = tc.id
            LEFT JOIN test_runs  tr ON i.run_id = tr.id
            LEFT JOIN devices    d  ON tr.device_id = d.id
            ORDER BY d.id, i.tc_id, i.created_at
        """)]

        # For each issue, find if the same TC passed or failed in other runs (same device)
        for iss in issues:
            if not iss.get("tc_id") or not iss.get("device_id"):
                iss["version_timeline"] = []
                continue
            timeline = c.execute("""
                SELECT tr.fw_version, tr.created_at, res.status,
                       tr.id as run_id
                FROM test_results res
                JOIN test_runs tr ON res.run_id = tr.id
                WHERE res.tc_id = ? AND tr.device_id = ?
                ORDER BY tr.created_at DESC, tr.id DESC
            """, (iss["tc_id"], iss["device_id"])).fetchall()
            iss["version_timeline"] = [dict(t) for t in timeline]

        return issues


def get_execution_trend():
    """
    For the 3-line trend chart.
    Returns per-device per-run: fw_version, executed count, pass count, total.
    """
    with get_conn() as c:
        rows = c.execute("""
            SELECT tr.id as run_id, tr.device_id, tr.fw_version, tr.name,
                   tr.created_at, d.name as device_name, d.code as device_code,
                   (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id) as total,
                   (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status!='Not Tested') as executed,
                   (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Pass') as passed,
                   (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status IN ('Blocked','Fail')) as failed
            FROM test_runs tr JOIN devices d ON tr.device_id=d.id
            ORDER BY d.id, tr.created_at ASC
        """).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            ex  = d["executed"] or 0
            pas = d["passed"]   or 0
            d["pass_rate"]  = round(pas / max(ex, 1) * 100, 1)
            d["completion"] = round(ex  / max(d["total"] or 1, 1) * 100, 1)
            result.append(d)
        return result

# ═══════════════════════════════════════════════════════════════════════════
# PLANNING MODULE — Release tasks, milestones, customer bugs, features
# ═══════════════════════════════════════════════════════════════════════════

def init_planning_db():
    """Create planning module tables."""
    with get_conn() as c:
        c.executescript("""
        -- Release task board (from SWTasks&ReleasePlan)
        CREATE TABLE IF NOT EXISTS release_tasks (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id     TEXT,
            category    TEXT,
            title       TEXT NOT NULL,
            type        TEXT,
            owner       TEXT,
            applies_to  TEXT,  -- comma: Elytone,SAudio,Arvus,EliteImage
            priority    TEXT DEFAULT 'P2',
            status      TEXT DEFAULT 'Pending',
            pic         TEXT,
            project_eta TEXT,
            rd_eta      TEXT,
            effort      TEXT,
            rd_comment  TEXT,
            latest_update TEXT,
            created_at  TEXT DEFAULT (datetime('now')),
            updated_at  TEXT DEFAULT (datetime('now'))
        );

        -- Release milestones / build timeline
        CREATE TABLE IF NOT EXISTS release_milestones (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            milestone_id TEXT,
            version     TEXT,
            features    TEXT,
            dev_date    TEXT,
            sqa_date    TEXT,
            release_date TEXT,
            notes       TEXT,
            status      TEXT DEFAULT 'Planned',
            created_at  TEXT DEFAULT (datetime('now')),
            updated_at  TEXT DEFAULT (datetime('now'))
        );

        -- Customer bug tracker (from Customer bug list)
        CREATE TABLE IF NOT EXISTS customer_bugs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            bug_id      TEXT,
            date_reported TEXT,
            customer    TEXT,
            feedback    TEXT NOT NULL,
            issue_type  TEXT,
            solution    TEXT,
            sprint      TEXT,
            eta         TEXT,
            version_fixed TEXT,
            resolved    TEXT DEFAULT 'No',
            resolved_date TEXT,
            environment TEXT,
            created_at  TEXT DEFAULT (datetime('now')),
            updated_at  TEXT DEFAULT (datetime('now'))
        );

        -- Project milestones (EVT/DVT/PVT)
        CREATE TABLE IF NOT EXISTS project_milestones (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            customer    TEXT,
            phase       TEXT,
            start_date  TEXT,
            end_date    TEXT,
            status      TEXT DEFAULT 'Planned',
            notes       TEXT,
            created_at  TEXT DEFAULT (datetime('now'))
        );

        -- Feature / PRD tracker
        CREATE TABLE IF NOT EXISTS features (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            product     TEXT,
            category    TEXT,
            feature     TEXT NOT NULL,
            detail      TEXT,
            status      TEXT DEFAULT 'TODO',
            pic         TEXT,
            priority    TEXT,
            release_plan TEXT,
            notes       TEXT,
            last_update TEXT,
            created_at  TEXT DEFAULT (datetime('now')),
            updated_at  TEXT DEFAULT (datetime('now'))
        );
        -- Custom calendar events
        CREATE TABLE IF NOT EXISTS calendar_events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            title       TEXT NOT NULL,
            event_date  TEXT NOT NULL,
            end_date    TEXT,
            event_type  TEXT DEFAULT 'Note',
            color       TEXT DEFAULT 'var(--amber)',
            description TEXT,
            created_by  TEXT,
            created_at  TEXT DEFAULT (datetime('now'))
        );
        """)

def get_calendar_events():
    with get_conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM calendar_events ORDER BY event_date")]

def create_calendar_event(title, event_date, end_date=None, event_type='Note', color='var(--amber)', description='', created_by=''):
    with get_conn() as c:
        cur = c.execute(
            "INSERT INTO calendar_events(title,event_date,end_date,event_type,color,description,created_by) VALUES(?,?,?,?,?,?,?)",
            (title, event_date, end_date, event_type, color, description, created_by))
        return cur.lastrowid

def delete_calendar_event(eid):
    with get_conn() as c:
        c.execute("DELETE FROM calendar_events WHERE id=?", (eid,))

# ── Release Tasks ───────────────────────────────────────────────────────────
def get_release_tasks(category=None, status=None, priority=None, search=None):
    sql = "SELECT * FROM release_tasks WHERE 1=1"
    params = []
    if category: sql += " AND category=?";  params.append(category)
    if status:   sql += " AND status=?";    params.append(status)
    if priority: sql += " AND priority=?";  params.append(priority)
    if search:
        s = f"%{search}%"
        sql += " AND (title LIKE ? OR pic LIKE ? OR category LIKE ?)"
        params += [s, s, s]
    sql += " ORDER BY CASE priority WHEN 'P1' THEN 1 WHEN 'P2' THEN 2 WHEN 'P3' THEN 3 ELSE 4 END, task_id"
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, params)]

def get_release_task_categories():
    with get_conn() as c:
        return [r[0] for r in c.execute("SELECT DISTINCT category FROM release_tasks WHERE category IS NOT NULL ORDER BY category")]

def create_release_task(data):
    with get_conn() as c:
        cur = c.execute("""INSERT INTO release_tasks
            (task_id,category,title,type,owner,applies_to,priority,status,
             pic,project_eta,rd_eta,effort,rd_comment,latest_update)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (data.get('task_id',''), data.get('category',''), data['title'],
             data.get('type',''), data.get('owner',''), data.get('applies_to',''),
             data.get('priority','P2'), data.get('status','Pending'),
             data.get('pic',''), data.get('project_eta',''), data.get('rd_eta',''),
             data.get('effort',''), data.get('rd_comment',''), data.get('latest_update','')))
        return cur.lastrowid

def update_release_task(tid, **kwargs):
    allowed = {'category','title','type','owner','applies_to','priority','status',
               'pic','project_eta','rd_eta','effort','rd_comment','latest_update','task_id'}
    fields = {k: v for k, v in kwargs.items() if k in allowed}
    if not fields: return
    fields['updated_at'] = datetime.now().isoformat()
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE release_tasks SET {sets} WHERE id=?",
                  list(fields.values()) + [tid])

def delete_release_task(tid):
    with get_conn() as c:
        c.execute("DELETE FROM release_tasks WHERE id=?", (tid,))

# ── Release Milestones ───────────────────────────────────────────────────────
def get_release_milestones():
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM release_milestones ORDER BY release_date, id")]

def create_release_milestone(data):
    with get_conn() as c:
        cur = c.execute("""INSERT INTO release_milestones
            (milestone_id,version,features,dev_date,sqa_date,release_date,notes,status)
            VALUES(?,?,?,?,?,?,?,?)""",
            (data.get('milestone_id',''), data.get('version',''),
             data.get('features',''), data.get('dev_date',''),
             data.get('sqa_date',''), data.get('release_date',''),
             data.get('notes',''), data.get('status','Planned')))
        return cur.lastrowid

def update_release_milestone(mid, **kwargs):
    allowed = {'milestone_id','version','features','dev_date','sqa_date',
               'release_date','notes','status'}
    fields = {k: v for k, v in kwargs.items() if k in allowed}
    if not fields: return
    fields['updated_at'] = datetime.now().isoformat()
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE release_milestones SET {sets} WHERE id=?",
                  list(fields.values()) + [mid])

def delete_release_milestone(mid):
    with get_conn() as c:
        c.execute("DELETE FROM release_milestones WHERE id=?", (mid,))

# ── Customer Bugs ────────────────────────────────────────────────────────────
def get_customer_bugs(customer=None, resolved=None, search=None):
    sql = "SELECT * FROM customer_bugs WHERE 1=1"
    params = []
    if customer: sql += " AND customer=?";  params.append(customer)
    if resolved: sql += " AND resolved=?";  params.append(resolved)
    if search:
        s = f"%{search}%"
        sql += " AND (feedback LIKE ? OR bug_id LIKE ? OR customer LIKE ?)"
        params += [s, s, s]
    sql += " ORDER BY date_reported DESC, id DESC"
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, params)]

def create_customer_bug(data):
    with get_conn() as c:
        cur = c.execute("""INSERT INTO customer_bugs
            (bug_id,date_reported,customer,feedback,issue_type,solution,
             sprint,eta,version_fixed,resolved,resolved_date,environment)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (data.get('bug_id',''), data.get('date_reported',''),
             data.get('customer',''), data['feedback'], data.get('issue_type',''),
             data.get('solution',''), data.get('sprint',''), data.get('eta',''),
             data.get('version_fixed',''), data.get('resolved','No'),
             data.get('resolved_date',''), data.get('environment','')))
        return cur.lastrowid

def update_customer_bug(bid, **kwargs):
    allowed = {'bug_id','date_reported','customer','feedback','issue_type','solution',
               'sprint','eta','version_fixed','resolved','resolved_date','environment'}
    fields = {k: v for k, v in kwargs.items() if k in allowed}
    if not fields: return
    fields['updated_at'] = datetime.now().isoformat()
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE customer_bugs SET {sets} WHERE id=?",
                  list(fields.values()) + [bid])

def delete_customer_bug(bid):
    with get_conn() as c:
        c.execute("DELETE FROM customer_bugs WHERE id=?", (bid,))

# ── Project Milestones (EVT/DVT/PVT) ────────────────────────────────────────
def get_project_milestones():
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM project_milestones ORDER BY customer, id")]

def upsert_project_milestone(customer, phase, start_date, end_date, status='Planned', notes=''):
    with get_conn() as c:
        existing = c.execute(
            "SELECT id FROM project_milestones WHERE customer=? AND phase=?",
            (customer, phase)).fetchone()
        if existing:
            c.execute("""UPDATE project_milestones
                SET start_date=?, end_date=?, status=?, notes=?
                WHERE id=?""", (start_date, end_date, status, notes, existing[0]))
        else:
            c.execute("""INSERT INTO project_milestones
                (customer,phase,start_date,end_date,status,notes) VALUES(?,?,?,?,?,?)""",
                (customer, phase, start_date, end_date, status, notes))

# ── Features ─────────────────────────────────────────────────────────────────
def get_features(product=None, status=None, search=None):
    sql = "SELECT * FROM features WHERE 1=1"
    params = []
    if product: sql += " AND product=?";  params.append(product)
    if status:  sql += " AND status=?";   params.append(status)
    if search:
        s = f"%{search}%"
        sql += " AND (feature LIKE ? OR category LIKE ? OR pic LIKE ?)"
        params += [s, s, s]
    sql += " ORDER BY product, category, id"
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, params)]

def get_feature_products():
    with get_conn() as c:
        return [r[0] for r in c.execute(
            "SELECT DISTINCT product FROM features WHERE product IS NOT NULL ORDER BY product")]

def create_feature(data):
    with get_conn() as c:
        cur = c.execute("""INSERT INTO features
            (product,category,feature,detail,status,pic,priority,release_plan,notes,last_update)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (data.get('product',''), data.get('category',''), data['feature'],
             data.get('detail',''), data.get('status','TODO'), data.get('pic',''),
             data.get('priority',''), data.get('release_plan',''),
             data.get('notes',''), data.get('last_update','')))
        return cur.lastrowid

def update_feature(fid, **kwargs):
    allowed = {'product','category','feature','detail','status','pic',
               'priority','release_plan','notes','last_update'}
    fields = {k: v for k, v in kwargs.items() if k in allowed}
    if not fields: return
    fields['updated_at'] = datetime.now().isoformat()
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE features SET {sets} WHERE id=?",
                  list(fields.values()) + [fid])

def delete_feature(fid):
    with get_conn() as c:
        c.execute("DELETE FROM features WHERE id=?", (fid,))

# ── Bulk import from Excel ────────────────────────────────────────────────────
def import_planning_excel(file_bytes):
    """Import all planning sheets from Elytone release planning Excel."""
    import io, re, openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)

    def cell(row, idx, default=''):
        if idx >= len(row): return default
        v = row[idx]
        if v is None: return default
        s = str(v).strip()
        # Clean up datetime objects displayed as strings
        s = re.sub(r'\s00:00:00$', '', s)
        return s

    counts = {}

    # ── Sheet 1: SWTasks&RelasePlan ─────────────────────────────────────────
    if 'SWTasks&RelasePlan' in wb.sheetnames:
        ws = wb['SWTasks&RelasePlan']
        rows = list(ws.iter_rows(values_only=True))
        n = 0
        last_cat = ''
        for row in rows[3:]:  # header at row 3 (index 2)
            if not any(v for v in row): continue
            task_id  = cell(row, 0)
            category = cell(row, 1) or last_cat
            title    = cell(row, 2)
            if not title or title.lower() in ('feature/task','request'): continue
            if category: last_cat = category

            # applies_to: columns 5-8 (Elytone, SAudio, Arvus, EliteImage)
            applies = []
            labels  = ['Elytone','SAudio','Arvus','EliteImage']
            for i, lbl in enumerate(labels, 5):
                if i < len(row) and row[i] and str(row[i]).strip() in ('v','V','✓','x','yes'):
                    applies.append(lbl)

            # Detect ETA, Priority, Status, PIC from remaining cols
            remaining = [cell(row, i) for i in range(5, len(row))]
            priority   = next((v for v in remaining if re.match(r'P[1-4]', v)), 'P3')
            status_val = next((v for v in remaining if v in
                ('DONE','On-going','Deferred','Not works yet','Pending','TBD')), 'Pending')
            # ETA = first date-like value
            eta_val    = next((v for v in remaining if re.search(r'\d{4}[-/]\d{1,2}', v)), '')
            pic_val    = cell(row, 13) if len(row) > 13 else ''
            comment    = cell(row, 16) if len(row) > 16 else ''

            create_release_task({
                'task_id': task_id, 'category': category, 'title': title,
                'type': cell(row, 3), 'owner': cell(row, 4),
                'applies_to': ','.join(applies),
                'priority': priority, 'status': status_val,
                'pic': pic_val, 'project_eta': eta_val,
                'rd_comment': comment,
            })
            n += 1
        counts['release_tasks'] = n

    # ── Sheet 2: Build release Milestone ────────────────────────────────────
    if 'Build release Milestone' in wb.sheetnames:
        ws = wb['Build release Milestone']
        rows = list(ws.iter_rows(values_only=True))
        n = 0
        for row in rows[2:]:  # Col A blank, B=ID, C=features, D=dev, E=release, F=version, G=notes
            if not any(v for v in row): continue
            mid      = cell(row, 1)
            features = cell(row, 2)
            if not features or features in ('General Feature','-'): continue
            dev_raw  = cell(row, 3)
            rel_raw  = cell(row, 4)
            version  = cell(row, 5)
            notes    = cell(row, 6)
            # Split dev/sqa from "DEV: 2025/10/15\nSQA: 2025/10/22" format
            dev_date = sqa_date = ''
            dm = re.search(r'DEV[:\s]+(\d{4}[\/\-]\d+[\/\-]\d+)', dev_raw or '')
            sm = re.search(r'S[QE]A[:\s]+(\d{4}[\/\-]\d+[\/\-]\d+)', dev_raw or '')
            if dm: dev_date = dm.group(1)
            if sm: sqa_date = sm.group(1)
            if not dev_date: dev_date = re.sub(r'\s00:00:00','', dev_raw or '')
            create_release_milestone({
                'milestone_id': mid, 'version': version,
                'features': features[:500],
                'dev_date': dev_date, 'sqa_date': sqa_date,
                'release_date': re.sub(r'\s00:00:00','', rel_raw or ''),
                'notes': notes, 'status': 'Released' if version else 'Planned',
            })
            n += 1
        counts['release_milestones'] = n

    # ── Sheet 3: Customer bug list ───────────────────────────────────────────
    if 'Customer bug list' in wb.sheetnames:
        ws = wb['Customer bug list']
        rows = list(ws.iter_rows(values_only=True))
        n = 0
        for row in rows[1:]:
            if not any(v for v in row): continue
            date_rep = re.sub(r'\s00:00:00','', cell(row, 0))
            bug_id   = cell(row, 1)
            customer = cell(row, 2)
            feedback = cell(row, 3)
            if not feedback or feedback in ('Customer Feedback',): continue
            create_customer_bug({
                'bug_id': bug_id, 'date_reported': date_rep,
                'customer': customer, 'feedback': feedback[:500],
                'issue_type': cell(row, 4), 'solution': cell(row, 5)[:300],
                'sprint': cell(row, 6), 'version_fixed': cell(row, 10),
                'resolved': 'Yes' if cell(row, 8).lower() in ('yes','resolved') else 'No',
            })
            n += 1
        counts['customer_bugs'] = n

    # ── Sheet 4: Milestones (EVT/DVT/PVT) ───────────────────────────────────
    if 'Milestones' in wb.sheetnames:
        ws = wb['Milestones']
        rows = list(ws.iter_rows(values_only=True))
        for row in rows[2:]:  # col A is blank, data starts col B (idx 1)
            if not any(v for v in row): continue
            customer = cell(row, 1)
            phase    = cell(row, 2)
            start    = re.sub(r'\s00:00:00','', cell(row, 3))
            end      = re.sub(r'\s00:00:00','', cell(row, 4))
            if customer and phase:
                upsert_project_milestone(customer, phase, start, end)
        counts['project_milestones'] = len(get_project_milestones())

    # ── Build release Milestone — fix column offsets too ─────────────────────
    # Col A blank, data: B=ID, C=features, D=dev_date, E=release_date, F=version, G=notes
    # Already imported above but with wrong col offsets — fix is in the import below

    # ── Sheet 5: ArvusPRD ────────────────────────────────────────────────────
    if 'ArvusPRD' in wb.sheetnames:
        ws = wb['ArvusPRD']
        rows = list(ws.iter_rows(values_only=True))
        last_cat = ''
        n = 0
        skip_labels = {'primary features overview','additional features','feature','detail',
                       'inputs','output','headphone','ir control','decode','render',
                       'dsp','channel and sample rate','source bit support',
                       'additional features overview','feature overview'}
        valid_statuses = {'done','todo','deffered','n/a','on-going','tbd','duplicated',
                          'not ready','wip','pending','in progress','deferred','cancelled'}
        for row in rows[1:]:
            if not any(v for v in row): continue
            # Col A=blank, B=category, C=feature, D=status, E=detail
            #     F=pic, G=notes, H=last_update, I=priority
            cat_raw = cell(row, 1)   # col B
            feature = cell(row, 2)   # col C
            if not feature: continue
            if cat_raw and cat_raw.lower() not in ('primary features overview','additional features'):
                last_cat = cat_raw
            if feature.lower() in skip_labels: continue
            if len(feature) > 120: continue
            raw_status = cell(row, 3)  # col D
            status = raw_status if raw_status.lower() in valid_statuses else 'TODO'
            detail  = cell(row, 4)[:300]  # col E
            pic     = cell(row, 5)        # col F
            pri     = cell(row, 8)        # col I
            create_feature({
                'product': 'ARVUS', 'category': last_cat, 'feature': feature,
                'detail': detail, 'status': status,
                'pic': pic, 'priority': pri,
                'release_plan': cell(row, 7),   # col H
                'notes': cell(row, 6),           # col G
                'last_update': re.sub(r'\s00:00:00','', cell(row, 5)),
            })
            n += 1
        counts['features_arvus'] = n

    # ── Sheet 6: VID Feature & Function ─────────────────────────────────────
    if 'VID Feature & Function' in wb.sheetnames:
        ws = wb['VID Feature & Function']
        rows = list(ws.iter_rows(values_only=True))
        n = 0
        for row in rows[2:]:
            if not any(v for v in row): continue
            cat     = cell(row, 0)
            feature = cell(row, 1)
            if not feature or feature.lower() in ('category','feature name'): continue
            create_feature({
                'product': 'VID', 'category': cat, 'feature': feature,
                'detail': cell(row, 2)[:300],
                'status': 'TODO',
                'notes': cell(row, 5)[:200],
            })
            n += 1
        counts['features_vid'] = n

    return counts

# ═══════════════════════════════════════════════════════════════════════════
# FUSION FEATURES — Attachments, Test Plans, Roles, Sections, Retest
# ═══════════════════════════════════════════════════════════════════════════

def init_fusion_db():
    """Create fusion feature tables."""
    with get_conn() as c:
        c.executescript("""
        -- File attachments on test results
        CREATE TABLE IF NOT EXISTS attachments (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id      INTEGER,
            tc_id       INTEGER,
            issue_id    INTEGER,
            filename    TEXT NOT NULL,
            filepath    TEXT NOT NULL,
            filetype    TEXT,
            filesize    INTEGER,
            uploaded_by TEXT,
            uploaded_at TEXT DEFAULT (datetime('now'))
        );

        -- Test Plans (group multiple runs into a release plan)
        CREATE TABLE IF NOT EXISTS test_plans (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            description TEXT,
            milestone   TEXT,
            status      TEXT DEFAULT 'Active',
            created_by  TEXT,
            created_at  TEXT DEFAULT (datetime('now')),
            updated_at  TEXT DEFAULT (datetime('now'))
        );

        -- Plan → Run mapping
        CREATE TABLE IF NOT EXISTS plan_runs (
            plan_id INTEGER,
            run_id  INTEGER,
            PRIMARY KEY (plan_id, run_id)
        );

        -- User roles
        CREATE TABLE IF NOT EXISTS user_roles (
            tester_name TEXT PRIMARY KEY,
            role        TEXT DEFAULT 'Tester',
            can_admin   INTEGER DEFAULT 0,
            can_approve INTEGER DEFAULT 0,
            can_execute INTEGER DEFAULT 1,
            can_view    INTEGER DEFAULT 1,
            updated_at  TEXT DEFAULT (datetime('now'))
        );

        -- TC sections / folders
        CREATE TABLE IF NOT EXISTS tc_sections (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            parent_id   INTEGER,
            description TEXT,
            sort_order  INTEGER DEFAULT 0
        );

        -- Step-level results
        CREATE TABLE IF NOT EXISTS step_results (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id      INTEGER NOT NULL,
            tc_id       INTEGER NOT NULL,
            step_index  INTEGER NOT NULL,
            step_text   TEXT,
            expected    TEXT,
            status      TEXT DEFAULT 'Not Tested',
            actual      TEXT,
            tester      TEXT,
            executed_at TEXT DEFAULT (datetime('now')),
            UNIQUE(run_id, tc_id, step_index)
        );

        """)
    # Safe column additions (silently ignored if already exist)
    safe_cols = [
        ("tc_sections",  "id",               "INTEGER PRIMARY KEY"),  # check table exists
        ("test_cases",   "section_id",        "INTEGER DEFAULT NULL"),
        ("test_cases",   "approval_status",   "TEXT DEFAULT 'Draft'"),
        ("test_cases",   "approved_by",       "TEXT"),
        ("test_cases",   "approved_at",       "TEXT"),
        ("test_results", "needs_retest",      "INTEGER DEFAULT 0"),
        ("test_results", "assigned_to",       "TEXT"),
    ]
    with get_conn() as c2:
        for tbl, col, typ in safe_cols:
            if col == "id": continue  # skip check col
            existing = [r[1] for r in c2.execute(f"PRAGMA table_info({tbl})")]
            if col not in existing:
                try:
                    c2.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {typ}")
                except Exception:
                    pass  # already exists

# ── Attachments ──────────────────────────────────────────────────────────────
def save_attachment(run_id, tc_id, issue_id, filename, filepath, filetype, filesize, uploaded_by):
    with get_conn() as c:
        cur = c.execute("""INSERT INTO attachments
            (run_id,tc_id,issue_id,filename,filepath,filetype,filesize,uploaded_by)
            VALUES(?,?,?,?,?,?,?,?)""",
            (run_id, tc_id, issue_id, filename, filepath, filetype, filesize, uploaded_by))
        return cur.lastrowid

def get_attachments(run_id=None, tc_id=None, issue_id=None):
    sql = "SELECT * FROM attachments WHERE 1=1"
    params = []
    if run_id:   sql += " AND run_id=?";   params.append(run_id)
    if tc_id:    sql += " AND tc_id=?";    params.append(tc_id)
    if issue_id: sql += " AND issue_id=?"; params.append(issue_id)
    sql += " ORDER BY uploaded_at DESC"
    with get_conn() as c:
        return [dict(r) for r in c.execute(sql, params)]

def delete_attachment(att_id):
    with get_conn() as c:
        row = c.execute("SELECT filepath FROM attachments WHERE id=?", (att_id,)).fetchone()
        c.execute("DELETE FROM attachments WHERE id=?", (att_id,))
        return row["filepath"] if row else None

# ── Test Plans ───────────────────────────────────────────────────────────────
def get_test_plans():
    with get_conn() as c:
        plans = [dict(r) for r in c.execute(
            "SELECT * FROM test_plans ORDER BY created_at DESC")]
        for p in plans:
            p["runs"] = [dict(r) for r in c.execute("""
                SELECT tr.id, tr.name, tr.fw_version, tr.status,
                       d.code as device_code, d.name as device_name,
                       (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id) as total,
                       (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status='Pass') as passed,
                       (SELECT COUNT(*) FROM test_results r WHERE r.run_id=tr.id AND r.status IN ('Blocked','Fail')) as failed
                FROM test_runs tr JOIN devices d ON tr.device_id=d.id
                JOIN plan_runs pr ON pr.run_id=tr.id
                WHERE pr.plan_id=?""", (p["id"],))]
            p["total_runs"] = len(p["runs"])
            all_passed = sum(r["passed"] for r in p["runs"])
            all_total  = sum(r["total"]  for r in p["runs"])
            all_failed = sum(r["failed"] for r in p["runs"])
            p["pass_rate"] = round(all_passed / max(all_passed + all_failed, 1) * 100, 1)
            p["total_tcs"] = all_total
        return plans

def create_test_plan(name, description="", milestone="", created_by=""):
    with get_conn() as c:
        cur = c.execute("""INSERT INTO test_plans(name,description,milestone,created_by)
            VALUES(?,?,?,?)""", (name, description, milestone, created_by))
        return cur.lastrowid

def update_test_plan(plan_id, **kwargs):
    allowed = {"name","description","milestone","status"}
    fields  = {k:v for k,v in kwargs.items() if k in allowed}
    if not fields: return
    fields["updated_at"] = datetime.now().isoformat()
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE test_plans SET {sets} WHERE id=?",
                  list(fields.values()) + [plan_id])

def delete_test_plan(plan_id):
    with get_conn() as c:
        c.execute("DELETE FROM plan_runs WHERE plan_id=?", (plan_id,))
        c.execute("DELETE FROM test_plans WHERE id=?", (plan_id,))

def add_run_to_plan(plan_id, run_id):
    with get_conn() as c:
        c.execute("INSERT OR IGNORE INTO plan_runs(plan_id,run_id) VALUES(?,?)",
                  (plan_id, run_id))

def remove_run_from_plan(plan_id, run_id):
    with get_conn() as c:
        c.execute("DELETE FROM plan_runs WHERE plan_id=? AND run_id=?",
                  (plan_id, run_id))

# ── User Roles ───────────────────────────────────────────────────────────────
ROLE_PERMISSIONS = {
    "Admin":   {"can_admin":1,"can_approve":1,"can_execute":1,"can_view":1},
    "SQA Lead":{"can_admin":0,"can_approve":1,"can_execute":1,"can_view":1},
    "SQA":     {"can_admin":0,"can_approve":0,"can_execute":1,"can_view":1},
    "Viewer":  {"can_admin":0,"can_approve":0,"can_execute":0,"can_view":1},
}

def get_user_roles():
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM user_roles ORDER BY can_admin DESC, can_approve DESC, tester_name")]

def set_user_role(tester_name, role):
    perms = ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS["SQA"])
    with get_conn() as c:
        c.execute("""INSERT INTO user_roles(tester_name,role,can_admin,can_approve,can_execute,can_view)
            VALUES(?,?,?,?,?,?)
            ON CONFLICT(tester_name) DO UPDATE SET
            role=excluded.role, can_admin=excluded.can_admin,
            can_approve=excluded.can_approve, can_execute=excluded.can_execute""",
            (tester_name, role, perms["can_admin"], perms["can_approve"],
             perms["can_execute"], perms["can_view"]))

# ── TC Sections ──────────────────────────────────────────────────────────────
def get_sections():
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM tc_sections ORDER BY parent_id NULLS FIRST, sort_order, name")]

def create_section(name, parent_id=None, description=""):
    with get_conn() as c:
        cur = c.execute("INSERT INTO tc_sections(name,parent_id,description) VALUES(?,?,?)",
                        (name, parent_id, description))
        return cur.lastrowid

def update_section(sec_id, **kwargs):
    allowed = {"name","parent_id","description","sort_order"}
    fields  = {k:v for k,v in kwargs.items() if k in allowed}
    if not fields: return
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_conn() as c:
        c.execute(f"UPDATE tc_sections SET {sets} WHERE id=?",
                  list(fields.values()) + [sec_id])

def delete_section(sec_id):
    with get_conn() as c:
        c.execute("UPDATE test_cases SET section_id=NULL WHERE section_id=?", (sec_id,))
        c.execute("DELETE FROM tc_sections WHERE id=?", (sec_id,))

def assign_tc_to_section(tc_id, section_id):
    with get_conn() as c:
        c.execute("UPDATE test_cases SET section_id=? WHERE id=?", (section_id, tc_id))

# ── Step-level results ───────────────────────────────────────────────────────
def save_step_result(run_id, tc_id, step_index, step_text, expected, status, actual="", tester=""):
    with get_conn() as c:
        c.execute("""INSERT INTO step_results
            (run_id,tc_id,step_index,step_text,expected,status,actual,tester,executed_at)
            VALUES(?,?,?,?,?,?,?,?,datetime('now'))
            ON CONFLICT(run_id,tc_id,step_index) DO UPDATE SET
            status=excluded.status, actual=excluded.actual,
            tester=excluded.tester, executed_at=excluded.executed_at""",
            (run_id, tc_id, step_index, step_text, expected, status, actual, tester))

def get_step_results(run_id, tc_id):
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM step_results WHERE run_id=? AND tc_id=? ORDER BY step_index",
            (run_id, tc_id))]

# ── TC Approval ───────────────────────────────────────────────────────────────
def approve_test_case(tc_id, approver):
    with get_conn() as c:
        c.execute("""UPDATE test_cases SET
            approval_status='Approved', approved_by=?, approved_at=datetime('now')
            WHERE id=?""", (approver, tc_id))

def reject_test_case(tc_id, approver):
    with get_conn() as c:
        c.execute("UPDATE test_cases SET approval_status='Rejected', approved_by=? WHERE id=?",
                  (approver, tc_id))

def get_pending_approvals():
    with get_conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM test_cases WHERE approval_status='Draft' ORDER BY created_at DESC")]

# ── Retest + Assignment ───────────────────────────────────────────────────────
def flag_needs_retest(run_id, tc_id, flag=1):
    with get_conn() as c:
        c.execute("""UPDATE test_results SET needs_retest=?
            WHERE run_id=? AND tc_id=?""", (flag, run_id, tc_id))

def assign_tc_to_tester(run_id, tc_ids, tester):
    with get_conn() as c:
        for tc_id in tc_ids:
            c.execute("""UPDATE test_results SET assigned_to=?
                WHERE run_id=? AND tc_id=?""", (tester, run_id, tc_id))

def get_tester_workload(run_id):
    with get_conn() as c:
        return [dict(r) for r in c.execute("""
            SELECT assigned_to as tester,
                   COUNT(*) as total,
                   SUM(CASE WHEN status='Pass' THEN 1 ELSE 0 END) as done
            FROM test_results
            WHERE run_id=? AND assigned_to IS NOT NULL AND assigned_to != ''
            GROUP BY assigned_to""", (run_id,))]
