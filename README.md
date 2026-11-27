# AI Lens

AI Lens filters job posts from a Telegram folder, scores them against a local resume using Groq, and sends matching posts to Telegram Saved Messages. It can also generate a PDF report.

## Local configuration

1. Install Python 3.12 and `uv`, then create an environment and install the app's dependencies:

   ```sh
   uv venv
   source .venv/bin/activate
   uv pip install telethon groq aiohttp beautifulsoup4 pymupdf fpdf2 requests
   ```

2. Copy `.env.example` to `.env` and add your Telegram API ID/hash and Groq API key.
3. Keep your resume PDF in this folder and set `RESUME_FILE` in `.env` to its filename.
4. Load the local settings and run the script:

   ```sh
   set -a; source .env; set +a
   python main.py
   ```

The scripts read credentials from environment variables. Never commit `.env`, a Telegram `.session` file, your resume, or `sent_jobs.json`. These local files are excluded by `.gitignore`.

The resume and job post text are sent to Groq for scoring. Review its data handling terms before using this tool with personal information.
