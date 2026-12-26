"""Building blocks for generated functions.

A function is a pipeline over one data type: a few STEPS (list -> list) and one
FINISH (list, k -> answer). Every block is (English sentence, Python lines) and
the two are generated together, so the specification and the reference solution
cannot drift apart. In the code, `x` is the working list, `k` the second
argument and `r` the answer.
"""

NAMES = ["ada", "bo", "cy", "dov", "eli", "fay", "gus", "hal"]
WORDS = ("amber basil cedar delta ember fjord grape hazel iris jolt kelp lemon maple noble "
         "ocean pearl quill river sage tulip umber violet willow yarrow zinc ash bay elm fir "
         "oak pine reed rose rush rye teak fern moss").split()


# ---------------------------------------------------------------- inputs
def in_ints(r):
    return [r.randint(-30, 60) for _ in range(r.randint(8, 14))]


def in_text(r):
    return " ".join(r.choice(WORDS) for _ in range(r.randint(8, 13)))


def in_records(r):
    return [[r.choice(NAMES), r.randint(-20, 60)] for _ in range(r.randint(8, 13))]


def in_intervals(r):
    out = []
    for _ in range(r.randint(6, 10)):
        s = r.randint(0, 80)
        out.append([s, s + r.randint(1, 16)])
    return out


# ---------------------------------------------------------------- helpers to build blocks
def P(**ranges):
    """Return a sampler for integer parameters."""
    return lambda rng: {n: rng.randint(lo, hi) for n, (lo, hi) in ranges.items()}


def B(text, code, **ranges):
    return {"text": text, "code": code.strip("\n").split("\n"), "params": P(**ranges)}


def fill(block, rng):
    p = block["params"](rng)
    p.update({f"{n}m1": v - 1 for n, v in list(p.items())})
    text, code = block["text"], block["code"]
    for n, v in p.items():
        text = text.replace("{%s}" % n, str(v))
        code = [c.replace("{%s}" % n, str(v)) for c in code]
    return text, code


RUN = """
best = cur = 0
prev = None
for v in x:
    cur = cur + 1 if prev is not None and v > prev else 1
    best = max(best, cur)
    prev = v
r = best * k + len(x)
"""

TYPES = {
    "ints": dict(
        sample=in_ints, arg="data is a non-empty list of integers.", prep="x = list(data)",
        scalar=("the largest value of the original input", "max(data)"),
        steps=[
            B("Remove every value that is divisible by {a}.", "x = [v for v in x if v % {a} != 0]", a=(2, 5)),
            B("Replace each value v with {a} * v - {b}.", "x = [{a} * v - {b} for v in x]", a=(2, 4), b=(1, 9)),
            B("Split the list into consecutive blocks of {a} values (the last block may be shorter) and reverse the order of the values inside each block.",
              "x = [v for i in range(0, len(x), {a}) for v in x[i:i + {a}][::-1]]", a=(2, 4)),
            B("Add to each value the value that stood {a} places before it at the start of this step; values with nothing {a} places before them stay the same.",
              "x = [v + (x[i - {a}] if i >= {a} else 0) for i, v in enumerate(x)]", a=(1, 3)),
            B("Sort the values by their remainder when divided by {a} (always a number from 0 to {am1}, also for negative values), smallest remainder first. Values with equal remainders keep their current order.",
              "x = sorted(x, key=lambda v: v % {a})", a=(3, 7)),
            B("Go through the list from left to right and keep a value only if it differs by at least {a} from the last value kept. The first value is always kept.",
              "kept = []\nfor v in x:\n    if not kept or abs(v - kept[-1]) >= {a}:\n        kept.append(v)\nx = kept", a=(8, 20)),
            B("Replace every value above {a} with {a}, and every value below -{b} with -{b}.",
              "x = [max(-{b}, min({a}, v)) for v in x]", a=(15, 35), b=(3, 12)),
        ],
        finish=[
            B("The answer is the largest sum of k neighbouring values, or the sum of the whole list if it has fewer than k values.",
              "r = max(sum(x[i:i + k]) for i in range(len(x) - k + 1)) if len(x) >= k else sum(x)"),
            B("The answer is the number of pairs of different positions in the list whose two values add up to a multiple of k + 1. Count each pair once.",
              "r = sum((x[i] + x[j]) % (k + 1) == 0 for i in range(len(x)) for j in range(i))"),
            B("The answer is the k-th smallest distinct value (k = 1 is the smallest), or 0 if there are fewer than k distinct values.",
              "s = sorted(set(x))\nr = s[k - 1] if len(s) >= k else 0"),
            B("Number the positions from 1. The answer is the sum of position * value, except that positions divisible by k + 1 are subtracted instead of added.",
              "r = sum((-1 if i % (k + 1) == 0 else 1) * i * v for i, v in enumerate(x, 1))"),
            B("Find the length of the longest run of neighbouring values in which each value is greater than the one before it (0 for an empty list). The answer is that length times k, plus the number of values in the list.", RUN),
        ]),
    "text": dict(
        sample=in_text, arg="data is a string of lowercase words separated by single spaces. Work on the list of words.", prep="x = data.split()",
        scalar=("the number of letters in the original input, not counting spaces", "len(data.replace(' ', ''))"),
        steps=[
            B("Remove every word with fewer than {a} letters.", "x = [w for w in x if len(w) >= {a}]", a=(4, 5)),
            B("Write every {a}. word backwards (word number {a}, {a} * 2, {a} * 3 and so on, counting from 1).",
              "x = [w[::-1] if i % {a} == 0 else w for i, w in enumerate(x, 1)]", a=(2, 3)),
            B("Move each letter {a} places forward in the alphabet, wrapping from z to a.",
              "x = [''.join(chr((ord(c) - 97 + {a}) % 26 + 97) for c in w) for w in x]", a=(1, 9)),
            B("If a word occurs more than once, keep only its last occurrence.",
              "x = [w for i, w in enumerate(x) if w not in x[i + 1:]]"),
            B("Sort the words by length, shortest first; words of equal length go in alphabetical order.", "x = sorted(x, key=lambda w: (len(w), w))"),
            B("Move the first {a} letters of each word to its end (a word with {a} or fewer letters stays the same).",
              "x = [w[{a}:] + w[:{a}] for w in x]", a=(1, 2)),
            B("Move the first {a} words to the end of the list, keeping their order.", "x = x[{a}:] + x[:{a}]", a=(1, 4)),
        ],
        finish=[
            B("The answer is a string: the first k words joined with '-'. Use all words if there are fewer than k, and '' if there are none.", "r = '-'.join(x[:k])"),
            B("The answer is a string made of the k-th letter of each word, in order, skipping words with fewer than k letters.", "r = ''.join(w[k - 1] for w in x if len(w) >= k)"),
            B("Join all words without spaces. The answer is a string made of every (k + 1)-th letter: letter number k + 1, 2 * (k + 1) and so on, counting from 1.",
              "r = ''.join(x)[k::k + 1]"),
            B("Join all words without spaces and count the letters. The answer is the k-th most frequent letter followed directly by its count, such as 'e7'. Letters with equal counts go in alphabetical order. If there are fewer than k different letters the answer is ''.",
              "s = ''.join(x)\no = sorted(set(s), key=lambda c: (-s.count(c), c))\nr = o[k - 1] + str(s.count(o[k - 1])) if len(o) >= k else ''"),
        ]),
    "records": dict(
        sample=in_records, arg="data is a non-empty list of [name, amount] items; amounts are integers and may be negative.", prep="x = [list(p) for p in data]",
        scalar=("the sum of all amounts in the original input", "sum(p[1] for p in data)"),
        steps=[
            B("Remove items whose amount is below {a}.", "x = [p for p in x if p[1] >= {a}]", a=(-8, 8)),
            B("Join neighbouring items that have the same name into one item whose amount is their sum.",
              "out = []\nfor n, v in x:\n    if out and out[-1][0] == n:\n        out[-1][1] += v\n    else:\n        out.append([n, v])\nx = out"),
            B("Lower every amount above {a} to {a}.", "x = [[n, min(v, {a})] for n, v in x]", a=(18, 40)),
            B("For names starting with a letter from a to d, change the sign of the amount.", "x = [[n, -v if n[0] <= 'd' else v] for n, v in x]"),
            B("Sort the items by amount, largest first; equal amounts go in alphabetical order of name.", "x = sorted(x, key=lambda p: (-p[1], p[0]))"),
            B("Keep only the first {a} items of each name.",
              "seen = {}\nout = []\nfor n, v in x:\n    seen[n] = seen.get(n, 0) + 1\n    if seen[n] <= {a}:\n        out.append([n, v])\nx = out", a=(1, 2)),
            B("Add {a} times its position to each amount, where the first item has position 0.", "x = [[n, v + {a} * i] for i, (n, v) in enumerate(x)]", a=(2, 6)),
        ],
        finish=[
            B("Total the amounts per name. The answer is the list of [name, total] items for the k names with the largest totals, largest first, equal totals in alphabetical order. Return all names if there are fewer than k.",
              "t = {}\nfor n, v in x:\n    t[n] = t.get(n, 0) + v\nr = [[n, t[n]] for n in sorted(t, key=lambda n: (-t[n], n))[:k]]"),
            B("The answer is the sum of the amounts of every item whose position is a multiple of k + 1, where the first item has position 0, minus the sum of all other amounts.",
              "r = sum(v if i % (k + 1) == 0 else -v for i, (n, v) in enumerate(x))"),
            B("The answer is the alphabetical list of names that occur in at least two items or have a total amount above 10 * k.",
              "c = {}\nt = {}\nfor n, v in x:\n    c[n] = c.get(n, 0) + 1\n    t[n] = t.get(n, 0) + v\nr = sorted(n for n in c if c[n] >= 2 or t[n] > 10 * k)"),
            B("Keep a balance that starts at 0 and add the amounts in order. Whenever the balance is above 20 * k after an addition, count one overflow and set it back to 0. The answer is the list [number of overflows, final balance].",
              "b = o = 0\nfor n, v in x:\n    b += v\n    if b > 20 * k:\n        o += 1\n        b = 0\nr = [o, b]"),
        ]),
    "intervals": dict(
        sample=in_intervals, arg="data is a non-empty list of [start, end] items with integers start < end. Each covers the whole numbers from start up to but not including end.", prep="x = [list(p) for p in data]",
        scalar=("the smallest start of the original input", "min(p[0] for p in data)"),
        steps=[
            B("Merge intervals that overlap or touch (one ends where another starts) until none do, and order the result by start.",
              "out = []\nfor s, e in sorted(x):\n    if out and s <= out[-1][1]:\n        out[-1][1] = max(out[-1][1], e)\n    else:\n        out.append([s, e])\nx = out"),
            B("Remove intervals shorter than {a} (length is end - start).", "x = [p for p in x if p[1] - p[0] >= {a}]", a=(4, 7)),
            B("Move the end of every interval {a} further.", "x = [[s, e + {a}] for s, e in x]", a=(1, 5)),
            B("Cut every interval down to the part between {a} and {b}, and remove intervals with nothing left.",
              "x = [[max(s, {a}), min(e, {b})] for s, e in x if max(s, {a}) < min(e, {b})]", a=(8, 25), b=(55, 80)),
            B("Shift every interval whose start is odd by {a} (add {a} to its start and end).", "x = [[s + {a}, e + {a}] if s % 2 else [s, e] for s, e in x]", a=(3, 12)),
            B("Sort the intervals by length, longest first; equal lengths go by smaller start first. Then remove the first one.",
              "x = sorted(x, key=lambda p: (p[0] - p[1], p[0]))[1:]"),
            B("Cut every interval longer than {a} into two: the first {a} numbers, and the rest directly after it in the list.",
              "x = [q for s, e in x for q in ([[s, s + {a}], [s + {a}, e]] if e - s > {a} else [[s, e]])]", a=(4, 8)),
        ],
        finish=[
            B("The answer is how many whole numbers are covered by at least k intervals.",
              "c = {}\nfor s, e in x:\n    for i in range(s, e):\n        c[i] = c.get(i, 0) + 1\nr = sum(v >= k for v in c.values())"),
            B("The answer is the sum of all covered whole numbers that are divisible by k + 1, counting each number once.",
              "r = sum(i for i in {i for s, e in x for i in range(s, e)} if i % (k + 1) == 0)"),
            B("The answer is the list of starts of the k longest intervals, longest first; equal lengths go by smaller start first. Use all intervals if there are fewer than k.",
              "r = [p[0] for p in sorted(x, key=lambda p: (p[0] - p[1], p[0]))[:k]]"),
            B("Number the intervals from 1 in their current order. The answer is the sum of number * length, leaving out intervals whose number is divisible by k + 1.",
              "r = sum(i * (e - s) for i, (s, e) in enumerate(x, 1) if i % (k + 1))"),
        ]),
}

DATA_TYPES = ["ints", "text", "records", "intervals"]   # the same for loose and linked projects
