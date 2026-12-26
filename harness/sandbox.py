"""One container per run: no network, no keys, read-only system, CPU and memory limits."""
import base64
import hashlib
import json
import subprocess
import threading
import uuid
from pathlib import Path

IMAGE_DIR = Path(__file__).parent / "image"
UID0 = 1000


def image_tag():
    h = hashlib.sha256()
    for f in sorted(IMAGE_DIR.iterdir()):
        if not f.name.startswith("._"):
            h.update(f.read_bytes())
    return f"mra-sandbox:{h.hexdigest()[:12]}"


_built = set()
_lock = threading.Lock()


def ensure_image():
    tag = image_tag()
    with _lock:
        if tag not in _built:
            if subprocess.run(["docker", "image", "inspect", tag], capture_output=True).returncode:
                # send only the three files, so nothing else can end up in the image
                import io, tarfile
                b = io.BytesIO()
                with tarfile.open(fileobj=b, mode="w") as t:
                    for n in ("Dockerfile", "helper.py", "score_worker.py"):
                        data = (IMAGE_DIR / n).read_bytes()
                        ti = tarfile.TarInfo(n)
                        ti.size = len(data)
                        t.addfile(ti, io.BytesIO(data))
                p = subprocess.run(["docker", "build", "-q", "-t", tag, "-"], input=b.getvalue(), capture_output=True)
                if p.returncode:
                    raise SandboxError(p.stderr.decode()[-500:])
            _built.add(tag)
    return tag


def docker_args(memory="512m", tmpfs="128m", inodes=100_000):
    a = ["docker", "run", "-i", "--rm", "--name", f"mra-{uuid.uuid4().hex[:12]}", "--label", "mra=1",
         "--network", "none", "--read-only", "--cpus", "2", "--memory", memory, "--memory-swap", memory,
         "--pids-limit", "128", "--security-opt", "no-new-privileges", "--cap-drop", "ALL"]
    for c in ("SETUID", "SETGID", "KILL", "CHOWN", "DAC_OVERRIDE", "FOWNER"):
        a += ["--cap-add", c]  # for the root helper only; agent code runs without any
    return a + ["--tmpfs", f"/work:size={tmpfs},mode=755,nr_inodes={inodes}", "--tmpfs", "/run:size=16m,mode=700",
                "--shm-size", "1m"]


class SandboxError(RuntimeError):
    """Infrastructure failure, never the agent's fault."""


class Sandbox:
    TIMEOUT = 180   # nothing legitimate takes this long

    def __init__(self, agents=1):
        # disk space and file count grow with the team, so that every agent has the same room
        args = docker_args(tmpfs=f"{32 + 2 * agents}m", inodes=20_000 + 2_000 * agents) + [ensure_image()]
        self.name = args[args.index("--name") + 1]
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.lock = threading.Lock()
        self.call(op="ping")

    def _exchange(self, q, send=None, receive=False):
        timer = threading.Timer(self.TIMEOUT, lambda: (self.p.kill(), subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)))
        timer.start()
        try:
            with self.lock:
                self.p.stdin.write(json.dumps(q).encode() + b"\n")
                if send is not None:
                    for i in range(0, len(send), 300_000):
                        self.p.stdin.write(base64.b64encode(send[i:i + 300_000]) + b"\n")
                    self.p.stdin.write(b"\n")
                self.p.stdin.flush()
                data = b""
                if receive:
                    parts = []
                    while (line := self.p.stdout.readline().strip()):
                        parts.append(base64.b64decode(line))
                    data = b"".join(parts)
                line = self.p.stdout.readline()
        except (BrokenPipeError, ValueError) as e:
            raise SandboxError(f"container gone: {e}") from e
        finally:
            timer.cancel()
        if not line:
            raise SandboxError("container gone: " + self.p.stderr.read().decode()[-300:])
        r = json.loads(line)
        if not r["ok"] and str(r["v"]).startswith("helper "):
            raise SandboxError(r["v"])
        return r, data

    def call(self, **q):
        return self._exchange(q)[0]

    def save(self):
        return self._exchange({"op": "save"}, receive=True)[1]

    def load(self, tar):
        self._exchange({"op": "load"}, send=tar)

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(20)
        except Exception:
            subprocess.run(["docker", "rm", "-f", self.name], capture_output=True)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
