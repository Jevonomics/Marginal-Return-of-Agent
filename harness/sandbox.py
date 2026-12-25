"""One container per run: no network, no keys, read-only system, CPU and memory limits."""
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


def docker_args(memory="512m", tmpfs="128m"):
    a = ["docker", "run", "-i", "--rm", "--name", f"mra-{uuid.uuid4().hex[:12]}", "--label", "mra=1",
         "--network", "none", "--read-only", "--cpus", "2", "--memory", memory, "--memory-swap", memory,
         "--pids-limit", "128", "--security-opt", "no-new-privileges", "--cap-drop", "ALL"]
    for c in ("SETUID", "SETGID", "KILL", "CHOWN", "DAC_OVERRIDE", "FOWNER"):
        a += ["--cap-add", c]  # for the root helper only; agent code runs without any
    return a + ["--tmpfs", f"/work:size={tmpfs},mode=755,nr_inodes=60000", "--tmpfs", "/run:size=16m,mode=700",
                "--shm-size", "1m"]


class SandboxError(RuntimeError):
    """Infrastructure failure, never the agent's fault."""


class Sandbox:
    def __init__(self):
        args = docker_args() + [ensure_image()]
        self.name = args[args.index("--name") + 1]
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.lock = threading.Lock()
        self.call(op="ping")

    def call(self, **q):
        with self.lock:
            try:
                self.p.stdin.write(json.dumps(q).encode() + b"\n")
                self.p.stdin.flush()
                line = self.p.stdout.readline()
            except (BrokenPipeError, ValueError) as e:
                raise SandboxError(f"container gone: {e}") from e
        if not line:
            raise SandboxError("container gone: " + self.p.stderr.read().decode()[-300:])
        r = json.loads(line)
        if not r["ok"] and str(r["v"]).startswith("helper "):
            raise SandboxError(r["v"])
        return r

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
