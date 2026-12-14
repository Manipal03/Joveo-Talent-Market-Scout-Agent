"""Offline hosted workflow checks. Each call uses a new in-memory database."""
from unittest import TestCase
from unittest.mock import patch
from cryptography.fernet import Fernet, InvalidToken

from api.step import step
from test_scout import ad, classify, choose, intent
import scout


class HostedTests(TestCase):
    def setUp(self):
        self.cipher = Fernet(Fernet.generate_key())
        self.enterContext(patch.object(scout, "ENV", {}))
        self.reader = self.enterContext(patch.object(scout, "structured", side_effect=classify))
        model = self.enterContext(patch.object(scout, "model"))
        model.return_value.bind_tools.return_value.invoke.side_effect = choose
        self.jobs = self.enterContext(patch.object(scout, "fetch", return_value=[ad(i) for i in range(20)]))

    def test_pause_resume_and_parallel_steps(self):
        self.reader.side_effect = [intent(role="Engineer",city=""),intent()]
        first = step({"request":"Engineer, Texas"}, self.cipher)
        self.assertEqual(first["stage"],"clarify")
        review = step({**first,"answer":"Data Analyst, Bangalore"}, self.cipher)
        self.assertEqual(review["stage"],"review")
        self.assertEqual(review["id"],first["id"])
        self.jobs.assert_not_called()
        self.reader.side_effect = classify
        state = step({**review,"answer":{"days":30,"target":10}},self.cipher)
        self.assertEqual(state["stage"],"search")
        self.jobs.assert_not_called()
        for expected in ["extract","extract","render","complete"]:
            state = step({**state,"stage":"continue"},self.cipher)
            self.assertEqual(state["stage"],expected)
        self.assertEqual(len(state["brief"]["evidence"]),20)
        self.assertIn("SQL",state["markdown"])
        self.jobs.assert_called_once()

    def test_reject_cross_thread_tampering_and_excess_volume(self):
        plan = step({"request":"Data Analyst, Bangalore"}, self.cipher)
        self.assertEqual(plan["stage"],"review")
        with self.assertRaises(ValueError):
            step({**plan,"id":"web-"+"0"*32},self.cipher)
        with self.assertRaises(InvalidToken):
            step(plan,Fernet(Fernet.generate_key()))
        with self.assertRaises(ValueError):
            step({**plan,"answer":{"days":30,"target":240}},self.cipher)
        self.jobs.assert_not_called()
