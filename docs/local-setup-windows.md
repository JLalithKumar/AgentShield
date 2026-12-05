# Windows PowerShell Local Setup Guide

## Prerequisites
- Python 3.12 (`.\.venv`)
- Node.js 20+ & npm
- Optional Local LLM: [Ollama for Windows](https://ollama.com/download) with a tool-calling model such as `qwen2.5:3b` or `qwen3:latest`
- Optional Cloud LLM: Free or paid `GROQ_API_KEY` from Groq Console

## 1. Configure Environment
Copy `.env.example` to `.env` (never commit `.env`):
```powershell
Copy-Item .env.example .env
```
For local SQLite + Ollama:
```powershell
$env:DATABASE_URL = "sqlite:///./agentshield.db"
$env:OLLAMA_BASE_URL = "http://localhost:11434"
$env:OLLAMA_MODEL = "qwen2.5:3b"
$env:LLM_DEFAULT_PROVIDER = "ollama"
```
To pull the local Ollama model (outside any restricted sandbox):
```powershell
ollama pull qwen2.5:3b
```
Or to use Groq cloud inference:
```powershell
$env:LLM_DEFAULT_PROVIDER = "groq"
$env:GROQ_API_KEY = "<your-groq-api-key>"
$env:GROQ_MODEL = "llama-3.3-70b-versatile"
```

## 2. Database Initialization / Migration
`init_db()` runs automatically on backend startup, creating all tables and applying idempotent schema column migrations. To initialize or verify PostgreSQL/Neon manually:
```powershell
.\.venv\Scripts\python.exe scripts\init_neon_db.py
```

## 3. Start Backend & Frontend
Terminal 1 (FastAPI Backend on port 8000):
```powershell
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```
Terminal 2 (React + Vite Frontend on port 5173):
```powershell
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173`.

## 4. Run Automated Tests
```powershell
# Backend + Evaluator V2 + Governance E2E tests (mocked providers)
.\.venv\Scripts\python.exe -m pytest -m "not live_llm" -q
.\.venv\Scripts\python.exe -m pytest evaluation/test -q

# Live LLM smoke test (requires running Ollama or GROQ_API_KEY)
$env:AGENTSHIELD_LIVE_LLM = "true"
.\.venv\Scripts\python.exe -m pytest -m live_llm -v

# Frontend tests & production build
cd frontend
npm test -- --run
npm run build
```
