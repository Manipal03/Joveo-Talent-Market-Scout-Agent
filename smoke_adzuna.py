"""Check one Adzuna result page without logging credentials or raw listings."""
import json
from collections import Counter
from datetime import datetime, timezone
from http.client import HTTPSConnection, HTTPException
from pathlib import Path
from urllib.parse import urlencode, urlsplit


def search():
    env = Path(__file__).with_name(".env")
    settings = {}
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            settings[name.strip()] = value.strip().strip("\x22'")
    for name in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        if not settings.get(name):
            raise SystemExit(f"Set {name} in .env")
    query = urlencode(dict(app_id=settings["ADZUNA_APP_ID"],
                           app_key=settings["ADZUNA_APP_KEY"],
                           what="JavaScript Developer", where="London",
                           results_per_page=20))
    connection = HTTPSConnection("api.adzuna.com", timeout=20)
    try:
        connection.request("GET", "/v1/api/jobs/gb/search/1?" + query,
                           headers={"Accept": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise SystemExit(f"Adzuna HTTP {response.status}")
        data = json.load(response)
    except (OSError, HTTPException, ValueError) as error:
        raise SystemExit(type(error).__name__) from None
    finally:
        connection.close()
    if not isinstance(data, dict) or not isinstance(data.get("results"), list) or not data["results"]:
        raise SystemExit("Empty or invalid results")
    return data["results"]


def report(rows):
    ids = [str(row["id"]) for row in rows if row.get("id")]
    dates = []
    links = set()
    pay = Counter()
    for row in rows:
        try:
            created = datetime.fromisoformat(row.get("created") or "")
            if created.tzinfo and created <= datetime.now(timezone.utc):
                dates.append(created.astimezone(timezone.utc))
        except ValueError:
            pass
        url = urlsplit(row.get("redirect_url") or "")
        if url.scheme in ("http", "https") and url.hostname:
            links.add(url.geturl())
        low, high = row.get("salary_min"), row.get("salary_max")
        valid = all(type(x) in (int, float) for x in (low, high)) and 0 < low <= high
        flag = str(row.get("salary_is_predicted"))
        origin = {"0": "unpredicted", "1": "predicted"}.get(flag, "unknown")
        pay[origin, "valid pair" if valid else "missing or invalid pair"] += 1
    print("HTTP 200, rows, IDs, unique IDs:", len(rows), len(ids), len(set(ids)))
    print("Distinct HTTP(S) redirect URLs:", len(links))
    print("Valid created UTC:", len(dates), min(dates, default=None), max(dates, default=None))
    print("Pay:", dict(pay))
    print("Fields:", sorted(set().union(*(row.keys() for row in rows))))


if __name__ == "__main__":
    report(search())
