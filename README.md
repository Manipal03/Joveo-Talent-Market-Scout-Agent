# Talent Market Scout

Scout helps a customer success manager decide how to position a hiring campaign. It searches Adzuna, filters and deduplicates the returned ads, then produces a market brief with source links and a reason for each pay exclusion.

[Architecture and failure modes](WRITEUP.md) | [Clear example](samples/clear/brief.md) | [Clarified example](samples/ambiguous/brief.md)

## Run locally

Tested with Python 3.13 on Windows. In PowerShell from the repository root, run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
```

Edit the local .env file. Add ADZUNA_APP_ID and ADZUNA_APP_KEY from [Adzuna](https://developer.adzuna.com/), plus GROQ_API_KEY from [Groq](https://console.groq.com/keys). GEMINI_API_KEY from [Google AI Studio](https://aistudio.google.com/apikey) enables optional fallback. Gemini can also handle a run if Groq is absent. The default models are GPT-OSS 120B on Groq and Gemini 3.1 Flash Lite. Both use LangChain's OpenAI-compatible chat client with provider-specific endpoints.

Only enter the role, location and hiring preferences. The model receives the request, clarifications, query terms and listing excerpts. Adzuna receives the search parameters. Live requests use your account quotas. Local checkpoints may contain excerpts and request text. Keep .env and .local/ private.

### Browser

```powershell
.\.venv\Scripts\python.exe dashboard.py
```

Open [Scout](http://127.0.0.1:8765). The first brief is a saved example. Use **New search** to start a live run. Respond to any questions and check the proposed titles, days and target before approving. Changing titles adjusts retrieval while the original role remains the relevance filter. Select a skill to see its evidence, open the search log, or download JSON and Markdown. Saved runs are indexed in this browser. Use one local server per project. This loopback server is intended for a single user.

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

At that pause the CLI also accepts a JSON object containing titles (one to three), days (1 to 90) or target (1 to 240). The browser offers fields for the same changes. On a temporary provider error, use --thread with the same ID and --retry. A pending question requires --resume. A successful run writes .local/<thread>/brief.json and brief.md. Checkpoints live in .local/runs.sqlite.

### Cross-run memory

The browser and CLI share one local workspace. Review is required before reusing preferences. Choose **Remember days and target across runs** or answer a CLI plan pause with **remember**. The next reviewed request in that country starts with those defaults. A one-time edit leaves them alone. Choose **Forget saved defaults after this run** or answer **forget** to clear the country's defaults. Plain CLI requests bypass preferences.

The LangGraph SqliteStore in .local/preferences.sqlite stores just the lookback and target in a country-specific namespace. This is separate from the SQLite checkpoint that resumes an individual run. On a shared PC, use a separate project folder for each user.

## Verify

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_scout
```

The offline suite uses synthetic ads and mocked providers. It covers 205 ads across 11 fixture pages with a two-worker concurrency check, opt-in memory across separate connections, interruption, wrong threads, retries, salary statistics, duplicate listings, optional preferences, malformed model output and recovery from partial batches. The saved examples are actual searches. The [clear JSON](samples/clear/brief.json) and [ambiguous JSON](samples/ambiguous/brief.json) include the original request, questions, answers, plan, searches and evidence. Results vary as listings and models change. For an offline large-run check, run python -m unittest test_scout.FlowTests.test_clear_and_over_200_in_batches in the virtual environment. The test uses a synchronization barrier so a serial implementation fails.

## How to interpret the brief

- A query reads up to 20 results per page. The number of pages depends on the remaining target, capped at 12 per title. The default target of ten uses one page. Scope starts at 5 km, then widens to 15 and 30 km when needed. Two expansion attempts are the maximum. A target is a stopping rule, never a guarantee.
- Skills must occur in the ad. A posting contributes at most once per normalized skill. Medium needs five ads across three named advertisers. High needs ten across five. The breadth requirement limits the influence of repeat advertisers. These thresholds are heuristics.
- The disclosure fraction uses all relevant ads as the denominator. Confirmed amounts must be non-predicted and consistent with a visible snippet, currency and pay period. The salary band requires four comparable observations. Annualized range midpoints use inclusive quartiles. Hourly or daily amounts and foreign currency conversions are excluded.
- Source data comes from [Adzuna](https://www.adzuna.com/). [Search API](https://developer.adzuna.com/docs/search) and [usage terms](https://developer.adzuna.com/docs/terms_of_service). Ads expire. Snippets can omit details, agencies can represent several clients, and identical ads can have multiple IDs. Search results reflect observed advertising activity. Candidate supply, total vacancies and time to hire remain unknown.
- A search without evidence returns no_evidence and a null outlook. Thin evidence carries a warning. Supported markets depend on the provider and the country table in market.py. The demonstration uses India, the United States and the United Kingdom.
