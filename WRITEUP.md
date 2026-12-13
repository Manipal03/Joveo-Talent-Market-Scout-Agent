# Talent Market Scout | Design notes

**Decision.** Before a campaign, a customer success manager needs a defensible title, skills to emphasize, and a view of competing ads. Every reported skill links to the postings behind it. Missing pay stays visible.

## Architecture

A typed LangGraph StateGraph stores the request and dialogue, preferences, plan, attempted queries, canonical postings, duplicate IDs, per-ad readings and final brief. Intake routes a complete request to planning. An incomplete one pauses for clarification. A second, optional review lets the user edit retrieval titles, lookback and target before the first API call.

The model calls a bound LangChain jobs tool with an allowed title. Python owns geography, credentials and retry limits. It merges repeated IDs and matching long descriptions with the same employer, title and pay. LangGraph Send dispatches up to two eight-ad batches at a time. Each response requires one named reading per input. Python merges by posting ID, verifies literal skill evidence and calculates counts and salary statistics. One Pydantic brief renders both output formats.

## Human control and recovery

SQLite checkpoints preserve the thread. Each interrupt node only collects input. Command(resume=...) restarts it on the same ID without repeating a jobs request. A vague reply can trigger another question. A separate LangGraph SqliteStore remembers days and target per country only when requested. Successful parallel work survives a sibling failure. Model errors can switch to Gemini before tool execution. Transient Adzuna retries repeat the same request and do not consume expansion attempts.

## Limits and tradeoffs

The coverage decision counts unique relevant ads. Below the target, the agent varies titles and widens the radius at most twice. Pagination is capped at 12 pages per search. This bounds cost but can miss niche roles. Ad excerpts sometimes hide salary periods. A posted rate may count as a disclosure even when it cannot support an annual comparison. In the Dallas sample all 19 relevant ads had predicted pay, so the brief withholds a band.

Outlook combines advertiser breadth with the share posted in seven days. The thresholds are transparent planning assumptions. A busy ad market cannot establish talent scarcity. Zero evidence yields no rating. Role judgments can still be wrong, and a truncated snippet can hide qualifications or work mode.

## Next experiment

Compare relevance and duplicate decisions with a manually reviewed set across cities and occupations. Measure precision and missed matches, then calibrate confidence and demand thresholds against campaign outcomes. Add pagination where another page contributes more distinct evidence than a wider search.
