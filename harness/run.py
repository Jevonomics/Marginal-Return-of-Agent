"""Run one team on one project. Can be killed at any moment and resumed without losing or repeating anything.

results/raw/<run id>/
  run.json          configuration, code version, seed
  events.jsonl      append-only: every request, reply and action
  checkpoint.gz     state and workspace after the last complete round (replaced atomically)
  final.tar.gz      final workspace
  result.json       score and measurements; its existence means the run is finished

A round: every active agent sends one request based on the state at the start of
the round. The replies are then carried out one agent at a time in random order,
so a slow or fast reply cannot change who gets ahead.
"""
import base64
import gzip
import hashlib
import json
import os
import random
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tasks.generate import MODULE_SIZE, generate, render
from tasks.pool import load_pool
from tasks.score import score

from . import agent as A
from .client import InfraFailure, settle_saved
from .money import MODEL_IDS, usd
from .sandbox import UID0, Sandbox

ROOT = Path(__file__).parent.parent


def code_version():
    h = hashlib.sha256()
    for d in ("tasks", "harness"):
        for f in sorted((ROOT / d).rglob("*")):
            if f.suffix in (".py",) or f.name == "Dockerfile":
                if not f.name.startswith("._"):
                    h.update(f.name.encode() + f.read_bytes())
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True)
    return {"code_sha": h.hexdigest()[:16], "git": git.stdout.strip() if git.returncode == 0 else None}


def write_atomic(path, data):
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class Log:
    """Append-only JSON lines. A line cut short by a crash is skipped when reading."""

    def __init__(self, path):
        self.path = path
        self.old = read_log(path)
        self.f = open(path, "ab")
        if self.f.tell():
            self.f.write(b"\n")  # ends a possibly incomplete line
        self.lock = threading.Lock()

    def add(self, sync=False, **e):
        e["t"] = time.time()
        with self.lock:
            self.f.write(json.dumps(e, ensure_ascii=False).encode() + b"\n")
            if sync:
                self.f.flush()
                os.fsync(self.f.fileno())

    def flush(self):
        with self.lock:
            self.f.flush()
            os.fsync(self.f.fileno())


def read_log(path):
    out = []
    if path.exists():
        for line in path.read_bytes().split(b"\n"):
            try:
                if line:
                    out.append(json.loads(line))
            except ValueError:
                pass
    return out


def split_modules(M, n, seed):
    """Even split for teams without communication: module -> agent."""
    mods = [f"m{i:03d}" for i in range(M // MODULE_SIZE)]
    if len(mods) % n:
        raise ValueError("modules cannot be split evenly")
    random.Random(f"split:{seed}").shuffle(mods)
    return {m: i * n // len(mods) for i, m in enumerate(mods)}


class Run:
    def __init__(self, spec, client, raw_dir, pool):
        """spec: id, block, provider, level, N, M, budget (per agent, picodollars), seed, mode (parallel|serial),
        comm (bool), org (none|told|dice|king), and the shared settings (params, max_output, min_output, compact_at, max_rounds)."""
        self.s, self.client, self.pool = spec, client, pool
        self.dir = Path(raw_dir) / spec["id"]
        self.dir.mkdir(parents=True, exist_ok=True)
        self.provider = spec["provider"]
        self.resend = self.provider == "deepseek"  # DeepSeek requires earlier reasoning to be sent back
        self.cfg = dict(provider=self.provider, budget=spec["budget"], board=spec["comm"],
                        team=spec["N"] if spec["comm"] else 1, org=spec["org"], modules=spec["M"] // MODULE_SIZE,
                        **{k: spec[k] for k in ("params", "max_output", "min_output", "compact_at")})

    # -------------------------------------------------------------- life cycle
    def execute(self):
        res = self.dir / "result.json"
        if res.exists():
            return json.loads(res.read_text())
        meta = self.dir / "run.json"
        if meta.exists():
            old = json.loads(meta.read_text())
            if old["spec"] != json.loads(json.dumps(self.s)):
                raise ValueError(f"{self.s['id']}: configuration differs from the one it was started with")
            if old["version"]["code_sha"] != code_version()["code_sha"]:
                raise ValueError(f"{self.s['id']}: code has changed since this run started")
        else:
            write_atomic(meta, json.dumps({"spec": self.s, "version": code_version(), "t": time.time()}, indent=1).encode())
        self.project = generate(self.s["seed"], self.s["M"], self.s["level"], load_pool(self.s.get("pool")))
        final = self.dir / "final.tar.gz"
        if not final.exists():
            self._work(final)
        return self._finish(final, res)

    def _work(self, final):
        self.log = Log(self.dir / "events.jsonl")
        self.replies = {(e["round"], e["agent"]): e for e in self.log.old if e["type"] == "reply"}
        ck = self.dir / "checkpoint.gz"
        with Sandbox(self.s["team_N"]) as self.box:
            if ck.exists():
                d = json.loads(gzip.decompress(ck.read_bytes()))
                self.st = d["state"]
                self.box.load(base64.b64decode(d["tar"]))
            else:
                self.st = {"round": 0, "board": [], "writes": [], "agents": [A.new_agent(self.s["id"], i, self.cfg) for i in range(self.s["N"])]}
                self._box(op="setup", spaces=self._spaces())
            while self._active() and self.st["round"] < self.s["max_rounds"]:
                self._round()
                tar = base64.b64encode(self.box.save()).decode()
                self.log.flush()
                write_atomic(ck, gzip.compress(json.dumps({"state": self.st, "tar": tar}).encode(), 1))
            tar = self.box.save()
        self.log.add(type="end", sync=True, state=self._summary_state())
        self.log.f.close()
        write_atomic(self.dir / "state.json", json.dumps(self._summary_state()).encode())
        write_atomic(final, tar)

    def _spaces(self):
        if self.s["comm"]:
            return {"team": {"uid": UID0, "files": self.project.visible}}
        own = split_modules(self.s["M"], self.s["N"], self.s["seed"])
        return {f"a{i:02d}": {"uid": UID0 + i, "files": render(self.project, only={m for m, o in own.items() if o == i})}
                for i in range(self.s["N"])}

    def _box(self, **q):
        r = self.box.call(**q)
        if not r["ok"] and q["op"] == "setup":
            raise InfraFailure(r["v"])
        return r

    def _active(self):
        act = [a for a in self.st["agents"] if not a["done"]]
        if self.s["org"] == "king" and not self.st.get("released"):
            king = self.st["agents"][0]
            if king["done"] or self.st["round"] > A.KING_ROUNDS or any(p["from"] == 0 for p in self.st["board"]):
                self.st["released"] = self.st["round"] + 1     # first round in which everyone works
            else:
                return [king]                              # waiting costs the others nothing
        return act[:1] if self.s["mode"] == "serial" else act

    # -------------------------------------------------------------- one round
    def _round(self):
        rnd = self.st["round"] = self.st["round"] + 1
        todo = []
        for a in self._active():
            body = A.next_body(a, self.cfg, MODEL_IDS[self.provider])
            if body is None:
                a["done"] = "allowance used up"
            else:
                todo.append((a, body))
        futs = [(a, self.pool.submit(self._ask, rnd, a, body)) for a, body in todo]
        got, err = [], None
        for a, f in futs:  # wait for all, so that every paid reply is saved
            try:
                got.append((a, f.result()))
            except Exception as e:
                err = err or e
        if err:
            raise err
        random.Random(f"order:{self.s['id']}:{rnd}").shuffle(got)
        for a, reply in got:
            self._act(rnd, a, reply)

    def _ask(self, rnd, a, body):
        key = (rnd, a["i"])
        if key in self.replies:  # paid for before a restart
            e = self.replies[key]
            settle_saved(self.client.ledger, self.provider, e["call"], e["reply"], A.meter_cost(a, e["reply"]["usage"]))
            return e["reply"]
        msgs = body["messages"]
        self.log.add(type="request", round=rnd, agent=a["i"], first=a["logged"], new=msgs[a["logged"]:], n=len(msgs),
                     max_tokens=body["max_tokens"], tool_choice=body.get("tool_choice"), sha=request_sha(msgs))
        meta = {"run": self.s["id"], "round": rnd, "agent": a["i"], "session": a["session"]}
        save = lambda cid, reply: self.log.add(type="reply", sync=True, round=rnd, agent=a["i"], call=cid, reply=reply)
        return self.client.call(body, meta, A.prompt_bound(a, self.cfg), save, lambda u: A.meter_cost(a, u))

    def _reasoning(self, msg):
        """DeepSeek refuses a request with tools when earlier reasoning is missing."""
        return {"reasoning_content": msg.get("reasoning_content") or ""} if self.resend and "reasoning_content" in msg else {}

    def _act(self, rnd, a, reply):
        msg, usage = json.loads(json.dumps(reply["message"])), reply["usage"]
        a["logged"] = len(a["messages"])
        if a["compacting"]:
            A.account(a, usage, self.resend, {"compaction": 1})
            if not (msg.get("content") or "").strip() and a["compact_tries"] < 2:
                a["compact_tries"] += 1      # it called a tool or wrote nothing: ask again
                a["pending"] = {"compaction": 1}
                a["messages"] += [{"role": "assistant", "content": "(no notes)", **self._reasoning(msg)}, {"role": "user", "content": A.COMPACT}]
                return
            m = A.Meter(**a["meter"])
            m.compacted()
            a.update(meter=m.state(), compacting=False, last_prompt=0, logged=0, compactions=a["compactions"] + 1, pending={"compaction": 1})
            a["messages"] = a["messages"][:1] + [{"role": "user", "content": A.NOTES + (msg.get("content") or "(empty)")}]
            return
        calls = A.parse_calls(msg)
        cats = {}
        for _, name, args in calls:
            c = A.category(name, args or {})
            cats[c] = cats.get(c, 0) + len(json.dumps(args or {}))
        A.account(a, usage, self.resend, cats or {"no action": 1})
        keep = {"role": "assistant", "content": msg.get("content") or ("" if calls else "(no text)"), **self._reasoning(msg)}
        if calls:
            keep["tool_calls"] = [{"id": cid, "type": "function", "function": {"name": n, "arguments": json.dumps(ar or {}, ensure_ascii=False)}} for cid, n, ar in calls]
        a["messages"].append(keep)
        cut = reply["finish"] == "length"
        a["cut_off"] += cut
        a["filtered"] += reply["finish"] == "content_filter"
        if not calls:
            if cut:
                a["messages"].append({"role": "user", "content": A.CUT_OFF})
            elif a["nudged"]:
                a["done"] = "quit"
            else:
                a["nudged"] = True
                a["messages"].append({"role": "user", "content": A.CONTINUE})
            a["pending"] = {"no action": 1}
            return
        results = []
        for n, (cid, name, args) in enumerate(calls):
            if n >= A.MAX_CALLS_PER_TURN:
                text = f"Not carried out: at most {A.MAX_CALLS_PER_TURN} tool calls per reply."
            elif args is None:
                text = "Not carried out: the arguments were not valid JSON" + (" because the reply was cut off." if cut else ".")
            else:
                text = self._tool(rnd, a, name, args)
            results.append(text)
            c = A.category(name, args or {})
            a["pending"][c] = a["pending"].get(c, 0) + len(text)
        left = max(0, a["meter"]["budget"] - a["meter"]["spent"]) * 100 // a["meter"]["budget"]
        status = f"\n[allowance left: {left}%; longest possible reply: {A.longest_reply(a, self.cfg, ''.join(results))} tokens"
        if self.s["comm"]:
            status += f"; unread posts: {len(self.st['board']) - a['board_seen']}"
        for n, ((cid, _, _), text) in enumerate(zip(calls, results)):
            a["messages"].append({"role": "tool", "tool_call_id": cid, "content": text + (status + "]" if n == len(calls) - 1 else "")})
        self.log.add(type="action", round=rnd, agent=a["i"], calls=[[n, ar] for _, n, ar in calls], results=results)

    def _tool(self, rnd, a, name, args):
        if self.s["comm"]:
            uid, ws = UID0, "team"
        else:
            uid, ws = UID0 + a["i"], f"a{a['i']:02d}"
        try:
            if any("\0" in str(args.get(k, "")) for k in ("path", "command")):
                return "Error: invalid arguments (NUL character)."
            if name == "read_file":
                off = max(0, int(args.get("offset") or 0))
                r = self._box(op="read", uid=uid, ws=ws, path=str(args["path"]), offset=off, limit=A.READ_LIMIT)
                if not r["ok"]:
                    return "Error: " + clean(r["v"], ws)
                v = r["v"]
                end = off + len(v["text"])
                return v["text"] + (f"\n[{v['size'] - end} more characters; continue with offset {end}]" if end < v["size"] else "")
            if name == "write_file":
                path = str(args["path"])
                r = self._box(op="write", uid=uid, ws=ws, path=path, content=str(args["content"]))
                if not r["ok"]:
                    return "Error: " + clean(r["v"], ws)
                self.st["writes"].append([rnd, a["i"], os.path.normpath(path)])
                return "Written."
            if name == "run_command":
                r = self._box(op="run", uid=uid, ws=ws, cmd=str(args["command"]), cpu=10, wall=20, limit=A.RUN_LIMIT)
                if not r["ok"]:
                    return "Error: " + clean(r["v"], ws)
                v = r["v"]
                self.st["writes"] += [[rnd, a["i"], p] for p in v["changed"]]
                more = f"\n[output cut: {v['size']} bytes in total]" if v["size"] > A.RUN_LIMIT else ""
                return f"[exit code: {v['code']}]\n{v['text']}{more}"
            if self.s["comm"] and name == "post_to_board":
                text = str(args["message"])[:A.POST_LIMIT]
                self.st["board"].append({"from": a["i"], "round": rnd, "text": text})
                if a["board_seen"] == len(self.st["board"]) - 1:
                    a["board_seen"] += 1  # own post is not unread
                over = len(str(args["message"])) - A.POST_LIMIT
                return "Posted." if over <= 0 else f"Posted, but cut off: the last {over} characters were over the limit and are lost."
            if self.s["comm"] and name == "read_board":
                out, size = [], 0
                while a["board_seen"] < len(self.st["board"]):
                    p = self.st["board"][a["board_seen"]]
                    line = f"#{a['board_seen'] + 1} from {'you' if p['from'] == a['i'] else 'member ' + str(p['from'] + 1)}: {p['text']}"
                    if out and size + len(line) > A.BOARD_LIMIT:
                        break
                    out.append(line)
                    size += len(line)
                    a["board_seen"] += 1
                return "\n".join(out) or "No unread posts."
            return f"Error: there is no tool named {name}."
        except (KeyError, TypeError, ValueError) as e:
            return f"Error: invalid arguments ({type(e).__name__})."

    # -------------------------------------------------------------- results
    def _summary_state(self):
        return {"rounds": self.st["round"], "released": self.st.get("released"), "board": self.st["board"], "writes": self.st["writes"],
                "agents": [{k: v for k, v in a.items() if k not in ("messages", "pending")} for a in self.st["agents"]]}

    def _finish(self, final, res):
        owner = None if self.s["comm"] else {m: f"a{o:02d}" for m, o in split_modules(self.s["M"], self.s["N"], self.s["seed"]).items()}
        sc = score(self.project, final.read_bytes(), owner)
        st = json.loads((self.dir / "state.json").read_text())
        writers = {}
        for _, i, p in st["writes"]:
            writers.setdefault(p, set()).add(i)
        paths = {f.path for f in self.project.fns.values()}
        ag = st["agents"]
        spend = {}
        for a in ag:
            for k, v in a["spend"].items():
                spend[k] = spend.get(k, 0) + v / 10**12
        real = self.client.ledger.db.execute  # read only
        with self.client.ledger.lock:
            real_cost = real("SELECT COALESCE(SUM(amount),0) FROM calls WHERE run=?", (self.s["id"],)).fetchone()[0]
        out = {**{k: self.s[k] for k in ("id", "block", "phase", "provider", "level", "N", "team_N", "M", "seed", "tag", "mode", "comm", "org")},
               "budget_usd": usd(self.s["budget"]), "Y": sc["Y"], "Y2": sc["Y2"], "unstable": sc["unstable"], "share": sc["Y"] / self.s["M"],
               "why": sc["why"], "rounds": st["rounds"], "posts": len(st["board"]), "released": st["released"], "same_start": same_start(st["writes"], paths),
               "spent_usd": sum(usd(a["meter"]["spent"]) for a in ag), "unused_usd": sum(usd(a["meter"]["budget"] - a["meter"]["spent"]) for a in ag),
               "real_usd": usd(real_cost), "spend_by_purpose_usd": spend,
               "tokens": {k: sum(a["tokens"][k] for a in ag) for k in ag[0]["tokens"]},
               "written": sum(f["written"] for f in sc["functions"].values()),
               "written_by_several": sum(len(w) > 1 for p, w in writers.items() if p in paths),
               "extra_writers": sum(len(w) - 1 for p, w in writers.items() if p in paths),
               "ended": {r: sum(a["done"] == r for a in ag) for r in {a["done"] for a in ag} if r},
               "compactions": sum(a["compactions"] for a in ag), "cut_off": sum(a["cut_off"] for a in ag), "filtered": sum(a["filtered"] for a in ag), "finished": time.time(),
               "calls": sum(a["calls"] for a in ag), "functions": sc["functions"], "version": json.loads((self.dir / "run.json").read_text())["version"]}
        write_atomic(res, json.dumps(out).encode())
        return out


def same_start(writes, paths):
    """How many agents began on a module that another agent also began on (first function file each one wrote)."""
    first = {}
    for _, i, p in writes:
        if p in paths:
            first.setdefault(i, p.split("/")[1])
    n = list(first.values())
    return {"agents": len(n), "shared": sum(n.count(m) > 1 for m in n)}


def clean(msg, ws):
    return str(msg).replace(f"/work/{ws}/", "")


def request_sha(messages):
    return hashlib.sha256(json.dumps(messages, ensure_ascii=False).encode()).hexdigest()[:16]


def rebuild_requests(events):
    """Full messages of every request from the compact log: {(round, agent): messages}. Checks the hashes."""
    out, cur, last = {}, {}, {}
    for e in events:
        if e["type"] == "request":
            last[e["round"], e["agent"]] = e  # a round repeated after a crash: the last one counts
    for (r, i), e in sorted(last.items()):
        cur[i] = cur.get(i, [])[:e["first"]] + e["new"]
        if len(cur[i]) != e["n"] or request_sha(cur[i]) != e["sha"]:
            raise ValueError(f"request {r}/{i} cannot be rebuilt")
        out[r, i] = list(cur[i])
    return out


def run_many(specs, client, raw_dir, workers=4, on_done=None):
    """Run a batch. Money, alarm or service trouble stops everything cleanly; calling again resumes."""
    results, errors = {}, {}
    pool = ThreadPoolExecutor(256)

    def one(s):
        if client.stop.is_set():
            return
        try:
            results[s["id"]] = Run(s, client, raw_dir, pool).execute()
            if results[s["id"]]["unstable"]:
                client.halt(f"{s['id']}: the two scorings differ; check the scorer")
            if on_done:
                on_done(results[s["id"]])
        except Exception as e:
            errors[s["id"]] = e
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(one, specs))
    pool.shutdown()
    return results, errors
