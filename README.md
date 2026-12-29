# Aura — Personal AI Call Agent (Sarvam AI + ULTRON Cerebro)

**Aura** is a bilingual (**Tamil / Tanglish / English**) personal AI call agent that picks up your missed/forwarded phone calls, talks naturally with **barge-in interruption support**, knows your **college/work hours and break times**, and fetches real-time answers from your **ULTRON Cerebro** personal memory vault.

---

## Sample Audio

Listen to a real test call answered by **Aura** (female Tamil voice, interruption handling, live Cerebro lookup):

- **[`sample-audio/aura-sample-call.wav`](./sample-audio/aura-sample-call.wav)**

---

## How It Works (Architecture)

```mermaid
flowchart LR
    Caller["Incoming Caller"] --> SIM["Personal SIM (Jio / Airtel / Vi)<br/>Call Forward: When Unanswered / Busy"]
    SIM --> Vobiz["Rented Virtual Number<br/>(Sarvam Managed / Vobiz)"]
    Vobiz --> Aura["Aura Voice Agent<br/>(Sarvam Samvaad · Tamil Female Voice)"]
    Aura <-->|"POST /api/cerebro/swaram-lookup<br/>(Header: X-Swaram-Token)"| Cerebro["ULTRON Cerebro API<br/>(Hugging Face Space)"]
    Aura --> Logs["Monitor → Agent Analytics<br/>(Audio, Transcript, Priority Score)"]
    User["Owner"] -->|"/cerebro &lt;new fact&gt;"| Cerebro
```

> **24/7 Cloud Setup:** Because both **Aura** (Sarvam Samvaad) and **Cerebro** (Hugging Face Space) run in the cloud, your laptop does **not** need to stay ON for calls to work!

---

## Two Ways to Build This

### Path A (Recommended): Sarvam Voice Agents + ULTRON Cerebro API
Zero Twilio/Exotel accounts, zero ngrok, zero separate server hosting.

1. **Expose Cerebro as a FastAPI endpoint on ULTRON (Hugging Face)**
   - Add `POST /api/cerebro/swaram-lookup` to your ULTRON `cloud_server.py` (see [`docs/cerebro_bridge_snippet.py`](./docs/cerebro_bridge_snippet.py)).
   - Key features built into the lookup endpoint:
     - **Auth:** `X-Swaram-Token` header verified with `SWARAM_TOOL_TOKEN` (stored in Hugging Face **Settings → Variables and secrets**).
     - **Tamil + English + Typo Matching:** Handles Tamil queries (`போன் நம்பர்`, `ஆதார்`, `ஜிமெயில்`, `பிரேக் டைம்`), synonyms (`email` ↔ `gmail` / `college mail`, `mobile` ↔ `phone`), and typos (`aadhar` ↔ `aadhaar`, `apar` ↔ `apaar`).
     - **Full Memory + Document Recall:** Searches all active Cerebro memories (including sensitive rows when authorized) plus uploaded documents, while filtering out filename-only placeholder stubs.
   - **Live updates via `/cerebro <text>`:** Inside ULTRON chat, typing `/cerebro <anything>` saves a new **normal** memory directly into Cerebro — Aura reads it immediately on the very next call with no retraining!
   - **Settings Toggle:** A checkbox (**`Allow Sensitive Memories in AI`**) under **Cerebro → Settings & Backup** lets ULTRON chat access sensitive items too without moving them.

2. **Create Aura on Sarvam Voice Agents (`indus.sarvam.ai`)**
   - Open **Voice Agents → Home** and paste the template from [`docs/sarvam-agent-prompt.md`](./docs/sarvam-agent-prompt.md).
   - Pick a natural Tamil **female** voice (e.g., `Thenmozhi` on Bulbul v4).
   - Recommended settings:
     - **Starting language:** Tamil (with English auto-switching `ON`)
     - **Let callers interrupt (barge-in):** `ON`
     - **Output numbers in Indic:** `OFF` (so digits read clearly)
     - **Max call length:** `2` minutes (keeps credit usage low)
   - Remove any contradictory refusal lines inside **Instructions** if you explicitly want Aura to read back `swaram_lookup` results.

3. **Connect the Cerebro HTTP Tool**
   - Inside your agent → **Tools → Add HTTP Tool** (`During the conversation`):
     - **Tool name:** `swaram_lookup`
     - **Method:** `POST`
     - **URL:** `https://<your-hf-space>.hf.space/api/cerebro/swaram-lookup`
     - **Headers:** `Content-Type: application/json`, `X-Swaram-Token` (**Fixed value** → same as `SWARAM_TOOL_TOKEN`)
     - **Body:** `query` (**Let the agent decide**, required), `top_k` (**Fixed value** → `3`)
     - **Response sent to agent:** `@answer`
   - Run live **Send** tests for each category (`phone number`, `gmail`, `break time`, etc.), then **Commit** the agent version.

4. **Rent a Number & Deploy Inbound**
   - Go to **Deploy → Phone numbers → Rent from Sarvam** (powered by Vobiz).
   - Complete one-time KYC (PAN/Aadhaar for Individual).
   - Pick an Indian number and attach your committed **Aura** agent under **Deploy → Inbound calls** (24/7, `Asia/Kolkata`).

5. **Enable Auto Call Forwarding on Your Personal SIM**
   Dial once from your phone (replace `<your-virtual-number>` with your rented Sarvam number):

   | Carrier | When Unanswered *(recommended)* | When Busy *(for app timer)* | Cancel All |
   | :--- | :--- | :--- | :--- |
   | **Jio** | `*403*<your-virtual-number>` | `*405*<your-virtual-number>` | `*413` |
   | **Airtel** | `**61*<your-virtual-number>#` | `**67*<your-virtual-number>#` | `##004#` |
   | **Vi** | `**61*<your-virtual-number>#` | `**67*<your-virtual-number>#` | `##004#` |

   - Leave **`Always forward` OFF** so your phone rings first!
   - Enable **`When unanswered`**, **`When busy`**, and **`When unreachable`**.

> **Note on ring timing:** Indian mobile carriers typically lock **`When unanswered`** to ~20–30 seconds (~5–6 rings) and drop unanswered calls around 25–45 seconds. If you want an exact **shorter** timer (like **10s or 15s**), use the Android companion app below with **`When busy`** enabled.

---

### Path B (Optional): Self-Hosted Python Voice Agent Server

This repository also includes a standalone FastAPI backend (`call_agent/`) if you want to run your own server with **Twilio** or **Exotel** + **Sarvam AI APIs** (`saaras:v4` STT, `sarvam-105b` LLM, `bulbul:v3` TTS) + **Telegram/WhatsApp summaries**:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env   # Fill in SARVAM_API_KEY, CEREBRO_API_URL, TELEGRAM_BOT_TOKEN, etc.
uvicorn call_agent.server:app --host 0.0.0.0 --port 8000
```

- Open `http://localhost:8000` for the built-in **Test Call Simulator** and call log dashboard.
- Expose via `ngrok http 8000` (or cloud host) and point:
  - **Twilio:** `POST https://<your-host>/voice/twilio` (streams 8 kHz μ-law over `/ws/twilio`)
  - **Exotel:** `wss://<your-host>/ws/exotel` (streams 8 kHz PCM16)
- Run tests:
  ```powershell
  pytest -v
  ```

---

## Repository Structure

```text
├── sample-audio/
│   └── aura-sample-call.wav          # Real Tamil test call recording
├── docs/
│   ├── sarvam-agent-prompt.md        # Reusable Aura prompt & tool setup template
│   └── cerebro_bridge_snippet.py     # Reference FastAPI endpoint for ULTRON Cerebro
├── call_agent/                       # Optional self-hosted FastAPI backend
│   ├── server.py                     # HTTP & WebSocket endpoints + simulator API
│   ├── sarvam_client.py              # Async Sarvam AI STT/LLM/TTS client
│   ├── cerebro_client.py             # Client for /api/cerebro/swaram-lookup
│   ├── assistant.py                  # Dialogue manager & post-call summarizer
│   ├── audio_utils.py                # Pure-Python G.711 mu-law, resampling & VAD
│   ├── telephony.py                  # Twilio & Exotel bidirectional stream handler
│   ├── notifier.py                   # Telegram & Twilio WhatsApp summary alerts
│   ├── store.py                      # Thread-safe SQLite call log store
│   └── config.py                     # Environment loader
├── web/
│   └── index.html                    # Local test simulator & call history dashboard
├── android-ring-forwarder/           # Optional Android Kotlin companion app (custom ring timer)
├── tests/                            # Unit & API tests (pytest)
├── .env.example                      # Safe configuration template (no real secrets)
├── requirements.txt
└── README.md
```

---

## Privacy & Security Checklist
- **Never commit `.env`**, API keys, tokens, databases (`data/*.db`), or real phone numbers.
- Store `SWARAM_TOOL_TOKEN` in your host's **Secrets** panel and set `X-Swaram-Token` as a **Fixed value** (or Auth credential) inside Sarvam.
- Review any sample audio recordings before publishing them to a public repository.
