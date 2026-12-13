"""Offline regressions. No network, provider credentials or persistent checkpoints."""
import argparse
from threading import Barrier
from tempfile import TemporaryDirectory
from pathlib import Path
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import unittest
from unittest.mock import Mock, patch

import httpx
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import market
import scout


def intent(**overrides):
    fields = dict(role="Data Analyst", city="Bangalore", region="", country="IN",
                  seniority="", work_mode="", currency="", alternatives=["BI Analyst", "Data Specialist"])
    return scout.Intent(**{**fields, **overrides})


def ad(number):
    return dict(id=str(number), title="Data Analyst", company={"display_name": f"Employer {number}"},
                location={"display_name": "Bangalore"}, description="SQL and Postgres.",
                redirect_url=f"https://example.org/job/{number}?utm_source=private",
                created=datetime.now(timezone.utc).isoformat())


def classify(schema, prompt, payload):
    if schema is scout.Intent:
        return intent()
    return schema(**{name: scout.Reading(relevant=True, skills=["SQL", "SQL", "Postgres"])
                     for name in payload["ads"]})


def choose(messages):
    import json
    data = json.loads(messages[1][1])
    return Mock(tool_calls=[{"name": "jobs", "args": {"title": data["allowed_titles"][0]}}])


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(scout, "ENV", {}))
        self.output = self.enterContext(redirect_stdout(StringIO()))
        self.app = scout.graph(InMemorySaver())
        self.config = {"configurable": {"thread_id": "test"}, "recursion_limit": 100}
        self.reader = self.enterContext(patch.object(scout, "structured", side_effect=classify))
        self.model = self.enterContext(patch.object(scout, "model"))
        self.model.return_value.bind_tools.return_value.invoke.side_effect = choose
        self.fetch = self.enterContext(patch.object(scout, "fetch", return_value=[]))

    def test_clear_and_over_200_in_batches(self):
        # Exercise actual page boundaries and prove two model calls overlap.
        def page_of_ads(country, params, page):
            start = (page - 1) * params["results_per_page"]
            return [ad(i) for i in range(start, min(start + 20, 205))]

        both_running = Barrier(2)

        def concurrent_read(schema, prompt, payload):
            if schema is not scout.Intent:
                both_running.wait(timeout=10)
            return classify(schema, prompt, payload)

        self.fetch.side_effect = page_of_ads
        self.reader.side_effect = concurrent_read
        self.app.invoke({"request": "Data Analyst, Bangalore", "review_plan": True}, self.config)
        result = self.app.invoke(Command(resume={"target": 205}), self.config)
        self.assertFalse(result["question"])
        self.assertFalse(result["dialogue"])
        self.assertEqual(len(result["brief"]["evidence"]), 205)
        self.assertEqual(result["brief"]["insights"][0]["evidence_count"], 205)
        batches = [len(call.args[2]["ads"]) for call in self.reader.call_args_list[1:]]
        self.assertEqual(sum(batches), 205)
        self.assertLessEqual(max(batches), scout.BATCH_SIZE)
        self.assertEqual([c.kwargs["page"] for c in self.fetch.call_args_list], list(range(1,12)))
        self.assertEqual(result["searches"][0]["pages"], 11)
        self.model.return_value.bind_tools.assert_called_once()

    def test_clear_country_names_and_codes_route_directly(self):
        for label, code in [("India","in"),("IND","in"),("U.S.A.","us"),("UK","gb"),("GB","gb")]:
            self.reader.side_effect = [intent(country=label)]
            parsed = scout.intake({"request":"Data Analyst, Bangalore, India"})
            self.assertEqual(parsed["country"],code)
            self.assertEqual(scout.route(parsed),"plan")

    def test_cross_thread_memory_survives_restart_and_can_be_forgotten(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(scout, "LOCAL", Path(folder)))

        def open_plan(key, change=None):
            config = {"configurable": {"thread_id": key}}
            with scout.local_graph() as app:
                reply = app.invoke({"request":"Data Analyst, Bangalore", "review_plan":True}, config)
                proposal = reply["__interrupt__"][0].value
                if change is not None:
                    app.invoke(Command(resume=change), config)
                return proposal

        initial = open_plan("save", {"memory":"remember", "days":14, "target":6})
        self.assertFalse(initial["memory_used"])
        recalled = open_plan("repeat", {"days":7})
        self.assertTrue(recalled["memory_used"])
        self.assertEqual((recalled["plan"]["days"], recalled["plan"]["target"]), (14, 6))
        with scout.SqliteStore.from_conn_string(str(Path(folder)/"preferences.sqlite")) as store:
            self.assertEqual(store.get(scout.PREFS,"in").value, {"days":14, "target":6})
            self.assertIsNone(store.get(scout.PREFS,"us"))
        self.assertEqual(open_plan("clear", "forget")["plan"]["days"], 14)
        reset = open_plan("last")
        self.assertFalse(reset["memory_used"])
        self.assertEqual(reset["plan"]["days"], 30)

    def test_pagination_stops_on_repeated_page(self):
        self.fetch.return_value = [ad(i) for i in range(20)]
        self.app.invoke({"request":"Data Analyst, Bangalore","review_plan":True},self.config)
        result = self.app.invoke(Command(resume={"target":240}),self.config)
        self.assertEqual([item["pages"] for item in result["searches"]],[2,2,2])
        self.assertEqual(len(result["brief"]["evidence"]),20)

    def test_resume_same_thread_and_still_vague(self):
        incomplete = intent(role="", city="", region="TX", country="US")
        self.reader.side_effect = [incomplete, incomplete,
                                   intent(role="Data Engineer", city="Dallas", region="TX", country="US")]
        first = self.app.invoke({"request": "Engineer, Texas"}, self.config)
        self.assertTrue(first["__interrupt__"])
        wrong = self.app.get_state({"configurable": {"thread_id": "other"}})
        with self.assertRaises(scout.ScoutError):
            scout.start_input(wrong, argparse.Namespace(request=None, resume="Dallas"))
        second = self.app.invoke(Command(resume="Anything"), self.config)
        self.assertTrue(second["__interrupt__"])
        self.fetch.assert_not_called()
        result = self.app.invoke(Command(resume="Data Engineer, Dallas, Texas"), self.config)
        self.assertEqual(result["city"], "Dallas")
        self.assertEqual(len(result["dialogue"]), 2)
        self.assertEqual(result["brief"]["status"], "no_evidence")
        self.assertIsNone(result["brief"]["outlook"])
        self.assertIsNone(result["brief"]["compensation"]["disclosure_share"])

    def test_empty_search_avoids_false_precision(self):
        result = self.app.invoke({"request": "Data Analyst, Bangalore"}, self.config)
        self.assertEqual(result["brief"]["status"], "no_evidence")
        self.assertIsNone(result["brief"]["outlook"])
        self.assertNotIn("0/0", market.Brief.model_validate(result["brief"]).markdown())
        self.assertEqual(len(result["searches"]), 3)

    def test_three_distinct_queries_and_preferences(self):
        self.reader.side_effect = [intent(work_mode="hybrid", seniority="Senior", currency="INR")]
        result = self.app.invoke({"request": "Senior Data Analyst Bangalore hybrid INR"}, self.config)
        calls = [call.args[1] for call in self.fetch.call_args_list]
        self.assertEqual([c["distance"] for c in calls], [5, 15, 30])
        self.assertEqual(len({c["what"] for c in calls}), 3)
        self.assertEqual(calls[0]["what"], "Senior Data Analyst hybrid")
        self.assertEqual(calls[1]["what"], "Senior BI Analyst")
        self.assertEqual(calls[2]["what"], "Data Specialist")
        self.assertEqual(result["work_mode"], "hybrid")
        self.assertEqual(result["seniority"], "Senior")
        self.assertEqual(result["brief"]["compensation"]["currency"], "INR")

    def test_review_pause_edit_and_validation(self):
        state = self.app.invoke({"request":"Data Analyst, Bangalore", "review_plan":True}, self.config)
        self.assertEqual(state["__interrupt__"][0].value["kind"], "plan")
        self.app.invoke(Command(resume={"days": -1}), self.config)
        self.fetch.assert_not_called()
        state = self.app.invoke(Command(resume={"days": 14, "target": 5, "titles":["BI Analyst"]}), self.config)
        self.assertTrue(state["reviewed"])
        self.assertEqual(self.fetch.call_args_list[0].args[1]["what"], "BI Analyst")
        self.assertEqual(self.fetch.call_args_list[0].args[1]["max_days_old"], 14)

    def test_repeated_ids_and_reposts(self):
        row = dict(ad(1), description="SQL " * 40)
        copy = dict(row, id="2", company={"display_name": "Employer 1 Ltd"})
        self.fetch.return_value = [row, row, copy, dict(ad(3), created="2001-01-01"), {}]
        result = self.app.invoke({"request": "Data Analyst Bangalore"}, self.config)
        self.assertEqual(len(result["brief"]["evidence"]), 1)
        self.assertEqual(result["duplicates"], {"2": "1"})
        self.assertEqual(self.fetch.call_count, 3)
        self.assertEqual(self.reader.call_count, 2)
        self.assertEqual(result["brief"]["status"], "thin")
        brief = market.Brief.model_validate(result["brief"])
        self.assertNotIn("utm_source", brief.markdown())
        self.assertIn("Merged repost", brief.markdown())

    def test_failed_batch_resumes_without_refetch(self):
        self.fetch.return_value = [ad(i) for i in range(11)]
        def fail_second(schema, instructions, payload):
            if len(payload.get("ads", {})) == 3:
                raise scout.ScoutError("temporary failure")
            return classify(schema, instructions, payload)
        self.reader.side_effect = fail_second
        with self.assertRaises(scout.ScoutError):
            self.app.invoke({"request": "Data Analyst Bangalore"}, self.config)
        snapshot = self.app.get_state(self.config)
        self.assertTrue(snapshot.next)
        self.reader.side_effect = classify
        result = self.app.invoke(None, self.config)
        self.fetch.assert_called_once()
        self.assertEqual(len(result["brief"]["evidence"]), 11)
        self.assertEqual(sorted(len(c.args[2]["ads"]) for c in self.reader.call_args_list[1:]), [3, 3, 8])


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(scout, "ENV", {"ADZUNA_APP_ID": "local", "ADZUNA_APP_KEY": "local"}))
        self.get = self.enterContext(patch.object(httpx, "get"))
        self.sleep = self.enterContext(patch.object(scout, "sleep"))

    @patch.object(scout, "model")
    def test_fallback_after_malformed_primary(self, model):
        primary, secondary = Mock(), Mock()
        model.side_effect = [primary, secondary]
        primary.with_structured_output.return_value.invoke.return_value = None
        secondary.with_structured_output.return_value.invoke.return_value = intent()
        with patch.dict(scout.ENV, GEMINI_API_KEY="offline"), redirect_stdout(StringIO()):
            self.assertEqual(scout.structured(scout.Intent, "", {}).city, "Bangalore")
        model.assert_called_with("gemini")

    def test_transport_and_rate_limit(self):
        self.get.side_effect = [httpx.ReadTimeout("timeout"), httpx.Response(429, headers={"Retry-After":"2"}),
                                httpx.Response(200, json={"results": []})]
        self.assertEqual(scout.fetch("in", {}), [])
        self.assertEqual(self.get.call_count, 3)
        self.assertEqual(self.sleep.call_count, 2)

    def test_bounded_failure(self):
        self.get.return_value = httpx.Response(503)
        with self.assertRaisesRegex(scout.ScoutError, "three attempts"):
            scout.fetch("in", {})
        self.assertEqual(self.get.call_count, 3)

    def test_groq_quota_and_bounded_wait(self):
        response = httpx.Response(429, headers={"retry-after": "3"}, request=httpx.Request("POST", "https://example.org"))
        limit = scout.RateLimitError("quota", response=response, body=None)
        client = Mock()
        client.invoke.side_effect = [limit, "resumed"]
        with redirect_stdout(StringIO()):
            self.assertEqual(scout.invoke_model(client, []), "resumed")
        self.sleep.assert_called_once_with(3)
        response.headers["retry-after"] = "600"
        client.invoke.side_effect = limit
        with self.assertRaises(scout.ScoutError):
            scout.invoke_model(client, [])
        self.sleep.assert_called_once()

    def test_invalid_page_and_credentials(self):
        for response in (httpx.Response(200, json={"results": None}), httpx.Response(401)):
            self.get.return_value = response
            with self.assertRaises(scout.ScoutError):
                scout.fetch("us", {})
        self.assertEqual(self.get.call_count, 2)

    @patch.object(scout, "model")
    def test_bad_model_structure(self, model):
        invoke = model.return_value.with_structured_output.return_value.invoke
        invoke.side_effect = [None, intent(), None, None]
        self.assertEqual(scout.structured(scout.Intent, "", {}).city, "Bangalore")
        with self.assertRaises(scout.ScoutError):
            scout.structured(scout.Intent, "", {})
        self.assertEqual(invoke.call_count, 4)


class MarketTests(unittest.TestCase):
    def pay(self, text, low, high, local="USD", requested="USD", flag=0):
        return market.pay_for(dict(description=text, salary_min=low, salary_max=high,
                                   salary_is_predicted=flag), local, requested)

    def test_periods_and_currency(self):
        self.assertEqual(self.pay("$4,000 to $6,000 per month", 4000, 6000).annual_midpoint, 60000)
        self.assertEqual(self.pay("$1,000 per week", 52000, 52000).annual_midpoint, 52000)
        self.assertEqual(self.pay("12-18 LPA", 1200000, 1800000, "INR", "INR").annual_midpoint, 1500000)
        self.assertEqual(self.pay("\u00a370k\u201385k per annum",70000,85000,"GBP","GBP").annual_midpoint,77500)
        self.assertIsNone(self.pay("$40 per hour",40,40).annual_midpoint)
        self.assertIsNone(self.pay("$100k per year",100000,100000,requested="GBP").annual_midpoint)
        self.assertIsNone(self.pay("$100k per year",100000,100000,flag="1").annual_midpoint)
        self.assertIsNone(self.pay("Up to $100k per year",100000,100000).annual_midpoint)
        self.assertIsNone(self.pay("",None,None).annual_midpoint)
        self.assertIsNone(self.pay("$70k-$80k",70000,80000).annual_midpoint)

    def test_explicit_period_and_shared_suffix(self):
        self.assertEqual(self.pay("Annual salary: GBP 65-80k",65000,80000,"GBP","GBP").annual_midpoint,72500)
        self.assertIsNone(self.pay("GBP 65-80k",65000,80000,"GBP","GBP").annual_midpoint)
        self.assertIsNone(self.pay("Annual salary: GBP 65-80k",65000,90000,"GBP","GBP").annual_midpoint)

    def test_pay_quartiles_and_denominators(self):
        rows = [Mock(pay=self.pay(f"USD {x} per year", x, x)) for x in (40000,60000,80000,100000)]
        rows.extend([Mock(pay=self.pay("$30/hr",30,30)), Mock(pay=self.pay("",None,None)),
                     Mock(pay=self.pay("$90k annual",90000,90000,flag=1))])
        stats, band = market.compensation(rows,"USD")
        self.assertEqual((stats.q1, stats.median, stats.q3), (55000,70000,85000))
        self.assertEqual((stats.disclosed, stats.comparable, stats.total), (5,4,7))
        self.assertIn("70,000", band)
        self.assertIsNone(market.compensation(rows[:3],"USD")[0].median)

    def test_aliases_and_unverified_skills(self):
        row = dict(ad(1), description="SQL, Postgres and PostgreSQL. Overtime, bonus. JavaScript.",
                   reading={"skills":["Postgres","PostgreSQL","SQL","SQL","overtime","bonus","Java","Python"]})
        self.assertEqual(market.skills_for(row), ["PostgreSQL", "SQL"])

    def test_constraints_need_support_in_listing(self):
        state = {"seniority":"Senior", "work_mode":"hybrid"}
        row = dict(ad(1), description="Experienced developer, hybrid working")
        self.assertFalse(market.matches_constraints(row, state))
        row["title"] = "Sr. Developer"
        self.assertTrue(market.matches_constraints(row, state))
        self.assertFalse(market.matches_constraints(row, {"work_mode":"remote"}))
        row["description"] = "Not remote. On-site only."
        self.assertFalse(market.matches_constraints(row, {"work_mode":"remote"}))
        self.assertTrue(market.matches_constraints(row, {"work_mode":"on-site"}))

    def test_outlook_accounts_for_concentration_and_freshness(self):
        self.assertEqual(market.signal([], 0, {})[0], None)
        self.assertEqual(market.signal([1]*12, 2, {"A":12})[0], "Favourable")
        self.assertEqual(market.signal([1]*12, 7, {i:1 for i in range(12)})[0], "Hard to fill")
        self.assertEqual(market.signal([1]*12, 2, {i:1 for i in range(12)})[0], "Competitive")


if __name__ == "__main__":
    unittest.main()
