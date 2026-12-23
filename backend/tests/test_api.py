import asyncio
import json

import pytest
from fastapi.testclient import TestClient

import main


def test_app_imports_and_answers_without_keys():
    # no context manager, so the startup hook does not run
    client = TestClient(main.app)
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/presignals").json() == []


def test_startup_explains_a_missing_key():
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        asyncio.run(main.startup())


def test_every_client_gets_every_brief_once():
    async def run():
        main.brief_history.append({"signal_id": "old"})
        streams = [(await main.stream_briefs()).body_iterator for _ in range(2)]
        first = [json.loads((await anext(s))[6:])["signal_id"] for s in streams]
        for queue in main.subscribers:
            queue.put_nowait({"signal_id": "new"})
        second = [json.loads((await anext(s))[6:])["signal_id"] for s in streams]
        for s in streams:
            await s.aclose()
        return first, second

    try:
        assert asyncio.run(run()) == (["old", "old"], ["new", "new"])
        assert not main.subscribers
    finally:
        main.brief_history.clear()
