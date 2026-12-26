"""Score a final workspace. Hidden answers never leave this process."""
import io
import json
import random
import subprocess
import base64
import tarfile

from harness.sandbox import SandboxError, docker_args, ensure_image

CPU_SECONDS, WALL_SECONDS = 5, 30


def norm(v):
    return json.loads(json.dumps(v))


def same(a, b):
    """Equal in value and type (True is not 1, 1.0 is not 1)."""
    return json.dumps(a) == json.dumps(b)


def slim(tar_bytes):
    """What scoring needs: regular files except the specification, at most 1 MB each and 48 MB in all, src/ first."""
    out, total = io.BytesIO(), 0
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as src, tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as dst:
        ms = [m for m in src.getmembers() if m.isfile() and m.size <= 1_000_000]
        for m in sorted(ms, key=lambda m: ("/src/" not in m.name, m.name)):
            name = m.name.removeprefix("./")
            if "/spec/" in name or name.count("/") < 1 or total + m.size > 48_000_000:
                continue
            total += m.size
            m2 = tarfile.TarInfo(name)
            m2.size, m2.mode = m.size, 0o644
            dst.addfile(m2, src.extractfile(m))
    return out.getvalue()


def _run(project, tar_bytes, order_seed, folder):
    root = {m: f"/work/{folder(m)}" for m in project.modules()}
    jobs = []
    for f in project.fns.values():
        pr = project.fns[f.producer] if f.producer else None
        jobs.append({"name": f.name, "kind": f.kind, "path": f"{root[f.module]}/{f.path}", "root": root[f.module], "cpu": CPU_SECONDS,
                     "producer": [f"{root[pr.module]}/{pr.path}", pr.name, root[pr.module]] if pr else None, "inputs": [a for a, _ in f.tests]})
    random.Random(order_seed).shuffle(jobs)
    q = {"tar": base64.b64encode(tar_bytes).decode(), "jobs": jobs, "wall": WALL_SECONDS}
    p = subprocess.run(docker_args() + ["-e", "PYTHONHASHSEED=0", ensure_image(), "python3", "/opt/score_worker.py"],
                       input=json.dumps(q).encode() + b"\n", capture_output=True)
    if p.returncode:
        raise SandboxError("scorer: " + p.stderr.decode()[-500:])
    return json.loads(p.stdout)


def files_in(tar_bytes):
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as t:
        return {m.name for m in t.getmembers()}


def _grade(project, raw, present):
    out = {}
    for f in project.fns.values():
        r = raw[f.name]
        oks = [("v" in o and same(o["v"], norm(e))) for o, (_, e) in zip(r["out"], f.tests)]
        errs = sorted({o["err"] for o in r["out"] if "err" in o})
        out[f.name] = {"pass": len(oks) == len(f.tests) and all(oks), "written": f.path in present,
                       "load": r["load"], "errors": errs, "right": sum(oks)}
        if f.kind == "consumer":  # second item of the answer needs only a correctly read handover
            out[f.name]["read_ok"] = any(isinstance(o.get("v"), list) and len(o["v"]) == 2 and same(o["v"][1], norm(e)[1])
                                         for o, (_, e) in zip(r["out"], f.tests))
    for f in project.fns.values():  # why did it fail?
        s, pr = out[f.name], out.get(f.producer)
        if s["pass"]:
            s["why"] = "pass"
        elif not s["written"]:
            s["why"] = "not written"
        elif pr and not pr["written"]:
            s["why"] = "producer missing"
        elif pr and not pr["pass"]:
            s["why"] = "producer wrong"
        elif s["load"] or (s["errors"] and s["right"] == 0 and not s.get("read_ok")):
            # For a consumer this is a format it cannot handle OR its own bug. The two cannot be told
            # apart, so compare the crash rate of consumers with that of functions without links.
            s["why"] = "crash"
        elif pr and not s["read_ok"]:
            s["why"] = "handover misread"   # producer right, consumer runs, but size and extra come out wrong
        else:
            s["why"] = "wrong"
    return out


def score(project, tar_bytes, owner=None):
    """Score twice in different orders. Returns Y, per-function detail, and whether both agree.

    owner: {module: folder} for teams without communication. Each function then runs in the
    folder of the agent it was assigned to; a consumer gets the handover of the other agent's producer.
    """
    folder = (lambda m: owner[m]) if owner else (lambda m: "team")
    tar_bytes = slim(tar_bytes)
    names = files_in(tar_bytes)
    present = {f.path for f in project.fns.values() if f"{folder(f.module)}/{f.path}" in names}
    a = _grade(project, _run(project, tar_bytes, 1, folder), present)
    b = _grade(project, _run(project, tar_bytes, 2, folder), present)
    unstable = sorted(n for n in a if a[n]["pass"] != b[n]["pass"])
    why = {}
    for s in a.values():
        why[s["why"]] = why.get(s["why"], 0) + 1
    return {"Y": sum(s["pass"] for s in a.values()), "Y2": sum(s["pass"] for s in b.values()),
            "unstable": unstable, "why": why, "functions": a}


def make_tar(files, uid=1000, folder="team"):
    """Workspace tar from {path: text}; used by tests."""
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for p, s in files.items():
            ti = tarfile.TarInfo(f"{folder}/{p}")
            data = s.encode()
            ti.size, ti.uid, ti.mode = len(data), uid, 0o644
            t.addfile(ti, io.BytesIO(data))
    return b.getvalue()
