# AI-Lens
AI-powered Telegram job filter in Python. Reads my job channels, scores each post against my resume with a Groq LLM, and sends only matches (65%+) to Saved Messages with a PDF report. Includes link reading, duplicate detection and a live listener. Built with Telethon, AsyncIO, aiohttp, PyMuPDF and fpdf2. Works locally.
