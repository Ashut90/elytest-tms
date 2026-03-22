# ElytestTMS

> Internal SQA Test Management System — Elytone Electronics

[![CI](https://github.com/YOUR_USERNAME/elyte-tms/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR_USERNAME/elyte-tms/actions/workflows/ci.yml)
[![Deploy](https://github.com/YOUR_USERNAME/elyte-tms/actions/workflows/deploy.yml/badge.svg)](https://github.com/YOUR_USERNAME/elyte-tms/actions/workflows/deploy.yml)

Manual test execution platform for SQA teams. Real-time collaboration, Excel import/export, Jira integration, test history, pass-rate charts.

**Live demo:** https://elyte-tms.onrender.com *(replace with your URL after deploy)*

---

## Features

- Multi-device test runs (VID-1X1, Apantac, future products)
- Shared TC library — import once, run on any device
- Real-time sync — all team members see results instantly
- Charts — pass rate trend, area coverage, donut summary
- Compare runs — same TC across different devices side-by-side
- TC history — see how each test performed across all runs ever
- Bulk actions — mark entire area as Pass/Fail at once
- Issues tracker with Jira push
- Excel import (Apantac format) + Excel report export

---

## Quick Start (Local)

```bash
git clone https://github.com/YOUR_USERNAME/elyte-tms.git
cd elyte-tms
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python3 app.py
# Open http://localhost:5000
```

---

## Deploy to Render.com (Free Hosting)

See [DEPLOY.md](DEPLOY.md) for full step-by-step guide.

Short version:
1. Fork this repo
2. Create free account at render.com
3. New Web Service → connect your fork
4. Render reads `render.yaml` automatically
5. Done — your URL is `https://your-service.onrender.com`

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) — anyone on the team can contribute.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python / Flask |
| Real-time | Flask-SocketIO (WebSockets) |
| Database | SQLite (persistent disk on Render) |
| Frontend | Vanilla JS + Chart.js |
| CI/CD | GitHub Actions |
| Hosting | Render.com |

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `SECRET_KEY` | Yes | Flask session secret |
| `TMS_DB` | No | SQLite path (default: `elyte_tms.db`) |
| `JIRA_URL` | No | `https://name.atlassian.net` |
| `JIRA_EMAIL` | No | Atlassian email |
| `JIRA_TOKEN` | No | API token |
| `JIRA_PROJECT` | No | Project key (default: `PIP`) |
