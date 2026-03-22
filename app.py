"""
ElytestTMS — Flask + SocketIO backend
Elytone Electronics Internal Test Management System
"""
from flask import Flask, render_template, request, jsonify, send_file
from flask_socketio import SocketIO
import io, os
import db, jira_client, excel_io

# ── App setup ───────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "elytone-tms-dev-key-change-in-prod")

# Use eventlet in production, threading in dev
async_mode = "eventlet" if os.environ.get("RENDER") else "threading"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode=async_mode)

_ready = False

@app.before_request
def startup():
    global _ready
    if not _ready:
        db.init_db()
        db.init_planning_db()
        db.init_fusion_db()
        flag = os.path.join(os.path.dirname(db.DB_PATH), "seeded.flag")
        if not os.path.exists(flag):
            try:
                import seed_data; seed_data.seed()
                open(flag, "w").close()
            except Exception as e:
                print(f"[seed] {e}")
        _ready = True

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/health")
def health():
    """Health check endpoint for Render and monitoring."""
    return jsonify({"status": "ok", "version": "1.0.0"})

# ── Devices ─────────────────────────────────────────────────────────────────
@app.route("/api/devices", methods=["GET"])
def api_devices(): return jsonify(db.get_devices())

@app.route("/api/devices", methods=["POST"])
def api_create_device():
    d = request.json
    try:
        did = db.create_device(d["name"], d["code"], d.get("description", ""))
        return jsonify({"id": did})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/devices/<int:did>", methods=["PUT"])
def api_update_device(did):
    d = request.json
    db.update_device(did, d["name"], d.get("description", ""))
    return jsonify({"ok": True})

@app.route("/api/devices/<int:did>", methods=["DELETE"])
def api_delete_device(did):
    db.delete_device(did)
    return jsonify({"ok": True})

@app.route("/api/areas")
def api_areas(): return jsonify(db.get_areas())

@app.route("/api/areas", methods=["POST"])
def api_create_area():
    d = request.json
    db.upsert_area(d["code"].upper(), d["name"])
    return jsonify({"ok": True})

# ── Testers ──────────────────────────────────────────────────────────────────
@app.route("/api/testers")
def api_testers(): return jsonify(db.get_testers())

@app.route("/api/testers", methods=["POST"])
def api_add_tester():
    d = request.json
    ok = db.add_tester(d["name"], d.get("role", "SQA"))
    return jsonify({"ok": ok})

@app.route("/api/testers/<int:tid>", methods=["DELETE"])
def api_remove_tester(tid):
    db.remove_tester(tid)
    return jsonify({"ok": True})

# ── Settings ─────────────────────────────────────────────────────────────────
@app.route("/api/settings")
def api_get_settings():
    s = db.get_all_settings()
    s["jira_url"]        = jira_client.JIRA_URL
    s["jira_email"]      = jira_client.JIRA_EMAIL
    s["jira_project"]    = jira_client.PROJECT_KEY
    s["jira_configured"] = str(jira_client.is_configured())
    return jsonify(s)

@app.route("/api/settings", methods=["POST"])
def api_save_settings():
    for k, v in (request.json or {}).items():
        if k not in ("jira_url", "jira_email", "jira_project"):
            db.set_setting(k, v)
    return jsonify({"ok": True})

# ── Test Cases ────────────────────────────────────────────────────────────────
@app.route("/api/test-cases")
def api_test_cases():
    return jsonify(db.get_test_cases(
        area_code=request.args.get("area"),
        priority =request.args.get("priority"),
        search   =request.args.get("q"),
    ))

@app.route("/api/test-cases", methods=["POST"])
def api_create_tc():
    d = request.json
    try:
        tid = db.create_test_case(
            d.get("tc_id", ""), d["name"], d.get("description", ""),
            d.get("steps", ""), d.get("expected_result", ""),
            d.get("priority", "High"), d.get("area_code", "GEN"), d.get("tags", ""))
        socketio.emit("tc_added", {"count": db.count_test_cases()})
        return jsonify({"id": tid})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/test-cases/<int:tid>", methods=["PUT"])
def api_update_tc(tid):
    db.update_test_case(tid, **request.json)
    return jsonify({"ok": True})

@app.route("/api/test-cases/<int:tid>", methods=["DELETE"])
def api_delete_tc(tid):
    db.delete_test_case(tid)
    return jsonify({"ok": True})

@app.route("/api/test-cases/<int:tid>/history")
def api_tc_history(tid):
    return jsonify(db.get_tc_history(tid))

@app.route("/api/test-cases/delete-all", methods=["POST"])
def api_delete_all_tcs():
    db.delete_all_test_cases()
    return jsonify({"ok": True})

# ── Runs ──────────────────────────────────────────────────────────────────────
@app.route("/api/runs")
def api_runs():
    return jsonify(db.get_runs(request.args.get("device_id")))

@app.route("/api/runs", methods=["POST"])
def api_create_run():
    d = request.json
    try:
        rid = db.create_run(d["device_id"], d["name"],
                            d.get("fw_version", ""), d.get("created_by", ""), d.get("notes", ""))
        socketio.emit("run_created", {"run_id": rid})
        return jsonify({"id": rid})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/runs/<int:rid>")
def api_run_detail(rid):
    run = db.get_run(rid)
    if not run: return jsonify({"error": "Not found"}), 404
    # Sync new TCs into run — do it synchronously but with a simple try/except
    try:
        db.sync_run_with_tc_library(rid)
    except Exception as e:
        print(f"[sync] warning: {e}")
    results    = db.get_run_results(rid)
    stats      = db.get_run_stats(rid)
    area_stats = db.get_area_stats(rid)
    issues     = db.get_issues(run_id=rid)
    return jsonify({"run": run, "results": results, "stats": stats,
                    "area_stats": area_stats, "issues": issues})

@app.route("/api/runs/<int:rid>", methods=["PUT"])
def api_update_run(rid):
    db.update_run(rid, **request.json)
    return jsonify({"ok": True})

@app.route("/api/runs/<int:rid>", methods=["DELETE"])
def api_delete_run(rid):
    db.delete_run(rid)
    return jsonify({"ok": True})

@app.route("/api/runs/<int:rid>/result", methods=["POST"])
def api_update_result(rid):
    d       = request.json
    tc_id   = d["tc_id"]
    status  = d["status"]
    notes   = d.get("notes", "")
    tester  = d.get("tester", "")

    db.update_result(rid, tc_id, status, notes, tester)
    stats = db.get_run_stats(rid)

    # Auto-create issue when TC is marked Fail or Blocked
    auto_issue = None
    if status in ("Blocked",):
        # Check if issue already exists for this TC + run
        existing = db.get_issues(run_id=rid)
        already  = any(i.get("tc_id") == tc_id for i in existing)
        if not already:
            tc   = db.get_test_case(tc_id)
            run  = db.get_run(rid)
            if tc and run:
                title = f"[{tc.get('tc_id') or tc['name'][:30]}] {status} — {tc['name'][:60]}"
                desc  = (f"Marked {status} during test execution.\n"
                         f"FW: {run.get('fw_version','')}\n"
                         f"Tester: {tester}\n"
                         f"Steps: {tc.get('steps','')[:300]}\n"
                         f"Expected: {tc.get('expected_result','')[:200]}")
                if notes:
                    desc += f"\nNotes: {notes}"
                severity = "Critical" if tc.get("priority") == "Critical" else "Major"
                iss_id = db.create_issue(
                    tc_id=tc_id, run_id=rid,
                    title=title, description=desc,
                    severity=severity, priority=tc.get("priority","High"),
                    root_cause="Under investigation — marked by " + tester
                )
                auto_issue = {"id": iss_id, "title": title, "status": "Open"}
                socketio.emit("issue_created", {"run_id": rid, "tc_id": tc_id})

    socketio.emit("result_updated", {
        "run_id": rid, "tc_id": tc_id,
        "status": status, "notes": notes,
        "tester": tester, "stats": stats,
        "auto_issue": auto_issue,
    })
    return jsonify({"ok": True, "stats": stats, "auto_issue": auto_issue})

@app.route("/api/runs/<int:rid>/bulk", methods=["POST"])
def api_bulk_update(rid):
    d = request.json
    db.bulk_update_results(rid, d["tc_ids"], d["status"], d.get("tester", ""))
    stats = db.get_run_stats(rid)
    socketio.emit("bulk_updated", {"run_id": rid, "stats": stats})
    return jsonify({"ok": True, "stats": stats})

@app.route("/api/runs/<int:rid>/area-stats")
def api_area_stats(rid):
    return jsonify(db.get_area_stats(rid))

@app.route("/api/runs/<int:rid>/tc-list")
def api_tc_list(rid):
    """Return TCs for a run filtered by area_code and/or status."""
    area   = request.args.get("area")
    status = request.args.get("status")
    results = db.get_run_results(rid)
    if area:
        results = [r for r in results if r.get("area_code") == area]
    if status:
        results = [r for r in results if r.get("status") == status]
    return jsonify(results)

@app.route("/api/runs/<int:rid>/export")
def api_export(rid):
    run = db.get_run(rid)
    if not run: return jsonify({"error": "Not found"}), 404
    xlsx = excel_io.export_run_report(run, db.get_run_results(rid),
                                      db.get_issues(run_id=rid), db.get_run_stats(rid))
    fname = f"run_{run['device_code']}_{run['fw_version'] or rid}_{run['name'][:20].replace(' ','_')}.xlsx"
    return send_file(io.BytesIO(xlsx),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True, download_name=fname)

@app.route("/api/runs/<int:rid>/report-meta", methods=["PUT"])
def api_update_report_meta(rid):
    d = request.json or {}
    db.update_run_meta(rid,
        release_notes=d.get("release_notes"),
        sqa_justification=d.get("sqa_justification"))
    return jsonify({"ok": True})

@app.route("/api/runs/<int:rid>/report")
def api_run_report(rid):
    run = db.get_run(rid)
    if not run: return "Run not found", 404
    results    = db.get_run_results(rid)
    stats      = db.get_run_stats(rid)
    issues     = db.get_issues(run_id=rid)
    area_stats = db.get_area_stats(rid)
    # Previous version: find the run just before this one for the same device
    all_runs = db.get_runs(device_id=run["device_id"])
    prev_run = None
    for i, r in enumerate(all_runs):
        if r["id"] == rid and i + 1 < len(all_runs):
            prev_run = all_runs[i + 1]
            break
    prev_results = {}
    if prev_run:
        for r in db.get_run_results(prev_run["id"]):
            prev_results[r["tc_id"]] = r["status"]
    return render_template("report.html",
        run=run, results=results, stats=stats,
        issues=issues, area_stats=area_stats,
        prev_run=prev_run, prev_results=prev_results)

# ── Compare / Trend ────────────────────────────────────────────────────────────
@app.route("/api/compare")
def api_compare():
    try:
        run_ids = [int(x) for x in request.args.get("run_ids", "").split(",") if x.strip()]
    except:
        return jsonify({"error": "Invalid run_ids"}), 400
    matrix, runs = db.get_comparison_matrix(run_ids)
    return jsonify({"matrix": matrix, "runs": runs})

@app.route("/api/trend")
def api_trend():
    return jsonify(db.get_trend_data(request.args.get("device_id")))

# ── Issues ─────────────────────────────────────────────────────────────────────
@app.route("/api/issues")
def api_issues():
    return jsonify(db.get_issues(
        run_id   =request.args.get("run_id"),
        status   =request.args.get("status"),
        device_id=request.args.get("device_id")))

@app.route("/api/issues", methods=["POST"])
def api_create_issue():
    d = request.json
    try:
        iid = db.create_issue(d.get("tc_id"), d.get("run_id"), d["title"],
            d.get("description", ""), d.get("severity", "Major"),
            d.get("priority", "High"), d.get("root_cause", ""),
            d.get("assignee", ""), d.get("start_date"), d.get("due_date"),
            d.get("fw_version_found"), d.get("area_code"))
        socketio.emit("issue_created", {"issue_id": iid})
        return jsonify({"id": iid})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/issues/<int:iid>", methods=["PUT"])
def api_update_issue(iid):
    db.update_issue(iid, **request.json)
    return jsonify({"ok": True})

@app.route("/api/issues/<int:iid>", methods=["DELETE"])
def api_delete_issue(iid):
    with db.get_conn() as c:
        c.execute("DELETE FROM issues WHERE id=?", (iid,))
    return jsonify({"ok": True})

@app.route("/api/issues/<int:iid>/jira", methods=["POST"])
def api_push_jira(iid):
    issue = db.get_issue(iid)
    if not issue: return jsonify({"error": "Not found"}), 404
    d = request.json or {}
    key, url_or_err = jira_client.create_issue(
        title=issue["title"], description=issue.get("description", ""),
        priority=issue.get("priority", "High"), labels=d.get("labels", ["PIP"]),
        tc_ref=d.get("tc_ref", ""), fw_version=d.get("fw_version", ""))
    if key:
        db.update_issue(iid, jira_key=key, jira_url=url_or_err)
        return jsonify({"key": key, "url": url_or_err})
    return jsonify({"error": url_or_err}), 400

# ── Import ──────────────────────────────────────────────────────────────────────
@app.route("/api/import", methods=["POST"])
def api_import():
    if "file" not in request.files:
        return jsonify({"error": "No file uploaded"}), 400

    file_bytes   = request.files["file"].read()
    device_id    = request.form.get("device_id")
    save_history = request.form.get("save_history") == "true"
    # Optional manual overrides — only used if Excel has no version info
    manual_fw    = request.form.get("fw_version", "").strip()
    manual_name  = request.form.get("run_name", "").strip()

    try:
        excel_io._unrecognised_statuses.clear()
        tcs, errors, versions_found = excel_io.import_excel(file_bytes)

        # ── Step 1: Build / update TC library ──────────────────────────────
        created, skipped = 0, 0
        tc_id_map = {}

        for tc in tcs:
            name  = tc.get("name", "").strip()
            steps = tc.get("steps", "")
            tid   = tc.get("tc_id", "").strip()
            if not name: continue

            if db.tc_exists(tid, name, steps):
                skipped += 1
                existing = db.find_tc_by_name_steps(name, steps)
                if existing:
                    tc_id_map[name + "||" + steps] = existing["id"]
                    # Update tc_id and area_code if the existing record has empty tc_id
                    if tid and not existing.get("tc_id"):
                        db.update_test_case(existing["id"], tc_id=tid, area_code=tc.get("area_code","GEN"))
            else:
                new_id = db.create_test_case(
                    tid, name, tc.get("description",""), steps,
                    tc.get("expected_result",""), tc.get("priority","High"),
                    tc.get("area_code","GEN"))
                tc_id_map[name + "||" + steps] = new_id
                created += 1

        result = {
            "imported":        created,
            "skipped":         skipped,
            "errors":          errors,
            "versions_found":  versions_found,
            "runs_created":    [],
        }

        # ── Step 2: Create historical runs (one per version) ────────────────
        if save_history and device_id:
            dev_id = int(device_id)

            # Determine which versions to create runs for
            if versions_found:
                versions_to_create = list(versions_found)
                # If user supplied a new manual FW version, add it — but only as "Not Tested" template
                # so testers can open the run and execute. Mark it "In Progress" not "Completed".
                if manual_fw and manual_fw not in versions_to_create:
                    for tc in tcs:
                        vmap = tc.setdefault("versions", {})
                        if manual_fw not in vmap:
                            vmap[manual_fw] = {"status": "Not Tested", "notes": tc.get("remark", "")}
                    versions_to_create.append(manual_fw)
            elif manual_fw:
                # No version info in Excel — use manual override
                # Flatten all tc results into one version
                for tc in tcs:
                    if not tc.get("versions"):
                        tc["versions"] = {manual_fw: {"status": "Not Tested", "notes": tc.get("remark","")}}
                versions_to_create = [manual_fw]
            else:
                versions_to_create = []

            total_issues = 0
            for ver in versions_to_create:
                tcs_with_this_ver = [t for t in tcs if ver in t.get("versions", {})]
                if not tcs_with_this_ver:
                    continue

                if ver == manual_fw and manual_name:
                    run_label = manual_name
                elif ver == manual_fw:
                    run_label = f"Test run — {ver}"
                else:
                    run_label = f"Historical import — {ver}"
                run_id, n_issues = db.import_historical_run(
                    device_id  = dev_id,
                    name       = run_label,
                    fw_version = ver,
                    tcs        = tcs,
                    tc_id_map  = tc_id_map,
                    is_new_run = (ver == manual_fw and manual_fw not in versions_found),
                )
                total_issues += n_issues
                result["runs_created"].append({
                    "run_id":         run_id,
                    "fw_version":     ver,
                    "run_name":       run_label,
                    "results_saved":  len(tcs_with_this_ver),
                    "issues_created": n_issues,
                })

            result["issues_created"] = total_issues

        # Warn about any unrecognised status values found in the Excel
        unrecog = sorted(excel_io._unrecognised_statuses)
        if unrecog:
            result["warnings"] = [
                f"Unrecognised status values (treated as Not Tested): {', '.join(repr(v) for v in unrecog)}"
            ]

        return jsonify(result)
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500

# ── Dashboard / Activity ────────────────────────────────────────────────────────
@app.route("/api/dashboard")
def api_dashboard():
    return jsonify(db.get_dashboard_stats())

@app.route("/api/activity")
def api_activity():
    return jsonify(db.get_recent_activity(int(request.args.get("limit", 30))))

# ── Jira ───────────────────────────────────────────────────────────────────────
@app.route("/api/jira/test")
def api_jira_test():
    ok, msg = jira_client.test_connection()
    return jsonify({"ok": ok, "message": msg})




# ═══════════════════════════════════════════════════════════════════════════
# AI ANALYSIS AGENT
# ═══════════════════════════════════════════════════════════════════════════

# ── AI Chat (Ollama proxy) ────────────────────────────────────────────────────
import os as _os, json as _json, urllib.request as _urllib

OLLAMA_URL   = _os.environ.get("OLLAMA_URL",   "http://localhost:11434")
OLLAMA_MODEL = _os.environ.get("OLLAMA_MODEL", "llama3.2")

@app.route("/api/ai/status")
def api_ai_status():
    try:
        req = _urllib.Request(f"{OLLAMA_URL}/api/tags")
        with _urllib.urlopen(req, timeout=3) as resp:
            data   = _json.loads(resp.read())
            models = [m["name"] for m in data.get("models", [])]
            return jsonify({"running": True, "models": models,
                            "current": OLLAMA_MODEL, "url": OLLAMA_URL})
    except Exception as e:
        return jsonify({"running": False, "error": str(e)})

@app.route("/api/ai/chat", methods=["POST"])
def api_ai_chat():
    messages = request.json.get("messages", [])
    if not messages:
        return jsonify({"error": "No messages"}), 400
    # Check Ollama is running
    try:
        _urllib.urlopen(_urllib.Request(f"{OLLAMA_URL}/api/tags"), timeout=3)
    except Exception:
        return jsonify({"error":
            f"Ollama not running. In a terminal run:\n"
            f"  ollama serve\n"
            f"  ollama pull {OLLAMA_MODEL}"}), 503
    # Call Ollama
    payload = _json.dumps({
        "model":    OLLAMA_MODEL,
        "messages": messages,
        "stream":   False,
        "options":  {"temperature": 0.3, "num_predict": 1024}
    }).encode()
    try:
        req = _urllib.Request(
            f"{OLLAMA_URL}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST")
        with _urllib.urlopen(req, timeout=120) as resp:
            result = _json.loads(resp.read())
        answer = result.get("message", {}).get("content", "No response")
        return jsonify({"answer": answer, "model": result.get("model", OLLAMA_MODEL)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/ai/context")
def api_ai_context():
    """Gather all data for AI analysis — returns structured context."""
    try:
        # All runs with stats
        runs = db.get_runs()
        run_data = []
        for r in runs:
            s = db.get_run_stats(r["id"])
            areas = db.get_area_stats(r["id"])
            run_data.append({
                "id":          r["id"],
                "device":      r["device_code"],
                "fw_version":  r["fw_version"],
                "name":        r["name"],
                "date":        (r.get("created_at") or "")[:10],
                "status":      r["status"],
                "total":       s["total"],
                "passed":      s["passed"],
                "failed":      s["failed"],
                "not_run":     s["not_run"],
                "pass_rate":   s["pass_rate"],
                "areas":       [{"area": a["area_code"], "pass": a["passed"],
                                 "fail": a["failed"], "total": a["total"]}
                                for a in areas if a["total"] > 0]
            })

        # All open issues
        issues = db.get_issues(status="Open")
        issue_data = [{
            "id":        i["id"],
            "title":     i["title"],
            "device":    i["device_code"],
            "fw":        i["fw_version"],
            "severity":  i["severity"],
            "tc":        i["tc_ref"] or i["tc_name"],
            "root_cause":i["root_cause"],
            "area":      (i.get("area_code") or ""),
        } for i in issues]

        # Customer bugs
        cbugs = db.get_customer_bugs()
        cbug_data = [{
            "id":        b["id"],
            "customer":  b["customer"],
            "feedback":  b["feedback"],
            "solution":  b["solution"],
            "version":   b["version_fixed"],
            "resolved":  b["resolved"],
        } for b in cbugs]

        # Release tasks (on-going + pending)
        tasks = db.get_release_tasks()
        task_data = [{
            "id":       t["id"],
            "category": t["category"],
            "title":    t["title"],
            "priority": t["priority"],
            "status":   t["status"],
            "pic":      t["pic"],
        } for t in tasks if t["status"] in ("On-going","Pending","TBD","Not works yet")]

        # Features not done
        features = db.get_features()
        feat_data = [{
            "product":  f["product"],
            "category": f["category"],
            "feature":  f["feature"],
            "status":   f["status"],
            "priority": f["priority"],
        } for f in features if f["status"] not in ("DONE","N/A","Duplicated")]

        # TC library summary by area
        tcs = db.get_test_cases()
        area_tc_count = {}
        for tc in tcs:
            a = tc.get("area_code","GEN")
            area_tc_count[a] = area_tc_count.get(a, 0) + 1

        return jsonify({
            "runs":        run_data,
            "issues":      issue_data,
            "customer_bugs": cbug_data,
            "pending_tasks": task_data,
            "pending_features": feat_data,
            "tc_library":  {"total": len(tcs), "by_area": area_tc_count},
            "devices":     [{"id":d["id"],"code":d["code"],"name":d["name"]} for d in db.get_devices()],
        })
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500

# ═══════════════════════════════════════════════════════════════════════════
# PLANNING MODULE ROUTES
# ═══════════════════════════════════════════════════════════════════════════

# ── Release Tasks ────────────────────────────────────────────────────────────
@app.route("/api/planning/tasks")
def api_tasks():
    return jsonify(db.get_release_tasks(
        category=request.args.get("category"),
        status  =request.args.get("status"),
        priority=request.args.get("priority"),
        search  =request.args.get("q"),
    ))

@app.route("/api/planning/tasks/categories")
def api_task_categories():
    return jsonify(db.get_release_task_categories())

@app.route("/api/planning/tasks", methods=["POST"])
def api_create_task():
    d = request.json
    try:
        tid = db.create_release_task(d)
        return jsonify({"id": tid})
    except Exception as e:
        return jsonify({"error": str(e)}), 400

@app.route("/api/planning/tasks/<int:tid>", methods=["PUT"])
def api_update_task(tid):
    db.update_release_task(tid, **request.json)
    return jsonify({"ok": True})

@app.route("/api/planning/tasks/<int:tid>", methods=["DELETE"])
def api_delete_task(tid):
    db.delete_release_task(tid)
    return jsonify({"ok": True})

# ── Release Milestones ────────────────────────────────────────────────────────
@app.route("/api/planning/milestones")
def api_milestones():
    return jsonify(db.get_release_milestones())

@app.route("/api/planning/milestones", methods=["POST"])
def api_create_milestone():
    tid = db.create_release_milestone(request.json)
    return jsonify({"id": tid})

@app.route("/api/planning/milestones/<int:mid>", methods=["PUT"])
def api_update_milestone(mid):
    db.update_release_milestone(mid, **request.json)
    return jsonify({"ok": True})

@app.route("/api/planning/milestones/<int:mid>", methods=["DELETE"])
def api_delete_milestone(mid):
    db.delete_release_milestone(mid)
    return jsonify({"ok": True})

# ── Customer Bugs ─────────────────────────────────────────────────────────────
@app.route("/api/planning/customer-bugs")
def api_customer_bugs():
    return jsonify(db.get_customer_bugs(
        customer=request.args.get("customer"),
        resolved=request.args.get("resolved"),
        search  =request.args.get("q"),
    ))

@app.route("/api/planning/customer-bugs", methods=["POST"])
def api_create_customer_bug():
    tid = db.create_customer_bug(request.json)
    return jsonify({"id": tid})

@app.route("/api/planning/customer-bugs/<int:bid>", methods=["PUT"])
def api_update_customer_bug(bid):
    db.update_customer_bug(bid, **request.json)
    return jsonify({"ok": True})

@app.route("/api/planning/customer-bugs/<int:bid>", methods=["DELETE"])
def api_delete_customer_bug(bid):
    db.delete_customer_bug(bid)
    return jsonify({"ok": True})

# ── Project Milestones ────────────────────────────────────────────────────────
@app.route("/api/planning/project-milestones")
def api_project_milestones():
    return jsonify(db.get_project_milestones())

@app.route("/api/planning/project-milestones", methods=["POST"])
def api_create_project_milestone():
    d = request.json
    db.upsert_project_milestone(d["customer"], d["phase"],
        d.get("start_date",""), d.get("end_date",""),
        d.get("status","Planned"), d.get("notes",""))
    return jsonify({"ok": True})

# ── Features ──────────────────────────────────────────────────────────────────
@app.route("/api/planning/features")
def api_features():
    return jsonify(db.get_features(
        product=request.args.get("product"),
        status =request.args.get("status"),
        search =request.args.get("q"),
    ))

@app.route("/api/planning/features/products")
def api_feature_products():
    return jsonify(db.get_feature_products())

@app.route("/api/planning/features", methods=["POST"])
def api_create_feature():
    tid = db.create_feature(request.json)
    return jsonify({"id": tid})

@app.route("/api/planning/features/<int:fid>", methods=["PUT"])
def api_update_feature(fid):
    db.update_feature(fid, **request.json)
    return jsonify({"ok": True})

@app.route("/api/planning/features/<int:fid>", methods=["DELETE"])
def api_delete_feature(fid):
    db.delete_feature(fid)
    return jsonify({"ok": True})

# ── Import planning Excel ────────────────────────────────────────────────────
@app.route("/api/planning/import", methods=["POST"])
def api_import_planning():
    if "file" not in request.files:
        return jsonify({"error": "No file"}), 400
    file_bytes = request.files["file"].read()
    try:
        db.init_planning_db()
        db.init_fusion_db()
        counts = db.import_planning_excel(file_bytes)
        return jsonify({"ok": True, "counts": counts})
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500

# ── History & cross-version ────────────────────────────────────────────────
@app.route("/api/history")
def api_history():
    device_id = request.args.get("device_id")
    return jsonify(db.get_version_history(device_id))

@app.route("/api/history/matrix")
def api_history_matrix():
    device_id = request.args.get("device_id")
    matrix, runs = db.get_tc_version_matrix(device_id)
    return jsonify({"matrix": matrix, "runs": runs})

@app.route("/api/history/issues")
def api_history_issues():
    return jsonify(db.get_issue_version_timeline())

@app.route("/api/trend/execution")
def api_execution_trend():
    return jsonify(db.get_execution_trend())

# ── Admin ──────────────────────────────────────────────────────────────────────
# ── Calendar Events ───────────────────────────────────────────────────────────
@app.route("/api/calendar/events")
def api_calendar_events():
    return jsonify(db.get_calendar_events())

@app.route("/api/calendar/events", methods=["POST"])
def api_create_calendar_event():
    d = request.json or {}
    if not d.get("title") or not d.get("event_date"):
        return jsonify({"error": "title and event_date required"}), 400
    eid = db.create_calendar_event(
        d["title"], d["event_date"],
        d.get("end_date"), d.get("event_type","Note"),
        d.get("color","var(--amber)"), d.get("description",""),
        d.get("created_by",""))
    return jsonify({"id": eid})

@app.route("/api/calendar/events/<int:eid>", methods=["DELETE"])
def api_delete_calendar_event(eid):
    db.delete_calendar_event(eid)
    return jsonify({"ok": True})

# ── Test Plans ────────────────────────────────────────────────────────────────
@app.route("/api/plans")
def api_get_plans():
    with db.get_conn() as c:
        plans = [dict(r) for r in c.execute("SELECT * FROM test_plans ORDER BY created_at DESC")]
    for p in plans:
        with db.get_conn() as c:
            runs = [dict(r) for r in c.execute(
                """SELECT tr.id, tr.name, tr.fw_version, tr.status, d.code as device_code
                   FROM plan_runs pr JOIN test_runs tr ON pr.run_id=tr.id
                   JOIN devices d ON tr.device_id=d.id WHERE pr.plan_id=?""", (p["id"],))]
        p["runs"] = runs
    return jsonify(plans)

@app.route("/api/plans", methods=["POST"])
def api_create_plan():
    d = request.json or {}
    with db.get_conn() as c:
        cur = c.execute(
            "INSERT INTO test_plans(name,description,milestone,status,created_by) VALUES(?,?,?,?,?)",
            (d.get("name","New Plan"), d.get("description",""),
             d.get("milestone",""), d.get("status","Active"),
             d.get("created_by",""))
        )
        return jsonify({"id": cur.lastrowid})

@app.route("/api/plans/<int:pid>", methods=["PUT"])
def api_update_plan(pid):
    d = request.json or {}
    allowed = {"name","description","milestone","status"}
    fields = {k: v for k, v in d.items() if k in allowed}
    if fields:
        sets = ", ".join(f"{k}=?" for k in fields)
        with db.get_conn() as c:
            c.execute(f"UPDATE test_plans SET {sets}, updated_at=datetime('now') WHERE id=?",
                      list(fields.values()) + [pid])
    return jsonify({"ok": True})

@app.route("/api/plans/<int:pid>", methods=["DELETE"])
def api_delete_plan(pid):
    with db.get_conn() as c:
        c.execute("DELETE FROM plan_runs WHERE plan_id=?", (pid,))
        c.execute("DELETE FROM test_plans WHERE id=?", (pid,))
    return jsonify({"ok": True})

@app.route("/api/plans/<int:pid>/runs", methods=["POST"])
def api_add_run_to_plan(pid):
    run_id = (request.json or {}).get("run_id")
    if not run_id:
        return jsonify({"error": "run_id required"}), 400
    with db.get_conn() as c:
        try:
            c.execute("INSERT INTO plan_runs(plan_id,run_id) VALUES(?,?)", (pid, run_id))
        except Exception:
            pass  # already linked
    return jsonify({"ok": True})

@app.route("/api/plans/<int:pid>/runs/<int:rid>", methods=["DELETE"])
def api_remove_run_from_plan(pid, rid):
    with db.get_conn() as c:
        c.execute("DELETE FROM plan_runs WHERE plan_id=? AND run_id=?", (pid, rid))
    return jsonify({"ok": True})

@app.route("/api/admin/dedup", methods=["POST"])
def api_dedup():
    removed = db.remove_duplicate_tcs()
    return jsonify({"removed": removed, "remaining": db.count_test_cases()})

@app.route("/api/admin/dedup-issues", methods=["POST"])
def api_dedup_issues():
    removed = db.dedup_issues()
    total   = len(db.get_issues())
    return jsonify({"removed": removed, "remaining": total})

@app.route("/api/issues/summary")
def api_issues_summary():
    return jsonify(db.get_issues_summary())

@app.route("/api/admin/reset", methods=["POST"])
def api_reset():
    d = request.json or {}
    if d.get("confirm") != "YES":
        return jsonify({"error": "Send confirm=YES"}), 400
    with db.get_conn() as c:
        c.executescript("""
            DELETE FROM activity_log; DELETE FROM issues;
            DELETE FROM test_results; DELETE FROM test_runs;
            DELETE FROM test_cases;  DELETE FROM areas;
            DELETE FROM devices;
        """)
    flag = os.path.join(os.path.dirname(db.DB_PATH), "seeded.flag")
    if os.path.exists(flag): os.remove(flag)
    db.init_db()
    import seed_data; seed_data.seed()
    open(flag, "w").close()
    return jsonify({"ok": True, "tc_count": db.count_test_cases()})

# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    db.init_db()
    flag = os.path.join(os.path.dirname(db.DB_PATH), "seeded.flag")
    if not os.path.exists(flag):
        import seed_data; seed_data.seed()
        open(flag, "w").close()

    host = os.environ.get("TMS_HOST", "0.0.0.0")
    port = int(os.environ.get("TMS_PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"

    print(f"[TMS] Starting → http://{host}:{port}")
    print(f"[TMS] Debug: {debug}")
    socketio.run(app, host=host, port=port, debug=debug, allow_unsafe_werkzeug=True)
