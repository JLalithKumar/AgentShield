# Cloud Staging Deployment (Render + Neon PostgreSQL)

> [!IMPORTANT]
> Keep the existing Techthon submitted production service untouched unless authorized. Deploy Grand Finale updates to a dedicated staging service or staging branch first.

## 1. Provision Staging Neon Database
Run idempotent migrations against your Neon staging connection string:
```powershell
python scripts/init_neon_db.py "postgresql://<username>:<password>@<neon-host>/<database>?sslmode=require"
```

## 2. Backend Staging Service (Render Web Service)
- **Root Directory:** repo root
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check:** `/health`
- **Environment Variables:**
  - `DATABASE_URL` = Neon staging connection string (`sslmode=require`)
  - `LLM_DEFAULT_PROVIDER` = `groq`
  - `GROQ_API_KEY` = server-side Groq API key (Render secret)
  - `GROQ_MODEL` = `llama-3.3-70b-versatile`
  - `COOKIE_SECURE` = `true`
  - `COOKIE_SAMESITE` = `lax`
  - `CORS_ORIGINS` = `https://<your-staging-frontend>.onrender.com`

## 3. Frontend Staging Service (Render Static Site)
- **Root Directory:** `frontend`
- **Build Command:** `npm ci && npm run build`
- **Publish Directory:** `dist`
- **Routes:**
  - Rewrite `/api/*` -> `https://<your-staging-backend>.onrender.com/api/*`
  - Rewrite `/*` -> `/index.html` (supports `/studio/*`, `/app/*`, `/novabank/*` tab routes)
- **Environment Variable:** `VITE_API_BASE_URL=/api`

## 4. Docker Compose Local Full-Stack Staging
Set `POSTGRES_PASSWORD` in `.env` (copied from `.env.example`) or in your shell environment, then run:
```powershell
docker compose up --build
```
- Frontend Nginx + SPA: `http://127.0.0.1:3000`
- Backend FastAPI Swagger: `http://127.0.0.1:8000/docs`
