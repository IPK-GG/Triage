import unittest

from evalharness.cassette import CassetteMiss, CassetteStore, request_key, strip_volatile


class CassetteTest(unittest.TestCase):
    def test_key_ignores_volatile_fields(self):
        base = {
            "model": "m",
            "messages": [{"role": "user", "content": "hi", "timestamp": "2026-01-01"}],
            "tools": [],
            "temperature": 0.0,
            "seed": 0,
            "max_tokens": 100,
        }
        other = {
            "model": "m",
            "messages": [
                {"role": "user", "content": "hi", "timestamp": "2026-12-31", "request_id": "x"}
            ],
            "tools": [],
            "temperature": 0.0,
            "seed": 0,
            "max_tokens": 100,
        }
        self.assertEqual(request_key(base), request_key(other))

    def test_key_changes_with_content(self):
        base = {"model": "m", "messages": [{"role": "user", "content": "hi"}], "temperature": 0.0}
        changed = {"model": "m", "messages": [{"role": "user", "content": "hoi"}], "temperature": 0.0}
        self.assertNotEqual(request_key(base), request_key(changed))

    def test_strip_volatile_nested(self):
        payload = {"a": [{"id": "1", "x": 2}], "created_at": "now"}
        self.assertEqual(strip_volatile(payload), {"a": [{"x": 2}]})

    def test_record_then_replay(self):
        from tests.support import TmpCase

        tmp = TmpCase()
        try:
            store = CassetteStore(tmp.sub("c"), mode="record")
            response, replayed = store.get_or_call("k1", {"model": "m"}, lambda: {"text": "hello"})
            self.assertFalse(replayed)
            self.assertEqual(response["text"], "hello")

            replay = CassetteStore(tmp.sub("c"), mode="replay")
            response, replayed = replay.get_or_call("k1", {"model": "m"}, lambda: {"text": "other"})
            self.assertTrue(replayed)
            self.assertEqual(response["text"], "hello")
        finally:
            tmp.cleanup()

    def test_replay_miss_raises(self):
        from tests.support import TmpCase

        tmp = TmpCase()
        try:
            store = CassetteStore(tmp.sub("c"), mode="replay")
            with self.assertRaises(CassetteMiss):
                store.get_or_call("missing", {"model": "m"}, lambda: {"text": "x"})
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
