"""Generate a project from a seed.

`generate(seed, M, level)` returns a Project with two strictly separate halves:
  visible: {path: text} - the only thing that is ever sent into a container
  hidden:  reference sources, hidden inputs and expected answers - host only

Loose and linked projects are matched. Both have the same data types, steps and
answers. In a linked project three quarters of the functions ("consumers") start
from a value handed over by another function ("producer"); in a loose project
the same kinds of function ("second", "first") start from the data itself.
"""
import copy
import json
import random
from dataclasses import dataclass, field

from .templates import DATA_TYPES, TYPES, fill

UNIT = 16            # M must be a multiple of this; every unit has the same mix
MODULE_SIZE = 8
SLACK = 1.2          # a pool must be this much larger than a project drawn from it
N_HIDDEN, N_EXAMPLES, N_STEPS = 8, 2, 2
CONSUMERS_PER_PRODUCER = 3
LEVELS = ("loose", "linked")


@dataclass
class Fn:
    name: str
    module: str
    kind: str                     # linked: producer | consumer; loose: first | second
    type: str
    text: str = ""
    source: str = ""              # reference solution (hidden)
    producer: str | None = None   # for consumers: name of the producer
    n_steps: int = 0
    recipe: dict | None = None    # hidden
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


def _ref(fn, prod, args):
    """The answer that is tested: a producer's first value; a consumer fed by its producer; otherwise the return value."""
    if fn.kind == "consumer":
        return run_ref(fn.source, fn.name, run_ref(prod.source, prod.name, args[0])[1], args[1])
    out = run_ref(fn.source, fn.name, *args)
    return out[0] if fn.kind == "producer" else out


class NoFit(RuntimeError):
    pass


def draw_recipe(typ, rng):
    t = TYPES[typ]
    return {"type": typ, "steps": [fill(b, rng) for b in rng.sample(t["steps"], N_STEPS)], "finish": fill(rng.choice(t["finish"]), rng),
            "k": rng.randint(1, 4), "prose": None}


def _build(fn, rng, prod=None, items=None):
    """Draw a recipe and tests until leaving out any step shows and answers are not trivial.

    items: pool entries of this type and role that the project has not used yet."""
    t = TYPES[fn.type]
    own_k = fn.kind in ("producer", "first")     # these take only `data`; their k is fixed in the text
    size = "len(data.split())" if fn.type == "text" else "len(data)"
    scalar = t["scalar"][1]
    for attempt in range(400 if items is None else 5 * len(items)):
        if items is None:
            recipe = draw_recipe(fn.type, rng)
        else:
            if attempt and attempt % 5 == 0:
                items.insert(0, items.pop())    # does not suit this producer: put it back, try another
            recipe = items[-1]
        steps, (ftext, fcode), k = recipe["steps"], recipe["finish"], recipe["k"]
        c1 = rng.randint(2, 9)

        def make(steps):
            body = [l for _, code in steps for l in code]
            if fn.kind == "producer":
                return _source(fn.name, "data", t["prep"], [f"k = {k}", *body, "final = list(x)", *fcode], f"return r, (final, {size}, {scalar})")
            if fn.kind == "first":
                return _source(fn.name, "data", t["prep"], [f"k = {k}", *body, *fcode], f"return [r, {size}, {scalar}]")
            if fn.kind == "second":
                return _source(fn.name, "data, k", t["prep"], [*body, *fcode], f"return [r, {c1} * {size} + {scalar}]")
            copy_ = "x = [list(p) for p in x]" if fn.type in ("records", "intervals") else "x = list(x)"
            return _source(fn.name, "handover, k", "x, size, scalar = handover", [copy_, *body, *fcode], f"return [r, {c1} * size + scalar]")

        fn.source = make(steps)
        inputs, seen = [], set()
        while len(inputs) < N_HIDDEN + N_EXAMPLES:
            a = [t["sample"](rng)] + ([] if own_k else [rng.randint(1, 4)])
            key = json.dumps(a)
            if key not in seen:
                seen.add(key)
                inputs.append(a)
        cases = [(a, _ref(fn, prod, a)) for a in inputs]
        hidden = cases[N_EXAMPLES:]
        if len({json.dumps(e if fn.kind == "producer" else e[0]) for _, e in hidden}) < 5:
            continue

        def differs(alt):
            f2 = Fn(fn.name, fn.module, fn.kind, fn.type, source=make(alt))
            return any(json.dumps(_ref(f2, prod, a)) != json.dumps(e) for a, e in hidden)
        try:
            if not all(differs(steps[:i] + steps[i + 1:]) for i in range(len(steps))):
                continue
        except Exception:
            continue
        fn.recipe = recipe
        fn.examples, fn.tests, fn.n_steps = cases[:N_EXAMPLES], hidden, len(steps)
        fn.text = _page_text(fn, t, steps, ftext + (f" Here k is {k}." if own_k else ""), c1, prod, recipe["prose"])
        if items is not None:
            items.pop()
        return fn
    raise NoFit(f"no valid function found for {fn.kind}/{fn.type}")


def _page_text(fn, t, steps, ftext, c1, prod, prose=None):
    args = {"producer": "(data)", "first": "(data)", "consumer": "(handover, k)", "second": "(data, k)"}[fn.kind]
    things = "words" if fn.type == "text" else "items"
    out = [f"## {fn.name}{args}", f"File: {fn.path}", ""]
    if fn.kind == "consumer":
        out += [f"`handover` is the second value returned by `{prod.name}(data)`, specified in spec/{prod.module}.md (file {prod.path}). "
                "k is an integer, at least 1.", "Start from the final list in the handover.", ""]
    else:
        out += [t["arg"] + (" k is an integer, at least 1." if fn.kind == "second" else ""), ""]
    out += [prose] if prose else [f"{i}. {s}" for i, s in enumerate([s for s, _ in steps] + [ftext], 1)]
    final = "the list as it stands after all changes, just before the answer is worked out" if prose else f"the final list as it is after step {len(steps)}"
    size, extra = f"the number of {things} in the original input", t["scalar"][0]
    if fn.kind == "producer":
        out += ["", "Return a pair (answer, handover). The handover is one value of your choice that other functions receive. It must carry: "
                f"{final}; {size}; and {extra}. Its format is not specified."]
    elif fn.kind == "first":
        out += ["", f"Return the list [answer, size, extra], where size is {size} and extra is {extra}."]
    else:
        out += ["", f"Return the list [answer, {c1} * size + extra], where size is {size} and extra is {extra}."
                + (" Both are carried by the handover." if fn.kind == "consumer" else "")]
    out += ["", "Examples:"]
    for a, e in fn.examples:
        if fn.kind == "consumer":
            out.append(f"- data = {a[0]!r}, k = {a[1]}: {fn.name}({prod.name}(data)[1], k) returns {e!r}")
        elif fn.kind == "producer":
            out.append(f"- the answer for data = {a[0]!r} is {e!r}")
        else:
            out.append(f"- {fn.name}({', '.join(map(repr, a))}) returns {e!r}")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ layout
def _place(units, n_modules, rng):
    """Slot -> (role, group). Producers go anywhere in the project at random; then consumers, also at
    random, except that none may share a module with its producer."""
    n, mod = units * UNIT, lambda i: i // MODULE_SIZE
    while True:
        where = rng.sample(range(n), units * 4)                 # slot of each group's producer
        per = [0] * n_modules
        for i in where:
            per[mod(i)] += 1
        # the consumers of a module's producers must fit outside that module
        if all(CONSUMERS_PER_PRODUCER * c <= units * 12 - (MODULE_SIZE - c) for c in per):
            break
    home = [mod(i) for i in where]
    free = sorted(set(range(n)) - set(where))
    cons = [g for g in range(units * 4) for _ in range(CONSUMERS_PER_PRODUCER)]
    rng.shuffle(cons)
    slot_mod = [mod(i) for i in free]
    bad = [j for j in range(len(free)) if home[cons[j]] == slot_mod[j]]
    while bad:   # swap a misplaced consumer with a random one, if both then stand well or no worse
        i, j = rng.choice(bad), rng.randrange(len(free))
        if home[cons[j]] != slot_mod[i]:
            cons[i], cons[j] = cons[j], cons[i]
            bad = [x for x in bad if home[cons[x]] == slot_mod[x]]
            if home[cons[j]] == slot_mod[j] and j not in bad:
                bad.append(j)
    out = [None] * n
    for g, i in enumerate(where):
        out[i] = ("p", g)
    for i, g in zip(free, cons):
        out[i] = ("c", g)
    return out


def generate(seed, M, level, pool=None):
    """pool: entries from tasks/pool.py. Without it, functions are described in template sentences,
    which a capable agent can translate by program: use that for free tests only."""
    if level not in LEVELS:
        raise ValueError(level)
    if M <= 0 or M % UNIT:
        raise ValueError(f"M must be a positive multiple of {UNIT}, got {M}")
    rng = random.Random(f"{level}:{M}:{seed}")
    n_mod, units = M // MODULE_SIZE, M // UNIT
    mk = lambda i, kind, typ: Fn(f"fn_{i:04d}", f"m{i // MODULE_SIZE:03d}", kind, typ)
    slots = _place(units, n_mod, rng)
    gtype = DATA_TYPES * units
    rng.shuffle(gtype)
    names = {"p": "producer", "c": "consumer"} if level == "linked" else {"p": "first", "c": "second"}
    fns = [mk(i, names[r], gtype[g]) for i, (r, g) in enumerate(slots)]
    for redraw in range(10):     # rarely, the last consumers left do not suit their producers
        try:
            left = None
            if pool:
                left = {}
                for e in rng.sample(pool, len(pool)):
                    left.setdefault((e["role"], e["type"]), []).append(e)
                if any(len(left.get((r, t), [])) < SLACK * units * (1 if r == "p" else 3) for r in "pc" for t in DATA_TYPES):
                    raise ValueError("the pool is too small for this project")
            prods = {}
            for f, (r, g) in zip(fns, slots):
                if r == "p":
                    prods[g] = _build(f, rng, items=left and left[r, f.type])
            for f, (r, g) in zip(fns, slots):
                if r == "c":
                    if level == "linked":
                        f.producer = prods[g].name
                    _build(f, rng, prods[g], left and left[r, f.type])
            break
        except NoFit:
            if redraw == 9 or not pool:
                raise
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
