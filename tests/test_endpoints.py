"""The LLM and embedding clients against a local mock server."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from namematch import (EmbeddingClient, EndpointError, Evaluation, LabelledPair, LLMAdjudicator, NameMatcher,
                       RuleAdjudicator, adjudicate)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s = self.server
        s.requests.append((self.path, self.headers.get("Authorization"), body))
        status = s.failures.pop(0) if s.failures else 200
        if self.path == "/api/embed":
            answer = {"embeddings": [[len(t), 1.0] for t in body["input"]]}
        elif self.path == "/v1/embeddings":
            answer = {"data": [{"index": i, "embedding": [len(t), 1.0]} for i, t in enumerate(body["input"])][::-1]}
        else:
            answer = {"model": "mock", "choices": [{"message": {"content": s.reply}}]}
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Endpoints(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.server.requests, self.server.failures = [], []
        self.server.reply = '```json\n{"decision":"match","confidence":0.9,"reason":"same"}\n```'
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        patches = mock.patch.dict(os.environ, {"no_proxy": "*"}), mock.patch("time.sleep")
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.matcher = NameMatcher(use_evidence_model=False)      # the older scores put these pairs in the grey zone
        self.grey = self.matcher.match("Smith, Catherine", "Katherine Smyth")

    def test_llm_verdict_cache_and_audit(self):
        with tempfile.TemporaryDirectory() as d:
            cache, log = os.path.join(d, "cache.json"), os.path.join(d, "audit.jsonl")
            llm = LLMAdjudicator(self.url + "/v1", "m", "secret", cache_file=cache, audit_file=log)
            out = adjudicate(self.grey, self.matcher.config, llm)
            self.assertEqual((out.decision, out.applied, out.score), ("match", True, 0.85))
            again = LLMAdjudicator(self.url + "/v1", "m", "secret", cache_file=cache, audit_file=log)
            self.assertEqual(adjudicate(self.grey, self.matcher.config, again).decision, "match")
            self.assertTrue(again.audit[0]["cached"])
            with open(log, encoding="utf-8") as fh:
                text = fh.read()
            self.assertEqual(len(text.splitlines()), 2)
            self.assertNotIn("secret", text)
        self.assertEqual(len(self.server.requests), 1)
        path, auth, body = self.server.requests[0]
        self.assertEqual((path, auth, body["temperature"]), ("/v1/chat/completions", "Bearer secret", 0))
        self.assertEqual(json.loads(body["messages"][1]["content"])["name_a"], "Smith, Catherine")

    def test_low_confidence_and_no_match(self):
        self.server.reply = '{"decision":"no_match","confidence":0.3,"reason":""}'
        out = adjudicate(self.grey, self.matcher.config, LLMAdjudicator(self.url, "a"))
        self.assertEqual((out.applied, out.score), (False, self.grey.score))
        self.server.reply = '{"decision":"no_match","confidence":0.9,"reason":""}'
        out = adjudicate(self.grey, self.matcher.config, LLMAdjudicator(self.url, "a"))
        self.assertEqual((out.decision, out.score), ("no_match", 0.64))
        self.assertIsNone(self.server.requests[0][1])

    def test_only_grey_zone_pairs_are_sent(self):
        llm = LLMAdjudicator(self.url)
        for a, b in [("Li Wei", "Li Wei"), ("John Smith", "Mary Jones")]:
            self.assertFalse(adjudicate(self.matcher.match(a, b), self.matcher.config, llm).eligible)
        self.assertEqual(self.server.requests, [])

    def test_errors(self):
        self.server.failures = [503, 429]
        LLMAdjudicator(self.url).judge(self.grey)
        self.assertEqual(len(self.server.requests), 3)
        self.server.failures = [401]
        with self.assertRaisesRegex(EndpointError, "401"):
            LLMAdjudicator(self.url).judge(self.grey)
        self.assertEqual(len(self.server.requests), 4)
        self.server.reply = "I think so"
        with self.assertRaises(EndpointError):
            LLMAdjudicator(self.url).judge(self.grey)
        for url in ("file:///etc/passwd", "http://127.0.0.1:1"):
            with self.assertRaises(EndpointError):
                LLMAdjudicator(url).judge(self.grey)

    def test_evaluation_stops_when_the_server_is_down(self):
        pairs = [LabelledPair("Smith, Catherine", f"Katherine {s}", 1) for s in ("Smyth", "Smythe", "Smitt", "Smyt", "Smid")]
        ev = Evaluation(self.matcher, pairs)
        r = ev.adjudicate(LLMAdjudicator("http://127.0.0.1:1"))
        self.assertEqual((r["grey_zone"], r["failed"], r["judged"], r["changed"]), (5, 3, 0, 0))

    def test_embeddings(self):
        for protocol, base in (("ollama", ""), ("openai", "/v1")):
            with self.subTest(protocol):
                self.server.requests.clear()
                client = EmbeddingClient(protocol, self.url + base + "/")
                texts = ["x" * i for i in range(1, 41)]
                client.fetch(texts + texts)
                self.assertEqual([len(r[2]["input"]) for r in self.server.requests], [32, 8])
                self.assertAlmostEqual(client.cosine("x", "x"), 1)
                self.assertAlmostEqual(client.cosine("x", "xxx"), 4 / 20 ** 0.5)
                self.assertIsNone(client.cosine("x", "unknown"))
                self.assertEqual(client.test(), 2)

    def test_embeddings_as_classifier_feature(self):
        pairs = [LabelledPair("Li Wei", "Wei Li", 1), LabelledPair("Li Wei", "John Roe", 0)] * 15
        _, report = Evaluation(self.matcher, pairs).train_classifier(EmbeddingClient(url=self.url))
        self.assertTrue(report["endpoint_embeddings"])


class Rules(unittest.TestCase):
    def test_homophones_stay_open(self):
        m = NameMatcher()
        out = adjudicate(m.match("王伟", "王玮"), m.config, RuleAdjudicator())
        self.assertEqual((out.verdict.decision, out.applied, out.decision), ("uncertain", False, "review"))


if __name__ == "__main__":
    unittest.main()
