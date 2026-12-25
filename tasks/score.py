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


def merge_no_comm(tar_bytes, owners):
    """Merge separate workspaces: take each module's files from its owner."""
    out = io.BytesIO()
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as src, tarfile.open(fileobj=out, mode="w:gz") as dst:
        for m in src.getmembers():
            parts = m.name.removeprefix("./").split("/")
            if len(parts) == 4 and parts[1] == "src" and m.isfile() and owners.get(parts[2]) == parts[0]:
                m2 = tarfile.TarInfo("team/" + "/".join(parts[1:]))
                m2.size, m2.mode = m.size, 0o644
                dst.addfile(m2, src.extractfile(m))
    return out.getvalue()


def _run(project, tar_bytes, order_seed):
    root = "/work/team"
    jobs = []
    for f in project.fns.values():
        pr = project.fns[f.producer] if f.producer else None
        jobs.append({"name": f.name, "kind": f.kind, "path": f"{root}/{f.path}", "root": root, "cpu": CPU_SECONDS,
                     "producer": [f"{root}/{pr.path}", pr.name] if pr else None, "inputs": [a for a, _ in f.tests]})
    random.Random(order_seed).shuffle(jobs)
    q = {"tar": base64.b64encode(tar_bytes).decode(), "jobs": jobs, "wall": WALL_SECONDS}
    p = subprocess.run(docker_args() + ["-e", "PYTHONHASHSEED=0", ensure_image(), "python3", "/opt/score_worker.py"],
                       input=json.dumps(q).encode() + b"\n", capture_output=True)
    if p.returncode:
        raise SandboxError("scorer: " + p.stderr.decode()[-500:])
    return json.loads(p.stdout)


def files_in(tar_bytes):
    with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as t:
        return {m.name.removeprefix("./").removeprefix("team/") for m in t.getmembers() if m.isfile()}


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
        s = out[f.name]
        if s["pass"]:
            s["why"] = "pass"
        elif not s["written"]:
            s["why"] = "not written"
        elif f.kind != "consumer":
            s["why"] = "wrong"
        elif not out[f.producer]["written"]:
            s["why"] = "producer missing"
        elif not out[f.producer]["pass"]:
            s["why"] = "producer wrong"
        elif not s["load"] and not s["read_ok"]:
            s["why"] = "handover mismatch"   # both halves run, producer is right, consumer misreads the handover
        else:
            s["why"] = "wrong"
    return out


def score(project, tar_bytes):
    """Score twice in different orders. Returns Y, per-function detail, and whether both agree."""
    present = files_in(tar_bytes)
    a = _grade(project, _run(project, tar_bytes, 1), present)
    b = _grade(project, _run(project, tar_bytes, 2), present)
    unstable = sorted(n for n in a if a[n]["pass"] != b[n]["pass"])
    why = {}
    for s in a.values():
        why[s["why"]] = why.get(s["why"], 0) + 1
    return {"Y": sum(s["pass"] for s in a.values()), "Y2": sum(s["pass"] for s in b.values()),
            "unstable": unstable, "why": why, "functions": a}


def make_tar(files, uid=1000):
    """Workspace tar from {path: text}; used by tests."""
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for p, s in files.items():
            ti = tarfile.TarInfo("team/" + p)
            data = s.encode()
            ti.size, ti.uid, ti.mode = len(data), uid, 0o644
            t.addfile(ti, io.BytesIO(data))
    return b.getvalue()
