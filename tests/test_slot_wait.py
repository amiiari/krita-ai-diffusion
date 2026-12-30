"""A Klein edit waits while a forge link slot is generating (ComfyClient._wait_for_slots)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from ai_diffusion import eventloop
from ai_diffusion.backend import comfy_client
from ai_diffusion.backend.api import WorkflowInput, WorkflowKind
from ai_diffusion.backend.comfy_client import ComfyClient, JobInfo

from .conftest import qtapp


@pytest.fixture
def broker(tmp_path, monkeypatch):
    replies, asked = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            blob = json.dumps(replies.pop(0) if len(replies) > 1 else replies[0]).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)

        def log_message(self, *a):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    token = tmp_path / ".token"
    token.write_text("t")
    monkeypatch.setattr(comfy_client, "forge_link_url", f"http://127.0.0.1:{httpd.server_port}")
    monkeypatch.setattr(comfy_client, "forge_link_token", token)
    yield replies, asked
    httpd.shutdown()


def waiting(url="http://127.0.0.1:7861"):
    client = ComfyClient(url)
    job = JobInfo.create(WorkflowInput(WorkflowKind.generate))
    client._waiting_job.set(job)
    return client, job


@qtapp
async def test_waits_until_granted(broker):
    replies, asked = broker
    replies += [{"granted": False, "holder": "1"}, {"granted": True, "holder": None}]
    client, job = waiting()
    await client._wait_for_slots(job)
    assert len(asked) == 2 and asked[0]["auth"] == "t"
    assert client._waiting_job.peek() is job


@qtapp
async def test_cancel_ends_the_wait(broker):
    replies, asked = broker
    replies.append({"granted": False, "holder": "1"})
    client, job = waiting()
    eventloop._loop.call_later(1.5, client._waiting_job.clear)
    await client._wait_for_slots(job)
    assert client._waiting_job.peek() is None and len(asked) >= 1


@qtapp
async def test_gives_up_waiting(broker, monkeypatch):
    replies, asked = broker
    replies.append({"granted": False, "holder": "1"})
    monkeypatch.setattr(comfy_client, "forge_link_max_wait", 0.5)
    client, job = waiting()
    await client._wait_for_slots(job)
    assert client._waiting_job.peek() is job and len(asked) == 2


@qtapp
async def test_no_broker_goes_ahead(broker, monkeypatch):
    monkeypatch.setattr(comfy_client, "forge_link_url", "http://127.0.0.1:1")
    client, job = waiting()
    await client._wait_for_slots(job)


@qtapp
async def test_remote_server_is_not_gated(broker):
    _, asked = broker
    client, job = waiting("http://10.0.0.5:7861")
    await client._wait_for_slots(job)
    assert not asked
