"""Gmail asks to slow down during a first sync. No network."""

import unittest
from unittest.mock import patch

import httpx

from app import services


class Limit(unittest.TestCase):
    def call(self, *replies, **headers):
        replies = list(replies)
        api = object.__new__(services.Gmail)
        api.client = httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(replies[0][0], json=replies.pop(0)[1], headers=headers)
            )
        )
        self.addCleanup(api.client.close)
        with patch.object(services.time, "sleep") as sleep:
            try:
                result = api("messages/a")
            except httpx.HTTPStatusError as exc:
                result = exc.response.status_code
            self.waited = [c.args[0] for c in sleep.call_args_list[1:]]  # the first is the pause
            return result, len(self.waited)

    def test_waits_only_when_told_to_slow_down(self):
        slow = (403, {"error": {"errors": [{"reason": "rateLimitExceeded"}]}})
        denied = (403, {"error": {"errors": [{"reason": "insufficientPermissions"}]}})
        self.assertEqual(self.call(slow, slow, (200, {"id": "a"})), ({"id": "a"}, 2))
        self.assertEqual(self.call(denied), (403, 0))
        self.assertEqual(self.call(*[(429, {})] * 4), (429, 3))

    def test_honours_the_wait_gmail_names(self):
        self.call((429, {}), (200, {}), **{"retry-after": "40"})
        self.assertEqual(self.waited, [40])

    def test_pauses_between_messages_only(self):
        api = object.__new__(services.Gmail)
        api.client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
        self.addCleanup(api.client.close)
        with patch.object(services.time, "sleep") as sleep:
            api("profile")
            self.assertEqual(sleep.call_count, 0)
            api("messages/a")
            api("messages/b")
        first, second = (c.args[0] for c in sleep.call_args_list)
        self.assertEqual(first, 0)
        self.assertAlmostEqual(second, services.PAUSE, 1)


if __name__ == "__main__":
    unittest.main()
