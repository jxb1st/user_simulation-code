"""The engine's side of the socket: JSON lines to blender/server.py."""
import json
import socket
import time


class ServerError(RuntimeError):
    """The server answered ok: false; the message is its reason."""


class BlenderClient:
    def __init__(self, host="127.0.0.1", port=5555, timeout=180.0, connect_wait_s=120.0, alive=None):
        """Connects, retrying for connect_wait_s; `alive()` (the launcher's process check) aborts the wait as soon as the server died."""
        t0 = time.time()
        last = None
        while True:
            try:
                self.sock = socket.create_connection((host, port), timeout=timeout)
                break
            except OSError as e:
                last = e
                if alive is not None and not alive():
                    raise OSError(f"the server process died before listening on {host}:{port}") from None
                if time.time() - t0 > connect_wait_s:
                    raise OSError(f"no server at {host}:{port} after {connect_wait_s:.0f} s: {last}") from None
                time.sleep(0.5)
        self.sock.settimeout(timeout)
        self.f = self.sock.makefile("rwb")

    def call(self, cmd, **kw):
        self.f.write((json.dumps({"cmd": cmd, **kw}) + "\n").encode())
        self.f.flush()
        line = self.f.readline()
        if not line:
            raise ServerError(f"{cmd}: the server closed the connection")
        resp = json.loads(line)
        if not resp.get("ok", False):
            raise ServerError(f"{cmd}: {resp.get('error', 'no reason given')}")
        return resp

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass
