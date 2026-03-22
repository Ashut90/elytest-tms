"""Jira Cloud REST API client for ElytestTMS"""
import requests
import base64
import os

JIRA_URL   = os.environ.get("JIRA_URL",   "https://YOUR_DOMAIN.atlassian.net")
JIRA_EMAIL = os.environ.get("JIRA_EMAIL", "your@email.com")
JIRA_TOKEN = os.environ.get("JIRA_TOKEN", "YOUR_API_TOKEN")
PROJECT_KEY = os.environ.get("JIRA_PROJECT", "PIP")

def _headers():
    token = base64.b64encode(f"{JIRA_EMAIL}:{JIRA_TOKEN}".encode()).decode()
    return {"Authorization": f"Basic {token}",
            "Content-Type": "application/json", "Accept": "application/json"}

def is_configured():
    return not any(v.startswith("YOUR") for v in [JIRA_URL, JIRA_EMAIL, JIRA_TOKEN])

def create_issue(title, description, priority="High", labels=None, tc_ref="", fw_version=""):
    if not is_configured():
        return None, "Jira not configured — edit config.py"
    labels = labels or []
    body_text = f"TC Reference: {tc_ref}\nFW Version: {fw_version}\n\n{description}"
    payload = {
        "fields": {
            "project":     {"key": PROJECT_KEY},
            "summary":     title,
            "description": {
                "type": "doc", "version": 1,
                "content": [{"type": "paragraph",
                             "content": [{"type": "text", "text": body_text}]}]
            },
            "issuetype": {"name": "Bug"},
            "priority":  {"name": priority},
            "labels":    labels
        }
    }
    try:
        r = requests.post(f"{JIRA_URL}/rest/api/3/issue",
                          headers=_headers(), json=payload, timeout=10)
        r.raise_for_status()
        data = r.json()
        key = data.get("key")
        return key, f"{JIRA_URL}/browse/{key}"
    except Exception as e:
        return None, str(e)

def get_issue_status(jira_key):
    if not is_configured():
        return None
    try:
        r = requests.get(f"{JIRA_URL}/rest/api/3/issue/{jira_key}",
                         headers=_headers(), timeout=10)
        r.raise_for_status()
        return r.json()["fields"]["status"]["name"]
    except:
        return None

def test_connection():
    if not is_configured():
        return False, "Not configured"
    try:
        r = requests.get(f"{JIRA_URL}/rest/api/3/project",
                         headers=_headers(), timeout=8)
        r.raise_for_status()
        projects = [p["key"] for p in r.json()]
        return True, f"Connected — projects: {', '.join(projects)}"
    except Exception as e:
        return False, str(e)
