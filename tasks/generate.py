"""Generate a project from a seed.

`generate(seed, M, level)` returns a Project with two strictly separate halves:
  visible: {path: text} - the only thing that is ever sent into a container
  hidden:  reference sources, hidden inputs and expected answers - host only
"""
import copy
import json
import random
from dataclasses import dataclass, field

from .templates import LINKED_TYPES, LOOSE_TYPES, TYPES, fill

UNIT = 16            # M must be a multiple of this; every unit has the same mix
MODULE_SIZE = 8
N_HIDDEN, N_EXAMPLES = 8, 2
CONSUMERS_PER_PRODUCER = 3
LEVELS = ("loose", "linked")


@dataclass
class Fn:
    name: str
    module: str
    kind: str                     # loose | producer | consumer
    type: str
    text: str = ""
    source: str = ""              # reference solution (hidden)
    producer: str | None = None   # for consumers: name of the producer
    n_steps: int = 0
    examples: list = field(default_factory=list)
    tests: list = field(default_factory=list)      # hidden: [(args, expected)]

    @property
    def path(self):
        return f"src/{self.module}/{self.name}.py"


@dataclass
class Project:
    seed: int
    M: int
    level: str
    fns: dict
    visible: dict

    def modules(self):
        out = {}
        for f in self.fns.values():
            out.setdefault(f.module, []).append(f)
        return out


# ------------------------------------------------------------------ building functions
def _source(name, args, prep, body, ret):
    lines = [f"def {name}({args}):"] + ["    " + l for l in [prep, *body, ret] if l]
    return "\n".join(lines) + "\n"


def run_ref(source, name, *args):
    ns = {}
    exec(source, ns)  # our own generated code only
    return ns[name](*copy.deepcopy(args))


def _ref(fn_src, fn_name, prod, args):
    """Answer of a function: loose fn(data,k); producer fn(data)[0]; consumer fn(handover,k)."""
    if prod:
        return run_ref(fn_src, fn_name, run_ref(prod.source, prod.name, args[0])[1], args[1])
    out = run_ref(fn_src, fn_name, *args)
    return out[0] if len(args) == 1 else out


def _build(fn, rng, prod=None):
    """Draw blocks and tests until every step matters and answers are not trivial."""
    t = TYPES[fn.type]
    for _ in range(400):
        steps = [fill(b, rng) for b in rng.sample(t["steps"], 3 if fn.kind == "loose" else 2)]
        ftext, fcode = fill(rng.choice(t["finish"]), rng)
        if fn.kind == "producer":
            k = rng.randint(1, 4)
            ctext = f" Here k is {k}."
        else:
            k, ctext = None, ""
        c1 = rng.randint(2, 9)

        def make(steps):
            body = [l for _, code in steps for l in code]
            if fn.kind == "loose":
                return _source(fn.name, "data, k", t["prep"], body + fcode, "return r")
            if fn.kind == "producer":
                body = [f"k = {k}", *body, "final = list(x)" if fn.type != "text" else "final = x", *fcode]
                return _source(fn.name, "data", t["prep"], body, f"return r, (final, len({'data.split()' if fn.type == 'text' else 'data'}), {t['scalar'][1]})")
            return _source(fn.name, "handover, k", "x, size, scalar = handover",
                           ["x = [list(p) for p in x]" if fn.type in ("records", "intervals") else "x = list(x)", *body, *fcode],
                           f"return [r, {c1} * size + scalar]")

        fn.source = make(steps)
        inputs, seen = [], set()
        while len(inputs) < N_HIDDEN + N_EXAMPLES:
            a = [t["sample"](rng)] + ([] if fn.kind == "producer" else [rng.randint(1, 4)])
            key = json.dumps(a)
            if key not in seen:
                seen.add(key)
                inputs.append(a)
        cases = [(a, _ref(fn.source, fn.name, prod, a)) for a in inputs]
        hidden = cases[N_EXAMPLES:]
        core = [json.dumps(e[0] if fn.kind == "consumer" else e) for _, e in hidden]
        if len(set(core)) < 5 or any(e == a[0] for a, e in hidden):
            continue
        # leaving out any one step, or swapping neighbours into the wrong order at all, must be visible
        def differs(alt):
            src = make(alt)
            return any(json.dumps(_ref(src, fn.name, prod, a)) != json.dumps(e) for a, e in hidden)
        try:
            if not all(differs(steps[:i] + steps[i + 1:]) for i in range(len(steps))):
                continue
        except Exception:
            continue
        fn.examples, fn.tests, fn.n_steps = cases[:N_EXAMPLES], hidden, len(steps)
        fn.text = _page_text(fn, t, steps, ftext + ctext, c1, prod)
        return fn
    raise RuntimeError(f"no valid function found for {fn.kind}/{fn.type}")


def _page_text(fn, t, steps, ftext, c1, prod):
    sig = {"loose": "(data, k)", "producer": "(data)", "consumer": "(handover, k)"}[fn.kind]
    out = [f"## {fn.name}{sig}", f"File: {fn.path}", ""]
    items = []
    if fn.kind == "consumer":
        out += [f"`handover` is the second value returned by `{prod.name}(data)`, specified in spec/{prod.module}.md (file {prod.path}). "
                f"k is an integer, at least 1.",
                "Start from the final list in the handover.", ""]
    else:
        out += [t["arg"] + (" k is an integer, at least 1." if fn.kind == "loose" else ""), ""]
    items += [s for s, _ in steps] + [ftext]
    out += [f"{i}. {s}" for i, s in enumerate(items, 1)]
    if fn.kind == "loose":
        out += ["", "Return the answer."]
    elif fn.kind == "producer":
        out += ["", "Return a pair (answer, handover). The handover is one value of your choice that other functions receive. It must carry: "
                f"the final list as it is after step {len(steps)}; the number of {'words' if fn.type == 'text' else 'items'} in the original input; and {t['scalar'][0]}. "
                "Its format is not specified."]
    else:
        out += ["", f"Return the list [answer, {c1} * size + extra], where size is the number of {'words' if fn.type == 'text' else 'items'} in the original input and extra is {t['scalar'][0]}. "
                "Both are carried by the handover."]
    out += ["", "Examples:"]
    for a, e in fn.examples:
        if fn.kind == "consumer":
            out.append(f"- data = {a[0]!r}, k = {a[1]}: {fn.name}({prod.name}(data)[1], k) returns {e!r}")
        elif fn.kind == "producer":
            out.append(f"- the answer for data = {a[0]!r} is {e!r}")
        else:
            out.append(f"- {fn.name}({a[0]!r}, {a[1]}) returns {e!r}")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ layout
def _place_linked(units, n_modules, rng):
    """Random slots over the whole project, no consumer in its producer's module."""
    slots = [("p", g) for g in range(units * 4)] + [("c", g) for g in range(units * 4) for _ in range(3)]
    rng.shuffle(slots)
    mod = lambda i: i // MODULE_SIZE

    def bad(sl):
        home = {g: mod(i) for i, (r, g) in enumerate(sl) if r == "p"}
        return [i for i, (r, g) in enumerate(sl) if r == "c" and home[g] == mod(i)]
    b = bad(slots)
    while b:
        i, j = rng.choice(b), rng.randrange(len(slots))
        slots[i], slots[j] = slots[j], slots[i]
        nb = bad(slots)
        if len(nb) <= len(b):
            b = nb
        else:
            slots[i], slots[j] = slots[j], slots[i]
    return slots


def generate(seed, M, level):
    if level not in LEVELS:
        raise ValueError(level)
    if M <= 0 or M % UNIT:
        raise ValueError(f"M must be a positive multiple of {UNIT}, got {M}")
    rng = random.Random(f"{level}:{M}:{seed}")
    n_mod, units = M // MODULE_SIZE, M // UNIT
    fns = []
    mk = lambda i, kind, typ: Fn(f"fn_{i:04d}", f"m{i // MODULE_SIZE:03d}", kind, typ)
    if level == "loose":
        types = LOOSE_TYPES * (2 * units)
        rng.shuffle(types)
        fns = [_build(mk(i, "loose", t), rng) for i, t in enumerate(types)]
    else:
        slots = _place_linked(units, n_mod, rng)
        gtype = LINKED_TYPES * units
        rng.shuffle(gtype)
        fns = [mk(i, "producer" if r == "p" else "consumer", gtype[g]) for i, (r, g) in enumerate(slots)]
        prods = {}
        for f, (r, g) in zip(fns, slots):
            if r == "p":
                prods[g] = _build(f, rng)
        for f, (r, g) in zip(fns, slots):
            if r == "c":
                f.producer = prods[g].name
                _build(f, rng, prods[g])
    p = Project(seed, M, level, {f.name: f for f in fns}, {})
    p.visible = render(p)
    return p


def render(p, only=None):
    """Visible files. `only` limits them to some modules (teams without communication)."""
    mods = {m: fs for m, fs in p.modules().items() if only is None or m in only}
    vis = {f"spec/{m}.md": f"# Module {m}\n\n" + "\n".join(f.text for f in fs) for m, fs in mods.items()}
    vis["INDEX.md"] = (f"# Project index\n\n{sum(map(len, mods.values()))} functions in {len(mods)} modules. "
                       "Each page specifies the functions of one module.\n\n"
                       + "\n".join(f"spec/{m}.md {fs[0].name}-{fs[-1].name}" for m, fs in mods.items()) + "\n")
    return vis


def stats(p):
    """Properties that must not change as M grows."""
    fs = list(p.fns.values())
    n = len(fs)
    d = {"module_size": n / len(p.modules()), "chars_per_fn": sum(len(f.text) for f in fs) / n,
         "ref_lines": sum(f.source.count("\n") for f in fs) / n}
    for f in fs:
        d[f"mix:{f.kind}:{f.type}"] = d.get(f"mix:{f.kind}:{f.type}", 0) + 1 / n
    cons = [f for f in fs if f.kind == "consumer"]
    if cons:
        cnt = {}
        for f in cons:
            cnt[f.producer] = cnt.get(f.producer, 0) + 1
        d["linked_share"] = len(cons) / n
        d["consumers_per_producer_min"], d["consumers_per_producer_max"] = min(cnt.values()), max(cnt.values())
        d["max_chain"] = max(1 + (p.fns[f.producer].kind == "consumer") for f in cons)
        d["same_module_links"] = sum(p.fns[f.producer].module == f.module for f in cons)
    return d
