"""Seed: devices, areas, testers only. TCs come from Excel import."""
import db

def seed():
    db.init_db()

    devices = [
        ("NAP1 VID-1X1 AVR",          "VID1X1",  "ADI ADSP-SC598 · Jasmine decoder · ADV7671A · eARC/ARC"),
        ("Apantac DA-HDTV-DANTE-Tx-UHD","APANTAC", "Dolby/DTS decode · 16ch Dante output · Web UI control"),
        ("Arvus H1-D",                 "ARVUS",   "Arvus H1-D AVR · shared test cases with APANTAC"),
    ]
    for name, code, desc in devices:
        try:
            db.create_device(name, code, desc)
        except Exception:
            pass  # already exists

    areas = [
        ("HW","Hardware & Physical Interface"), ("WUI","Web UI"),
        ("FW","Firmware"),                      ("AUD","Audio Codec & Streaming"),
        ("SPK","Speaker Layouts"),              ("NET","Network / Dante / AES67"),
        ("VID","Video Signal & HDMI"),          ("EHR","Error Handling & Recovery"),
        ("STB","Stability & Soak Testing"),     ("CMP","Compatibility & Stream Quality"),
        ("CHM","Channel Map Verification"),     ("GEN","General"),
    ]
    for code, name in areas:
        db.upsert_area(code, name)

    testers = [
        ("Ashutosh Tiwari","SQA"),
        ("Denny Chen",     "SQA"),
        ("Ken Wang",       "SQA"),
        ("Alvis Lin",      "SQA"),
        ("Johnny Lin",     "SQA Lead"),
    ]
    for name, role in testers:
        db.add_tester(name, role)

    devs = db.get_devices()
    print(f"[seed] Devices: {[d['code'] for d in devs]}")
    print(f"[seed] Areas: {len(areas)}, Testers: {len(testers)}")
    print(f"[seed] TC Library is EMPTY — go to Import to load your Excel")

if __name__ == "__main__":
    seed()
