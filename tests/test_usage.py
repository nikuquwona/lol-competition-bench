"""Gateway accounting tests use only synthetic counters, never private traces."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from forecasting.gateway.wire import FILENAME, WireLog
from forecasting.offline.usage import efficiency, measure, payment_required


CHAT = "/chat/completions"
RESPONSES = "/responses"
MESSAGES = "/anthropic/v1/messages"


def record(log, route, *events, stream=True, status=200, state=None):
    call = log.start("provider", route, "demo", b"{}")
    call.head(status, "text/event-stream" if stream else "application/json")
    for event in events:
        body = json.dumps(event).encode()
        call.append(b"data: " + body + b"\r\n\r\n" if stream else body)
    if stream:
        call.append(b"data: [DONE]\r\n\r\n")
    call.finish(state)


class UsageTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / FILENAME

    def test_efficiency_pools_cost_and_uses_each_metrics_own_coverage(self):
        def case(reward, tokens, turns):
            return dict(rewards=dict(brier_reward=reward), usage=dict(tokens=tokens, turns=turns))

        scores = efficiency([case(.75, 20_000, 4), case(.25, 80_000, 1), case(.5, None, 7),
                             case(1, 0, 0), case(None, 80_000, 20), dict(rewards={})])
        self.assertEqual(scores["token_efficiency"], dict(n=2, total=100_000, per_case=50_000, mean=10))
        self.assertEqual(scores["turn_efficiency"], dict(n=3, total=12, per_case=4, mean=1.25))
        for score in efficiency([case(1, None, 0)]).values():
            self.assertEqual(score, dict(n=0, total=0, per_case=None, mean=None))

    def test_streaming_final_usage_once_per_turn(self):
        with WireLog(self.path) as log:
            record(log, CHAT, {"usage": None}, {"usage": {
                "prompt_tokens": 100, "completion_tokens": 6, "prompt_cache_hit_tokens": 90,
                "completion_tokens_details": {"reasoning_tokens": 4}}})
            record(log, RESPONSES, {"type": "response.created", "response": {"usage": None}},
                   {"type": "response.completed", "response": {"usage": {
                       "input_tokens": 120, "output_tokens": 9, "input_tokens_details": {"cached_tokens": 110},
                       "output_tokens_details": {"reasoning_tokens": 7}}}})
            start = dict(input_tokens=10, cache_read_input_tokens=80, cache_creation_input_tokens=40)
            record(log, MESSAGES, {"type": "message_start", "message": {"usage": dict(start, output_tokens=1)}},
                   {"type": "message_delta", "usage": {"output_tokens": 5}},
                   {"type": "message_delta", "usage": dict(start, output_tokens=11)},
                   {"type": "message_stop"})
            record(log, MESSAGES, {"type": "message_start", "message": {"usage": start}},
                   {"type": "message_delta", "usage": {"output_tokens": 14}})
        self.assertEqual(measure(self.path), dict(turns=4, input_tokens=480, output_tokens=40, tokens=520))

    def test_json_ignores_failures_and_unrelated_routes(self):
        with WireLog(self.path) as log:
            record(log, CHAT, {"usage": {"prompt_tokens": 4, "completion_tokens": 0}}, stream=False)
            record(log, RESPONSES, {"usage": {"input_tokens": 8, "output_tokens": 3}}, stream=False)
            record(log, MESSAGES, {"usage": {"input_tokens": 3, "output_tokens": 2,
                   "cache_read_input_tokens": 5, "cache_creation_input_tokens": 6}}, stream=False)
            record(log, CHAT, status=429)
            record(log, CHAT, state="client_disconnected")
            record(log, "/bench/search", {}, stream=False)
        self.assertEqual(measure(self.path), dict(turns=3, input_tokens=26, output_tokens=5, tokens=31))

    def test_only_actual_402_responses_flag_billing(self):
        self.assertFalse(payment_required(self.path))
        with WireLog(self.path) as log:
            record(log, CHAT, status=429)
            record(log, CHAT, {"usage": {"prompt_tokens": 402, "completion_tokens": 1}})
            self.assertFalse(payment_required(self.path))
            record(log, CHAT, status=402)
        self.assertTrue(payment_required(self.path))
        self.assertEqual(measure(self.path)["turns"], 1)

    def test_truncation_recovery_requires_matching_calls_and_totals(self):
        first = {"usage": {"prompt_tokens": 12, "completion_tokens": 7}}
        with WireLog(self.path, body_limit=200) as log:
            record(log, CHAT, first)
            record(log, CHAT, {"padding": "x" * 500})

        def recover(*pairs, totals=(32, 15)):
            trace = dict(steps=[dict(metrics=dict(prompt_tokens=i, completion_tokens=o)) for i, o in pairs],
                         final_metrics=dict(total_prompt_tokens=totals[0], total_completion_tokens=totals[1]))
            return measure(self.path, sealed_trace=trace)

        self.assertIsNone(measure(self.path)["tokens"])
        self.assertEqual(recover((12, 7), (20, 8)), dict(turns=2, input_tokens=32, output_tokens=15,
                                                        tokens=47, atif_turns=1))
        self.assertIsNone(recover((12, 7), (20, 8), totals=(32, 14))["tokens"])
        for pairs in [[(12, 7)], [(20, 8), (12, 7)], [(12, 7), (20, None)], [(12, 7), (20, -1)]]:
            self.assertIsNone(recover(*pairs)["tokens"])

    def test_atif_cannot_replace_an_unreadable_or_absent_journal(self):
        trace = dict(steps=[dict(metrics=dict(prompt_tokens=4, completion_tokens=2))],
                     final_metrics=dict(total_prompt_tokens=4, total_completion_tokens=2))
        self.assertIsNone(measure(self.path, sealed_trace=trace)["tokens"])
        with WireLog(self.path, body_limit=50) as log:
            record(log, CHAT, {"padding": "x" * 500})
        self.assertIsNone(measure(self.path, sealed_trace=trace)["tokens"])
        self.path.unlink()
        with WireLog(self.path) as log:
            record(log, CHAT, {"missing": "usage"})
        self.assertIsNone(measure(self.path, sealed_trace=trace)["tokens"])

    def test_missing_truncated_or_incomplete_counters_never_return_partial_sum(self):
        self.assertEqual(measure(self.path), dict.fromkeys(("turns", "input_tokens", "output_tokens", "tokens")))
        valid = {"usage": {"prompt_tokens": 12, "completion_tokens": 7}}
        partial = {"type": "message_start", "message": {"usage": {"input_tokens": 4, "output_tokens": 0}}}
        for i, bad in enumerate([{}, partial, {"usage": {"input_tokens": -1, "output_tokens": 2}},
                                 {"usage": {"input_tokens": 5}}, {"padding": "x" * 500, **valid}]):
            with self.subTest(case=i), WireLog(self.path, body_limit=200) as log:
                record(log, CHAT, valid)
                record(log, MESSAGES, bad)
                record(log, CHAT, valid)
                self.assertEqual(measure(self.path), dict(turns=3, input_tokens=None, output_tokens=None, tokens=None))
            self.path.unlink()
