"""A pool of functions whose logic is described in free prose, each in its own words.

Why: with template sentences one small program translates a whole specification into
code, however large it is (seen in the first pilot runs). Prose has to be read.

make_pool: draw recipes -> a model rewrites each one -> another call implements it from
the page alone -> keep it if that code passes the hidden tests (two tries).
"""
import hashlib
import json
import random
import re
from concurrent.futures import ThreadPoolExecutor

from .generate import DATA_TYPES, draw_recipe, generate
from .score import make_tar, score

THINGS = {"ints": "a list of integers", "text": "a list of lowercase words", "records": "a list of [name, amount] items",
          "intervals": "a list of [start, end] intervals; each covers the whole numbers from start up to but not including end"}
SETTINGS = ("a weather station", "a harbour office", "a bakery", "a chess club", "a railway depot", "a beekeeper's diary", "a film archive", "a mountain rescue team",
            "a violin maker", "a night market", "a seed bank", "a lighthouse", "a cycling race", "a museum store room", "a radio studio", "a vineyard", "a ferry line",
            "a school kitchen", "an observatory", "a pottery workshop", "no particular setting", "no particular setting", "no particular setting")
VOICES = ("a colleague explaining at a desk", "a terse maintenance note", "a careful legal clause", "a letter to a new employee", "a textbook author", "minutes of a meeting",
          "an instruction that starts from the desired result and works backwards", "a spoken explanation, with asides", "a very compact paragraph", "a patient teacher",
          "a reviewer pointing out what is easily misread", "an old-fashioned manual")

REWRITE = """Below is an exact procedure on {thing}, called the list. Rewrite it so that a programmer could implement it exactly, but in completely different words.

{steps}

Requirements
- Write flowing prose, no numbered or bulleted steps, no code, no formulas. Voice: {voice}. Setting: {setting} (rename the things in the list to suit it, but say clearly which part of each item is meant).
- Do not reuse the sentences or typical phrases above. Vary the sentence structure; you may describe things by their effect, or mention a detail earlier or later than above, as long as the order in which things happen stays clear.
- Keep every rule, number, boundary, tie-break and special case exactly. Add nothing. {k}
- At most 130 words. Reply with the prose only."""

SOLVE = """Implement this function in Python 3.13 (standard library only). Reply with one Python code block that defines exactly this function and nothing else.

{page}"""


def candidates(units, seed):
    """Recipes for `units` * 16 functions with the usual mix, checked to be non-trivial by generate()."""
    rng, out = random.Random(f"pool:{seed}"), []
    p = generate(seed, units * 16, "loose")        # reuse its checks that every step matters
    for f in p.fns.values():
        out.append({**f.recipe, "role": "p" if f.kind == "first" else "c", "voice": rng.choice(VOICES), "setting": rng.choice(SETTINGS)})
    return out


def rewrite_prompt(e):
    steps = [s for s, _ in e["steps"]] + [e["finish"][0]]
    if e["role"] == "p":
        steps[-1] += f" Here k is {e['k']}."
    k = f"Write the value of k ({e['k']}) into the text; do not mention k itself." if e["role"] == "p" else "k is given by the caller as a whole number of at least 1; keep calling it k."
    return REWRITE.format(thing=THINGS[e["type"]], steps="\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)), voice=e["voice"], setting=e["setting"], k=k)


def code_of(text):
    m = re.findall(r"```(?:python)?\n(.*?)```", text or "", re.S)
    return m[-1] if m else (text or "")


def make_pool(ask, units, seed, workers=32):
    """ask(name, prompt, max_tokens) -> text or None. Returns (kept, dropped)."""
    items = candidates(units, seed)
    with ThreadPoolExecutor(workers) as ex:
        for e, text in zip(items, ex.map(lambda a: ask(f"rewrite-{seed}/{a[0]}", rewrite_prompt(a[1]), 1500), enumerate(items))):
            e["prose"] = " ".join((text or "").split())
        items = [e for e in items if e["prose"]]
        solved = set()
        for attempt in (1, 2):
            todo = [i for i in range(len(items)) if i not in solved]
            pages = {i: single(items[i], seed * 1000 + i) for i in todo}
            codes = dict(zip(todo, ex.map(lambda i: code_of(ask(f"solve{attempt}-{seed}/{i}", SOLVE.format(page=pages[i][1]), 3000)), todo)))
            project = merge([pages[i][0] for i in todo])
            files = {pages[i][0].path: codes[i] for i in todo}
            r = score(project, make_tar(files))
            solved |= {i for i in todo if r["functions"][pages[i][0].name]["pass"]}
    return [e for i, e in enumerate(items) if i in solved], [e for i, e in enumerate(items) if i not in solved]


def single(e, i):
    """One pool entry as a loose function with its page."""
    from .generate import MODULE_SIZE, Fn, _build
    f = Fn(f"fn_{i:06d}", f"m{i // MODULE_SIZE:05d}", "first" if e["role"] == "p" else "second", e["type"])
    _build(f, random.Random(f"single:{i}"), items=[e] * 40)      # up to 200 tries
    return f, f.text


def merge(fns):
    from .generate import Project
    return Project(0, len(fns), "loose", {f.name: f for f in fns}, {})


def save_pool(path, items):
    data = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in items).encode()
    path.write_bytes(data)
    return f"{path.name}#{hashlib.sha256(data).hexdigest()[:12]}"


def load_pool(ref):
    """ref: 'file#hash', so that a run can never silently use a changed pool."""
    if not ref:
        return None
    from pathlib import Path
    name, want = ref.split("#")
    data = (Path(__file__).parent / "pools" / name).read_bytes()
    if hashlib.sha256(data).hexdigest()[:12] != want:
        raise ValueError(f"pool {name} has changed")
    return [json.loads(x) for x in data.decode().splitlines()]
