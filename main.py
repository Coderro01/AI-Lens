# ==============================================================
#  AI LENS - Telegram Job Filter  (beginner-friendly version)
# ==============================================================
#  What this program does, in simple steps:
#    1. Reads your resume (PDF).
#    2. Logs in to your Telegram account.
#    3. Opens your Telegram folder called "Job" and reads recent posts.
#    4. Skips posts that do not look like jobs (keyword check).
#    5. Opens links inside the post and reads the job page.
#    6. Asks the Groq AI: "How well does this job match my resume?"
#    7. If the score is 65 or more, sends the job to your Saved Messages.
#    8. Saves a PDF report in your Downloads folder.
#    9. Remembers sent jobs so you never get the same job twice.
#   10. Keeps running and checks new posts as they arrive.
# ==============================================================

import asyncio  # lets the program wait for slow things (internet) without freezing
import json  # used to save/load the list of already-seen posts
import os  # used for file and folder paths
import re  # used to find text patterns (links, scores)
from datetime import datetime, timedelta, timezone

import aiohttp  # downloads web pages (job links)
import requests  # asks Groq which AI models exist
from bs4 import BeautifulSoup  # turns a web page into plain text
from fpdf import FPDF, XPos, YPos  # makes the PDF report
from groq import Groq  # talks to the Groq AI
from telethon import TelegramClient, events  # talks to Telegram
from telethon.tl.functions.channels import ReadHistoryRequest
from telethon.tl.functions.messages import (
    GetDialogFiltersRequest,
    GetPeerDialogsRequest,
)


# ==============================================================
#  STEP 1: SETTINGS  (change these values to suit you)
# ==============================================================
API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
GROQ_KEY = os.environ["GROQ_KEY"]

MIN_SCORE = 65  # only send jobs scoring this or higher
JOB_FOLDER_NAME = "Job"  # name of your Telegram folder
SCAN_DAYS = 3  # how many days back to read
MAX_MESSAGES_PER_CHANNEL = 500  # read at most this many posts per channel
RESUME_FILE = os.getenv("RESUME_FILE", "resume.pdf")
SEEN_FILE = "sent_jobs.json"  # file that remembers sent jobs
FETCH_TIMEOUT = 10  # seconds to wait for a job link to open

# Links containing these words are skipped (they need a login)
SKIP_WORDS = [
    "linkedin.com",
    "instagram.com",
    "facebook.com",
    "twitter.com",
    "x.com",
    "login",
    "signin",
]

# A post is only checked by the AI if it contains one of these words
JOB_WORDS = [
    "hiring",
    "job",
    "vacancy",
    "opening",
    "opportunity",
    "apply",
    "engineer",
    "developer",
    "intern",
    "fresher",
    "position",
    "role",
    "urgent",
    "requirement",
    "required",
    "looking for",
    "lpa",
    "ctc",
    "experience",
    "remote",
    "wfh",
    "work from home",
    "full time",
    "part time",
    "contract",
    "joining",
    "salary",
    "package",
    "drive",
    "campus",
    "off campus",
    "walk in",
    "walkin",
    "referral",
]

# Words that mean a Groq model is NOT suitable (too small a limit, not a chat model...)
BAD_MODEL_WORDS = [
    "compound",
    "whisper",
    "distil",
    "guard",
    "tool-use",
    "orpheus",
    "tts",
    "playai",
    "speech",
    "embed",
    "safeguard",
    "prompt-guard",
]

# Our favourite models, best first. The program picks the first one Groq offers.
FAVOURITE_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3-32b",
    "llama-3.3-70b-versatile",
    "llama-3.1-70b-versatile",
    "llama3-70b-8192",
    "llama-3.1-8b-instant",
    "llama3-8b-8192",
    "mixtral-8x7b-32768",
    "gemma2-9b-it",
    "llama-4-scout-17b-16e-instruct",
    "meta-llama/llama-4-scout-17b-16e-instruct",
]

# ---- Shared variables (the whole program uses these) ----
groq_client = None  # the Groq connection (created in main)
groq_model = None  # the AI model name we picked
telegram = None  # the Telegram connection (created in main)
web_session = None  # the web connection used to open job links
resume_text = ""  # the text of your resume
seen_ids = set()  # ids of posts we already sent
script_folder = ""  # folder where this file lives
posts_checked = 0  # how many posts the AI has looked at
jobs_sent = 0  # how many matching jobs we sent
matched_jobs = []  # list of matching jobs (used for the PDF)


# ==============================================================
#  STEP 2: SMALL HELPER FUNCTIONS
# ==============================================================
def match_label(score):
    """Turn a score number into a friendly label."""
    if score >= 90:
        return "Perfect Match"
    if score >= 80:
        return "Strong Match"
    return "Worth Checking"


def pick_groq_model():
    """Ask Groq which models exist and pick the best one for us."""
    try:
        answer = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": "Bearer " + GROQ_KEY},
            timeout=10,
        )
        all_models = answer.json().get("data", [])

        # Keep only the models that are not in the "bad" list
        good_models = []
        for model in all_models:
            name = model["id"]
            is_bad = False
            for bad_word in BAD_MODEL_WORDS:
                if bad_word in name.lower():
                    is_bad = True
            if not is_bad:
                good_models.append(name)

        print("   Available models:", good_models[:5])

        # Pick the first favourite that is available
        for favourite in FAVOURITE_MODELS:
            if favourite in good_models:
                print("✅  Groq model selected:", favourite)
                return favourite

        # None of our favourites exist: use the first CHAT-type model we can recognise
        # (this stops the program from picking a voice/speech model by mistake)
        chat_words = ["llama", "gpt", "qwen", "mixtral", "gemma", "kimi", "mistral"]
        for name in good_models:
            for word in chat_words:
                if word in name.lower():
                    print("✅  Groq model selected:", name)
                    return name
    except Exception as error:
        print("⚠️  Could not get the model list:", error)

    print("⚠️  No suitable chat model found - using backup model")
    return "llama-3.3-70b-versatile"  # backup choice


def load_seen_ids():
    """Read the list of already-sent post ids from the file."""
    path = os.path.join(script_folder, SEEN_FILE)
    try:
        with open(path) as file:
            return set(json.load(file))
    except Exception:
        return set()  # file missing or empty -> start with nothing


def save_seen_ids():
    """Write the list of already-sent post ids to the file."""
    path = os.path.join(script_folder, SEEN_FILE)
    try:
        with open(path, "w") as file:
            json.dump(list(seen_ids), file)
    except Exception as error:
        print("⚠️  Could not save the seen list:", error)


def read_resume(path):
    """Read all the text from the resume PDF."""
    try:
        import pymupdf as fitz  # newer name of the PDF library
    except ImportError:
        import fitz  # older name
    document = fitz.open(path)
    text = ""
    for page in document:
        text = text + page.get_text()
    document.close()
    return text.strip()


def find_links(text):
    """Return all web links (http/https) found inside a text."""
    return re.findall(r"https?://[^\s\)\]\>\"\'<]+", text)


def should_skip_link(link):
    """True if the link needs a login and should not be opened."""
    for word in SKIP_WORDS:
        if word in link.lower():
            return True
    return False


def looks_like_job(text):
    """True if the text is long enough and has a job-related word."""
    if not text or len(text) < 30:
        return False
    lower_text = text.lower()
    for word in JOB_WORDS:
        if word in lower_text:
            return True
    return False


def get_score(ai_answer):
    """Find the number after 'SCORE:' in the AI answer."""
    found = re.search(r"SCORE:\s*(\d+)", ai_answer)
    if found:
        return int(found.group(1))
    return 0


def get_field(ai_answer, field_name):
    """Find the text after 'ROLE:' / 'MATCHED_SKILLS:' / 'REASON:'."""
    found = re.search(field_name + r":\s*(.+)", ai_answer)
    if found:
        return found.group(1).strip()
    return "-"


def clean_for_pdf(text):
    """The PDF font cannot print some symbols, so swap them for simple ones."""
    text = text.replace("—", "-")  # long dash
    text = text.replace("–", "-")  # medium dash
    text = text.replace("’", "'")  # curly apostrophe
    text = text.replace("‘", "'")
    text = text.replace("“", '"')  # curly quotes
    text = text.replace("”", '"')
    # Anything still unsupported becomes a "?"
    return text.encode("latin-1", "replace").decode("latin-1")


# ==============================================================
#  STEP 3: OPEN A JOB LINK AND READ THE PAGE
# ==============================================================
async def read_web_page(link):
    """Download a web page and return its text (max 4000 characters)."""
    if should_skip_link(link):
        return ""
    try:
        timeout = aiohttp.ClientTimeout(total=FETCH_TIMEOUT)
        headers = {"User-Agent": "Mozilla/5.0"}
        async with web_session.get(
            link, timeout=timeout, headers=headers, ssl=False
        ) as response:
            if response.status != 200:
                return ""
            html = await response.text(errors="ignore")

        page = BeautifulSoup(html, "html.parser")
        # Remove parts of the page we do not need
        for part in page(["script", "style", "nav", "footer", "header", "aside"]):
            part.decompose()

        # Collect the non-empty lines of text
        good_lines = []
        for line in page.get_text("\n").splitlines():
            line = line.strip()
            if line != "":
                good_lines.append(line)
        return "\n".join(good_lines)[:4000]
    except Exception:
        return ""  # any problem -> just say "no page text"


# ==============================================================
#  STEP 4: ASK THE GROQ AI TO SCORE A JOB
# ==============================================================
async def ask_groq(post_text, page_text):
    """Send the resume + job to Groq and return its answer.
    If Groq says 'too many requests' (error 429) we wait and try again."""
    job_text = post_text
    if page_text != "":
        job_text = job_text + "\n\n--- FULL JOB PAGE ---\n" + page_text
    job_text = job_text[:4000]

    prompt = f"""You are an expert technical recruiter and resume matcher.
Analyze if this job matches the candidate's skills.

=== CANDIDATE RESUME ===
{resume_text}

=== JOB CONTENT ===
{job_text}

Score 90-100: 3+ exact skill matches AND fitting role
  (Python, React.js, LangChain, RAG, FastAPI, LLMs, Generative AI,
   Node.js, AI Agents, LangGraph, ChromaDB, FAISS, Whisper, HuggingFace)
Score 80-89: 2+ matching skills, good role fit
Score 65-79: 1-2 matching skills, partial fit
Score 0-64:  Poor match (Java, DevOps, SAP, HR, Sales) or NOT a job post
Fresher/0-2 years jobs are GOOD. Remote/WFH/hybrid acceptable.
If NOT a job post -> SCORE: 0

Respond ONLY in this format:
SCORE: [0-100]
ROLE: [job title]
MATCHED_SKILLS: [matched skills comma separated]
REASON: [one sentence]"""

    # Try up to 5 times
    for try_number in range(5):
        try:
            reply = groq_client.chat.completions.create(
                model=groq_model,
                messages=[{"role": "user", "content": prompt}],
                max_tokens=250,
                temperature=0.0,
            )
            return reply.choices[0].message.content.strip()
        except Exception as error:
            message = str(error)
            if "429" in message or "rate_limit" in message.lower():
                # Groq tells us how long to wait, e.g. "try again in 7.5s"
                wait_seconds = 5
                found = re.search(r"try again in (\d+\.?\d*)s", message)
                if found:
                    wait_seconds = float(found.group(1)) + 1
                print(f"   ⏳ Rate limited - waiting {wait_seconds:.1f} seconds...")
                await asyncio.sleep(wait_seconds)
            elif "413" in message:
                raise Exception("Request too large")
            else:
                raise error  # unknown problem -> give up

    raise Exception("Max retries reached")


# ==============================================================
#  STEP 5: MAKE THE PDF REPORT
# ==============================================================
def write_line(pdf, height, text, fill=False, align="L"):
    """Write one line of text in the PDF, then move to the next line."""
    pdf.cell(
        0,
        height,
        clean_for_pdf(text),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
        fill=fill,
        align=align,
    )


def make_pdf():
    """Create the PDF report in the Downloads folder."""
    now = datetime.now()
    file_name = "AILens_JobReport_" + now.strftime("%Y-%m-%d_%I-%M-%p") + ".pdf"
    downloads = os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(downloads, exist_ok=True)

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title
    pdf.set_font("Helvetica", "B", 20)
    write_line(pdf, 12, "AI Lens - Job Report", align="C")

    # Subtitle
    pdf.set_font("Helvetica", "", 10)
    subtitle = (
        "Generated: "
        + now.strftime("%d %b %Y  %I:%M %p")
        + "  |  Matches: "
        + str(len(matched_jobs))
        + "  |  Posts checked: "
        + str(posts_checked)
    )
    write_line(pdf, 8, subtitle, align="C")
    pdf.ln(5)

    if len(matched_jobs) == 0:
        pdf.set_font("Helvetica", "I", 12)
        write_line(pdf, 10, "No matches found in this scan.", align="C")
    else:
        number = 1
        for job in matched_jobs:
            # Blue heading bar for each job
            pdf.set_fill_color(220, 235, 255)
            pdf.set_font("Helvetica", "B", 12)
            heading = f"{number}. [{job['label']}]  -  {job['score']}% fit"
            write_line(pdf, 10, heading, fill=True)

            # The details
            pdf.set_font("Helvetica", "", 10)
            write_line(pdf, 7, "  Role            : " + job["role"])
            write_line(pdf, 7, "  Channel         : " + job["channel"])
            write_line(pdf, 7, "  Matched Skills  : " + job["skills"])
            write_line(pdf, 7, "  Why             : " + job["reason"])
            write_line(pdf, 7, "  Analysed        : " + job["source"])
            write_line(pdf, 7, "  Date            : " + job["date"])

            # A short preview of the original post
            pdf.set_font("Helvetica", "I", 9)
            pdf.multi_cell(0, 6, clean_for_pdf(job["preview"][:600]))
            pdf.ln(3)

            # A grey line between jobs
            pdf.set_draw_color(160, 160, 160)
            pdf.line(10, pdf.get_y(), 200, pdf.get_y())
            pdf.ln(4)
            number = number + 1

    pdf.output(os.path.join(downloads, file_name))
    print("\n📄  PDF saved to Downloads:", file_name)


# ==============================================================
#  STEP 6: TELEGRAM HELPERS
# ==============================================================
async def get_job_channels():
    """Return the list of channels inside the Telegram folder called 'Job'."""
    try:
        folders = await telegram(GetDialogFiltersRequest())
    except Exception as error:
        print("⚠️  Cannot read your Telegram folders:", error)
        return []

    # Find the folder whose name is "Job"
    job_folder = None
    for folder in folders.filters:
        title = getattr(folder, "title", "")
        title = getattr(title, "text", title)  # newer Telegram wraps the title
        if str(title).lower() == JOB_FOLDER_NAME.lower():
            job_folder = folder
            break

    if job_folder is None:
        print("⚠️  Folder not found:", JOB_FOLDER_NAME)
        return []

    # IMPORTANT: pinned chats are stored in a separate list, so we add both lists.
    normal_chats = list(getattr(job_folder, "include_peers", []))
    pinned_chats = list(getattr(job_folder, "pinned_peers", []))
    all_chats = normal_chats + pinned_chats
    print(
        f"✅  '{JOB_FOLDER_NAME}' folder - {len(all_chats)} channels (including pinned)"
    )

    channels = []
    for chat in all_chats:
        try:
            entity = await telegram.get_entity(chat)
            name = getattr(entity, "title", getattr(entity, "first_name", "Unknown"))

            # How many unread messages does this channel have?
            unread = 0
            try:
                info = await telegram(GetPeerDialogsRequest(peers=[chat]))
                if info.dialogs:
                    unread = info.dialogs[0].unread_count
            except Exception:
                unread = 0

            channels.append(
                {"peer": chat, "entity": entity, "name": name, "unread": unread}
            )
        except Exception as error:
            print("   ⚠️  Could not load one channel:", error)
    return channels


async def mark_as_read(entity):
    """Mark a channel as read in Telegram."""
    try:
        await telegram(ReadHistoryRequest(channel=entity, max_id=0))
    except Exception:
        try:
            await telegram.send_read_acknowledge(entity)
        except Exception:
            pass


# ==============================================================
#  STEP 7: CHECK ONE POST  (the heart of the program)
# ==============================================================
async def check_post(text, channel_name, message_id, message_date):
    """Check one Telegram post: score it and send it if it is a good match."""
    global posts_checked, jobs_sent

    # Skip posts that do not look like jobs
    if not looks_like_job(text):
        return
    # Skip posts we already sent before
    if message_id in seen_ids:
        return

    posts_checked = posts_checked + 1
    print(f"\n🔍 [{posts_checked}] {channel_name[:50]}")

    # --- Read the pages behind the links in the post (max 3 links) ---
    page_parts = []
    for link in find_links(text)[:3]:
        if should_skip_link(link):
            print("   🔗 Skip (needs login):", link[:55])
            continue
        print("   🔗 Fetching:", link[:55])
        page_text = await read_web_page(link)
        if page_text != "":
            page_parts.append(page_text)
            print("   ✅ Got", len(page_text), "characters")
        else:
            print("   ⚠️  Could not fetch")
    all_page_text = "\n\n".join(page_parts)

    # --- Ask the AI for a score ---
    try:
        answer = await ask_groq(text, all_page_text)
        score = get_score(answer)
        role = get_field(answer, "ROLE")
        skills = get_field(answer, "MATCHED_SKILLS")
        reason = get_field(answer, "REASON")
    except Exception as error:
        print("   ⚠️  Groq error:", error)
        return

    # --- Not good enough? Stop here. ---
    if score < MIN_SCORE:
        print(f"   ❌ Skip ({score}%) | {role}")
        return

    # --- Good match! Build the message for Saved Messages ---
    jobs_sent = jobs_sent + 1
    label = match_label(score)
    if score >= 90:
        emoji = "🔥"
    elif score >= 80:
        emoji = "✅"
    else:
        emoji = "👀"

    if all_page_text != "":
        source = "message + page"
    else:
        source = "message only"

    if message_date:
        date_text = message_date.strftime("%d %b %Y %I:%M %p")
    else:
        date_text = "-"

    preview = text[:1500]
    if len(text) > 1500:
        preview = preview + "..."

    line = "━" * 30
    telegram_message = (
        f"{emoji} {label}  —  {score}% fit\n"
        f"{line}\n"
        f"📌 Role          : {role}\n"
        f"🛠 Matched Skills: {skills}\n"
        f"✅ Why           : {reason}\n"
        f"🔍 Analysed      : {source}\n"
        f"{line}\n\n"
        f"{preview}\n\n"
        f"{line}\n"
        f"📢 Source Channel: {channel_name}"
    )
    await telegram.send_message("me", telegram_message)  # "me" = Saved Messages

    # --- Remember it for the PDF report ---
    matched_jobs.append(
        {
            "label": label,
            "score": score,
            "role": role,
            "channel": channel_name,
            "skills": skills,
            "reason": reason,
            "source": source,
            "date": date_text,
            "preview": text[:600],
        }
    )

    # --- Remember the post id so we never send it twice ---
    if message_id:
        seen_ids.add(message_id)
        save_seen_ids()

    print(f"   {emoji} {label} | {score}% | {role}")
    print("   🛠", skills)
    print(f"   📊 {jobs_sent} sent / {posts_checked} checked")


# ==============================================================
#  STEP 8: SCAN OLD POSTS (runs once at the start)
# ==============================================================
async def scan_old_posts(channels, full_scan):
    """Read the last few days of every channel."""
    oldest_allowed = datetime.now(timezone.utc) - timedelta(days=SCAN_DAYS)
    print(f"\n📜 Scanning last {SCAN_DAYS} days from {len(channels)} channels...\n")

    for channel in channels:
        name = channel["name"]
        unread = channel["unread"]

        # Normal mode: skip channels with nothing new
        if not full_scan and unread == 0:
            await mark_as_read(channel["entity"])
            print(f"   ✉️  Marked as read: {name} (no new messages)")
            continue

        if unread == 0:
            print(f"\n📂 [full scan] {name}")
        else:
            print(f"\n📂 [{unread} unread] {name}")

        ai_checked_here = 0
        try:
            async for message in telegram.iter_messages(
                channel["peer"], limit=MAX_MESSAGES_PER_CHANNEL
            ):
                # Messages come newest first, so stop at the first old one
                if message.date and message.date < oldest_allowed:
                    break

                count_before = posts_checked
                await check_post(message.text or "", name, message.id, message.date)
                if posts_checked > count_before:
                    ai_checked_here = ai_checked_here + 1

            await mark_as_read(channel["entity"])
            if ai_checked_here == 0:
                print(f"   ✉️  Marked as read: {name} (all already seen)")
            else:
                print(
                    f"   ✉️  Marked as read: {name} ({ai_checked_here} posts checked by AI)"
                )
        except Exception as error:
            print(f"   ⚠️  {name}: {error}")


# ==============================================================
#  STEP 9: WATCH FOR NEW POSTS (runs after the scan)
# ==============================================================
def start_live_listener(channels):
    """Tell Telegram: 'call on_new_post whenever a new message arrives'."""
    channel_ids = []
    for channel in channels:
        channel_ids.append(abs(getattr(channel["entity"], "id", 0)))

    # The line below (a "decorator") connects the function to new-message events
    @telegram.on(events.NewMessage)
    async def on_new_post(event):
        if not event.is_channel:
            return
        if len(channel_ids) > 0 and abs(event.chat_id) not in channel_ids:
            return  # not one of our Job channels

        chat = None
        channel_name = "Unknown"
        try:
            chat = await event.get_chat()
            channel_name = getattr(chat, "title", "Unknown")
        except Exception:
            pass

        await check_post(
            event.message.text or "", channel_name, event.message.id, event.message.date
        )

        if chat is not None:
            await mark_as_read_up_to(chat, event.message.id)


async def mark_as_read_up_to(entity, message_id):
    """Mark messages as read up to one message id."""
    try:
        await telegram(ReadHistoryRequest(channel=entity, max_id=message_id))
    except Exception:
        pass


# ==============================================================
#  STEP 10: THE MAIN PROGRAM (everything starts here)
# ==============================================================
async def main():
    global groq_client, groq_model, telegram, web_session
    global resume_text, seen_ids, script_folder

    print("=" * 57)
    print("  🤖 AI Lens - Telegram Job Filter")
    print("=" * 57)

    # ---- Ask which scan mode to use ----
    print("\nChoose scan mode:")
    print("  1. Full scan   - ALL channels, last 3 days (ignores read/unread)")
    print("  2. Normal scan - only channels with NEW/unread messages\n")
    choice = ""
    while choice != "1" and choice != "2":
        choice = input("Enter 1 or 2: ").strip()
    full_scan = choice == "1"
    if full_scan:
        print("\n✅  Mode: Full scan (all channels)\n")
    else:
        print("\n✅  Mode: Normal scan (unread only)\n")

    # ---- Read the resume ----
    script_folder = os.path.dirname(os.path.abspath(__file__))
    resume_path = os.path.join(script_folder, RESUME_FILE)
    if not os.path.exists(resume_path):
        print("❌  Resume not found:", resume_path)
        return
    try:
        resume_text = read_resume(resume_path)
        print(f"✅  Resume loaded: {RESUME_FILE} ({len(resume_text)} characters)")
    except Exception as error:
        print("❌  Could not read the resume:", error)
        return

    # ---- Connect to Groq ----
    groq_client = Groq(api_key=GROQ_KEY)
    groq_model = pick_groq_model()

    # ---- Connect to Telegram (first time it asks for phone + code) ----
    telegram = TelegramClient("job_filter_session", API_ID, API_HASH)
    await telegram.start()
    me = await telegram.get_me()
    print("✅  Logged in as:", me.first_name)

    # ---- Load the Job folder ----
    print(f"\n📁  Loading '{JOB_FOLDER_NAME}' folder...")
    channels = await get_job_channels()

    channels_with_new = 0
    for channel in channels:
        if channel["unread"] > 0:
            channels_with_new = channels_with_new + 1

    print("\n" + "=" * 57)
    print(f"  📁  Job folder - {len(channels)} channels total")
    print(f"  📬  {channels_with_new} channels have new/unread messages")
    print(f"  ✅  {len(channels) - channels_with_new} channels already up to date")
    print("=" * 57)

    # ---- Load the list of already-sent posts ----
    seen_ids = load_seen_ids()
    print(f"🔁  Duplicate guard: ON ({len(seen_ids)} already seen)")
    print("🔗  Link fetching: ON")
    print(f"👂  Min match: {MIN_SCORE}%  |  🔥90+  ✅80+  👀65+")
    print("💾  Matching jobs → Telegram Saved Messages")
    print("-" * 57)

    # ---- Open the web connection used for job links ----
    web_session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False))

    # ---- Scan old posts, then make the PDF ----
    await scan_old_posts(channels, full_scan)
    print(f"\n✅  Scan done! ({jobs_sent} matches / {posts_checked} posts checked)")
    make_pdf()
    print("-" * 57)

    # ---- Keep running and watch new posts ----
    start_live_listener(channels)
    print("\n⏳ Listening for new posts... (press Ctrl+C to stop)\n")
    try:
        await telegram.run_until_disconnected()
    finally:
        await web_session.close()


# This line runs main() when you start the file
if __name__ == "__main__":
    asyncio.run(main())
