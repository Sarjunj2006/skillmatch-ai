# SkillMatch AI: full-stack SaaS

Paste a job description and a resume. Get skill gaps ranked **High / Medium / Low**, a learning plan, and a tailored resume (DOCX).
Multi-tenant: every client organisation has its own accounts, private data, and monthly AI-run limit.

```
backend/     FastAPI + SQLAlchemy + JWT auth + OpenAI (structured outputs)   -> /api/*
frontend/    React + Vite (login, analyze, history, results, settings/team)
extension/   Chrome extension: right-click selected job text -> opens the app prefilled
Dockerfile, docker-compose.yml   production-style run with PostgreSQL
```

## 1. Run locally (no Docker)

Requires Python 3.11+ and Node 20+.

```bash
cp .env.example .env            # Windows: copy .env.example .env
# edit .env: set OPENAI_API_KEY (empty = demo mode) and SECRET_KEY

# backend
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload                         # http://localhost:8000  (API + docs at /docs)

# frontend (second terminal)
cd frontend
npm install
npm run dev                                           # http://localhost:5173 (proxies /api to :8000)
```

To serve everything from one port instead, run `npm run build` in `frontend/`; the backend then serves `frontend/dist` at http://localhost:8000.

Run the tests: `cd backend && pytest`

## 2. Run with Docker (Postgres + app)

```bash
cp .env.example .env     # set SECRET_KEY, POSTGRES_PASSWORD, OPENAI_API_KEY, ADMIN_TOKEN
docker compose up --build
```

Open http://localhost:8000. Put it behind HTTPS (Caddy, Nginx, or your host's load balancer) before real users sign in.

## 3. Chrome extension

1. Chrome -> `chrome://extensions` -> enable Developer mode -> **Load unpacked** -> choose the `extension/` folder.
2. Extension options: set your site address (default `http://localhost:8000`).
3. On any job page: select the job description text -> right-click -> **Analyze with SkillMatch AI**.

The extension only receives text the user selected. It never reads or scrapes the page on its own.

## How the AI part works

| Step | Code | Model |
|---|---|---|
| Extract skills from the job description | `backend/app/ai/llm.py` | `MODEL_FAST` (default `gpt-6-luna`) |
| Parse the resume | same | `MODEL_FAST` |
| Match + High/Medium/Low + score | `backend/app/ai/matching.py` (plain code) | none |
| Learning plan | `llm.py` | `MODEL_SMART` (default `gpt-6.1-terra`) |
| Tailored resume (never invents experience) | `llm.py` | `MODEL_SMART` |

Priority rules: **High** = required skill missing, or any missing skill mentioned 3+ times. **Medium** = required but partly covered, or preferred and mentioned 2+ times. **Low** = nice-to-have mentioned once.
Estimated cost per full run is a few cents. Every call is logged to `usage_logs` with tokens and cost per organisation.
Model names and prices live in `.env` and `llm.PRICES`; check https://developers.openai.com/api/docs/pricing.

## Selling it to clients

- **Organisation = client.** Registering creates an organisation with an owner. The owner adds team members (Settings -> Organisation). Members see only their own history; the owner sees usage and cost per member.
- **Plans** are in `backend/app/config.py` (`PLANS`: AI runs per month). When the limit is hit the API returns 402 with an upgrade message.
- **Upgrade a client** (until you add Stripe): set `ADMIN_TOKEN`, then
  `curl -X PUT $URL/api/admin/tenants/ID/plan -H "X-Admin-Token: $ADMIN_TOKEN" -H "Content-Type: application/json" -d '{"plan":"pro"}'`
  and list clients and their cost with `GET /api/admin/tenants`.
- **Data protection:** users can delete their analyses and their whole account; owners can remove members and their data. Resumes are personal data: add a privacy policy and terms, serve over HTTPS, and review OpenAI's API data-retention terms for your clients.

## Known limits and next steps

1. **Billing:** no payment integration yet (Stripe Checkout + webhook that sets `tenant.plan`).
2. **Migrations:** tables are created automatically on start. Add Alembic before changing models in production.
3. **Login throttling** is in memory (fine for one server). Use Redis if you run several instances.
4. **No email flows** (verification, password reset). Members get an owner-set initial password.
5. **Sessions** use a bearer token in `localStorage` (7 days). For stricter security, move to httpOnly cookies + CSRF protection.
6. Quality: build a 30-50 pair evaluation set before changing the default models or prompts.
7. Docker files and the Chrome extension were not run in the build environment (no Docker daemon or Chrome extension host there); everything else was.
