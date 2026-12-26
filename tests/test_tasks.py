import json
import os
import subprocess
import sys

import pytest

from tasks.generate import LEVELS, UNIT, generate, render, stats
from tasks.score import make_tar, score


def refs(p):
    return {f.path: f.source for f in p.fns.values()}


@pytest.mark.parametrize("level", LEVELS)
def test_known_answers(level):
    """Alarm 2: nothing scores 0, reference solutions score 100%, twice."""
    p = generate(5, 64, level)
    r = score(p, make_tar(p.visible))
    assert (r["Y"], r["Y2"], r["unstable"]) == (0, 0, [])
    r = score(p, make_tar({**p.visible, **refs(p)}))
    assert (r["Y"], r["Y2"], r["unstable"]) == (64, 64, []), r["why"]


@pytest.mark.parametrize("level", LEVELS)
def test_trivial_answers_score_zero(level):
    p = generate(6, 64, level)
    bodies = ["return None", "return 0", "return []", "return ''", "return args[0]", "return (0, args[0])", "return [0, 0]"]
    for b in bodies:
        files = {f.path: f"def {f.name}(*args):\n    {b}\n" for f in p.fns.values()}
        assert score(p, make_tar(files))["Y"] == 0, b


def test_one_broken_file_costs_one_function():
    p = generate(7, 32, "loose")
    bad = ["def (", "import os\nos._exit(0)\n", "while True: pass\n", "import os,signal\nos.kill(-1, 9)\n",
           "raise SystemExit\n", "x = [0] * 10**10\n"]
    files, names = refs(p), list(p.fns.values())
    for f, b in zip(names, bad):
        files[f.path] = b
    r = score(p, make_tar(files))
    assert r["Y"] == 32 - len(bad) and not r["unstable"], r["why"]


@pytest.mark.parametrize("level", LEVELS)
def test_mix_constant_as_project_grows(level):
    """Exact for mix and linking; close for text length and solution length (random parameters)."""
    size = {}
    for M in (32, 64, 128, 512, 2048):
        ss = [stats(generate(s, M, level)) for s in range({32: 8, 64: 6, 128: 4}.get(M, 1))]
        exact = {k: v for k, v in ss[0].items() if k not in ("chars_per_fn", "ref_lines")}
        for s in ss:
            assert {k: v for k, v in s.items() if k in exact} == pytest.approx(exact)
        size[M] = (exact, [sum(s[k] for s in ss) / len(ss) for k in ("chars_per_fn", "ref_lines")])
    base = size[32][0]
    for M, (e, soft) in size.items():
        assert e == pytest.approx(base), M
        assert soft == pytest.approx(size[2048][1], rel=0.05), M
    if level == "linked":
        assert base["linked_share"] == 0.75 and base["max_chain"] == 1 and base["same_module_links"] == 0
        assert base["consumers_per_producer_min"] == base["consumers_per_producer_max"] == 3


@pytest.mark.parametrize("level", LEVELS)
def test_hidden_inputs_not_in_spec(level):
    p = generate(8, 128, level)
    text = "\n".join(p.visible.values())
    for f in p.fns.values():
        for a, _ in f.tests:
            assert repr(a[0]) not in text
        assert f.source not in text


def test_same_seed_same_project():
    code = ("from tasks.generate import generate; import hashlib, json;"
            "p=generate(3,64,'linked'); print(hashlib.sha256(json.dumps([p.visible,[f.source for f in p.fns.values()],"
            "[f.tests for f in p.fns.values()]]).encode()).hexdigest())")
    outs = {subprocess.check_output([sys.executable, "-c", code], env={**os.environ, "PYTHONHASHSEED": s}) for s in "123"}
    assert len(outs) == 1
    assert generate(3, 64, "linked").visible != generate(4, 64, "linked").visible


def test_planted_coordination_failure_is_detected():
    """Producers and consumers that are each right on their own terms, but disagree on the handover format."""
    p = generate(9, 128, "linked")
    good = refs(p)
    bad = dict(good)
    for f in p.fns.values():
        if f.kind == "producer":  # hand over a dict instead of a tuple
            bad[f.path] = f.source + (f"\n_orig = {f.name}\ndef {f.name}(data):\n    a, (x, n, s) = _orig(data)\n"
                                      "    return a, {'final': x, 'size': n, 'scalar': s}\n")
    r = score(p, make_tar(bad))
    assert r["why"].get("handover misread", 0) + r["why"].get("crash", 0) == 96 and r["Y"] == 32, r["why"]
    assert r["why"]["handover misread"] >= 20      # some formats are misread silently
    # another agreed format is fine: the scorer does not care which one is used
    agreed = dict(bad)
    for f in p.fns.values():
        if f.kind == "consumer":
            agreed[f.path] = f.source.replace("x, size, scalar = handover", "x, size, scalar = handover['final'], handover['size'], handover['scalar']")
    assert score(p, make_tar(agreed))["Y"] == 128
    # a consumer that reads the handover but computes something else is not a mismatch
    c = next(f for f in p.fns.values() if f.kind == "consumer")
    r = score(p, make_tar({**good, c.path: c.source.replace("return [r,", "return [None,")}))
    assert r["functions"][c.name]["why"] == "wrong" and r["Y"] == 127
    # its own crash is not called a misread handover
    r = score(p, make_tar({**good, c.path: c.source.replace("return [r,", "1 / 0\n    return [r,")}))
    assert r["functions"][c.name]["why"] == "crash"
    # a missing producer is told apart from a mismatch
    gone = next(f for f in p.fns.values() if f.kind == "producer")
    r = score(p, make_tar({k: v for k, v in good.items() if k != gone.path}))
    assert r["why"]["producer missing"] == 3 and r["Y"] == 124


def test_unstable_answers_are_flagged():
    p = generate(10, 16, "loose")
    f = next(iter(p.fns.values()))
    files = refs(p)
    files[f.path] = f.source + f"\nimport time\n_o = {f.name}\ndef {f.name}(*a):\n    return _o(*a) if BIT else None\n"
    # flips between the two scorings with probability 1/2, so try until it does
    files[f.path] = files[f.path].replace("import time", "import time\nBIT = time.time_ns() // 1000 % 2")
    assert any(score(p, make_tar(files))["unstable"] == [f.name] for _ in range(12))


def test_placement_always_finishes():
    import random
    from tasks.generate import _place
    for units, seeds in ((1, 300), (2, 300), (4, 100), (16, 10)):
        for seed in range(seeds):
            slots = _place(units, units * 2, random.Random(seed))
            home = {g: i // 8 for i, (r, g) in enumerate(slots) if r == "p"}
            assert all(home[g] != i // 8 for i, (r, g) in enumerate(slots) if r == "c")


def test_loose_and_linked_are_matched():
    """The levels differ in the link only: same types, steps and kinds of function."""
    a, b = generate(12, 256, "loose"), generate(12, 256, "linked")
    pair = {"first": "producer", "second": "consumer"}
    count = lambda p: sorted((pair.get(f.kind, f.kind), f.type, f.n_steps) for f in p.fns.values())
    assert count(a) == count(b)
    assert not any(f.producer for f in a.fns.values())


def test_separate_folders_keep_helper_files():
    """Without communication each function runs in its owner's folder, with that agent's helper files."""
    import io, tarfile
    p = generate(13, 32, "linked")
    owner = {m: f"a{i % 2:02d}" for i, m in enumerate(p.modules())}
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        def add(name, text):
            ti = tarfile.TarInfo(name)
            ti.size = len(text)
            t.addfile(ti, io.BytesIO(text.encode()))
        for a in ("a00", "a01"):      # same helper name in both folders, different content
            add(f"{a}/src/helpers.py", f"WHO = {a!r}\n")
        for f in p.fns.values():
            o = owner[f.module]
            add(f"{o}/{f.path}", f"from src.helpers import WHO\nassert WHO == {o!r}\n" + f.source)
    assert score(p, b.getvalue(), owner)["Y"] == 32


def test_no_comm_projects():
    p = generate(11, 128, "loose")
    vis = render(p, only={"m003", "m004"})
    assert set(vis) == {"INDEX.md", "spec/m003.md", "spec/m004.md"} and "m005" not in vis["INDEX.md"]
    assert UNIT == 16


def test_pool_projects():
    """Prose from a pool: every function once per project, same answers scheme, changed pools are refused."""
    from tasks.pool import candidates, load_pool, save_pool
    from pathlib import Path
    items = candidates(6, 1)
    for i, e in enumerate(items):
        e["prose"] = f"PROSE-{i}-"
    for level in LEVELS:
        p = generate(3, 64, level, items)
        text = "\n".join(p.visible.values())
        assert len({f.recipe["prose"] for f in p.fns.values()}) == 64
        assert sum(e["prose"] in text for e in items) == 64
        assert not any(s in text for e in items for s, _ in e["steps"])      # no template sentence is left
        assert score(p, make_tar(refs(p)))["Y"] == 64
    with pytest.raises(ValueError):
        generate(3, 96, "loose", items)          # needs 20% spare
