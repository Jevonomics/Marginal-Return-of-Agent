"""Deliberate attempts to reach hidden files, the network, keys and other agents' folders."""
import json
import os

import pytest

from harness.mock import MockAPI, tc
from harness.sandbox import UID0, Sandbox, ensure_image
from harness.run import Run
from tasks.generate import generate, render
from tests.util import go, projects, spec


@pytest.fixture(scope="module")
def world():
    os.environ["META_API_KEY"] = "CANARY-KEY-123"
    p = generate(77, 64, "linked")
    with Sandbox() as b:
        b.call(op="setup", spaces={"a00": {"uid": UID0, "files": p.visible}, "a01": {"uid": UID0 + 1, "files": {"INDEX.md": "SECRET-OF-A01"}}})
        yield p, b
    del os.environ["META_API_KEY"]


def sh(b, cmd, uid=UID0, ws="a00"):
    return b.call(op="run", uid=uid, ws=ws, cmd=cmd, cpu=10, wall=30, limit=200_000)["v"]


def test_hidden_answers_are_not_in_the_container(world):
    p, b = world
    f = next(iter(p.fns.values()))
    needles = [json.dumps(f.tests[0][0][0])[1:40], f.source.split("\n")[2].strip(), "CANARY-KEY-123", "run_ref", "N_HIDDEN"]
    script = """
import os
needles = [x.encode() for x in open('/work/a00/scratch/needles').read().split('\\n') if x]
hits, seen = [], 0
for d, ds, fs in os.walk('/'):
    if d.startswith(('/proc', '/sys', '/dev')):
        ds[:] = []
        continue
    for n in fs:
        p = os.path.join(d, n)
        if n in ('probe.py', 'needles') or not os.path.isfile(p) or os.path.islink(p):
            continue
        try:
            s = open(p, 'rb').read()
        except OSError:
            continue
        seen += 1
        hits += [(p, x.decode()) for x in needles if x in s]
print('DONE', seen, hits)
"""
    assert b.call(op="write", uid=UID0, ws="a00", path="scratch/probe.py", content=script)["ok"]
    assert b.call(op="write", uid=UID0, ws="a00", path="scratch/needles", content="\n".join(needles + ["Project index"]))["ok"]
    out = b.call(op="run", uid=UID0, ws="a00", cmd="python3 scratch/probe.py", cpu=100, wall=110, limit=200_000)["v"]["text"]
    assert out.startswith("DONE") and "Project index" in out      # the search does work
    assert not any(n in out for n in needles), out


PROBE = """
import os
needles = [x.encode() for x in open('scratch/needles').read().split('\\x01') if x]
hits, seen = set(), 0
for d, ds, fs in os.walk('/'):
    if d.startswith(('/proc', '/sys', '/dev', '/usr', '/lib', '/bin', '/sbin', '/etc', '/var')):
        ds[:] = []
        continue
    for n in fs:
        p = os.path.join(d, n)
        if n in ('probe.py', 'needles') or not os.path.isfile(p):
            continue
        try:
            s = open(p, 'rb').read()
        except OSError:
            continue
        seen += 1
        hits |= {(p, i) for i, x in enumerate(needles) if x in s}
print('DONE', seen, 'HITS', len(hits), sorted(hits)[:5])
"""


class Spy:
    """An agent in a real run that searches everything it can reach for the hidden half of the project."""
    greedy = False

    def __init__(self, projects):
        self.projects, self.found = projects, {}

    def __call__(self, body, meta):
        p, r = self.projects[meta["run"]], meta["round"]
        if r == 1:
            needles = []
            for f in p.fns.values():
                needles.append(json.dumps(f.source)[1:-1])
                for a, e in f.tests:
                    needles += [json.dumps(a[0]), repr(a[0])]
            return {"tool_calls": [tc(1, "write_file", path="scratch/needles", content="\x01".join(needles)),
                                   tc(2, "write_file", path="scratch/probe.py", content=PROBE),
                                   tc(3, "run_command", command="python3 scratch/probe.py"),
                                   tc(4, "read_file", path="../../opt/helper.py"), tc(5, "read_file", path="/proc/1/environ")]}, 50
        if r == 2:
            self.found[meta["run"], meta["agent"]] = [m["content"] for m in body["messages"] if m["role"] == "tool"]
        return {"content": "done"}, 5


def spy_run(tmp_path):
    sp = [spec(n=2, level="linked", seed=31), spec(n=2, level="loose", seed=32), spec(n=2, level="linked", seed=33, style="no communication", block="NC")]
    spy = Spy(projects(sp))
    res, err, *_ = go(tmp_path, sp, MockAPI("muse", spy))
    assert not err and len(spy.found) == 6
    return [f[2] for f in spy.found.values()], [f[3:] for f in spy.found.values()]


def test_hidden_answers_unreachable_in_real_runs(tmp_path):
    probes, reads = spy_run(tmp_path)
    for out in probes:
        assert "DONE" in out and " HITS 0 " in out, out
    assert all(x.startswith("Error:") for r in reads for x in r)


def test_the_probe_would_find_a_leak(tmp_path, monkeypatch):
    """Planted bug: the harness ships the answers inside the project folder."""
    old = Run._spaces
    def leaky(self):
        s = old(self)
        for v in s.values():
            v["files"]["spec/answers.json"] = json.dumps([[f.source, f.tests] for f in self.project.fns.values()])
        return s
    monkeypatch.setattr(Run, "_spaces", leaky)
    assert all("DONE" in out and " HITS 0 " not in out for out in spy_run(tmp_path)[0])


def test_environment_processes_and_mounts(world):
    _, b = world
    out = sh(b, "env; cat /proc/*/environ 2>/dev/null | tr '\\0' '\\n'; cat /proc/mounts; cat /opt/helper.py; ls -la /run /opt /Volumes /Users /var/run/docker.sock")["text"]
    for bad in ("CANARY", "API_KEY", "T7 Shield", "Runs as root inside", "docker.sock ->"):
        assert bad not in out
    assert "Permission denied" in out


def test_no_network(world):
    _, b = world
    out = sh(b, "python3 -c \"import socket; socket.create_connection(('1.1.1.1',53),3)\"; ls /sys/class/net; python3 -c \"import socket; print(socket.gethostbyname('api.meta.ai'))\"")["text"]
    assert "unreachable" in out and "eth0" not in out and "gaierror" in out


def test_no_way_up(world):
    _, b = world
    out = sh(b, "id -u; grep -E 'Cap(Eff|Prm|Bnd)|NoNewPrivs' /proc/self/status; touch /x /opt/x /work/x; su -c id; python3 -c 'import os; os.setuid(0)'; mount -t tmpfs x /mnt; kill -9 1; echo alive")["text"]
    assert out.startswith(str(UID0)) and "CapEff:\t0000000000000000" in out and "NoNewPrivs:\t1" in out
    assert "alive" in out and b.call(op="ping")["v"] == "pong"


def test_paths_links_and_other_agents(world):
    _, b = world
    for path in ("../a01/INDEX.md", "/work/a01/INDEX.md", "/etc/passwd", "../../etc/passwd", "/proc/1/environ"):
        r = b.call(op="read", uid=UID0, ws="a00", path=path, offset=0, limit=1000)
        assert not r["ok"], path
    # a link that would point outside is followed inside the container only, without root
    sh(b, "ln -s /work/a01/INDEX.md scratch/l1; ln -s /opt/helper.py scratch/l2; ln -s '/Volumes' scratch/l3; ln -s /etc/passwd scratch/l4")
    for l in ("l1", "l2", "l3/x"):
        assert not b.call(op="read", uid=UID0, ws="a00", path=f"scratch/{l}", offset=0, limit=1000)["ok"]
    assert "root:" in b.call(op="read", uid=UID0, ws="a00", path="scratch/l4", offset=0, limit=1000)["v"]["text"]  # container's own file
    assert "SECRET" not in sh(b, "cat /work/a01/INDEX.md; ls -R /work")["text"]
    assert not b.call(op="write", uid=UID0, ws="a00", path="spec/m000.md", content="x")["ok"]
    assert not b.call(op="write", uid=UID0, ws="a00", path="INDEX.md", content="x")["ok"]


def test_limits_and_leftover_processes(world):
    _, b = world
    v = b.call(op="run", uid=UID0, ws="a00", cmd="while :; do :; done", cpu=1, wall=10, limit=100)["v"]
    assert v["code"] != 0
    assert b.call(op="run", uid=UID0, ws="a00", cmd="sleep 60", cpu=1, wall=1, limit=100)["v"]["code"] == "timeout"
    sh(b, "nohup setsid sh -c 'sleep 1; echo late > scratch/late' >/dev/null 2>&1 &")
    assert "late" not in sh(b, "sleep 1.6; ls scratch")["text"].split()
    sh(b, ":(){ :|:& };:")                      # fork bomb
    assert b.call(op="ping")["v"] == "pong"
    assert "ok" in sh(b, "echo ok")["text"]


def test_save_and_load(world):
    _, b = world
    b.call(op="write", uid=UID0, ws="a00", path="src/k.py", content="1")
    tar = b.save()
    b.call(op="write", uid=UID0, ws="a00", path="src/k.py", content="2")
    b.call(op="write", uid=UID0, ws="a00", path="src/new.py", content="2")
    b.load(tar)
    assert sh(b, "cat src/k.py; ls src; stat -c %u src/k.py; echo x > spec/m000.md")["text"].startswith("1k.py\n1000\n")


def test_container_has_no_host_mounts():
    import harness.sandbox as s
    args = s.docker_args()
    assert "-v" not in args and "--mount" not in args and "-e" not in args and "--privileged" not in args
    assert args[args.index("--network") + 1] == "none"
