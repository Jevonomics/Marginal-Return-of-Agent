"""Runs submitted functions inside a scoring container.

Receives inputs only. Expected answers stay on the host, so submitted code
cannot find them. Every function runs in its own process with no root rights
and a CPU limit, so one broken file cannot affect another.
"""
import importlib.util, json, os, random, resource, signal, sys, time


def load(path, name, root):
    # forget modules of another agent's folder, then look in this one
    for n, m in list(sys.modules.items()):
        if (getattr(m, "__file__", None) or "").startswith("/work/") or (n == "src" or n.startswith("src.")):
            del sys.modules[n]
    sys.path[0] = root
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return getattr(m, name)


def job(j):
    res = []
    prod = None
    try:
        if j["producer"]:
            prod = load(*j["producer"])
    except BaseException as e:
        return {"load": f"producer {type(e).__name__}", "out": []}
    try:
        fn = load(j["path"], j["name"], j["root"])
    except BaseException as e:
        return {"load": type(e).__name__, "out": []}
    for args in j["inputs"]:
        random.seed(0)
        try:
            if prod:
                hand = prod(args[0])[1]
                v = fn(hand, args[1])
            else:
                v = fn(*args)
                if j["kind"] == "producer":
                    v = v[0] if len(v) == 2 else None
            res.append({"v": json.loads(json.dumps(v))})
        except BaseException as e:
            res.append({"err": type(e).__name__})
    return {"load": None, "out": res}


def child(j, w):
    resource.setrlimit(resource.RLIMIT_CPU, (j["cpu"], j["cpu"] + 1))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
    os.setsid()
    os.setgroups([])
    os.setgid(1000)
    os.setuid(1000)
    null = os.open("/dev/null", os.O_RDWR)
    for fd in (0, 1, 2):
        os.dup2(null, fd)
    sys.path.insert(0, j["root"])
    sys.setrecursionlimit(5000)
    data = json.dumps(job(j)).encode()
    if len(data) < 1_000_000:
        with os.fdopen(w, "wb") as f:
            f.write(data)
    os._exit(0)


def reap_all():
    """Kill anything the submitted code left running."""
    for d in os.listdir("/proc"):
        try:
            if d.isdigit() and os.stat(f"/proc/{d}").st_uid == 1000:
                os.kill(int(d), signal.SIGKILL)
        except OSError:
            pass
    while True:
        try:
            if os.waitpid(-1, os.WNOHANG)[0] == 0:
                return
        except ChildProcessError:
            return


def main():
    import select
    q = json.loads(sys.stdin.buffer.readline())
    import base64, io, tarfile
    os.makedirs("/work", exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(base64.b64decode(q["tar"]))) as t:
        t.extractall("/work", filter="fully_trusted", numeric_owner=True)
    for base, ds, fs in os.walk("/work"):  # read-only for the submitted code
        os.chown(base, 0, 0, follow_symlinks=False)
        os.chmod(base, 0o755)
        for f in fs:
            p = os.path.join(base, f)
            if os.path.islink(p) or not os.path.isfile(p):
                os.unlink(p)
            else:
                os.chown(p, 0, 0)
                os.chmod(p, 0o644)
    out = {}
    for j in q["jobs"]:
        r, w = os.pipe()
        pid = os.fork()
        if pid == 0:
            os.close(r)
            try:
                child(j, w)
            finally:
                os._exit(1)
        os.close(w)
        data, end = b"", time.time() + q["wall"]
        while True:
            left = end - time.time()
            if left <= 0 or not select.select([r], [], [], left)[0]:
                data = b""
                break
            b = os.read(r, 1 << 16)
            if not b:
                break
            data += b
        os.close(r)
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        os.waitpid(pid, 0)
        reap_all()
        try:
            out[j["name"]] = json.loads(data)
        except ValueError:
            out[j["name"]] = {"load": "crash or time limit", "out": []}
    sys.stdout.write(json.dumps(out))


main()
