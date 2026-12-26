from harness.client import Client
from harness.grid import common, make_spec
from harness.money import USD, Ledger
from harness.run import run_many
from tasks.generate import generate

SMALL = {**common(), "pool": None, "m": {"loose": 32, "linked": 32}, "b_usd": {"muse": 0.004, "deepseek": 0.008}}


def spec(block="T", provider="muse", level="loose", n=1, seed=1, com=None, **kw):
    return make_spec(block, provider, level, n, seed, com or SMALL, "test", **kw)


def projects(specs):
    cache = {}
    return {s["id"]: cache.setdefault((s["seed"], s["M"], s["level"]), None) or cache.__setitem__((s["seed"], s["M"], s["level"]),
            generate(s["seed"], s["M"], s["level"])) or cache[s["seed"], s["M"], s["level"]] for s in specs}


def go(tmp, specs, api, workers=4, caps=None, alarms=True, provider="muse", **kw):
    led = Ledger(tmp / "ledger.sqlite", caps=caps or {"muse": 1000 * USD, "deepseek": 1000 * USD}, phase_caps={})
    cl = Client(provider, api, led, "test", alarms=alarms, backoff=0.01, **kw)
    try:
        res, err = run_many(specs, cl, tmp / "raw", workers)
        return res, err, led.summary(), led.spent(provider)
    finally:
        led.close()
