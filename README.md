# Joveo | Talent Market Scout Agent

Scout helps a customer success manager decide how to position a hiring campaign. It searches Adzuna, filters and deduplicates the returned ads, then produces a market brief with source links and a reason for each pay exclusion.

[Live demo](https://joveo-talent-market-scout-agent.vercel.app) | [Architecture](#agent-architecture) | [Run locally](#run-locally) | [Deploy on Vercel](#deploy-from-github-on-vercel) | [Design notes](WRITEUP.md) | [Tests](#verify) | [Limitations](#how-to-interpret-the-brief)

![Scout dashboard showing the saved Dallas Data Engineer brief, hiring outlook, matching ads and requested skills](docs/scout-dashboard.png)

## Explore two real searches

These saved runs open on GitHub without credentials. The counts describe the ads returned during each run. Listings can change or expire.

| Starting request | What happened | Ads reviewed | Matches | Brief |
| --- | --- | ---: | ---: | --- |
| Data Analyst, Bangalore | Went straight to planning | 20 | 20 | [Markdown](samples/clear/brief.md) / [JSON](samples/clear/brief.json) |
| Engineer, Texas | Paused and resumed with Data Engineer, Dallas, Texas | 20 | 19 | [Markdown](samples/ambiguous/brief.md) / [JSON](samples/ambiguous/brief.json) |

In Dallas, 6 of the 19 matches mentioned Python. Open the [Dallas brief](samples/ambiguous/brief.md) to follow the posting IDs to the source ads. Too few ads had comparable disclosed pay to recommend a salary band.

## Agent architecture

![Scout asks for missing details, reviews the plan, searches Adzuna, analyzes distinct ads and widens the search up to twice before producing one brief.](docs/scout-architecture.svg)

[View full size](docs/scout-architecture.svg) | [Editable Excalidraw source](docs/scout-architecture.excalidraw) | [Architecture and failure modes](WRITEUP.md)

The dashboard and CLI share the same graph. Local runs save checkpoints in SQLite on disk. On Vercel, the browser tab holds an encrypted SQLite checkpoint between requests so a different worker can resume the same thread.

## How Scout works

1. **Clarify and plan.** A typed LangGraph `StateGraph` routes clear requests to planning. An ambiguous request pauses with `interrupt()`. A SQLite checkpointer lets `Command(resume=...)` continue on the same thread. The dashboard also pauses for plan approval.
2. **Search and check coverage.** The model chooses an allowed title through a bound LangChain `@tool`. Python queries Adzuna, filters unusable results and merges duplicates. If the relevant count falls short, the graph can widen the search twice.
3. **Read the ads.** LangGraph `Send` distributes up to two batches of eight ads at a time. The model extracts skills and evidence. Python verifies the evidence, counts each skill once per ad and computes the pay statistics.
4. **Write the brief.** A single Pydantic model supplies both JSON and Markdown. Each skill includes a count, confidence level and links to supporting ads.

## Run locally

Tested with Python 3.13 on Windows. To start from a fresh checkout, open PowerShell and run

```powershell
git clone https://github.com/Manipal03/Joveo-Talent-Market-Scout-Agent.git
Set-Location Joveo-Talent-Market-Scout-Agent
```

From the repository root, create a project environment and install the dependencies.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

**To explore the saved dashboard or run offline tests, skip the keys.** For live searches, edit the local `.env` file. Restart the dashboard after changing it.

| Provider | Local variables | Purpose |
| --- | --- | --- |
| [Adzuna](https://developer.adzuna.com/) | `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` | Required for live job searches |
| [Groq](https://console.groq.com/keys) | `GROQ_API_KEY` | Primary model, GPT-OSS 120B |
| [Google AI Studio](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` | Fallback or standalone model, Gemini 3.1 Flash Lite by default |

Configure at least one model provider. LangChain uses each provider's OpenAI-compatible endpoint. No OpenAI key is required.

Only enter the role, location and hiring preferences. The model receives the request, clarifications, query terms and listing excerpts. Adzuna receives the search parameters. Live requests use your account quotas. Local checkpoints may contain excerpts and request text. Keep `.env` and `.local/` private.

### Browser

```powershell
.\.venv\Scripts\python.exe dashboard.py
```

Open [Scout](http://127.0.0.1:8765). The first brief is a saved example. Select **About Scout** and **Try a search**, or choose **New search**. Example buttons fill the request without submitting it. Respond to any questions and check the proposed titles, days and target before approving. Changing titles adjusts retrieval while the original role remains the relevance filter. Follow the live counts for completed searches, ads found and ads analyzed. Select a skill to see its evidence, open the search log, or download JSON and Markdown. Saved runs are indexed in this browser. Use one local server per project. This loopback server is intended for a single user.

### CLI

Use a fresh thread name for each new request. A clear request runs immediately.

```powershell
.\.venv\Scripts\python.exe scout.py --thread clear01 --request "Data Analyst, Bangalore"
.\.venv\Scripts\python.exe scout.py --thread texas01 --request "Engineer, Texas"
.\.venv\Scripts\python.exe scout.py --thread texas01 --resume "Data Engineer, Dallas, Texas"
```

To add an approval step to the CLI, run

```powershell
.\.venv\Scripts\python.exe scout.py --thread plan01 --review --request "Software Developer, London, UK"
.\.venv\Scripts\python.exe scout.py --thread plan01 --resume approve
```

At that pause the CLI also accepts a JSON object containing titles (one to three), days (1 to 90) or target (1 to 240). The browser offers fields for the same changes. On a temporary provider error, use --thread with the same ID and --retry. A pending question requires --resume. A successful run writes `.local/<thread>/brief.json` and `.local/<thread>/brief.md`. Checkpoints live in `.local/runs.sqlite`.

### Cross-run memory

The browser and CLI share one local workspace. Review is required before reusing preferences. Choose **Remember days and target across runs** or answer a CLI plan pause with **remember**. The next reviewed request in that country starts with those defaults. A one-time edit leaves them alone. Choose **Forget saved defaults after this run** or answer **forget** to clear the country's defaults. Plain CLI requests bypass preferences.

The LangGraph SqliteStore in .local/preferences.sqlite stores just the lookback and target in a country-specific namespace. This is separate from the SQLite checkpoint that resumes an individual run. On a shared PC, use a separate project folder for each user.

## Verify

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_scout
```

The offline suite uses synthetic ads and mocked providers. It covers 205 ads across 11 fixture pages with a two-worker concurrency check, opt-in memory across separate connections, interruption, wrong threads, retries, salary statistics, duplicate listings, optional preferences, malformed model output and recovery from partial batches. The saved examples are actual searches. The [clear JSON](samples/clear/brief.json) and [ambiguous JSON](samples/ambiguous/brief.json) include the original request, questions, answers, plan, searches and evidence. Results vary as listings and models change. For an offline large-run check, run `python -m unittest test_scout.FlowTests.test_clear_and_over_200_in_batches` in the virtual environment. The test uses a synchronization barrier so a serial implementation fails.

## How to interpret the brief

- A query reads up to 20 results per page. The number of pages depends on the remaining target, capped at 12 per title. The default target of ten uses one page. Scope starts at 5 km, then widens to 15 and 30 km when needed. Two expansion attempts are the maximum. A target is a stopping rule, never a guarantee.
- Skills must occur in the ad. A posting contributes at most once per normalized skill. Medium needs five ads across three named advertisers. High needs ten across five. The breadth requirement limits the influence of repeat advertisers. These thresholds are heuristics.
- The disclosure fraction uses all relevant ads as the denominator. Confirmed amounts must be non-predicted and consistent with a visible snippet, currency and pay period. The salary band requires four comparable observations. Annualized range midpoints use inclusive quartiles. Hourly or daily amounts and foreign currency conversions are excluded.
- Source data comes from [Adzuna](https://www.adzuna.com/). [Search API](https://developer.adzuna.com/docs/search) and [usage terms](https://developer.adzuna.com/docs/terms_of_service). Ads expire. Snippets can omit details, agencies can represent several clients, and identical ads can have multiple IDs. Search results reflect observed advertising activity. Candidate supply, total vacancies and time to hire remain unknown.
- A search without evidence returns `no_evidence` and a null outlook. Thin evidence carries a warning. Supported markets depend on the provider and the country table in market.py. The demonstration uses India, the United States and the United Kingdom.

## Deploy from GitHub on Vercel

Select the existing GitHub repository under **Add New > Project** on your personal Hobby account. Use the repository root, branch `main` and preset **Other**. Leave the build and output overrides off. [vercel.json](vercel.json) builds the public assets with Node, and [api/step.py](api/step.py) serves the Python function.

### Production environment

Mark each variable **Sensitive** and scope it to **Production**. Enter values separately using Vercel's Environment Variables panel. Do not prefix these names with `NEXT_PUBLIC_` or put them in client files. Changes to variables require a new deployment.

| Variable | Value |
| --- | --- |
| `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` | Your two Adzuna settings |
| `GROQ_API_KEY` and `GEMINI_API_KEY` | Configure one or both model providers |
| SCOUT_CHECKPOINT_KEY | Optional independent Fernet key. Without it, the server derives a separate encryption key using HMAC with the private Adzuna key. Rotating the source key expires pending runs. |

### Verify production

Open both samples and start a live search in a private window. Try **Engineer, Texas**, clarify with **Data Engineer, Dallas, Texas**, and approve the plan. Check the evidence and downloads.

The public endpoint uses the owner's provider quota. Each warm worker allows five new requests and 40 steps per client per minute, with overall limits of 20 starts and 180 steps per minute. These limits reset on cold starts and do not span workers. Set spending limits at each provider for account-wide control.

The hosted demo uses HTTPS requests for individual graph steps. The browser tab holds an encrypted, authenticated SQLite checkpoint between steps. Each checkpoint expires after two hours. Closing the tab clears the tab's run history. Opt-in numeric preferences remain in this browser. Live requests use the owner's provider quotas. The demo caps the target at 20, and limits searches to three one-page attempts. It is intended for a small review group. Use the local version for larger runs.

For offline tests of both adapters, run `.\.venv\Scripts\python.exe -m unittest -q test_scout test_hosted`.

## Project guide

| Path | Responsibility |
| --- | --- |
| [scout.py](scout.py) | CLI, typed graph, routing, checkpoints, model calls and jobs tool |
| [market.py](market.py) | Deduplication, pay rules, confidence thresholds and brief rendering |
| [dashboard.py](dashboard.py) and [web/](web/) | Local server, human review, progress and downloads |
| [test_scout.py](test_scout.py) | Offline regression tests |
| [WRITEUP.md](WRITEUP.md) | Architecture, design tradeoffs and recovery |

Built by [Manipal](https://github.com/Manipal03) for the Joveo AI Enablement Engineer Fellowship.
