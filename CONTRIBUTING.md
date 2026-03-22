# Contributing to ElytestTMS

This is an internal Elytone Electronics project. Anyone on the team can
contribute improvements, bug fixes, or new features.

---

## Quick Start for Contributors

```bash
# 1. Fork the repo on GitHub (click Fork button top-right)

# 2. Clone YOUR fork
git clone https://github.com/YOUR_USERNAME/elyte-tms.git
cd elyte-tms

# 3. Create virtual environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 4. Run tests (must all pass before you start)
pytest tests/ -v

# 5. Start the dev server
FLASK_DEBUG=1 python3 app.py
# Open http://localhost:5000
```

---

## Making Changes

### Always work on a branch — never commit directly to main

```bash
# Create a branch for your change
git checkout -b feature/add-slack-notifications
# or
git checkout -b fix/duplicate-tc-import
# or
git checkout -b improve/dashboard-charts
```

### Branch naming convention
- `feature/` — new feature
- `fix/` — bug fix
- `improve/` — improvement to existing feature
- `docs/` — documentation only

---

## Before Submitting

```bash
# 1. Run all tests — must all pass
pytest tests/ -v

# 2. Make sure the app starts cleanly
python3 app.py
# Check http://localhost:5000 works

# 3. Commit your changes
git add .
git commit -m "fix: resolve duplicate TC import from Apantac Excel"

# 4. Push to your fork
git push origin feature/your-branch-name
```

---

## Commit Message Format

Use this format so everyone can read the history clearly:

```
type: short description

Longer explanation if needed (optional)
```

Types:
- `feat:` — new feature
- `fix:` — bug fix
- `improve:` — enhancement
- `docs:` — documentation
- `test:` — adding tests
- `refactor:` — code cleanup, no functional change

Examples:
```
feat: add Slack notification when TC fails
fix: channel-map sheet import skipping valid rows
improve: show pass rate trend chart on dashboard
test: add tests for bulk result update endpoint
```

---

## Opening a Pull Request

1. Go to **github.com/elytone/elyte-tms**
2. Click **"Compare & pull request"**
3. Fill in:
   - **Title:** same format as commit message
   - **Description:** what you changed and why
   - **Screenshots:** if you changed the UI
4. Tag **@Ashutosh** for review

GitHub Actions will automatically run all tests on your PR.
**PRs with failing tests will not be merged.**

---

## What Can You Work On?

### Easy (good first issues)
- Add more team members to seed data
- Add more test area codes
- Improve error messages
- Fix typos in test steps

### Medium
- Add email notification when a run completes
- Add CSV export option
- Improve the import parser for new Excel formats
- Add pagination to test case list

### Advanced
- Add user authentication (login page)
- PostgreSQL support (replace SQLite for larger teams)
- REST API documentation
- Mobile-responsive UI improvements

---

## Project Structure

```
elyte_tms/
├── app.py           All API routes (Flask)
├── db.py            Database layer (all SQL queries here)
├── excel_io.py      Excel import and export logic
├── jira_client.py   Jira REST API integration
├── seed_data.py     Initial data (devices, areas)
├── templates/
│   └── index.html   Entire frontend (single HTML file)
├── tests/
│   └── test_app.py  Test suite — add tests for your changes
├── .github/
│   └── workflows/   CI/CD automation
└── render.yaml      Deployment config
```

### Key rules
1. **Add tests for any new API endpoint** — add to `tests/test_app.py`
2. **Database changes go in `db.py`** — never write SQL in `app.py`
3. **UI changes go in `templates/index.html`**
4. **Never commit `.env` or `*.db` files**

---

## Questions?

Open a GitHub Issue or message Ashutosh Tiwari directly.
