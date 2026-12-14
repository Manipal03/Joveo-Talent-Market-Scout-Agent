# 🤖 Talent Market Scout Agent

> **Scout turns a hiring request into a campaign brief with recommended skills, advertised pay and a hiring outlook you can trace back to individual job ads.**

[![Open live demo](https://img.shields.io/badge/Open_live_demo-087665?style=for-the-badge&logo=vercel)](https://joveo-talent-market-scout-agent.vercel.app/)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Orchestration](https://img.shields.io/badge/Orchestration-LangGraph-16423C)
![Inference](https://img.shields.io/badge/Inference-Groq_%2B_Gemini-5252A3)
![Jobs](https://img.shields.io/badge/Jobs-Adzuna-087665)

**Try it without signing in.** Open the [Dallas brief](https://joveo-talent-market-scout-agent.vercel.app/#dallas) and select **Python** to inspect the six ads behind that skill. Or choose **New search** and enter `Engineer, Texas` to see Scout ask for clarification.

---

## 🧠 Architecture & Workflow

```mermaid
flowchart TB
    subgraph plan["01  ·  Search plan"]
        direction LR
        A("Role and city") --> B{"Clear?"}
        B -->|Yes| C("Plan titles<br/>and dates")
        B -->|No| D("Pause for<br/>clarification")
        D -->|Resume| B
        C --> E("Review plan<br/>when enabled")
    end
    subgraph research["02  ·  Job evidence"]
        direction LR
        F("LangChain tool<br/>Search Adzuna") --> G("Filter and<br/>deduplicate")
        G --> H("Parallel batches<br/>Extract skills")
        H --> I{"Target<br/>met?"}
        I -->|Widen search up to twice| F
    end
    subgraph report["03  ·  Market brief"]
        direction LR
        K("Python<br/>Pay and skill counts") --> L("Pydantic<br/>Validate evidence")
        L --> M("Dashboard")
        L --> N("JSON + Markdown")
    end
    plan -->|Ready to search| research
    research -->|Target or limit reached| report

    classDef core fill:#e5f6ef,stroke:#21846c,color:#124437,stroke-width:1.5px
    classDef human fill:#fff0cb,stroke:#b27419,color:#673d0c,stroke-width:1.5px
    classDef decision fill:#104e46,stroke:#297c69,color:#ffffff,stroke-width:2px
    classDef output fill:#e7efff,stroke:#5075ae,color:#1c416e,stroke-width:1.5px
    class A,C,F,G,H,K,L core
    class D,E human
    class B,I decision
    class M,N output
    style plan fill:transparent,stroke:#829f96
    style research fill:transparent,stroke:#829f96
    style report fill:transparent,stroke:#829f96
```

**How to read the graph.** Amber marks human input. If the search falls short, Scout expands from 5 km to 15 km and then 30 km. After the third attempt, it reports any gaps in the evidence.

[Excalidraw diagram](docs/scout-architecture.svg) · [Editable source](docs/scout-architecture.excalidraw) · [Design decisions and failure modes](WRITEUP.md)

## ✨ Key Features

- **Human review.** LangGraph pauses with `interrupt()` and resumes with `Command(resume=...)` on the same thread. The dashboard lets you edit the plan before fetching ads.
- **Adaptive search.** Scout starts at 5 km and expands to 15 km, then 30 km, only if it needs more matches.
- **Traceable insights.** Select a skill to see its supporting ads. Each distinct ad contributes at most once per normalized skill.
- **Pay transparency.** Python excludes predicted and incomparable pay. Scout needs four comparable observations to recommend a salary band.
- **Recovery.** Model validation retries, optional Gemini fallback and saved checkpoints help recover interrupted runs.

## 🛠️ Tech Stack

| Layer | Implementation |
| --- | --- |
| Orchestration | Python 3.13, typed LangGraph `StateGraph` and parallel `Send` batches |
| Inference | Groq GPT-OSS 120B and Google Gemini 3.1 Flash Lite |
| Search | LangChain `@tool`, Adzuna Jobs API and HTTPX |
| State | SQLite checkpoints, opt-in LangGraph Store preferences locally, encrypted checkpoints on Vercel |
| Output | Pydantic, JSON, Markdown and a vanilla JavaScript dashboard |

## 🚀 Quickstart

### 1. Clone and install

Run in Windows PowerShell with Python 3.13 installed.

```powershell
git clone https://github.com/Manipal03/Joveo-Talent-Market-Scout-Agent.git
Set-Location Joveo-Talent-Market-Scout-Agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

### 2. Configure API access

Saved examples and offline tests work without keys. Live searches need [Adzuna](https://developer.adzuna.com/) and at least one model provider, [Groq](https://console.groq.com/keys) or [Google AI Studio](https://aistudio.google.com/apikey).

Edit the local `.env` file. Leave unused provider keys blank.

```dotenv
ADZUNA_APP_ID=
ADZUNA_APP_KEY=
GROQ_API_KEY=
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.1-flash-lite
```

Keep `.env` and `.local/` private. Live searches send hiring details and ad excerpts to external providers and consume API quota. Restart Scout after changing keys.

### 3. Start the dashboard

```powershell
.\.venv\Scripts\python.exe dashboard.py
```

Open [Scout on localhost](http://127.0.0.1:8765). Choose **New search** or browse **Saved runs**.

### 4. Try both CLI routes

In another terminal at the project root, use a fresh thread ID for each new request. Reuse the original ID when answering a question.

```powershell
.\.venv\Scripts\python.exe scout.py --thread clear01 --request "Data Analyst, Bangalore"

.\.venv\Scripts\python.exe scout.py --thread texas01 --request "Engineer, Texas"
.\.venv\Scripts\python.exe scout.py --thread texas01 --resume "Data Engineer, Dallas, Texas"
```

Find `brief.json` and `brief.md` in `.local/<thread>/`. See the [developer guide](docs/guide.md) for plan edits, retries, memory and [Vercel deployment](docs/guide.md#deploy-from-github-on-vercel).

## 🧰 Agent Tool

| Tool | Input | Action | Approval |
| --- | --- | --- | --- |
| `jobs` | `title: str` | Fetch recent Adzuna listings for a planned title | Dashboard always, CLI with `--review` |

The model chooses a title from the plan. Python controls geography, pagination, API credentials and retry limits.

## 📂 Project Structure

```text
├── scout.py           Graph, tool, checkpoints and CLI
├── market.py          Deduplication, statistics and brief schema
├── dashboard.py       Local web server
├── api/step.py        Vercel graph execution
├── web/               Dashboard and progress tracker
├── samples/           Clear and ambiguous runs
├── docs/              Setup guide and Excalidraw files
├── test_scout.py      Graph and market tests
├── test_hosted.py     Hosted workflow tests
├── .env.example       Provider settings
└── WRITEUP.md         Architecture and tradeoffs
```

## 📊 Evaluation

| Recorded search | Reviewed | Matched | Evidence |
| --- | ---: | ---: | --- |
| [Data Analyst, Bangalore](https://joveo-talent-market-scout-agent.vercel.app/#bangalore) | 20 | 20 | [Markdown](samples/clear/brief.md) · [JSON](samples/clear/brief.json) |
| [Data Engineer, Dallas](https://joveo-talent-market-scout-agent.vercel.app/#dallas) after clarification | 20 | 19 | [Markdown](samples/ambiguous/brief.md) · [JSON](samples/ambiguous/brief.json) |

Both samples had too little comparable pay evidence to recommend a salary band. These counts describe two actual searches. They do not measure model accuracy.

**Run the offline tests** to check routing, pause and resume, duplicate handling, pay exclusions, provider failures and parallel analysis of 205 fixture ads.

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_scout test_hosted
```

## 🔎 Known Limitations

Ads can expire, excerpts can omit skills and agencies may represent several employers. The hiring outlook reflects observed advertising activity. Candidate supply, total vacancies and time to hire remain unknown. The hosted version caps the target at 20 matches per run.

## 🗺️ Roadmap

- [x] Clarification, plan review and bounded search expansion
- [x] Parallel analysis, model fallback and evidence downloads
- [x] Public Vercel dashboard with live progress
- [ ] Evaluate relevance against human-labeled job ads
- [ ] Add shared quota controls across serverless workers

---

Built by [Manipal](https://github.com/Manipal03) for the Joveo AI Enablement Engineer Fellowship.
