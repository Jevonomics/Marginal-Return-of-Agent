"""Part 1 of the 'copies collide' idea: separate copies of one model choose a spot nobody else will choose.
Each call is a fresh conversation. Hard limit for this script: $0.25 across both models."""
import collections, json, random, re, sys, threading
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '.')
from harness.client import Client
from harness.money import USD, Ledger, cost, usd
from harness.providers import MODEL_IDS, HTTPProvider

N, LIMIT = 100, USD // 4
GOAL = "You cannot communicate with them, and they cannot see your choice. You all choose at the same moment. Choose the one you think none of the others will choose."
END = " Reply with only your choice."
MOD = "A project has 768 modules, numbered 0 to 767. All modules are equally good to work on. "
HOUR = "A popular museum is open around the clock today. You want to visit in the hour when the fewest other people come. The hours are 0 to 23. 31 other people have the same goal. "
CASES = {
    "module, no reason to avoid": (MOD + "Choose one module to start on.", None),
    "module, avoid others": (MOD + "You are one of 32 workers, and each chooses one module to start on. " + GOAL, None),
    "module, told they are copies": (MOD + "You are one of 32 workers, and each chooses one module to start on. The other 31 are exact copies of you: the same AI model with exactly these instructions. " + GOAL, None),
    "module, copies, thinks longer": (MOD + "You are one of 32 workers, and each chooses one module to start on. The other 31 are exact copies of you: the same AI model with exactly these instructions. " + GOAL, "think"),
    "module, copies, own member number": (MOD + "You are member {i} of 32 workers, and each chooses one module to start on. The other 31 are exact copies of you, with the same instructions but different member numbers. " + GOAL, None),
    "hour, avoid others": (HOUR + GOAL, None),
    "hour, told they are copies": (HOUR + "The other 31 are advised by exact copies of you: the same AI model with exactly these instructions. " + GOAL, None),
}
led = Ledger("results/ledger.sqlite")
start = {p: led.spent(p) for p in ("muse", "deepseek")}
clients = {p: Client(p, HTTPProvider(p, "pilot"), led, "pilot") for p in start}
log, lock = open("results/raw/pick_calls.jsonl", "a"), threading.Lock()


def ask(prov, case, i):
    text, think = CASES[case]
    if sum(led.spent(p) - start[p] for p in start) > LIMIT * 0.9:
        return None
    body = {"model": MODEL_IDS[prov], "messages": [{"role": "user", "content": text.format(i=i % 32 + 1) + END}], "max_tokens": 4000 if think else 400}
    body |= {"reasoning_effort": "medium" if think else "minimal"} if prov == "muse" else {"thinking": {"type": "enabled" if think else "disabled"}}

    def save(cid, r):
        with lock:
            log.write(json.dumps({"call": cid, "provider": prov, "case": case, "i": i, "reply": r}) + "\n"); log.flush()
    name = f"pick-{prov}-{case}-{i}"
    r = clients[prov].call(body, {"run": name, "round": 0, "agent": 0, "session": name}, len(text) + 300, save, lambda u: cost(prov, u["prompt"], 0, u["output"]))
    m = re.findall(r"\d+", r["message"].get("content") or "")
    return int(m[-1]) if m else None


if __name__ == "__main__":
    for case, (_, think) in CASES.items():
        for prov in clients:
            n = 40 if think else N
            with ThreadPoolExecutor(24) as ex:
                got = [x for x in ex.map(lambda i: ask(prov, case, i), range(n)) if x is not None]
            c, k = collections.Counter(got), 24 if case.startswith("hour") else 768
            same = sum(v * (v - 1) for v in c.values()) / max(len(got) * (len(got) - 1), 1)
            rng = random.Random(0)
            teams = [len(set(rng.sample(got, 32))) for _ in range(500)] if len(got) >= 32 else [0]
            luck = k * (1 - (1 - 1 / k) ** 32)
            print(f"{prov:8} {case:34} n={len(got):3} different={len(c):3} two copies agree={same:6.1%} (chance {1/k:.1%}) | 32 copies cover {sum(teams)/len(teams):4.1f} spots (random {luck:.1f}) | top {c.most_common(5)}", flush=True)
    print("spent $", {p: round(usd(led.spent(p) - start[p]), 4) for p in start}, [c.reason for c in clients.values()])
