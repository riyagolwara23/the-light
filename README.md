# The Light 🕯️

A lightweight web app to practice spoken English: read a book → speak to your camera →
get AI feedback (fillers, rewrites, vocabulary, pronunciation, pace, confidence) → track your progress.

Built with plain HTML/CSS/JS, Python Flask, and MongoDB. Deploys on Vercel.

**Privacy by design:** video is a live on-screen mirror only and is never uploaded. Audio is
sent to the backend, transcribed, then immediately discarded — only the transcript and
feedback metrics are stored.

---

## 1. Local setup

### Requirements
- Python 3.9+
- A free MongoDB Atlas cluster (or run without one — see "Running without a database" below)
- (Optional) An OpenAI API key for real transcription + AI feedback

### Install dependencies
```bash
pip install -r requirements.txt
```

### Configure environment variables
Copy the example file and fill in your values:
```bash
cp .env.example .env
```
Then edit `.env`:
```
MONGODB_URI=mongodb+srv://<username>:<password>@<cluster>.mongodb.net/thelight?retryWrites=true&w=majority
AI_API_KEY=sk-...your-openai-key...
AI_PROVIDER=openai
```

### Run it locally
```bash
python api/index.py
```
Then open **http://localhost:5000** in your browser.

### Running without a database or AI key
The app is designed to degrade gracefully:
- No `MONGODB_URI`? It uses a temporary in-memory store so you can still click through
  the whole flow locally (data resets each time you restart the server).
- No `AI_API_KEY`? Transcription returns empty and analysis falls back to a rule-based
  placeholder so every screen in the app still works end-to-end.

---

## 2. Environment variables reference

| Variable       | Required | Description                                             |
|----------------|----------|-----------------------------------------------------------|
| `MONGODB_URI`  | Recommended | Your MongoDB Atlas connection string                  |
| `AI_API_KEY`   | Optional | OpenAI API key (enables real transcription + AI feedback) |
| `AI_PROVIDER`  | Optional | Currently only `openai` is supported (default)          |

---

## 3. Deploying to Vercel (step-by-step for first-timers)

### Step 0 — Install the basics (one time)
1. Install Git: [git-scm.com](https://git-scm.com)
2. Create a free GitHub account: [github.com](https://github.com)
3. Create a free Vercel account at [vercel.com](https://vercel.com) — sign up with GitHub so they're linked.

### Step 1 — Get the code onto your computer
You already have this folder (`the-light/`) with all the files. Keep the structure exactly as-is.

### Step 2 — Set up MongoDB Atlas
1. Create a free cluster at [mongodb.com/atlas](https://www.mongodb.com/atlas).
2. Create a database user (username + password) under **Database Access**.
3. Under **Network Access**, add IP `0.0.0.0/0` (allow from anywhere) so Vercel can connect.
4. Click **Connect → Drivers**, copy the connection string — that's your `MONGODB_URI`.
   Replace `<username>` and `<password>` with the ones you created.

### Step 3 — Test locally first (recommended)
```bash
cp .env.example .env
# edit .env and paste in your MONGODB_URI and AI_API_KEY
pip install -r requirements.txt
python api/index.py
```
Open `http://localhost:5000`, add a book, start a timer, speak, and check you get feedback.

### Step 4 — Push your code to GitHub
In the project folder's terminal:
```bash
git init
git add .
git commit -m "first version of The Light"
```
Then on GitHub: click **New repository**, name it `the-light`, leave it empty, and create it.
GitHub will show you two commands under "push an existing repository" — copy and run them, e.g.:
```bash
git remote add origin https://github.com/<your-username>/the-light.git
git branch -M main
git push -u origin main
```

### Step 5 — Import into Vercel and deploy
1. On [vercel.com](https://vercel.com), click **Add New → Project**.
2. Pick your `the-light` GitHub repo and click **Import**.
3. Leave build settings as detected (Vercel reads `vercel.json` automatically).
4. Open **Environment Variables** and add:
   - `MONGODB_URI` = your Atlas connection string
   - `AI_API_KEY` = your OpenAI key (optional but recommended)
   - `AI_PROVIDER` = `openai`
5. Click **Deploy** and wait ~1–2 minutes.

### Step 6 — You're live! 🎉
Vercel gives you a public URL like `the-light.vercel.app`. Open it and test everything.
Every future `git push` to `main` automatically redeploys the new version.

---

## 4. If something breaks

- Check Vercel's **Deployment → Logs** for the error, copy it, and troubleshoot from there.
- Most first-time issues are:
  - A missing or mistyped environment variable name (must match exactly: `MONGODB_URI`, `AI_API_KEY`).
  - MongoDB **Network Access** not set to `0.0.0.0/0`.
  - A filename that doesn't match the expected structure (`api/index.py` must exist at that exact path).
  - Camera/mic permission denied in the browser — the app will show a message; click "Allow" when the browser prompts.

---

## 5. Project structure

```
the-light/
├── index.html
├── vercel.json
├── requirements.txt
├── .env.example
├── README.md
├── static/
│   ├── css/styles.css
│   └── js/app.js
└── api/
    ├── index.py          # Vercel entry point (exposes Flask `app`)
    ├── app.py             # All Flask routes
    └── services/
        ├── ai.py          # Swappable transcription + analysis module
        └── db.py          # MongoDB connection + in-memory fallback
```

## 6. API endpoints

- `GET/POST/DELETE /api/books`
- `POST /api/sessions/start`
- `POST /api/sessions/<id>/analyze`
- `GET /api/sessions/<id>`
- `GET/POST /api/vocab-goal?range=week`
- `GET /api/progress?range=week`
- `GET /api/health` — quick check that the server, DB, and AI key are configured correctly
