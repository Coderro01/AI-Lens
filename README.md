# 🔎 AI Lens: AI-Powered Telegram Job Filter

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white) ![Telethon](https://img.shields.io/badge/Telegram-Telethon-26A5E4?logo=telegram&logoColor=white) ![Groq](https://img.shields.io/badge/LLM-Groq-F55036) ![Status](https://img.shields.io/badge/Status-Working%20locally-22C55E)

AI Lens reads my Telegram job channels, scores every post against my resume with a Groq LLM, and sends only the relevant jobs to my **Saved Messages**, with a PDF report of each scan. It is a personal tool: one user, running locally.

## ❓ Problem

My Telegram "Job" folder has 15 channels and hundreds of unread posts, and most have nothing to do with my skills. AI Lens does the filtering for me.

## ✨ Features

- Scores each post against my **actual resume** (score, role, matched skills, one-line reason)
- Reads the **job page behind links** for more context
- Sends only matches scoring **65 or more**, labelled 🔥 Perfect (90+), ✅ Strong (80+), 👀 Worth Checking (65+)
- **Full scan** (all channels, today + 2 previous days) or **normal scan** (unread channels only)
- Per-channel **scan overview** and "channels scanned: X of Y" at the end
- **Duplicate detection**, pinned-channel support, automatic Groq model selection, 429 retry
- Timestamped **PDF report** in `~/Downloads`, plus a **live listener** for new posts

## 🧭 How It Works

```text
Telegram "Job" folder -> keyword filter + link fetch -> Groq LLM (+ resume text)
   -> score >= 65? -> Saved Messages -> PDF report      (sent_jobs.json blocks repeats)
```

1. Telethon loads the `Job` folder (normal and pinned chats) and reads posts from midnight two days ago until now (max 500 per channel).
2. Short or non-job posts are skipped; up to 3 links per post are fetched (login-only sites skipped, text capped at 4000 characters).
3. The resume and job text go to Groq, which must answer `SCORE / ROLE / MATCHED_SKILLS / REASON`.
4. Matches go to Saved Messages, are saved by `channel:message` ID so they are never sent twice, and are added to the PDF.

## 🛠 Tech Stack

| Tool | Role |
|---|---|
| Python 3.12, AsyncIO | Core language and event loop |
| Telethon | Reads channels, sends to Saved Messages, listens for new posts |
| Groq API (LLMs) | Scores each job against the resume |
| aiohttp, BeautifulSoup | Fetch and clean job pages |
| PyMuPDF, fpdf2 | Read the resume PDF, build the report |

## 🚀 Getting Started

**You need:** Python 3.12, a Telegram folder named `Job`, API ID/hash from <https://my.telegram.org>, a [Groq API key](https://console.groq.com), and your resume as a PDF.

```bash
git clone https://github.com/<your-username>/<your-repo>.git && cd <your-repo>
uv venv && source .venv/bin/activate
uv pip install telethon groq aiohttp beautifulsoup4 pymupdf fpdf2 requests
export TG_API_ID="..." TG_API_HASH="..." GROQ_KEY="..."   # never commit these
python main.py
```

- Put your resume PDF in the project folder (name must match `RESUME_FILE`).
- First run: enter your phone **with country code** (`+91...`); the login code arrives **inside the Telegram app**, not by SMS.
- Choose **1** (full scan) or **2** (unread only). Press Ctrl+C to stop.

| Setting | Default | Meaning |
|---|---|---|
| `MIN_SCORE` | 65 | Minimum score to send |
| `SCAN_DAYS` | 3 | Calendar days read (today + 2 before) |
| `MAX_MESSAGES_PER_CHANNEL` | 500 | Posts read per channel |
| `JOB_FOLDER_NAME` / `RESUME_FILE` | "Job" / your PDF | Folder and resume names |

`Skip (needs login)` and `Could not fetch` are normal: the post is still scored from its Telegram text.

## 🧩 Engineering Challenges

- **4 channels skipped:** pinned chats live in `pinned_peers`, not `include_peers`. Fix: read both lists.
- **Groq errors (401/404/413/429/400):** bad key, retired models, rate limits, and a text-to-speech model picked by mistake. Fix: list available models, exclude voice/guard models, retry 429 using the wait time given.
- **PDF crash:** fpdf2's core fonts are latin-1 only. Fix: a `clean()` helper for dashes and smart quotes.
- **Duplicate check mixed up channels:** message numbers repeat across channels. Fix: store `channel:message`.

## 🔐 Security

The Telegram `.session` file gives full account access. Never commit it, your keys, `sent_jobs.json` or your resume. Resume and job text are sent to Groq for scoring.

```gitignore
.venv/
*.session
*.session-journal
sent_jobs.json
*.pdf
.env
```

## 🧪 Status and Roadmap

Works locally. Limitations: runs only while my computer is on; JavaScript-only job pages can't be read; scores are a shortlisting aid, not a guarantee.

- [ ] Cloud deployment (a scheduled version is written, not deployed)
- [ ] Secrets from environment variables everywhere
- [ ] Remember low-scoring posts to cut repeat API calls
- [ ] Easier setup for others, and tests for the helpers

## 👤 Author

Built independently as a personal project. Feedback is welcome: open an issue.
