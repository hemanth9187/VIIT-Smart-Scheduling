# VIIT Central Smart Scheduling — demonstration release
One LangChain/LangGraph agent, five scheduling modules and human-controlled approval/publishing. Streamlit UI, OR-Tools solvers and SQLite storage; no n8n.

[![tests](https://github.com/hemanth9187/VIIT-Smart-Scheduling/actions/workflows/tests.yml/badge.svg)](https://github.com/hemanth9187/VIIT-Smart-Scheduling/actions/workflows/tests.yml)

## Local installation (WSL / Linux / macOS)
Extract into a NEW directory, not over an existing installation. Use Python 3.11+ with compatible dependency wheels (the existing demonstration used 3.14).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python -m pytest tests -q
cp .env.example .env
python -c 'from storage import Store; Store()'
python auth.py
python -c 'from schedule_refs import reference_map; reference_map(); from notification_service import initialize; initialize()'
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502
```
Set GOOGLE_API_KEY in .env for AI chat, using a supported Gemini model for your account. Never share the key. Create separate private passwords for admin and hod when prompted. Open http://127.0.0.1:8502.

## Cloud deployment (Streamlit Community Cloud or similar)
1. Deploy `app.py` from this repository.
2. Add these secrets: `GOOGLE_API_KEY`, `GEMINI_MODEL`, `VIIT_ADMIN_PASSWORD`, `VIIT_HOD_PASSWORD` (each password at least 10 characters) and, for self-service password reset, `VIIT_ADMIN_RECOVERY_CODE`, `VIIT_HOD_RECOVERY_CODE` (each at least 32 characters). The admin and hod accounts are created from these secrets on first start.
3. **Storage.** Data lives in one SQLite file.
   - On a host with a persistent disk (Render, Railway, Fly.io, a VM), set `VIIT_DB_PATH` to a file on that disk, e.g. `/data/viit.db`. Data then survives restarts and redeploys.
   - Streamlit Community Cloud has no persistent disk: users, drafts, approvals and history are wiped on every restart. The sidebar shows a "Demo storage" notice. Admins can download a backup under **Data Management → Database backup and restore** and restore it after a restart. A restore is checked first (valid database, required tables, an active admin), saves the current data to `backups/`, and signs everyone out.
4. **Demo mode (no passwords) is ON by default.** The login page then shows two buttons, **Enter as Administrator** and **Enter as Head of Department**, and the sidebar has **Switch role** to change between them. Password secrets are ignored in demo mode. Anyone with the link gets full Admin and HoD access, so use it only for a demonstration with sample data. On first start in demo mode, every module without a published schedule is generated, requested, approved and published automatically through the normal approval services (recorded in Approval History as "Automatic demo setup"), so the demo is ready even after Streamlit Cloud wipes the database. Set `VIIT_DEMO_SEED = "false"` to start empty instead. To require passwords instead, add the secret `VIIT_DEMO_MODE = "false"` and set the password secrets above.
5. Treat this as a demonstration deployment: share it only with reviewers and staff who need it.

## Accounts and sign-in security
- Passwords must be at least 10 characters. This applies to setup, recovery, `reset_password.py` and cloud secrets.
- After 5 wrong passwords (or recovery codes) the account is locked for 15 minutes. The login screen shows how long is left.
- Cloud deployments: `VIIT_ADMIN_PASSWORD` and `VIIT_HOD_PASSWORD` must be at least 10 characters, or the app stops at startup with a clear message.

## GitHub Codespaces
The dev container installs requirements and runs `streamlit run app.py` with Streamlit's default CORS and XSRF protection left on.

## Workflow
Administrator reviews input data, generates a draft, and requests HoD approval. HoD reviews the exact draft and approves or rejects. Administrator confirms publication of the approved version. AI chat cannot approve or publish. Final Reports Center exports published PDF/Excel reports. Notifications are in-app. Publish seating before roster; publish timetable before workload (roster optional). Calendar publication is not enforced as a prerequisite for other modules.

## Data and tests
Run `python -m pytest tests -q`. GitHub Actions runs the same suite on every push. Besides blocking invalid input, the tests check that valid sample data gives a clash-free timetable (no section, teacher or room double-booked), seats every exam registration exactly once, gives no duty to anyone on leave, covers every exam room with an invigilator, and enforces the password, lockout and backup rules.

Default sample is a reconstructed, anonymized demonstration dataset: 242 students, 1330 registrations, 14 exam rooms, six sessions, and a demonstration daily duty limit of two. These are not verified institutional records. The original invalid-input scenario is retained separately as an anonymized test fixture. Fresh databases have no published schedules or users. Actual solver results must be verified after installation; do not assume identical schedules or references to earlier demonstrations. Optional Google Sheets input uses GOOGLE_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_FILE; keep service credentials private.

## Limitations
Human review required; exact historical dependency provenance not verified; AI narrative can contain wording errors. No production certification. No private database or API key is included. The Google Sheets loader expects the tab names listed in `datasets.py` (Settings, Academic_Phases, Holidays, …); it does not read the separate n8n build's Sheet template. Test a fresh install separately from the working application.
