# Scholar.AI — Cloud & HTTPS Deployment Guide (`v1.1.0`)

Scholar.AI is packaged as a single self-contained **FastAPI + Static Educator Dashboard** web service with automatic HTTPS security headers, SQLite or PostgreSQL database support, PBKDF2/JWT authentication, and AES-256-GCM key vault encryption.

---

## Option 1 (Recommended — Free HTTPS, No Credit Card): Deploy on **Render**

`render.yaml` is already included in the repository root for 1-click Blueprint deployment.

1. **Push this project to GitHub** (secrets in `backend/.env` and local `*.db` files are automatically excluded by `.gitignore`):
   ```bash
   git init
   git add .
   git commit -m "Scholar.AI v1.1.0 production deployment ready"
   git branch -M main
   git remote add origin https://github.com/<your-username>/scholar-ai.git
   git push -u origin main
   ```
2. **Create a Render Blueprint**:
   - Sign in at [render.com](https://render.com) with GitHub.
   - Click **New +** → **Blueprint** → select your `scholar-ai` repository.
   - Render automatically reads `render.yaml`, generates strong `JWT_SECRET_KEY` and `VAULT_MASTER_KEY` values, and prompts you for your AI keys:
     - `GEMINI_API_KEY` (Google AI Studio)
     - `GROQ_API_KEY` (Groq Console)
     - `OPENROUTER_API_KEY` (Optional)
3. **Click Apply**: Render builds the service, runs the `/health` readiness check, and gives you a live **HTTPS URL** (e.g. `https://scholar-ai.onrender.com`).

> **Tip for Permanent Course Storage on Render**: Render's free web service filesystem resets when the instance restarts. For permanent multi-week Capstone evaluation storage, create a free PostgreSQL database on [Neon](https://neon.tech) or [Supabase](https://supabase.com) and set `DATABASE_URL` in Render's Environment tab (Scholar.AI automatically normalizes `postgres://` → `postgresql://` and creates all tables on startup!).

---

## Option 2: Deploy on **Railway** (Docker)

`Dockerfile` and `railway.json` are preconfigured.

1. Push the repository to GitHub (same steps as Option 1).
2. Open [railway.app](https://railway.app) → **New Project** → **Deploy from GitHub Repo** → select `scholar-ai`.
3. Add a Railway PostgreSQL plugin (or volume mounted at `/data` with `DATABASE_URL=sqlite:////data/scholar_ai.db`).
4. Add environment variables from `backend/.env.example` (`GEMINI_API_KEY`, `GROQ_API_KEY`, `JWT_SECRET_KEY`, `VAULT_MASTER_KEY`, `USE_MOCK_AI=false`).
5. Click **Generate Domain** under Settings → Networking to get your live HTTPS URL.

---

## Option 3: Deploy on **Google Cloud Run** (Serverless HTTPS)

With the Google Cloud CLI (`gcloud`) installed:

```bash
gcloud run deploy scholar-ai \
  --source . \
  --region asia-southeast1 \
  --allow-unauthenticated \
  --set-env-vars "ENVIRONMENT=production,USE_MOCK_AI=false"
```

Attach secrets (`GEMINI_API_KEY`, `GROQ_API_KEY`, `JWT_SECRET_KEY`, `VAULT_MASTER_KEY`, `DATABASE_URL`) via Secret Manager or `--set-env-vars`.

---

## Option 4: Run Locally with **Docker**

```bash
docker build -t scholar-ai:v1.1.0 .
docker run -d -p 8000:8000 \
  --env-file backend/.env \
  -e DATABASE_URL=sqlite:////data/scholar_ai.db \
  -v scholar_ai_data:/data \
  --name scholar-ai scholar-ai:v1.1.0
```

Verify health: `curl http://127.0.0.1:8000/health`

---

## Post-Deployment Verification Checklist
- [ ] `GET https://<your-domain>/health` returns `{"status": "healthy", "database": "connected", ...}`
- [ ] `GET https://<your-domain>/api/status` shows `"deployment_ready": true` and `"https_security_headers": true`
- [ ] Register/Sign In issues an `HS256` JWT session and unlocks the **AES-256-GCM API Key Vault**
- [ ] Generate a topic → verify **Module Destination Popup**, **Countdown Loading Screen**, **Lesson Viewer**, **Version History**, and **Export Module (`.zip`/`.pptx`/`.pdf`)**
