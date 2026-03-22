"""
ElytestTMS — Excel Import / Export

Multi-version aware import:
- Scans ALL result columns (e.g. "Result v0.0.26", "Result v0.0.28")
- Returns one tc dict per TC, each with a 'versions' dict: {fw_ver: {status, notes}}
- Caller creates one historical run per version

Channel-Map sheet handled separately (compares two version outputs).
"""
import io, re, datetime, openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ─── Status normalisation ───────────────────────────────────────────────────
_STATUS_MAP = {
    # Pass variants
    "pass":                  "Pass",
    "passed":                "Pass",
    "p":                     "Pass",
    "ok":                    "Pass",
    "yes":                   "Pass",
    "done":                  "Pass",
    "✓":                     "Pass",
    "✔":                     "Pass",
    # Pass with Comments
    "pass with comment":     "Pass with Comments",
    "pass with comments":    "Pass with Comments",
    "passed with comment":   "Pass with Comments",
    "passed with comments":  "Pass with Comments",
    "pass (with comment)":   "Pass with Comments",
    "pass (with comments)":  "Pass with Comments",
    "p+c":                   "Pass with Comments",
    "p/c":                   "Pass with Comments",
    "pass/comment":          "Pass with Comments",
    # Fail variants (kept separate from Blocked)
    "fail":                  "Fail",
    "failed":                "Fail",
    "failure":               "Fail",
    "f":                     "Fail",
    "no":                    "Fail",
    "✗":                     "Fail",
    "✘":                     "Fail",
    "x":                     "Fail",
    # Blocked variants
    "block":                 "Blocked",
    "blocked":               "Blocked",
    # Not Tested variants
    "not test":              "Not Tested",
    "not tested":            "Not Tested",
    "not run":               "Not Tested",
    "not_tested":            "Not Tested",
    "nt":                    "Not Tested",
    "nr":                    "Not Tested",
    "pending":               "Not Tested",
    "-":                     "Not Tested",
    # N/A variants
    "n/a":                   "N/A",
    "na":                    "N/A",
    "not applicable":        "N/A",
    "not app":               "N/A",
    "n.a.":                  "N/A",
    # In Progress
    "in progress":           "In Progress",
    "wip":                   "In Progress",
    "ongoing":               "In Progress",
    "on-going":              "In Progress",
}
_KNOWN_STATUSES = set(_STATUS_MAP.keys()) | {""}

def _norm_status(raw):
    if not raw: return ""
    r = str(raw).strip().lower()
    return _STATUS_MAP.get(r, "")

# Track unrecognised status values globally so the caller can warn the user
_unrecognised_statuses = set()

# ─── Garbage row filter ─────────────────────────────────────────────────────
_GARBAGE = {
    "type","count","pass","fail","block","blocked","not test","n/a","na",
    "summary","result","result summary","pass / pass with comment",
    "environment","environment and setting","test cases","id","category",
    "lv","level","remark","note","steps","expected","status",
    "pass with comment","not run","in progress","test step",
}

def _is_garbage(name):
    if not name: return True
    n = name.strip().lower()
    if n in _GARBAGE: return True
    if len(n.split()) == 1 and n in _GARBAGE: return True
    for p in ["result summary","pass / pass","environment and","test cases"]:
        if n.startswith(p): return True
    return False

# ─── Area code mapper ───────────────────────────────────────────────────────
def _area_code(category, sheet_name=""):
    cat  = (category or "").lower().strip()
    shtn = (sheet_name or "").lower()
    if not cat and not shtn:                               return "GEN"
    # Sheet-name fallback when category is empty or generic
    if "compat" in shtn and not cat:                       return "CMP"
    if "channel map" in shtn and not cat:                  return "CHM"
    if not cat:                                            return "GEN"
    # Explicit physical / hardware
    if "physical" in cat or "hardware" in cat:             return "HW"
    # Web UI
    if "web ui" in cat or "webui" in cat:                  return "WUI"
    # Firmware upgrades (before generic "config")
    if "fw upgrade" in cat or "firmware" in cat:           return "FW"
    if "adav" in cat or "adv7671" in cat or "adv" in cat:  return "FW"
    # Config sub-types
    if "config" in cat and "speaker" in cat:               return "SPK"
    if "config" in cat and ("audio" in cat or "volume" in cat or "delay" in cat): return "AUD"
    if "config" in cat and "headphone" in cat:             return "AUD"
    if "config" in cat:                                    return "GEN"
    # Codec / audio
    if "codec" in cat:                                     return "AUD"
    if "speaker" in cat or "layout" in cat:                return "SPK"
    # eARC / HDMI (before generic audio check)
    if "earc" in cat or "arc" in cat:                      return "VID"
    if "hdmi" in cat or "video" in cat:                    return "VID"
    # Compatibility (before audio/stream)
    if "compat" in cat or "netflix" in cat or "stream qual" in cat: return "CMP"
    # Audio / streaming
    if "audio stream" in cat and ("ch" in cat or "channel" in cat): return "SPK"
    if "audio" in cat or "stream" in cat:                  return "AUD"
    # Network
    if "dante" in cat or "aes67" in cat or "network" in cat: return "NET"
    # Stability
    if "stability" in cat or "overnight" in cat or "soak" in cat:  return "STB"
    # Channel map
    if "channel map" in cat or "channel-map" in cat:       return "CHM"
    # Error handling
    if "error" in cat or "recovery" in cat or "handling" in cat:   return "EHR"
    # Misc
    if "settings" in cat or "api" in cat or "osd" in cat:  return "WUI"
    if "device name" in cat:                               return "HW"
    if "auto stream" in cat:                               return "AUD"
    if "fw" in cat:                                        return "FW"
    return "GEN"

def _extract_version(header_text):
    """Extract version string from column header like 'Result\nv0.0.28', 'Result v0.9.5.x'"""
    if not header_text: return None
    t = str(header_text).strip()
    # Match version patterns: v0.0.28, v0.11.0, v0.9.5.x, 0.9.7.21, etc.
    # Include letters after last digit group (like 'x' in v0.9.5.x)
    m = re.search(r'[vV]?(\d+\.\d+[\.\d]*[a-zA-Z]?[\d]*)', t)
    if m:
        ver = m.group(0).rstrip('.')  # strip trailing dots from "v0.9.5."
        if not ver.startswith('v'): ver = 'v' + ver
        return ver
    return None

def _is_result_column(header_text):
    """Return True if this column header looks like a result/status column."""
    if not header_text: return False
    t = str(header_text).strip().lower()
    return t.startswith('result') or 'result\n' in t or 'result v' in t

# ═══════════════════════════════════════════════════════════════════════════
#  MAIN IMPORT
# ═══════════════════════════════════════════════════════════════════════════
def import_excel(file_bytes, device_id=None):
    """
    Parse Excel file.
    Returns (tcs, errors, versions_found).

    tcs: list of dicts with fields:
        tc_id, name, description, steps, expected_result, priority, area_code,
        versions: {fw_version_string: {status, notes}}

    versions_found: sorted list of all fw versions detected across all sheets
    """
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    all_tcs, errors = [], []
    all_versions = set()

    for sheet in wb.worksheets:
        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            continue

        # ── Channel-Map sheet ──────────────────────────────────────────────
        flat_hdr = " ".join(str(v).lower() for v in rows[:6] if v)
        is_chmap = any(
            any(kw in str(v).lower() for kw in ["stream type","sample rate","channel mapping"])
            for row in rows[:6] for v in row if v
        )
        if is_chmap:
            tcs, vers = _import_channel_map_sheet(sheet, rows)
            all_tcs.extend(tcs)
            all_versions.update(vers)
            continue

        # ── Standard sheet: find header row ───────────────────────────────
        # Skip environment/summary rows; require both a name col AND steps/result
        _SKIP_HDR = {
            "environment and setting", "result summary", "test cases",
            "model name", "firmware version", "test equipment",
            "environment", "build version",
        }
        hdr_idx, hdr_row = None, None
        for i, row in enumerate(rows):
            cells    = [str(v).strip() if v else "" for v in row]
            joined   = " ".join(c.lower() for c in cells if c)
            non_empty = sum(1 for c in cells if c)
            # Skip header/env rows
            if any(kw in joined for kw in _SKIP_HDR):
                continue
            has_name   = any(kw in joined for kw in ["summary","test case"])
            has_steps  = any(kw in joined for kw in ["steps","procedure","test step"])
            has_result = "result" in joined and "result summary" not in joined
            has_expect = "expect" in joined
            # Must have summary/test case AND steps or result/expect
            if non_empty >= 3 and has_name and (has_steps or has_result or has_expect):
                hdr_idx = i
                hdr_row = cells
                break

        if hdr_row is None:
            errors.append(f"Sheet '{sheet.title}': no header row found — skipped")
            continue

        # ── Find all result columns ────────────────────────────────────────
        result_cols = []  # list of (col_index, fw_version_or_None)
        for ci, h in enumerate(hdr_row):
            if _is_result_column(h):
                ver = _extract_version(h)
                result_cols.append((ci, ver))

        if not result_cols:
            # No result column — still import TCs with no version data
            result_cols = []

        # Track all versions from this sheet
        for _, ver in result_cols:
            if ver: all_versions.add(ver)

        # ── Find other columns ─────────────────────────────────────────────
        def ci_of(*names):
            for name in names:
                for i, h in enumerate(hdr_row):
                    if name in h.lower():
                        return i
            return None

        ci_id      = ci_of("tc-id", "tc id", "no.", "id")
        ci_name    = ci_of("summary", "name", "title", "test case")
        ci_steps   = ci_of("test step", "steps", "procedure", "step")
        ci_exp     = ci_of("expect", "expected")
        ci_area    = ci_of("category", "area", "type", "module")
        ci_pri     = ci_of("lv", "level", "priority")
        ci_remark  = ci_of("remark", "note", "comment")

        # For sheet 1: result cols are at index 2 (v0.0.26) and 7 (v0.0.28),
        # name is at index 3 ("Summary") — skip result cols for name detection
        if ci_name is None:
            errors.append(f"Sheet '{sheet.title}': no name/summary column — skipped")
            continue

        # Remove result cols from being mistakenly used as name
        for ci_r, _ in result_cols:
            if ci_name == ci_r:
                # Find next non-result col with name-like header
                for i, h in enumerate(hdr_row):
                    if i != ci_r and any(kw in h.lower() for kw in ["summary","name","title"]):
                        ci_name = i
                        break

        last_cat  = ""
        last_name = ""
        sheet_tc_seq = {}  # area_code → counter for auto-generating IDs

        for row in rows[hdr_idx + 1:]:
            if all(v is None for v in row):
                continue

            def val(ci):
                if ci is None or ci >= len(row): return ""
                v = row[ci]
                return str(v).strip() if v is not None else ""

            raw_name = val(ci_name)
            if not raw_name:
                raw_name = last_name
            else:
                last_name = raw_name

            if _is_garbage(raw_name):
                continue

            cat_val = val(ci_area) if ci_area is not None else ""
            if cat_val and not _is_garbage(cat_val):
                last_cat = cat_val
            category = last_cat

            # TC-ID — use column if present, else auto-generate as AREA-NNN
            area_for_id = _area_code(last_cat, sheet.title)
            tc_id_val = ""
            if ci_id is not None:
                raw_id = val(ci_id)
                # Accept numeric IDs (1, 2, 3...) and text IDs (TC-001)
                if raw_id and not _is_garbage(raw_id):
                    # If numeric, format as AREA-NNN
                    try:
                        num = int(float(raw_id))
                        tc_id_val = f"{area_for_id}-{num:03d}"
                    except (ValueError, TypeError):
                        tc_id_val = raw_id
            if not tc_id_val:
                # Auto-generate based on area + sequence
                sheet_tc_seq[area_for_id] = sheet_tc_seq.get(area_for_id, 0) + 1
                tc_id_val = f"{area_for_id}-{sheet_tc_seq[area_for_id]:03d}"

            # Priority
            raw_pri = val(ci_pri).strip().lower() if ci_pri is not None else ""
            if   raw_pri in ["1","critical"]: priority = "Critical"
            elif raw_pri in ["2","high"]:     priority = "High"
            elif raw_pri in ["3","medium"]:   priority = "Medium"
            elif raw_pri in ["4","low"]:      priority = "Low"
            else:                             priority = "High"

            steps   = val(ci_steps)  if ci_steps  is not None else ""
            exp     = val(ci_exp)    if ci_exp     is not None else ""
            remark  = val(ci_remark) if ci_remark  is not None else ""

            # ── Collect result per version ─────────────────────────────────
            versions = {}
            for ci_r, ver in result_cols:
                raw_res = val(ci_r)
                if not raw_res:
                    continue
                raw_lower = raw_res.strip().lower()
                status = _norm_status(raw_res)
                if status:
                    # Recognised status
                    ver_key = ver or "unknown"
                    versions[ver_key] = {"status": status, "notes": remark}
                elif len(raw_lower) <= 40:
                    # Unrecognised short value — track it so we can warn user
                    _unrecognised_statuses.add(raw_lower)
                # Long cell text (>40 chars) is likely a remark/note, skip silently

            all_tcs.append({
                "tc_id":           tc_id_val,
                "name":            raw_name,
                "description":     steps,
                "steps":           steps,
                "expected_result": exp,
                "priority":        priority,
                "area_code":       _area_code(category, sheet.title),
                "tags":            "",
                "remark":          remark,
                "versions":        versions,
                "source_sheet":    sheet.title,
            })

    return all_tcs, errors, sorted(all_versions)


def _import_channel_map_sheet(sheet, rows):
    """
    Handle the Channel-Map test sheet.
    Returns (tcs, versions_found).
    Each TC has a 'versions' dict with per-version output results.
    """
    # Find header row
    hdr_idx, hdr_row = None, None
    for i, row in enumerate(rows):
        cells = [str(v).strip() if v else "" for v in row]
        if any("stream" in c.lower() or "sample" in c.lower() for c in cells) and sum(1 for c in cells if c) >= 3:
            hdr_idx = i
            hdr_row = cells
            break

    if hdr_row is None:
        return [], []

    def ci_of(*names):
        for name in names:
            for i, h in enumerate(hdr_row):
                if name in h.lower(): return i
        return None

    stream_ci = ci_of("stream type", "stream")
    sr_ci     = ci_of("sample rate", "sample")
    ch_ci     = ci_of("channel")
    remark_ci = ci_of("remark")

    # Find all versioned output columns: "SPK output\nv0.10.3", "SPK output\nv0.11.0", etc.
    # Also handle single "SPK output" col with version extracted from sheet header rows
    output_cols = []  # (ci, version)
    for ci, h in enumerate(hdr_row):
        h_lower = h.lower()
        if "output" in h_lower or "spk output" in h_lower:
            ver = _extract_version(h)
            if ver:
                output_cols.append((ci, ver))

    # If no versioned output cols, look for version in the first few sheet rows
    if not output_cols:
        sheet_version = None
        for row in rows[:8]:
            for cell in row:
                if cell and 'version' in str(cell).lower():
                    v = _extract_version(str(cell))
                    if v:
                        sheet_version = v
                        break
                # Also check raw version strings like "0.9.7" in version rows
                if cell and re.match(r'\d+\.\d+', str(cell).strip()):
                    v = _extract_version(str(cell))
                    if v:
                        sheet_version = v
            if sheet_version:
                break

        # Use first "output" or "spk output" column without a version
        for ci, h in enumerate(hdr_row):
            if "output" in h.lower():
                ver = sheet_version or 'unknown'
                output_cols.append((ci, ver))
                break

    versions_found = [v for _, v in output_cols]

    if stream_ci is None:
        return [], versions_found

    tcs = []
    for row in rows[hdr_idx + 1:]:
        if all(v is None for v in row): continue

        def v(ci_):
            if ci_ is None or ci_ >= len(row): return ""
            return str(row[ci_]).strip() if row[ci_] is not None else ""

        stream = v(stream_ci)
        if not stream or _is_garbage(stream): continue

        sr     = v(sr_ci)
        ch     = v(ch_ci)
        remark = v(remark_ci)

        name   = f"{stream} — {sr} / {ch}ch"
        steps  = (f"1. Play {stream} source at {sr} sample rate\n"
                  f"2. Set channel count to {ch}ch, speaker layout 9.1.6\n"
                  f"3. Check audio output on Dante Controller\n"
                  f"4. Verify output channel count matches source")
        exp    = f"Output = {ch}ch. Audio present. No unwanted upmixing."

        # Collect per-version results from output columns
        # Output value is expected channel count — compare to actual
        versions = {}
        for ci_out, ver in output_cols:
            raw_out = v(ci_out)
            if not raw_out or raw_out.lower() in ('no tested', 'not tested', 'n/a'): continue
            remark_lower = remark.lower()
            raw_lower    = raw_out.lower().strip()

            # Definite fail: 0 output, no audio, unexpected upmix, partial output
            is_fail = (
                raw_lower == "0"                                          or
                "0/" in raw_lower                                         or  # "0/5.1" style
                "no audio" in remark_lower                                or
                "no output" in remark_lower                               or
                "not support" in remark_lower                             or
                ("only center" in remark_lower)                           or
                ("upmix" in remark_lower and "should" in remark_lower)    or
                ("unexpected" in remark_lower)
            )

            # Channel count mismatch = fail
            if not is_fail and ch:
                expected_ch = str(ch).strip().lower()
                # Clean up raw output (remove spaces, take first segment)
                actual_ch = raw_lower.split('/')[0].split('(')[0].strip()
                if expected_ch != actual_ch and actual_ch not in ('n/a',):
                    is_fail = True  # upmix or wrong channel count

            versions[ver] = {
                "status": "Blocked" if is_fail else "Pass",
                "notes":  remark or f"Output: {raw_out}",
            }

        tcs.append({
            "tc_id":           "",
            "name":            name,
            "description":     steps,
            "steps":           steps,
            "expected_result": exp,
            "priority":        "Critical" if any(d["status"]=="Blocked" for d in versions.values()) else "High",
            "area_code":       "CHM",
            "tags":            "",
            "remark":          remark,
            "versions":        versions,
            "source_sheet":    sheet.title,
        })

    return tcs, versions_found


# ═══════════════════════════════════════════════════════════════════════════
#  EXPORT — Run report to Excel
# ═══════════════════════════════════════════════════════════════════════════
def export_run_report(run, results, issues, stats):
    C_DARK="0D1B2A"; C_NAVY="1F2D3D"; C_BLUE="2E6DA4"; C_LBLUE="D9E8F5"
    C_WHITE="FFFFFF"; C_LGRAY="F2F4F6"; C_GREEN="1E7E34"; C_LGREEN="D4EDDA"
    C_RED="C0392B"; C_LRED="FDECEA"; C_ORANGE="D9780A"; C_LORANG="FFF3CD"
    THIN = Side(style="thin", color="BDC6D0")
    BDR  = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

    def sty(c, bold=False, bg=C_WHITE, fg="000000", size=10, h="left", wrap=False):
        c.font      = Font(name="Arial", bold=bold, color=fg, size=size)
        c.fill      = PatternFill("solid", fgColor=bg)
        c.alignment = Alignment(horizontal=h, vertical="center", wrap_text=wrap)
        c.border    = BDR

    wb = openpyxl.Workbook()
    ws = wb.active; ws.title = "Summary"; ws.sheet_view.showGridLines = False

    ws.merge_cells("A1:F1")
    c = ws["A1"]
    c.value = f"TEST RUN REPORT  ·  {run['name']}"
    c.font  = Font(name="Arial", bold=True, color=C_WHITE, size=14)
    c.fill  = PatternFill("solid", fgColor=C_DARK)
    c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 32

    for ri, (label, value) in enumerate([
        ("Device",     run.get("device_name","")),
        ("FW Version", run.get("fw_version","")),
        ("Run By",     run.get("created_by","")),
        ("Created",    run.get("created_at","")[:10]),
        ("Exported",   str(datetime.date.today())),
        ("Status",     run.get("status","")),
    ], 2):
        sty(ws.cell(ri,1,label), bold=True, bg=C_LBLUE, fg=C_NAVY)
        sty(ws.cell(ri,2,value))
        ws.row_dimensions[ri].height = 16

    kpi_row = 9
    ws.merge_cells(f"A{kpi_row}:F{kpi_row}")
    c = ws.cell(kpi_row,1,"RESULTS SUMMARY")
    c.font = Font(name="Arial", bold=True, color=C_WHITE, size=10)
    c.fill = PatternFill("solid", fgColor=C_NAVY)
    c.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[kpi_row].height = 20

    for ci,(label,value,color) in enumerate([
        ("Total",      stats.get("total",0),    C_NAVY),
        ("Pass",       stats.get("passed",0),   C_GREEN),
        ("P+C",        stats.get("pwc",0),      C_ORANGE),
        ("Blocked",    stats.get("blocked",0),  C_RED),
        ("Not Tested", stats.get("not_run",0),  "6C757D"),
        ("Pass Rate",  f"{stats.get('pass_rate',0)}%", C_BLUE),
    ], 1):
        sty(ws.cell(kpi_row+1,ci,label), bold=True, bg=C_NAVY, fg=C_WHITE, h="center")
        sty(ws.cell(kpi_row+2,ci,value), bold=True, bg=C_WHITE, fg=color, h="center", size=14)
        ws.row_dimensions[kpi_row+1].height = 16
        ws.row_dimensions[kpi_row+2].height = 24

    for col_l, width in zip("ABCDEF",[16,14,10,10,10,10]):
        ws.column_dimensions[col_l].width = width

    # Results sheet
    ws2 = wb.create_sheet("Test Results"); ws2.sheet_view.showGridLines=False; ws2.freeze_panes="A2"
    hdrs   = ["TC-ID","Test Case","Area","Priority","Status","Steps","Expected Result","Tester","Executed","Notes","Jira"]
    widths = [10,30,8,9,12,36,30,16,12,24,12]
    STATUS_BG = {
        "Pass":               (C_LGREEN,C_GREEN),
        "Pass with Comments": (C_LGRAY,C_ORANGE),
        "Blocked":            (C_LRED,C_RED),
        "Not Tested":         (C_LGRAY,"6C757D"),
        "N/A":                (C_LGRAY,"6C757D"),
        "In Progress":        (C_LBLUE,C_BLUE),
    }
    for ci,(h,w) in enumerate(zip(hdrs,widths),1):
        sty(ws2.cell(1,ci,h), bold=True, bg=C_NAVY, fg=C_WHITE, h="center")
        ws2.column_dimensions[get_column_letter(ci)].width = w
    ws2.row_dimensions[1].height = 20
    for ri,res in enumerate(results,2):
        row_bg = C_WHITE if ri%2==0 else C_LGRAY
        status = res.get("status","Not Tested")
        sbg,sfg = STATUS_BG.get(status,(row_bg,"000000"))
        vals = [res.get("tc_id",""),res.get("name",""),res.get("area_code",""),
                res.get("priority",""),status,res.get("steps",""),
                res.get("expected_result",""),res.get("tester",""),
                (res.get("executed_at","") or "")[:10],res.get("notes",""),res.get("jira_key","")]
        for ci,val in enumerate(vals,1):
            c = ws2.cell(ri,ci,val)
            if ci==5: sty(c,bold=True,bg=sbg,fg=sfg,h="center")
            else:     sty(c,bg=row_bg,h="left" if ci in [2,6,7,10] else "center",wrap=(ci in [6,7,10]))
        ws2.row_dimensions[ri].height = 22

    if issues:
        ws3 = wb.create_sheet("Issues"); ws3.sheet_view.showGridLines=False
        for ci,(h,w) in enumerate(zip(
            ["Title","TC","Device","FW","Severity","Priority","Status","Root Cause","Jira","Created"],
            [34,10,14,12,10,10,18,36,12,12]
        ),1):
            sty(ws3.cell(1,ci,h),bold=True,bg=C_RED,fg=C_WHITE,h="center")
            ws3.column_dimensions[get_column_letter(ci)].width=w
        ws3.row_dimensions[1].height=20
        for ri,iss in enumerate(issues,2):
            row_bg=C_LRED if iss.get("status")=="Open" else C_LGRAY
            vals=[iss.get("title",""),iss.get("tc_ref",""),iss.get("device_name",""),
                  iss.get("fw_version",""),iss.get("severity",""),iss.get("priority",""),
                  iss.get("status",""),iss.get("root_cause",""),
                  iss.get("jira_key",""),iss.get("created_at","")[:10]]
            for ci,val in enumerate(vals,1):
                sty(ws3.cell(ri,ci,val),bg=row_bg,h="left" if ci in[1,8] else "center",wrap=(ci==8))
            ws3.row_dimensions[ri].height=22

    buf=io.BytesIO(); wb.save(buf); buf.seek(0)
    return buf.getvalue()
