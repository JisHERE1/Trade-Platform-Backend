# PillaraLedger

Automated document chasing for UK accountancy practices. Connects to Xero, syncs your clients, and sends personalised AI-written chase emails via SendGrid — escalating from friendly reminder to firm final notice.

---

## Prerequisites

Make sure the following are installed before you start:

| Tool | Version | Install |
|------|---------|---------|
| Python | 3.11+ | https://python.org |
| Node.js | 18+ | https://nodejs.org |
| Docker Desktop | latest | https://docker.com |
| Git | any | https://git-scm.com |

You also need accounts at:

- **Xero Developer** — https://developer.xero.com (free)
- **SendGrid** — https://sendgrid.com (free tier works)
- **Anthropic** — https://console.anthropic.com (pay-as-you-go, ~$0.001 per email)

---

## Step 1 — Create a Xero OAuth 2.0 app

1. Go to https://developer.xero.com/app/manage and sign in.
2. Click **New app**.
3. Fill in:
   - **App name**: PillaraLedger (or anything)
   - **Integration type**: Web app
   - **Redirect URI**: `http://localhost:8000/auth/xero/callback`
4. Click **Create app**.
5. On the app page, copy your **Client ID** and **Client secret** — you'll need these in Step 4.

---

## Step 2 — Create a SendGrid verified sender

1. Sign up at https://sendgrid.com.
2. Go to **Settings → Sender Authentication** and verify a sender email address.
3. Go to **Settings → API Keys** and create a key with **Full Access**.
4. Copy the API key — it starts with `SG.`.

---

## Step 3 — Start PostgreSQL with Docker

From the project root (`pillaraledger/`):

```bash
docker compose up -d
```

PostgreSQL will start on port `5432`. The database, user, and password are all `pillaraledger`. No further setup is required — the backend runs migrations automatically on first start.

Verify it is healthy:

```bash
docker compose ps
```

---

## Step 4 — Configure and run the backend

### 4a — Create the virtual environment

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate          # Windows
```

### 4b — Install dependencies

```bash
pip install -r requirements.txt
```

### 4c — Create the environment file

```bash
cp .env.example .env
```

Open `backend/.env` and fill in every value:

```dotenv
DATABASE_URL=postgresql://pillaraledger:pillaraledger@localhost:5432/pillaraledger

XERO_CLIENT_ID=<from Step 1>
XERO_CLIENT_SECRET=<from Step 1>
XERO_REDIRECT_URI=http://localhost:8000/auth/xero/callback

SENDGRID_API_KEY=<from Step 2>
SENDGRID_FROM_EMAIL=<your verified sender email>

ANTHROPIC_API_KEY=<from https://console.anthropic.com>

FRONTEND_URL=http://localhost:3000
```

### 4d — Start the backend

```bash
uvicorn main:app --reload --port 8000
```

On first start the backend runs `alembic upgrade head` automatically, creating all three database tables. You will see Alembic log lines in the terminal confirming the migration ran.

The API will be available at http://localhost:8000. Interactive docs at http://localhost:8000/docs.

---

## Step 5 — Configure and run the frontend

Open a **new terminal** (keep the backend running):

```bash
cd frontend
```

### 5a — Install dependencies

```bash
npm install
```

### 5b — Create the environment file

```bash
cp .env.example .env.local
```

`frontend/.env.local` should contain:

```dotenv
NEXT_PUBLIC_API_URL=http://localhost:8000
```

### 5c — Start the frontend

```bash
npm run dev
```

The frontend will be available at http://localhost:3000.

---

## Step 6 — Use the app

1. Open http://localhost:3000.
2. Click **Sign in with Xero** — you will be redirected to Xero's login page.
3. Authorise PillaraLedger access to your organisation.
4. You land on the dashboard. The backend immediately syncs your Xero contacts and outstanding invoices.
5. Clients with unpaid invoices appear as **amber**.
6. Click **Send chases** to fire personalised emails to all amber clients. Claude Haiku generates each email; SendGrid delivers it.
7. After 2 chases a client turns **red** (unresponsive). You can still click Send chases to send the firm final-notice email.
8. When a client delivers their documents, click the **tick button** on their row to mark them **green**.

---

## Architecture overview

```
browser (port 3000)
    │
    │  REST / JSON
    ▼
FastAPI (port 8000)
    ├── GET  /auth/xero              → redirect to Xero login
    ├── GET  /auth/xero/callback     → exchange code, save token, redirect to dashboard
    ├── GET  /api/clients            → sync from Xero then return all clients
    ├── POST /api/send-chases        → generate emails (Claude Haiku) + send (SendGrid)
    ├── PATCH /api/client/{id}       → mark as green
    └── GET  /api/dashboard-stats   → metric card counts
         │
         ▼
    PostgreSQL (port 5432, Docker)
         tables: users · clients · email_logs
```

---

## Database tables

### users
| column | type | notes |
|--------|------|-------|
| id | integer PK | |
| email | string unique | from Xero userinfo |
| xero_token | JSON | full token dict including refresh_token |
| xero_tenant_id | string | first connected organisation |
| practice_name | string | tenant name from Xero |
| phone | string | editable in DB |
| created_at | datetime | |

### clients
| column | type | notes |
|--------|------|-------|
| id | integer PK | |
| user_id | integer FK | |
| xero_contact_id | string | UUID from Xero |
| name | string | |
| email | string | |
| status | string | amber / red / green |
| unpaid_invoice_count | integer | synced from Xero |
| chases_sent | integer | increments per send |
| last_chase_sent | datetime | |
| docs_received | boolean | set true when marked green |

### email_logs
| column | type | notes |
|--------|------|-------|
| id | integer PK | |
| user_id | integer FK | |
| client_id | integer FK | |
| email_body | text | full AI-generated email |
| sent_at | datetime | |
| chase_number | integer | 1, 2, or 3 |

---

## Email escalation logic

| Chase # | Trigger | Tone | Subject |
|---------|---------|------|---------|
| 1 | chases_sent = 0 | Friendly reminder | Documents needed for your year-end accounts |
| 2 | chases_sent = 1 | Mentions HMRC deadline, more urgent | HMRC deadline approaching — documents still outstanding |
| 3 | chases_sent = 2 | Firm — mentions £100+ penalty | FINAL NOTICE: Documents required to avoid HMRC penalties |

After chase 2 the client's status changes to **red**. After chase 3 the maximum is reached; no further automated emails are sent.

Each email is generated fresh by Claude Haiku (`claude-haiku-4-5-20251001`) using the client's name, your practice name, phone number, year-end date, and HMRC deadline.

---

## Useful commands

```bash
# View all containers
docker compose ps

# Stop PostgreSQL (data persists in Docker volume)
docker compose stop

# Destroy everything including the database volume
docker compose down -v

# Run migrations manually
cd backend && alembic upgrade head

# Roll back last migration
cd backend && alembic downgrade -1

# Generate a new migration after changing models.py
cd backend && alembic revision --autogenerate -m "describe change"

# Check API docs (backend must be running)
open http://localhost:8000/docs
```

---

## Production checklist

Before deploying this to production, address the following:

- [ ] Replace the `user_id` query-parameter auth with JWT tokens (FastAPI has good `python-jose` examples).
- [ ] Add HTTPS everywhere.
- [ ] Set a cryptographically random `state` parameter in the Xero OAuth flow.
- [ ] Store secrets in a vault (AWS Secrets Manager, Railway environment variables, etc.).
- [ ] Add `practice_name` and `phone` fields to a settings page so accountants can update them without DB access.
- [ ] Paginate the Xero Contacts API response for practices with > 1,000 contacts.
- [ ] Add rate limiting to `/api/send-chases` to prevent accidental double-sends.
- [ ] Configure SendGrid transactional email tracking and bounce handling.

---

## Troubleshooting

**`psycopg2` install fails on macOS**
```bash
brew install postgresql
pip install psycopg2-binary
```

**Xero callback returns "No Xero organisations found"**
Make sure you are logging into a Xero account that has at least one organisation connected.

**`alembic upgrade head` fails with "already exists"**
The tables were created by a previous `create_all` call. Run:
```bash
alembic stamp head
```
This tells Alembic the schema is already at the latest revision without re-running migrations.

**SendGrid returns 403**
Your `SENDGRID_FROM_EMAIL` must match a verified sender identity in your SendGrid account.

**Dashboard shows "Failed to load data"**
Check the backend terminal for errors. The most common cause is an expired Xero token — sign out and reconnect.
