# VIIT Central Smart Scheduling — demonstration release
One LangChain/LangGraph agent, five scheduling modules and human-controlled approval/publishing. Local Streamlit and SQLite; no n8n.

## Fresh WSL installation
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
Set GOOGLE_API_KEY in .env for AI chat, using a supported Gemini model for your account. Never share the key. Create separate private passwords for admin and hod when prompted. Open http://127.0.0.1:8502. Do not expose this local pilot publicly.

## Accounts and sign-in security
- Passwords must be at least 10 characters. This applies to setup, recovery, `reset_password.py` and cloud secrets.
- After 5 wrong passwords (or recovery codes) the account is locked for 15 minutes. The login screen shows how long is left.
- Cloud deployments: `VIIT_ADMIN_PASSWORD` and `VIIT_HOD_PASSWORD` must be at least 10 characters, or the app stops at startup with a clear message.

## GitHub Codespaces
The dev container installs requirements and runs `streamlit run app.py` with Streamlit's default CORS and XSRF protection left on.

## Workflow
Administrator reviews input data, generates a draft, and requests HoD approval. HoD reviews the exact draft and approves or rejects. Administrator confirms publication of the approved version. AI chat cannot approve or publish. Final Reports Center exports published PDF/Excel reports. Notifications are in-app. Publish seating before roster; publish timetable before workload (roster optional). Calendar publication is not enforced as a prerequisite for other modules.

## Data and tests
Default sample is a reconstructed, anonymized demonstration dataset: 242 students, 1330 registrations, 14 exam rooms, six sessions, and a demonstration daily duty limit of two. These are not verified institutional records. The original invalid-input scenario is retained separately as an anonymized test fixture. Fresh databases have no published schedules or users. Actual solver results must be verified after installation; do not assume identical schedules or references to earlier demonstrations. Optional Google Sheets input uses GOOGLE_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_FILE; keep service credentials private.

## Limitations
Human review required; exact historical dependency provenance not verified; AI narrative can contain wording errors. No production certification. No private database or API key is included. Test a fresh install separately from the working application.
