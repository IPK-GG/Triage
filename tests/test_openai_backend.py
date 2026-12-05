import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from evalharness.cassette import CassetteStore
from evalharness.llm import LLMClient, OpenAIBackend
from tests.support import TmpCase


class _Handler(BaseHTTPRequestHandler):
    requests: list[dict] = []
    fail_models: set[str] = set()

    def do_POST(self) -> None:  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        self.__class__.requests.append(
            {"path": self.path, "headers": dict(self.headers), "body": body}
        )
        if body.get("model") in self.__class__.fail_models:
            payload = {"error": {"message": "upstream boom"}}
            raw = json.dumps(payload).encode()
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if body.get("model") == "tool-model":
            payload = {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "get_order",
                                        "arguments": '{"order_id": "O3001"}',
                                    },
                                }
                            ],
                        },
                        "finish_reason": "tool_calls",
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 9},
            }
            raw = json.dumps(payload).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        payload = {
            "choices": [
                {
                    "message": {"role": "assistant", "content": '{"action":"final","answer":"ok"}'},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 7},
        }
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args) -> None:  # silence test server
        return


class OpenAICompatibleBackendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        _Handler.requests.clear()
        _Handler.fail_models.clear()
        self.tmp = TmpCase()
        self.cassettes = CassetteStore(self.tmp.sub("cassettes"), mode="record")
        self.client = LLMClient(
            backend=OpenAIBackend(base_url=self.base_url, api_key="test-key"),
            cassettes=self.cassettes,
            model="test-model",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_request_and_usage_are_parsed(self) -> None:
        tools = [{"type": "function", "function": {"name": "search_customer"}}]
        response = self.client.chat(
            [{"role": "user", "content": "hello"}],
            tools=tools,
            temperature=0.2,
            max_tokens=50,
        )
        self.assertIn("final", response.text)
        self.assertEqual(response.usage_source, "provider")
        self.assertEqual(response.in_tokens, 12)
        self.assertEqual(response.out_tokens, 7)
        self.assertGreater(response.cost_usd, 0)

        request = _Handler.requests[0]
        self.assertEqual(request["path"], "/chat/completions")
        self.assertEqual(request["body"]["model"], "test-model")
        self.assertEqual(request["body"]["temperature"], 0.2)
        self.assertEqual(request["body"]["max_tokens"], 50)
        self.assertEqual(request["body"]["tools"][0]["type"], "function")
        self.assertEqual(
            request["body"]["tools"][0]["function"]["name"], "search_customer"
        )
        self.assertEqual(request["headers"].get("Authorization"), "Bearer test-key")

    def test_native_tool_calls_are_converted(self) -> None:
        client = LLMClient(
            backend=OpenAIBackend(base_url=self.base_url, api_key="test-key"),
            cassettes=self.cassettes,
            model="tool-model",
        )
        response = client.chat([{"role": "user", "content": "where is O3001"}])
        payload = json.loads(response.text)
        self.assertEqual(payload["action"], "get_order")
        self.assertEqual(payload["args"], {"order_id": "O3001"})
        self.assertEqual(response.finish_reason, "tool_calls")

    def test_upstream_error_is_raised(self) -> None:
        _Handler.fail_models.add("boom-model")
        client = LLMClient(
            backend=OpenAIBackend(base_url=self.base_url, api_key="test-key"),
            cassettes=self.cassettes,
            model="boom-model",
        )
        with self.assertRaises(Exception):
            client.chat([{"role": "user", "content": "hi"}])

    def test_replay_serves_cache_without_http(self) -> None:
        first = self.client.chat([{"role": "user", "content": "cached"}])
        replay = LLMClient(
            backend=OpenAIBackend(base_url="http://127.0.0.1:1", api_key="unused"),
            cassettes=CassetteStore(self.tmp.sub("cassettes"), mode="replay"),
            model="test-model",
        )
        second = replay.chat([{"role": "user", "content": "cached"}])
        self.assertEqual(first.text, second.text)
        self.assertTrue(second.raw.get("replayed"))
        self.assertEqual(len(_Handler.requests), 1, "replay must not hit the network")


if __name__ == "__main__":
    unittest.main()
