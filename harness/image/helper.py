"""Runs as root inside the container and serves JSON requests on stdin.

Every operation on agent files, and all agent code, runs in a forked child that
has given up root. The host never touches agent files directly, so links or odd
names planted by an agent cannot reach host files. When stdin closes (the
harness finished or was killed) the helper exits and the container disappears.
"""
import base64, io, json, os, resource, shutil, signal, subprocess, sys, tarfile, time

ROOT = "/work"


def demote(uid):
    os.setgroups([])
    os.setgid(uid)
    os.setuid(uid)


def as_user(uid, fn):
    """Run fn in a child without root; return its JSON-able result."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        try:
            os.close(r)
            demote(uid)
            try:
                out = {"ok": True, "v": fn()}
            except Exception as e:
                out = {"ok": False, "v": f"{type(e).__name__}: {e}"}
            with os.fdopen(w, "wb") as f:
                f.write(json.dumps(out).encode())
        finally:
            os._exit(0)
    os.close(w)
    with os.fdopen(r, "rb") as f:
        data = f.read()
    os.waitpid(pid, 0)
    return json.loads(data) if data else {"ok": False, "v": "failed"}


def resolve(ws, path):
    base = os.path.join(ROOT, ws)
    p = os.path.normpath(os.path.join(base, path))
    if p != base and not p.startswith(base + "/"):
        raise ValueError("path is outside the project")
    return p


def read(ws, path, offset, limit):
    with open(resolve(ws, path), "rb") as f:
        text = f.read(4_000_000).decode("utf-8", "replace")
    return {"text": text[offset:offset + limit], "size": len(text)}


def write(ws, path, content):
    p = resolve(ws, path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = f"{p}.tmp{os.getpid()}"
    with open(tmp, "w") as f:
        f.write(content)
    os.replace(tmp, p)
    return len(content)


def kill_user(uid):
    """No process of this user survives a command."""
    for _ in range(20):
        alive = False
        for d in os.listdir("/proc"):
            if d.isdigit():
                try:
                    if os.stat(f"/proc/{d}").st_uid == uid:
                        state = open(f"/proc/{d}/stat").read().rsplit(")", 1)[1].split()[0]
                        if state != "Z":
                            os.kill(int(d), signal.SIGKILL)
                            alive = True
                except OSError:
                    pass
        while True:  # we are pid 1: reap orphans
            try:
                if os.waitpid(-1, os.WNOHANG)[0] == 0:
                    break
            except ChildProcessError:
                break
        if not alive:
            return
        time.sleep(0.01)


def limits(uid, cpu):
    def f():
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
        resource.setrlimit(resource.RLIMIT_FSIZE, (5_000_000, 5_000_000))
        resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        os.setsid()
        demote(uid)
    return f


def run(uid, ws, cmd, cpu, wall, limit):
    d = os.path.join(ROOT, ws)
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": f"{d}/scratch", "TMPDIR": f"{d}/scratch", "LANG": "C.UTF-8",
           "PYTHONHASHSEED": "0", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": d}
    with open("/run/out", "w+b") as f:
        p = subprocess.Popen(["/bin/sh", "-c", cmd], cwd=d, env=env, stdin=subprocess.DEVNULL,
                             stdout=f, stderr=subprocess.STDOUT, preexec_fn=limits(uid, cpu))
        try:
            code = p.wait(wall)
        except subprocess.TimeoutExpired:
            code = "timeout"
        if p.poll() is None:
            p.kill()
            p.wait()
        kill_user(uid)
        f.flush()
        size = f.seek(0, 2)
        f.seek(0)
        head = f.read(limit).decode("utf-8", "replace")
    return {"code": code, "text": head, "size": size}


def handle(q):
    op = q["op"]
    if op == "ping":
        return {"ok": True, "v": "pong"}
    if op == "setup":  # {ws: {"uid": n, "files": {...}}}
        for ws, s in q["spaces"].items():
            d = os.path.join(ROOT, ws)
            os.makedirs(os.path.join(d, "src"))
            for path, text in s["files"].items():
                p = os.path.join(d, path)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "w") as f:
                    f.write(text)
            # spec files stay owned by root: readable, not writable
            os.chmod(d, 0o750)
            os.chown(d, 0, s["uid"])
            os.chown(os.path.join(d, "src"), s["uid"], s["uid"])
            os.makedirs(os.path.join(d, "scratch"))
            os.chown(os.path.join(d, "scratch"), s["uid"], s["uid"])
        return {"ok": True, "v": None}
    if op == "read":
        return as_user(q["uid"], lambda: read(q["ws"], q["path"], q["offset"], q["limit"]))
    if op == "write":
        return as_user(q["uid"], lambda: write(q["ws"], q["path"], q["content"]))
    if op == "run":
        return {"ok": True, "v": run(q["uid"], q["ws"], q["cmd"], q["cpu"], q["wall"], q["limit"])}
    if op == "save":
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode="w:gz", compresslevel=1) as t:
            t.add(ROOT, arcname=".")
        return {"ok": True, "v": base64.b64encode(b.getvalue()).decode()}
    if op == "load":
        for e in os.scandir(ROOT):
            shutil.rmtree(e.path) if e.is_dir(follow_symlinks=False) else os.unlink(e.path)
        with tarfile.open(fileobj=io.BytesIO(base64.b64decode(q["tar"]))) as t:
            t.extractall(ROOT, filter="fully_trusted", numeric_owner=True)
        return {"ok": True, "v": None}
    return {"ok": False, "v": "unknown op"}


def main():
    out = os.fdopen(os.dup(1), "wb")
    for line in sys.stdin.buffer:
        try:
            res = handle(json.loads(line))
        except Exception as e:
            res = {"ok": False, "v": f"helper {type(e).__name__}: {e}"}
        out.write(json.dumps(res).encode() + b"\n")
        out.flush()


main()
