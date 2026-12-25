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


def in_grid(r):
    w = r.randint(3, 5)
    return [[r.randint(-9, 20) for _ in range(w)] for _ in range(r.randint(3, 6))]


def in_commands(r):
    return [[r.choice(["add", "sub", "mul", "neg"]), r.randint(1, 9)] for _ in range(r.randint(8, 13))]


def in_digits(r):
    return [r.randint(0, 9999) for _ in range(r.randint(7, 12))]


def in_marks(r):
    return "".join(r.choice("aabbcd.#") for _ in range(r.randint(16, 28)))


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
    "grid": dict(
        sample=in_grid, arg="data is a grid: a non-empty list of rows of equal, non-zero length, holding integers.", prep="x = [list(p) for p in data]",
        steps=[
            B("Turn the grid a quarter turn clockwise.", "x = [list(p) for p in zip(*x[::-1])]"),
            B("Swap rows and columns (the first row becomes the first column).", "x = [list(p) for p in zip(*x)]"),
            B("Shift each row to the left by its row number, counting rows from 0; values pushed out on the left come back on the right.",
              "x = [p[i % len(p):] + p[:i % len(p)] for i, p in enumerate(x)]"),
            B("Replace every value below {a} with {b}.", "x = [[{b} if v < {a} else v for v in p] for p in x]", a=(0, 6), b=(7, 15)),
            B("Reverse every second row, starting with the second one.", "x = [p[::-1] if i % 2 else p for i, p in enumerate(x)]"),
            B("Sort the rows by their sum, smallest first; rows with equal sums keep their current order.", "x = sorted(x, key=sum)"),
            B("Add {a} to every value whose row number plus column number is even, counting both from 0.",
              "x = [[v + {a} if (i + j) % 2 == 0 else v for j, v in enumerate(p)] for i, p in enumerate(x)]", a=(2, 9)),
        ],
        finish=[
            B("Read the grid row by row into one list. The answer is the list of every (k + 1)-th value, starting with the first value.", "r = [v for p in x for v in p][::k + 1]"),
            B("Count rows and columns from 0. The answer is the sum of the values whose row number minus column number is a multiple of k + 1.",
              "r = sum(v for i, p in enumerate(x) for j, v in enumerate(p) if (i - j) % (k + 1) == 0)"),
            B("The answer is the list of column sums, from left to right, where each column's k-th value from the top is counted twice (if the column has that many values).",
              "r = [sum(c) + (c[k - 1] if len(c) >= k else 0) for c in zip(*x)]"),
            B("For each row take its k-th largest value, counting repeated values separately, or its smallest value if the row has fewer than k values. The answer is the list of these values in row order.",
              "r = [sorted(p, reverse=True)[min(k, len(p)) - 1] for p in x]"),
        ]),
    "commands": dict(
        sample=in_commands, arg="data is a non-empty list of [command, n] items; command is 'add', 'sub', 'mul' or 'neg' and n is a positive integer.", prep="x = [list(p) for p in data]",
        steps=[
            B("Remove every 'neg' item that directly follows another 'neg' item in the list as it was at the start of this step.",
              "x = [p for i, p in enumerate(x) if not (p[0] == 'neg' and i and x[i - 1][0] == 'neg')]"),
            B("Turn every 'sub' with n greater than {a} into an 'add' with the same n.", "x = [['add', n] if c == 'sub' and n > {a} else [c, n] for c, n in x]", a=(2, 6)),
            B("After every 'mul' item insert the item ['add', {a}].", "x = [q for p in x for q in ([p, ['add', {a}]] if p[0] == 'mul' else [p])]", a=(1, 9)),
            B("Remove every {a}. item (item number {a}, {a} * 2 and so on, counting from 1).", "x = [p for i, p in enumerate(x, 1) if i % {a}]", a=(3, 5)),
            B("Replace every n with the remainder of n divided by {a}, plus 1.", "x = [[c, n % {a} + 1] for c, n in x]", a=(3, 6)),
            B("Move all 'neg' items to the end of the list, keeping the order within both groups.", "x = [p for p in x if p[0] != 'neg'] + [p for p in x if p[0] == 'neg']"),
            B("Reverse the order of the items.", "x = x[::-1]"),
        ],
        finish=[
            B("Start with the number k and run the items in order: 'add' adds n, 'sub' subtracts n, 'mul' multiplies by n, 'neg' changes the sign and then adds n. After every item replace the number by its remainder when divided by 997 (always 0 to 996). The answer is the final number.",
              "r = k\nfor c, n in x:\n    r = {'add': r + n, 'sub': r - n, 'mul': r * n, 'neg': -r + n}[c] % 997"),
            B("Start with the number 10 * k and run the items in order: 'add' adds n, 'sub' subtracts n, 'mul' adds 2 * n and 'neg' subtracts 3 * n. Whenever the number is below 0 after an item, set it to 0 straight away. The answer is the list [highest number reached after any item, final number]; with no items it is [10 * k, 10 * k].",
              "v = 10 * k\nh = []\nfor c, n in x:\n    v = max(0, v + {'add': n, 'sub': -n, 'mul': 2 * n, 'neg': -3 * n}[c])\n    h.append(v)\nr = [max(h), v] if h else [v, v]"),
            B("Keep one number per command, all starting at k. For each item in order multiply that command's number by 3, add n, and replace it by its remainder when divided by 101. The answer is the list of the four numbers in the order add, sub, mul, neg.",
              "t = {'add': k, 'sub': k, 'mul': k, 'neg': k}\nfor c, n in x:\n    t[c] = (t[c] * 3 + n) % 101\nr = [t[c] for c in ('add', 'sub', 'mul', 'neg')]"),
        ]),
    "digits": dict(
        sample=in_digits, arg="data is a non-empty list of integers from 0 to 9999.", prep="x = list(data)",
        steps=[
            B("Reverse the decimal digits of each number, dropping leading zeros of the result (120 becomes 21, 0 stays 0).", "x = [int(str(v)[::-1]) for v in x]"),
            B("Add to each number the sum of its decimal digits.", "x = [v + sum(map(int, str(v))) for v in x]"),
            B("Remove numbers that contain the digit {a}.", "x = [v for v in x if '{a}' not in str(v)]", a=(0, 9)),
            B("Halve every even number and multiply every odd number by 3.", "x = [v // 2 if v % 2 == 0 else v * 3 for v in x]"),
            B("Replace each number by its remainder when divided by {a}.", "x = [v % {a} for v in x]", a=(101, 899)),
            B("Sort the numbers by their last digit, smallest first; numbers with the same last digit keep their current order.", "x = sorted(x, key=lambda v: v % 10)"),
            B("Replace each number, except the first, by the absolute difference between it and the number before it. Use the values from the start of this step.",
              "x = [abs(v - x[i - 1]) if i else v for i, v in enumerate(x)]"),
        ],
        finish=[
            B("Write each number in base k + 1 (0 is written as 0). The answer is the sum of all the digits written." " For k = 1 this is the number of ones in binary.",
              "r = 0\nfor v in x:\n    while v:\n        r += v % (k + 1)\n        v //= k + 1"),
            B("Start with 0. For each number in order, multiply the running result by 10 * k + 1, add the number, and take the remainder when divided by 9973. The answer is the final result.",
              "r = 0\nfor v in x:\n    r = (r * (10 * k + 1) + v) % 9973"),
            B("The answer is a string: the k-th decimal digit from the right of each number, in order, using '0' where a number has fewer digits.",
              "r = ''.join(str(v // 10 ** (k - 1) % 10) for v in x)"),
            B("The answer is the list of the k largest numbers in their current order in the list. If equal numbers compete for the last places, prefer the earlier ones. Use the whole list if it has fewer than k numbers.",
              "o = sorted(sorted(range(len(x)), key=lambda i: (-x[i], i))[:k])\nr = [x[i] for i in o]"),
        ]),
    "marks": dict(
        sample=in_marks, arg="data is a non-empty string made of the characters a, b, c, d, '.' and '#'.", prep="x = data",
        steps=[
            B("Delete every '.' that stands directly before a '#'.", "x = x.replace('.#', '#')"),
            B("Go from left to right with an empty result. Append each character, but when the character is '#', remove the last character of the result instead (if there is one).",
              "out = []\nfor c in x:\n    if c != '#':\n        out.append(c)\n    elif out:\n        out.pop()\nx = ''.join(out)"),
            B("Replace every run of the same character that is {a} or more long with just {am1} of that character.",
              "out = ''\nfor c in x:\n    if not (len(out) >= {am1} and out[-{am1}:] == c * {am1}):\n        out += c\nx = out", a=(2, 3)),
            B("Change every a to b and every b to a, at the same time.", "x = x.translate(str.maketrans('ab', 'ba'))"),
            B("Cut the string into pieces of {a} characters (the last may be shorter) and put the pieces in reverse order, without changing the pieces.",
              "x = ''.join([x[i:i + {a}] for i in range(0, len(x), {a})][::-1])", a=(3, 6)),
            B("Insert a 'd' after every {a}. character (character number {a}, {a} * 2 and so on).",
              "x = ''.join(c + 'd' if i % {a} == 0 else c for i, c in enumerate(x, 1))", a=(3, 6)),
            B("Delete the first {a} letters c or d that occur in the string (all of them if there are fewer).",
              "n = 0\nout = ''\nfor c in x:\n    if c in 'cd' and n < {a}:\n        n += 1\n    else:\n        out += c\nx = out", a=(1, 3)),
        ],
        finish=[
            B("The answer is a string: each run of equal characters written as the character followed by the run's length, keeping only runs of length k or shorter.",
              "import itertools\nr = ''\nfor c, g in itertools.groupby(x):\n    n = len(list(g))\n    if n <= k:\n        r += c + str(n)"),
            B("Score a = 1, b = 2, c = 3, d = 4, and 0 for other characters. Number positions from 1. The answer is the sum of score * position over all positions that are not divisible by k + 1.",
              "r = sum(' abcd'.find(c) * i for i, c in enumerate(x, 1) if c in 'abcd' and i % (k + 1))"),
            B("The answer is the number of different substrings of length k + 1 that occur in the string, multiplied by 100, plus the length of the string.",
              "r = 100 * len({x[i:i + k + 1] for i in range(len(x) - k)}) + len(x)"),
            B("The answer is the list of the first k positions (counting from 0) at which the letter a or b stands directly before a different character. List fewer if there are fewer.",
              "r = [i for i in range(len(x) - 1) if x[i] in 'ab' and x[i + 1] != x[i]][:k]"),
        ]),
}

LOOSE_TYPES = ["ints", "text", "records", "intervals", "grid", "commands", "digits", "marks"]
LINKED_TYPES = ["ints", "text", "records", "intervals"]
