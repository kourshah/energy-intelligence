"""Shared by the tests: a pretend AI service, so they are free and need no key."""

import json

import httpx
import openai
import pytest


@pytest.fixture
def make_client():
    """Make a client whose AI gives these replies, one after the other, and keep the requests."""

    def make(*replies):
        replies = list(replies)
        requests = []

        def reply(request):
            requests.append(json.loads(request.content))
            message = {"role": "assistant", "content": replies.pop(0)}
            return httpx.Response(200, json={
                "id": "r", "object": "chat.completion", "created": 0, "model": "test",
                "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
            })

        client = openai.OpenAI(
            api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(reply))
        )
        return client, requests

    return make
