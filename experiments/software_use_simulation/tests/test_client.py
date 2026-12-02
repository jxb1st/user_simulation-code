"""Task 5b: the JSON-lines client against a fake socket server (the real server runs inside Blender; the smoke job covers it)."""
import json
import socket
import threading

import pytest

from swsim.client import BlenderClient, ServerError


def fake_server(handler):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def run():
        conn, _ = srv.accept()
        f = conn.makefile("rwb")
        for line in f:
            req = json.loads(line)
            resp = handler(req)
            f.write((json.dumps(resp) + "\n").encode()); f.flush()
            if req.get("cmd") == "quit":
                break
        conn.close(); srv.close()

    threading.Thread(target=run, daemon=True).start()
    return port


def test_call_round_trip():
    port = fake_server(lambda req: {"ok": True, "echo": req})
    c = BlenderClient("127.0.0.1", port, timeout=5)
    r = c.call("hello")
    assert r["ok"] and r["echo"] == {"cmd": "hello"}
    r = c.call("tick", n=3)
    assert r["echo"] == {"cmd": "tick", "n": 3}
    assert c.call("quit")["ok"]


def test_server_error_is_raised():
    port = fake_server(lambda req: {"ok": False, "error": "no such file"})
    c = BlenderClient("127.0.0.1", port, timeout=5)
    with pytest.raises(ServerError) as e:
        c.call("reset", file="x.blend")
    assert "no such file" in str(e.value)


def test_connect_waits_then_fails_fast():
    with pytest.raises(OSError):
        BlenderClient("127.0.0.1", 1, timeout=0.5, connect_wait_s=0.6)
