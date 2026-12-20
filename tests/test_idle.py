import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

import server


class IdleShutdown(unittest.IsolatedAsyncioTestCase):
    async def test_idle_exit_requires_matching_instance_and_no_workers(self):
        local = SimpleNamespace(should_exit=False)
        state = SimpleNamespace(local_server=local, instance_id="ours")
        request = SimpleNamespace(app=SimpleNamespace(state=state), headers={"X-FastRead-Idle": "other"})
        with self.assertRaises(HTTPException):
            await server.shutdown(request)
        self.assertFalse(local.should_exit)
        request.headers["X-FastRead-Idle"] = "ours"
        with patch.dict(server.TASK_RUNNERS, {"running": object()}):
            with self.assertRaises(HTTPException):
                await server.shutdown(request)
        self.assertFalse(local.should_exit)
        await server.shutdown(request)
        self.assertTrue(local.should_exit)
