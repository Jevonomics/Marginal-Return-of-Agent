"""Turn block configs into run specs, and run specs into balanced batches."""
import hashlib
import json
import random
from pathlib import Path

from .money import USD

ORG_STYLES = ("told", "dice", "king")      # style "team" is a team without any of these

CONFIGS = Path(__file__).parent.parent / "configs"
SEED0 = {"pilot": 900_000, "main": 0, "test": 500_000}   # pilot projects never reappear in the main data


def load(block):
    return json.loads((CONFIGS / f"{block}.json").read_text())


def common():
    return json.loads((CONFIGS / "common.json").read_text())


def make_spec(block, provider, level, n, seed, com, phase, project="N", style="team", allowance=1, tag=""):
    m, b = com["m"][level] * allowance, round(com["b_usd"][provider] * USD) * allowance
    M = m * (n if project == "N" else project)
    agents = 1 if style == "one agent" else n
    shared = {"params": com["params"][provider], **{k: com[k] for k in ("max_output", "min_output", "compact_at", "max_rounds")}}
    if com.get("pool"):
        shared["pool"] = com["pool"]    # "path#hash"
    from . import agent
    # tuning in the pilot changes this short hash, so runs with different settings never share a name
    h = hashlib.sha256(json.dumps([shared, b, m, agent.PROMPT, agent.ORGS, agent.TOOLS]).encode()).hexdigest()[:6]
    name = f"{block}-{provider}-{level}-N{n:02d}-s{seed}" + (f"-{tag}" if tag else "") + (f"-pilot-{h}" if phase == "pilot" else "")
    return {"id": name, "tag": tag, "block": block, "phase": phase, "provider": provider, "level": level,
            "N": agents, "team_N": n, "M": M, "budget": b * n // agents, "seed": seed,
            "mode": "serial" if style == "sessions" else "parallel", "comm": style != "no communication",
            "org": style if style in ORG_STYLES else "none", **shared}


def expand(block, phase, com=None, ns=None, levels=None, runs=None, first=0, tag=""):
    """All runs of a block. ns, levels, runs (per cell) and first (project number) select a part of it, for the pilot."""
    c, com = load(block), com or common()
    cells = {x["N"]: x["runs"] for x in c["cells"]}
    only = {x["N"]: x["levels"] for x in c["cells"] if "levels" in x}   # cells that exist for some levels only
    for n in ns or []:
        if n not in cells and runs is None:
            raise ValueError(f"block {block} has no cell N = {n}; give the number of runs")
    return [make_spec(c["block"], c["provider"], lv, n, SEED0[phase] + first + i, com, phase, c["project"], c.get("style", "team"), c.get("allowance", 1), tag)
            for lv in (levels or c["levels"]) for n in (ns or cells) if lv in only.get(n, c["levels"]) or levels for i in range(runs or cells[n])]


def batches(specs, k, seed=0):
    """k batches, each with a balanced share of every cell, in random order inside a batch.

    Every cell with r runs gives floor(r/k) or ceil(r/k) runs to each batch; which batches get
    the extra ones is random but spread so that batch sizes in dollars stay close."""
    rng = random.Random(f"batches:{seed}")
    cells = {}
    for s in specs:
        cells.setdefault((s["block"], s["level"], s["team_N"]), []).append(s)
    out, load_ = [[] for _ in range(k)], [0] * k
    for key in sorted(cells, key=lambda c: -c[2]):
        runs = cells[key][:]
        rng.shuffle(runs)
        for i in range(0, len(runs), k):
            part = runs[i:i + k]
            order = sorted(range(k), key=lambda j: (load_[j], rng.random()))
            for j, s in zip(order, part):
                out[j].append(s)
                load_[j] += s["budget"] * s["N"]
    for b in out:
        rng.shuffle(b)
    return out
