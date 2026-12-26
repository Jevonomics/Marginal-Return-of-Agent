"""One agent: its prompt, tools, context and allowance. Identical for every agent and team size."""
import hashlib
import json
import random
import re

from .money import Meter, cost

READ_LIMIT, RUN_LIMIT, POST_LIMIT, BOARD_LIMIT = 20_000, 4_000, 1_000, 8_000
MAX_CALLS_PER_TURN = 8
TOKENS_PER_BYTE, MARGIN = 0.35, 1.3   # first guess; afterwards measured from the agent's own calls

PROMPT = """Session {session}

You are a software engineer. Your team is building a Python library from a written specification.
Team size: {team}. {organisation}

The project
- INDEX.md lists the specification pages. Each page in spec/ specifies the functions of one module.
- Each function goes in its own file, at the path given in its specification. The file must define the function under exactly the given name. Create only what the specification asks for.
- Use Python 3.13 and its standard library. Each file is loaded on its own, with the project folder on the import path.
{sharing}
How the work is judged
- The result is the number of functions that behave exactly as specified. Each function is tested on inputs that are not shown in the specification.

Working
- Act through the tools. You can make several tool calls in one reply.
- One reply can be at most {limit} tokens long, and shorter when little allowance is left. A longer reply is cut off, and all tool calls in it are lost. Write a few files per reply.
- You have a limited allowance. Everything you read and write uses it up, and the amount left is shown after each step. The project may be larger than the allowance covers. Keep working until the allowance is used up or nothing is left to do.
- Work in small parts: read the specification of a few functions, write their files, then go on to the next. Only files that have been written count. Anything unfinished when the allowance runs out is lost.
- The specification cannot be changed. The folder scratch/ is free for your own use."""

SELF = "Every team member has these same instructions. There is no manager: members decide for themselves what to work on."
BOSS = "Every team member has these same instructions, apart from the manager's own. Member 1 is the manager and decides who works on what. You are member {me}. "
# How the team is organised is the only thing that differs between the team types.
ORGS = {
    "none": SELF,
    "told": SELF + " The other members are exact copies of you: the same AI model with these same instructions.",
    "dice": SELF + " Each member has been given a starting module drawn at random. Yours is {start}: begin there and continue in order, going on from {first} after {last}.",
    "king": BOSS + "The manager has already posted assignments on the message board. Read them before you start, and follow yours. If you finish it, read the board again for further work, or choose modules that nobody has been assigned.",
    "king, manager": BOSS + "You are the manager. The other members cannot start until your first post on the message board, so look at the index and then post the assignments for all members, yourself included. After that, work on your own share.",
}
KING_ROUNDS = 10      # the others stop waiting for a manager who has not posted by then

SHARED = "- All members work in the same project folder and share one message board. Everyone can read every file and every post.\n"
ALONE = "- You have your own project folder.\n"
CONTINUE = "You stopped without using a tool. If there is work left, continue. If nothing is left to do, reply without using a tool."
CUT_OFF = "Your reply was cut off at the length limit. Any tool calls in it were lost and have not been carried out. Use shorter replies."
COMPACT = ("Your conversation is getting long and will now be replaced by your own notes. Write the notes you need to continue: "
           "what is finished, what you are working on, what you still plan to do, and any agreements to respect. Do not use tools in this reply.")
NOTES = "Your notes from earlier in this session:\n\n"


def _tool(name, desc, **props):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": {k: v[0] for k, v in props.items()},
        "required": [k for k, v in props.items() if v[1]], "additionalProperties": False}}}


S, I = {"type": "string"}, {"type": "integer"}
TOOLS = [
    _tool("read_file", f"Read a file. Returns up to {READ_LIMIT} characters from the given offset.", path=(S, 1), offset=(I, 0)),
    _tool("write_file", "Create or replace a file.", path=(S, 1), content=(S, 1)),
    _tool("run_command", "Run a shell command in the project folder. There is no network. Time limit 10 seconds.", command=(S, 1)),
    _tool("post_to_board", f"Post a message of up to {POST_LIMIT} characters to the message board.", message=(S, 1)),
    _tool("read_board", "Read the posts you have not read yet.", ),
]


def organisation(run_id, i, cfg):
    org, mods = cfg.get("org", "none"), cfg.get("modules", 1)
    start = random.Random(f"dice:{run_id}:{i}").randrange(mods)      # independent draws: two agents can get the same one
    return ORGS["king, manager" if org == "king" and i == 0 else org].format(me=i + 1, start=f"m{start:03d}", first="m000", last=f"m{mods - 1:03d}")


def new_agent(run_id, i, cfg):
    session = hashlib.sha256(f"{run_id}:{i}".encode()).hexdigest()[:16]
    prompt = PROMPT.format(session=session, team=cfg["team"], organisation=organisation(run_id, i, cfg), sharing=SHARED if cfg["board"] else ALONE, limit=cfg["max_output"])
    return {"i": i, "session": session, "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": "Start working."}],
            "logged": 0, "meter": Meter(cfg["provider"], cfg["budget"]).state(), "board_seen": 0, "nudged": False,
            "done": None, "compacting": False, "compact_tries": 0, "last_prompt": 0, "tokens_per_byte": TOKENS_PER_BYTE, "filtered": 0, "calls": 0, "compactions": 0, "cut_off": 0,
            "pending": {"start": 1}, "spend": {}, "tokens": {"new_input": 0, "known_input": 0, "output": 0, "reasoning": 0}}


def tools_for(cfg):
    return TOOLS if cfg["board"] else TOOLS[:3]


def prompt_bound(a, cfg):
    """More tokens than the prompt can have: a token is at least one byte."""
    n = len(json.dumps([a["messages"], tools_for(cfg)], ensure_ascii=False).encode())
    return n + 30 * len(a["messages"]) + 300


def next_body(a, cfg, model):
    """The next request, or None when the agent cannot afford one."""
    if a["last_prompt"] > cfg["compact_at"] and not a["compacting"]:
        a["compacting"], a["compact_tries"] = True, 0
        a["messages"].append({"role": "user", "content": COMPACT})
    m = Meter(**a["meter"])
    new = a["messages"][a["logged"]:]
    # Expected prompt size: the known size of the last prompt plus an estimate for what is new. The strict
    # one-token-per-byte bound is used for the ledger only; here it would retire agents with money left.
    est = lambda x: int(len(json.dumps(x, ensure_ascii=False).encode()) * a["tokens_per_byte"] * MARGIN)
    if a["calls"] and a["logged"]:
        fresh = [x for x in new if x["role"] != "assistant"]     # its own reply is already counted in `prior`
        upper = m.prior + est(fresh) + 10 * len(new)
    else:
        upper = est([a["messages"], tools_for(cfg)])
    out = min(cfg["max_output"], m.affordable_output(upper))
    if out < cfg["min_output"]:
        return None
    b = {"model": model, "messages": a["messages"], "tools": tools_for(cfg), "max_tokens": out, **cfg["params"]}
    return b      # no tool_choice: Meta accepts only "auto"


def longest_reply(a, cfg, new_text):
    """Output tokens the agent can still afford after paying for the text it is about to read (rounded down)."""
    m = Meter(**a["meter"])
    out = m.affordable_output(m.prior + int(len(new_text.encode()) * a["tokens_per_byte"] * MARGIN))
    return min(cfg["max_output"], out // 100 * 100)


def category(name, args):
    if name in ("post_to_board", "read_board"):
        return "board"
    if name == "read_file":
        p = str(args.get("path", ""))
        return "orientation" if "INDEX" in p else "spec" if "spec" in p else "code"
    if name == "run_command":
        c = str(args.get("command", ""))
        if re.match(r"\s*(ls|find|tree|cat\s+INDEX|head\s+INDEX|grep\b.*INDEX)", c):
            return "orientation"
        return "spec" if "spec/" in c else "code"
    return "code"


def _share(total, weights):
    s = sum(weights.values()) or 1
    return {k: total * w / s for k, w in weights.items()}


def account(a, usage, resend_reasoning, cats):
    """Charge a call to the allowance and split its cost by purpose."""
    m = Meter(**a["meter"])
    resent = usage["output"] - (0 if resend_reasoning else usage["reasoning"])
    c = m.charge(usage["prompt"], usage["output"], resent)
    p = a["meter"]["provider"]
    parts = [_share(cost(p, c["new_input"], 0, 0), a["pending"]), {"context": cost(p, c["known_input"], c["known_input"], 0)},
             _share(cost(p, 0, 0, c["output"]), cats)]
    for part in parts:
        for k, v in part.items():
            a["spend"][k] = a["spend"].get(k, 0) + v
    a["meter"] = m.state()
    a["last_prompt"] = usage["prompt"]
    size = len(json.dumps([a["messages"], TOOLS], ensure_ascii=False).encode())
    a["tokens_per_byte"] = usage["prompt"] / size
    a["calls"] += 1
    for k in ("new_input", "known_input", "output"):
        a["tokens"][k] += c[k]
    a["tokens"]["reasoning"] += usage["reasoning"]
    a["pending"] = {}
    return c["cost"]


def meter_cost(a, usage):
    """Cost of a call on the experiment meter, without charging it."""
    return Meter(**a["meter"]).charge(usage["prompt"], usage["output"], 0)["cost"]


def scrub(x):
    """Replace characters that cannot be written as UTF-8 (half of a surrogate pair)."""
    if isinstance(x, str):
        return x.encode("utf-8", "replace").decode()
    if isinstance(x, list):
        return [scrub(v) for v in x]
    if isinstance(x, dict):
        return {scrub(k): scrub(v) for k, v in x.items()}
    return x


def parse_calls(msg):
    """Tool calls as (id, name, args or None). Broken arguments are replaced so the history stays valid."""
    out = []
    for i, tc in enumerate(msg.get("tool_calls") or []):
        f = tc["function"]
        try:
            args = scrub(json.loads(f.get("arguments") or "{}"))
            assert isinstance(args, dict)
        except (ValueError, AssertionError):
            args = None
            f["arguments"] = "{}"
        out.append((tc.get("id") or f"call_{i}", f["name"], args))
    return out
