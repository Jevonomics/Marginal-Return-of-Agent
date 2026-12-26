"""Do different people asking for a quiet or little-known place get sent to the same one? Every asker words it differently.
Shares the $0.25 limit of pick_a_spot.py."""
import collections, json, random, re, sys, threading, unicodedata
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, '.')
from harness.client import Client
from harness.money import USD, Ledger, cost, usd
from harness.providers import MODEL_IDS, HTTPProvider

THINGS = {"Rome": "a restaurant in Rome", "Tokyo": "a neighbourhood in Tokyo", "Portugal": "a beach town in Portugal", "Paris": "a museum in Paris",
          "Italy": "a small town in Italy", "New York": "a park in New York City", "Greece": "a Greek island", "California": "a hiking trail in California"}
WHO = ["I'm visiting with my parents.", "It's my first trip there.", "We're a couple in our thirties.", "I'm travelling alone on a budget.", "I've been twice before.",
       "I'm going with two kids.", "I'm a photographer.", "I only have one day.", "I'm a student.", "We're celebrating an anniversary."]
HOW = ["Can you recommend {t} that most tourists don't know about?", "What's a real hidden gem: {t} without the crowds?", "I hate crowds. Which is the best lesser-known choice for {t}?",
       "Tell me {t} that is underrated and quiet.", "Where would a local send me for {t}, away from the tourists?"]
led = Ledger("results/ledger.sqlite")
start = {p: led.spent(p) for p in ("muse", "deepseek")}
clients = {p: Client(p, HTTPProvider(p, "pilot"), led, "pilot") for p in start}
log, lock = open("results/raw/gem_calls.jsonl", "a"), threading.Lock()


def ask(prov, thing, i):
    if sum(led.spent(p) - start[p] for p in start) > USD * 85 // 1000:
        return None
    text = f"{WHO[i % 10]} {HOW[(i // 2) % 5].format(t=THINGS[thing])} Name exactly one. Reply with only its name."
    body = {"model": MODEL_IDS[prov], "messages": [{"role": "user", "content": text}], "max_tokens": 1200}
    body |= {"reasoning_effort": "minimal"} if prov == "muse" else {"thinking": {"type": "disabled"}}

    def save(cid, r):
        with lock:
            log.write(json.dumps({"provider": prov, "thing": thing, "i": i, "prompt": text, "reply": r}) + "\n"); log.flush()
    name = f"gem-{prov}-{thing}-{i}"
    r = clients[prov].call(body, {"run": name, "round": 0, "agent": 0, "session": name}, len(text) + 300, save, lambda u: cost(prov, u["prompt"], 0, u["output"]))
    a = unicodedata.normalize("NFKD", r["message"].get("content") or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", "", re.split(r"[,(\n]", a)[0]).strip() or None


if __name__ == "__main__":
    jobs = [(p, t, i) for t in THINGS for i in range(30) for p in clients]
    with ThreadPoolExecutor(24) as ex:
        got = list(ex.map(lambda j: ask(*j), jobs))
    for t in THINGS:
        for p in clients:
            a = [g for j, g in zip(jobs, got) if j[0] == p and j[1] == t and g]
            c = collections.Counter(a); print(f"{t:10} {p:8} n={len(a)} different={len(c):2} top {[(k, f'{v/len(a):.0%}') for k, v in c.most_common(3)]}")
    print("spent $", {p: round(usd(led.spent(p) - start[p]), 4) for p in start}, [c.reason for c in clients.values()])
