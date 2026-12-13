"""Deterministic evidence aggregation. All denominators are observed relevant ads."""
from collections import Counter
from datetime import date
from math import isfinite
import re
from statistics import quantiles
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, HttpUrl


CURRENCIES = {
    "gb": "GBP", "us": "USD", "in": "INR", "au": "AUD", "ca": "CAD",
    "nz": "NZD", "de": "EUR", "fr": "EUR", "it": "EUR", "nl": "EUR",
    "at": "EUR", "be": "EUR", "es": "EUR", "pl": "PLN", "za": "ZAR",
    "br": "BRL", "mx": "MXN", "ch": "CHF", "sg": "SGD",
}
Confidence = Literal["Low", "Medium", "High"]
Outlook = Literal["Favourable", "Competitive", "Hard to fill"]


class Pay(BaseModel):
    disclosed: bool = False
    annual_midpoint: float | None = None
    note: str


class Source(BaseModel):
    id: str
    title: str
    employer: str
    created: str
    link: HttpUrl
    skills: list[str]
    pay: Pay


class Insight(BaseModel):
    skill: str
    evidence_count: int
    advertiser_count: int
    confidence: Confidence
    ids: list[str]


class Compensation(BaseModel):
    currency: str
    total: int
    disclosed: int
    disclosure_share: float | None
    comparable: int
    q1: float | None = None
    median: float | None = None
    q3: float | None = None
    exclusions: dict[str, int]


class Brief(BaseModel):
    status: Literal["complete", "thin", "no_evidence"]
    recommended_title: str
    market: str
    summary: str
    insights: list[Insight]
    outlook: Outlook | None
    outlook_confidence: Confidence
    reason: str
    salary_band: str
    compensation: Compensation
    evidence: list[Source]
    notes: list[str]
    plan: dict
    searches: list[dict]
    recent_count: int
    advertisers: dict[str, int]
    recommendation: str

    def markdown(self):
        pay = self.compensation
        pay_line = "No relevant ads to assess for pay."
        if pay.total:
            pay_line = (f"Visible pay disclosures in {pay.disclosed}/{pay.total} ads "
                        f"({pay.disclosure_share:.0%}). {pay.comparable}/{pay.total} "
                        f"supported comparisons in {pay.currency} per year.")
        lines = [f"# {self.recommended_title} | {self.market}", "", self.summary, "",
                 f"**{self.outlook or 'Outlook unavailable'}** ({self.outlook_confidence} confidence). {self.reason}",
                 "", "## Campaign recommendation", self.recommendation, "", "## Compensation",
                 pay_line, self.salary_band]
        for reason, count in pay.exclusions.items():
            lines.append(f"- Excluded {count}: {reason}")
        lines.extend(["", "## Lead skills"])
        links = {job.id: job.link for job in self.evidence}
        for item in self.insights:
            citations = ", ".join(f"[{key}]({links[key]})" for key in item.ids)
            lines.append(f"- **{item.skill}** in {item.evidence_count}/{pay.total} ads "
                         f"across {item.advertiser_count} named advertisers ({item.confidence} confidence). {citations}")
        if not self.insights:
            lines.append("No explicit skills could be verified.")
        lines.extend(["", "## Run notes", *[f"- {note}" for note in self.notes], "", "## Sources"])
        for job in self.evidence:
            lines.append(f"- [{job.id}]({job.link}) {job.title}, {job.employer}, "
                         f"{job.created[:10]}. {job.pay.note}")
        return "\n".join(lines) + "\n"


def source_link(url: str):
    parsed = urlsplit(url)
    params = [part for part in parsed.query.split("&") if not part.startswith("utm_source=")]
    return parsed._replace(query="&".join(params)).geturl()


def employer_name(job):
    return (job.get("company") or {}).get("display_name") or "Unknown"


def employer_key(name):
    return re.sub(r"\s+(ltd\.?|limited|inc\.?)$", "", name.casefold().strip())


def deduplicate(rows):
    """Merge only matching title, employer, long snippet and pay within the same market."""
    unique, seen, duplicates = {}, {}, {}
    for key, job in rows.items():
        employer = employer_key(employer_name(job))
        text = " ".join((job.get("description") or "").casefold().split())
        title = " ".join(job["title"].casefold().split())
        signature = (employer, title, text, job.get("salary_min"), job.get("salary_max"))
        if employer not in ("", "unknown") and len(text) >= 100:
            original = seen.setdefault(signature, key)
            if original != key:
                duplicates[key] = original
                continue
        unique[key] = job
    return unique, duplicates


# A snippet must corroborate an amount. Never treat an API estimate as an offer.
_UNIT = r"(?:per\s+|/\s*)?(?:annum|yearly|years?|yrs?|annually|months?|monthly|weeks?|weekly|hours?|hourly|hrs?|day|p\.?a\.?|lpa)\b"
_MONEY = r"(?:\u00a3|\u20b9|\u20ac|\$|\b(?:GBP|USD|INR|EUR|AUD|CAD|NZD|SGD|ZAR|PLN|BRL|MXN|CHF|Rs\.?))"
_NUMBER = r"\d+(?:\.\d+)?\s*(?:[kK]|lakhs?|lacs?)?"
_RANGE = re.compile(
    rf"(?P<currency>{_MONEY})?\s*(?P<low>{_NUMBER})"
    rf"(?:\s*(?:[-\u2013\u2014]|to)\s*(?P<second>{_MONEY})?\s*(?P<high>{_NUMBER}))?"
    rf"\s*(?P<period>{_UNIT})?", re.I)
_SYMBOLS = {"\u00a3": "GBP", "\u20b9": "INR", "\u20ac": "EUR", "RS": "INR"}


def amount(value, lpa):
    value = value.strip().lower()
    number = float(re.match(r"\d+(?:\.\d+)?", value).group())
    if lpa or "la" in value:
        return number * 100000
    return number * 1000 if value.endswith("k") else number


def pay_for(job, local, requested):
    if job.get("salary_is_predicted") in (1, "1"):
        return Pay(note="predicted pay")
    if job.get("salary_is_predicted") not in (0, "0"):
        return Pay(note="unknown pay origin")
    bounds = [job.get("salary_min"), job.get("salary_max")]
    valid = all(type(x) in (int, float) and isfinite(x) and x > 0 for x in bounds)
    if not valid or bounds[0] > bounds[1]:
        return Pay(note="missing or invalid pay fields")
    text = re.sub(r"(?<=\d),(?=\d)", "", job.get("description") or "")
    fallback = Pay(note="pay fields unconfirmed in snippet")
    for match in _RANGE.finditer(text):
        unit = (match["period"] or "").lower()
        lpa = unit == "lpa"
        token = (match["currency"] or "").upper().rstrip(".")
        if not token and not lpa:
            continue
        if match["second"] and match["second"].upper().rstrip(".") != token:
            continue
        code = _SYMBOLS.get(token, token)
        if token == "$" and local in {"USD", "CAD", "AUD", "NZD", "SGD", "MXN"}:
            code = local
        if lpa and not token:
            code = "INR"
        low = amount(match["low"], lpa)
        high = amount(match["high"] or match["low"], lpa)
        if match["high"] and match["high"].strip().lower().endswith("k") and low < 1000 <= high:
            # Shared suffix shorthand, e.g. GBP 65-80k. Both API bounds must still match.
            low *= 1000
        if low > high or low <= 0:
            continue
        prefix = text[max(0, match.start() - 40):match.start()].lower()
        variable = re.search(r"\b(?:ote|on.target earnings|bonus|commission)\s*[:\-]?\s*$", prefix)
        one_sided = re.search(r"\b(?:up to|from|at least)\s*[:\-]?\s*$", prefix)
        if variable or (one_sided and not match["high"]):
            fallback = Pay(disclosed=True, note="one-sided amount or variable compensation")
            continue
        if re.search(r"\b(?:salary|base pay|basic pay|pay range)\b", prefix) or unit:
            fallback = Pay(disclosed=True, note="stated pay could not be reconciled with provider fields")
        factor = None
        if re.search(r"annual|annum|year|yr|p\.?a|lpa", unit):
            factor = 1
        elif "month" in unit:
            factor = 12
        elif "week" in unit:
            factor = 52
        pair = [low, high]
        if not unit and re.search(r"\b(?:annual|yearly|monthly|weekly) (?:base )?(?:salary|pay)\s*[:\-]?\s*$", prefix):
            factor = 12 if "monthly" in prefix else 52 if "weekly" in prefix else 1
        if not factor and unit:
            fallback = Pay(disclosed=True, note="hourly or daily pay, hours or days not assumed")
            continue
        annual = [x * factor for x in pair] if factor else None
        if bounds != pair and bounds != annual:
            continue
        if not factor:
            return Pay(disclosed=True, note="unspecified pay period")
        if code != requested or code != local:
            return Pay(disclosed=True, note="currency mismatch, no FX conversion")
        return Pay(disclosed=True, annual_midpoint=round(sum(annual) / 2, 2),
                   note=f"{code} {low:g}-{high:g} x {factor} per year")
    return fallback


def compensation(sources, currency):
    values = [j.pay.annual_midpoint for j in sources if j.pay.annual_midpoint is not None]
    disclosed = sum(j.pay.disclosed for j in sources)
    excluded = Counter(j.pay.note for j in sources if j.pay.annual_midpoint is None)
    stats = Compensation(currency=currency, total=len(sources), disclosed=disclosed,
                         disclosure_share=disclosed / len(sources) if sources else None,
                         comparable=len(values), exclusions=dict(excluded))
    if not sources:
        return stats, "Confirm the search scope before setting a salary target."
    if len(values) < 4:
        return stats, "Confirm the budget with the hiring manager. A proposed band requires at least four comparable ads."
    quartiles = quantiles(values, n=4, method="inclusive")
    stats.q1, stats.median, stats.q3 = [round(value, 2) for value in quartiles]
    return stats, (f"Annual midpoint median {currency} {stats.median:,.0f}. "
                   f"Use the middle 50% as a provisional band of {currency} "
                   f"{stats.q1:,.0f} to {stats.q3:,.0f}.")


EMPLOYMENT_TERMS = re.compile(
    r"\b(?:bonus(?:es)?|overtime|salary|earnings|holidays?|benefits?|commission|"
    r"pension|perks?|permanent|full.time|part.time|training|apprenticeships?|"
    r"career progression|remote work|flexible hours|paid leave|refer a friend|"
    r"sign.on|uncapped|health insurance|joining incentive|vacation|allowance)\b", re.I)

ALIASES = {".net": ".NET", "django": "Django", "apache spark": "Spark", "spark": "Spark", "pyspark": "PySpark",
           "azure": "Azure", "azure cloud": "Azure", "databricks": "Databricks",
           "artificial intelligence": "AI", "ai": "AI", "data modelling": "data modeling",
           "diagnose faults": "fault diagnosis", "general mechanical repairs": "mechanical repairs",
           "routine servicing": "servicing","js": "JavaScript", "javascript": "JavaScript", "typescript": "TypeScript",
           "postgres": "PostgreSQL", "postgresql": "PostgreSQL", "aws": "AWS", "react": "React",
           "amazon web services": "AWS", "node.js": "Node.js", "nodejs": "Node.js",
           "python": "Python", "sql": "SQL", "etl": "ETL", "excel": "Excel",
           "power bi": "Power BI", "powerbi": "Power BI", "c++": "C++", "c#": "C#"}


def skills_for(job):
    text = (job["title"] + " " + (job.get("description") or "")).casefold()
    skills = set()
    for skill in job["reading"]["skills"]:
        term = skill.casefold().strip()
        if EMPLOYMENT_TERMS.search(term) or term == job["title"].casefold():
            continue
        if term and len(term) <= 70 and re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text):
            skills.add(ALIASES.get(term, term))
    return sorted(skills)


LEVELS = {
    "senior": r"\b(?:senior|sr)\b",
    "junior": r"\b(?:junior|jr)\b",
    "entry-level": r"\b(?:entry[ -]level|graduate|fresher)\b",
    "mid-level": r"\b(?:mid[ -]level|intermediate)\b",
}
MODES = {
    "hybrid": r"\bhybrid\b|\b\d+ days? (?:in (?:the )?office|on[ -]?site)\b",
    "remote": r"\b(?:remote|work from home|wfh|home[ -]based)\b",
    "on-site": r"\b(?:on[ -]?site|office[ -]based|in[ -]office)\b",
}


def matches_constraints(job, state):
    """The model judges relevance. Required preferences also need literal support."""
    level = state.get("seniority", "").casefold()
    mode = state.get("work_mode")
    text = (job["title"] + " " + (job.get("description") or "")).casefold()
    if level:
        pattern = LEVELS.get(level, rf"\b{re.escape(level)}\b")
        if not re.search(pattern, text):
            return False
    if not mode:
        return True
    if mode != "hybrid" and re.search(MODES["hybrid"], text):
        return False
    if mode == "remote" and re.search(r"\b(?:no|not|non)[ -](?:fully )?remote\b", text):
        return False
    return bool(re.search(MODES[mode], text))


def relevant(state):
    return {key: job for key, job in state["postings"].items()
            if job["reading"]["relevant"] and matches_constraints(job, state)}


def signal(sources, recent, employers):
    """Heuristic for competing ads in this sample, never an estimate of talent supply."""
    total = len(sources)
    if not total:
        return None, "Low", "No relevant listings found. Hiring difficulty cannot be assessed."
    known = sum(employers.values())
    breadth = len(employers)
    base = f"{breadth} named advertisers across {total} ads, with {recent} new in the past week."
    if total < 10 or known < total * 0.7:
        return "Competitive", "Low", "Limited coverage. Treat competition as a planning assumption only."
    if breadth >= 8 and recent / total >= 0.5:
        return "Hard to fill", "Medium", base + " Broad and recent demand suggests competition for attention."
    if breadth <= 3 and recent / total <= 0.2:
        return "Favourable", "Low", base + " Few recent competing ads appeared in this sample."
    return "Competitive", "Medium", base + " Plan for competing offers."


def render(state):
    local = CURRENCIES[state["country"]]
    currency = state.get("currency") or local
    plan = state["plan"]
    sources = []
    for key, job in relevant(state).items():
        sources.append(Source(id=key, title=job["title"], employer=employer_name(job),
                              created=job["created"], link=source_link(job["redirect_url"]),
                              skills=skills_for(job), pay=pay_for(job, local, currency)))
    total = len(sources)
    counts = Counter(skill for job in sources for skill in job.skills)
    insights = []
    for skill, count in counts.most_common(5):
        matches = [j for j in sources if skill in j.skills]
        breadth = len({employer_key(j.employer) for j in matches if j.employer != "Unknown"})
        confidence = "Low"
        if count >= 10 and breadth >= 5:
            confidence = "High"
        elif count >= 5 and breadth >= 3:
            confidence = "Medium"
        insights.append(Insight(skill=skill, evidence_count=count, advertiser_count=breadth, confidence=confidence,
                                ids=[j.id for j in matches]))
    stats, band = compensation(sources, currency)
    names = {}
    employers = Counter()
    for job in sources:
        if job.employer != "Unknown":
            name = names.setdefault(employer_key(job.employer), job.employer)
            employers[name] += 1
    today = date.fromisoformat(plan["as_of"])
    recent = sum(0 <= (today - date.fromisoformat(j.created[:10])).days < 7 for j in sources)
    outlook, confidence, reason = signal(sources, recent, employers)
    notes = [f"Request: {state['request']}"]
    for turn in state.get("dialogue", []):
        notes.extend([turn["question"], f"Answer: {turn['answer']}"])
    if state.get("reviewed"):
        notes.append("Search plan reviewed before fetching.")
    if state.get("memory_used"):
        notes.append("Started from saved lookback and target defaults for this country.")
    if state.get("memory_action") == "remember":
        notes.append("Saved the approved lookback and target for future plan reviews.")
    if state.get("memory_action") == "forget":
        notes.append("Cleared saved defaults for this country.")
    notes.append(f"Adzuna through {today}, {plan['days']} days, target {plan['target']} distinct matches.")
    notes.append("Planned titles: " + " / ".join(plan["titles"]))
    for entry in state["searches"]:
        page_count = entry.get("pages", 1)
        page_note = f"{page_count} pages, " if page_count > 1 else ""
        notes.append(f"{entry.get('keywords', entry['title'])} within {entry['radius']} km: {page_note}{entry['rows']} rows, "
                     f"{entry['new_ids']} new IDs, {entry['excluded']} unusable rows.")
    for duplicate, original in state.get("duplicates", {}).items():
        notes.append(f"Merged repost {duplicate} into {original}.")
    if employers:
        notes.append("Top advertisers: " + ", ".join(f"{k} ({v})" for k, v in employers.most_common(3)))
    filtered = sum(job["reading"]["relevant"] for job in state["postings"].values()) - total
    if filtered:
        notes.append(f"Excluded {filtered} potential matches lacking explicit preference evidence.")
    notes.extend([
        "Each skill counts once per ad. High requires 10 ads and 5 advertisers, Medium 5 and 3. "
        "Smaller or concentrated samples are Low.",
        "Disclosure counts visible pay signals on ads with non-predicted fields. Comparable pay also needs matching amounts and a clear period. "
        "Annual equivalents use 12 months or 52 weeks. Hourly pay and FX conversion are excluded.",
        "Outlook uses recent competition as a proxy. At least 10 ads and 70% named advertisers "
        "are needed for a directional comparison. Eight or more advertisers with half the ads "
        "new this week suggests pressure. Three or fewer with at most 20% new suggests less. "
        "These are uncalibrated rules. Candidate supply is unknown.",
    ])
    if state.get("work_mode"):
        notes.append(f"Work mode: {state['work_mode']}. Match requires explicit evidence.")
    if state.get("seniority"):
        notes.append(f"Level: {state['seniority']}. The same level applies across all searches.")
    if total < plan["target"] and len(state["searches"]) == 3:
        notes.append("Thin evidence after two broader searches. Treat all recommendations as provisional.")
    title = plan["titles"][0]
    if insights and insights[0].evidence_count >= 2:
        lead = ", ".join(item.skill for item in insights[:3] if item.evidence_count >= 2)
        action = f"Use {title} as the headline. Lead with {lead} where relevant."
        if insights[0].confidence == "Low":
            action += " Confirm these priorities with the hiring manager given the limited evidence."
    else:
        action = f"Use {title} as a working title. Confirm skill priorities with the hiring manager."
    summary = (f"Of {len(state['postings'])} distinct ads reviewed, {total} matched the request "
               f"and {recent} of those appeared in the past week.")
    if insights and insights[0].evidence_count >= 2:
        first = insights[0]
        summary += f" {first.skill} appeared in {first.evidence_count} matching ads."
    else:
        summary += " The sample shows no recurring skill to prioritize."
    if stats.comparable < 4:
        summary += " Annual pay evidence is too limited to recommend a band."
    status = "complete" if total >= plan["target"] else "thin"
    if not total:
        status = "no_evidence"
        reviewed = len(state["postings"])
        summary = f"No matches among {reviewed} distinct ads." if reviewed else "The searches returned no usable ads."
        summary += " Try a larger area or confirm which constraints can be relaxed."
    brief = Brief(status=status, recommended_title=title, market=plan["place"] + ", " + state["country"].upper(),
                  summary=summary, insights=insights, salary_band=band, compensation=stats,
                  evidence=sources, notes=notes, outlook=outlook, outlook_confidence=confidence,
                  reason=reason, plan=plan, searches=state["searches"], recent_count=recent,
                  advertisers=dict(employers), recommendation=action)
    return {"brief": brief.model_dump(mode="json")}
