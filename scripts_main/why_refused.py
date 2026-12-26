"""After the agreed 10-minute wait: one tiny call, recorded in the ledger, to read why Meta refuses calls."""
import json, os, re, sys, time
sys.path.insert(0, ".")
import httpx
from harness.client import Alarms
from harness.money import MODEL_IDS, Ledger
from harness.providers import BASE, HTTPProvider, parse
HTTPProvider("muse", "main")      # refuses unless the owner has approved the phase
led = Ledger("results/ledger.sqlite")
row = led.db.execute("SELECT msg, t FROM alarms WHERE provider='muse' AND cleared IS NULL").fetchall()
assert all("rejected or failed" in m for m, _ in row), row
time.sleep(max(0, max([t for _, t in row] or [0]) + 600 - time.time()))
Alarms(led).clear("muse", "refused calls; owner's standing permission; single test call follows")
cid, key = f"why-refused-{int(time.time())}", os.environ["META_API_KEY"]
led.reserve(cid, "muse", "main", "why-refused", 200, 20)
r = httpx.post(BASE["muse"] + "/chat/completions", timeout=60, headers={"Authorization": f"Bearer {key}"},
               json={"model": MODEL_IDS["muse"], "messages": [{"role": "user", "content": "Say ok."}], "max_tokens": 20, "reasoning_effort": "minimal"})
print(time.strftime("%H:%M"), "status", r.status_code)
if r.status_code == 200:
    u = parse("muse", r.json())
    led.settle(cid, "muse", u["usage"]["prompt"], u["usage"]["cached"], u["usage"]["output"], u["model"])
    print("accepted", u["usage"])
else:
    led.release(cid, f"HTTP {r.status_code}")
    print(r.text[:800].replace(key, "KEY"))
print({k: v for k, v in r.headers.items() if re.search("limit|retry|quota|remaining|reset|credit", k, re.I)})
led.close()
