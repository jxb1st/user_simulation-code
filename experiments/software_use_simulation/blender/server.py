"""The command server inside the Blender GUI (design Part 1): JSON lines over a local TCP socket, executed from a bpy.app.timers
callback on the main thread; a `tick` runs the due UI step, lets the window redraw, captures the framebuffer and returns the frame
path and the scene graph. Start:
    blender --factory-startup -noaudio --window-geometry 0 0 1920 1080 assets/blank_layout.blend --python blender/server.py -- --port P --out DIR --fb FB
Commands: hello · reset {file} · issue {action, steps} · tick · state · save {path} · quit."""
import json
import os
import queue
import socket
import sys
import threading
import time
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import state as state_mod                         # noqa: E402
from execute import Executor, StepError           # noqa: E402

TICK_S = 1.2
CAPTURE_DELAY_S = 0.25                            # one redraw happens between two timer callbacks; this is the margin


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = {"port": 5555, "out": "/tmp/swsim", "fb": None}
    i = 0
    while i < len(argv):
        k = argv[i].lstrip("-")
        out[k] = argv[i + 1]
        i += 2
    out["port"] = int(out["port"])
    return out


def undo_push(message):
    """Operators called from Python push no undo step unless asked; one per change keeps `undo` meaningful."""
    try:
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            bpy.ops.ed.undo_push(message=message)
    except Exception as e:
        print("undo push failed:", e, flush=True)


def reset_window():
    """Every program starts from the same window: the Layout workspace, solid shading, the object tab; file browsers hidden."""
    win = bpy.context.window_manager.windows[0]
    if "Layout" in bpy.data.workspaces:
        win.workspace = bpy.data.workspaces["Layout"]
    for area in win.screen.areas:                               # the Layout screen only: the Shading workspace keeps its material preview
        if area.type == "VIEW_3D":
            area.spaces.active.shading.type = "SOLID"
        elif area.type == "PROPERTIES":
            try:
                area.spaces.active.context = "OBJECT"
            except TypeError:
                pass
    hide_file_browsers()


def hide_file_browsers():
    """The factory Shading workspace carries a File Browser that lists the home directory: a cluster path on every frame. It becomes an
    Image Editor (what a fresh user sees is the workspace, not our paths)."""
    n = 0
    for ws in bpy.data.workspaces:
        for screen in ws.screens:
            for area in screen.areas:
                if area.type == "FILE_BROWSER":
                    try:
                        area.type = "IMAGE_EDITOR"
                        n += 1
                    except Exception as e:                   # an inactive screen may refuse; the next reset tries again
                        print("file browser not retyped:", ws.name, e, flush=True)
    return n


class Server:
    def __init__(self, port, out_dir, fb):
        self.port, self.out_dir, self.fb = port, out_dir, fb
        os.makedirs(out_dir, exist_ok=True)
        self.log = open(os.path.join(out_dir, "server.log"), "a", buffering=1)
        self.inbox = queue.Queue()
        self.conn = None
        self.ex = Executor(fb, out_dir)
        self.reset_state(os.path.join(out_dir, "frames"))
        self.pending = None                       # a tick waiting for its capture: (t_due, done list)
        threading.Thread(target=self.listen, daemon=True).start()
        bpy.app.timers.register(self.pump, first_interval=0.5, persistent=True)
        self.say(f"server on 127.0.0.1:{port}; blender {bpy.app.version_string}; fb {fb}")

    def reset_state(self, frames_dir):
        self.frames_dir = frames_dir
        os.makedirs(frames_dir, exist_ok=True)
        self.tick = 0
        self.queue = []                           # [{"action", "index", "step", "left"}]
        self.results = []

    def say(self, *a):
        s = time.strftime("%H:%M:%S") + " " + " ".join(str(x) for x in a)
        print(s, flush=True)
        self.log.write(s + "\n")

    # ---- socket
    def listen(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", self.port))
        srv.listen(1)
        while True:
            conn, _ = srv.accept()
            self.conn = conn
            f = conn.makefile("rb")
            for line in f:
                try:
                    self.inbox.put(json.loads(line))
                except json.JSONDecodeError as e:
                    self.inbox.put({"cmd": "_bad", "error": str(e)})
            self.conn = None

    def reply(self, obj):
        data = (json.dumps(obj) + "\n").encode()
        try:
            self.conn.sendall(data)
        except Exception as e:                    # the client went away
            self.say("reply failed:", e)

    # ---- the main-thread pump
    def pump(self):
        try:
            if self.pending is not None:
                if time.time() >= self.pending[0]:
                    self.finish_tick(self.pending[1])
                    self.pending = None
                return 0.05
            try:
                req = self.inbox.get_nowait()
            except queue.Empty:
                return 0.05
            cmd = req.get("cmd")
            if cmd == "tick":
                done = self.advance()
                for a in bpy.context.window_manager.windows[0].screen.areas:
                    a.tag_redraw()
                self.pending = (time.time() + CAPTURE_DELAY_S, done)
                return 0.05
            if cmd == "reset":
                resp = self.handle(req)
                if resp.get("ok"):
                    self.pending = (time.time() + CAPTURE_DELAY_S, None)          # frame_00000 after the new file has drawn
                    return 0.05
                self.reply(resp)
                return 0.05
            self.reply(self.handle(req))
            if cmd == "quit":
                bpy.ops.wm.quit_blender()
                return None
        except Exception as e:
            self.say("pump error:", traceback.format_exc())
            self.reply({"ok": False, "error": f"{type(e).__name__}: {e}"})
            self.pending = None
        return 0.05

    def handle(self, req):
        cmd = req.get("cmd")
        if cmd == "hello":
            w = bpy.context.window_manager.windows[0]
            return {"ok": True, "blender": bpy.app.version_string, "window": [w.width, w.height], "workspace": w.workspace.name,
                    "areas": [[a.type, a.x, a.y, a.width, a.height] for a in w.screen.areas]}
        if cmd == "reset":
            path = req["file"]
            if not os.path.exists(path):
                return {"ok": False, "error": f"no such file {path}"}
            bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
            scene = bpy.context.scene
            if scene.render.engine not in {"BLENDER_EEVEE_NEXT", "CYCLES", "BLENDER_WORKBENCH"}:
                scene.render.engine = "BLENDER_EEVEE_NEXT"
            reset_window()
            self.reset_state(req.get("frames_dir") or os.path.join(self.out_dir, "frames"))
            self.ex = Executor(self.fb, self.frames_dir)
            self.ex.warp("viewport:center")
            for a in bpy.context.window_manager.windows[0].screen.areas:
                a.tag_redraw()
            g = state_mod.snapshot(0.0, self.ex.extra())
            self.say(f"reset {os.path.basename(path)}: {len(g['nodes'])} nodes")
            return {"ok": True, "graph": g, "tick": 0}
        if cmd == "issue":
            steps = req["steps"]
            if not isinstance(steps, list) or not steps:
                return {"ok": False, "error": "issue needs a non-empty list of steps"}
            for i, s in enumerate(steps):
                self.queue.append({"action": req.get("action"), "index": i, "step": s, "left": int(s.get("ticks", 1))})
            return {"ok": True, "ticks": sum(int(s.get("ticks", 1)) for s in steps), "queue": len(self.queue)}
        if cmd == "state":
            return {"ok": True, "graph": state_mod.snapshot(self.tick * TICK_S, self.ex.extra()), "tick": self.tick}
        if cmd == "save":
            bpy.ops.wm.save_as_mainfile(filepath=req["path"], copy=True)
            return {"ok": True, "path": req["path"]}
        if cmd == "quit":
            self.say("quit")
            return {"ok": True}
        if cmd == "_bad":
            return {"ok": False, "error": f"bad json: {req.get('error')}"}
        return {"ok": False, "error": f"unknown command {cmd!r}"}

    def advance(self):
        """Run the due step of this tick; returns the step results that completed (or failed) in it."""
        done = []
        if self.queue:
            item = self.queue[0]
            step = item["step"]
            try:
                fb = self.ex.run(step)
                if step["kind"] in ("op", "set", "mode", "sculpt"):
                    undo_push(f"{step['kind']} {step.get('name')}")
                item["left"] -= 1
                if item["left"] <= 0:
                    self.queue.pop(0)
                    done.append({"action": item["action"], "index": item["index"], "ok": True, "feedback": fb, "step": step})
            except Exception as e:
                reason = str(e) if isinstance(e, StepError) else f"{type(e).__name__}: {e}"
                self.say(f"step failed: {step} -> {reason}")
                self.queue = [q for q in self.queue if q["action"] != item["action"]]        # the rest of that action is dropped
                done.append({"action": item["action"], "index": item["index"], "ok": False, "error": reason, "step": step})
        self.tick += 1
        return done

    def finish_tick(self, done):
        if done is None:                                                            # the reset's capture: tick 0
            path = os.path.join(self.frames_dir, "frame_00000.png")
            try:
                self.ex.capture(path)
            except Exception as e:
                self.say("capture failed:", e)
                path = None
            self.reply({"ok": True, "graph": state_mod.snapshot(0.0, self.ex.extra()), "tick": 0, "frame": path})
            return
        t = self.tick * TICK_S
        path = os.path.join(self.frames_dir, f"frame_{self.tick:05d}.png")
        try:
            mean = self.ex.capture(path)
        except Exception as e:
            self.say("capture failed:", e)
            path, mean = None, None
        g = state_mod.snapshot(t, self.ex.extra())
        running = None
        if self.queue:
            q = self.queue[0]
            running = {"action": q["action"], "index": q["index"], "ticks_left": q["left"], "kind": q["step"]["kind"]}
        self.reply({"ok": True, "tick": self.tick, "t": round(t, 4), "frame": path, "mean": mean, "graph": g, "running": running, "done": done,
                    "queue": sum(q["left"] for q in self.queue)})


if __name__ == "__main__":
    A = _args()
    bpy.context.preferences.view.show_splash = False
    SERVER = Server(A["port"], A["out"], A["fb"])
