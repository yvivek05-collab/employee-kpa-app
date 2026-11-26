"""Excel-like formulas for Custom Tables, parsed and evaluated safely (never Python eval).

Syntax
* Column references: [Approved Cost]  (the header text, any case). Another row of the same
  column: [Approved Cost]@3 (row number 3) or [Approved Cost]@PREV (the row above).
* Numbers 12, 12.5, 50% (= 0.5); text "abc"; TRUE / FALSE.
* Operators: + - * / ^ ( ) and & (join text); comparisons = <> < > <= >=.
* Functions: ROUND, ROUNDUP, ROUNDDOWN, ABS, SUM, AVERAGE, MIN, MAX, COUNT, IF, IFERROR, AND, OR,
  NOT, ISBLANK, DAYS, TODAY, DATE, YEAR, MONTH, DAY, CONCAT, LEN, UPPER, LOWER, PERCENT, and column
  totals COLSUM, COLAVG, COLMIN, COLMAX, COLCOUNT (argument: a column reference).
* Dates: Date - Date = days between them; Date + 5 = five days later.
A blank cell counts as 0 in arithmetic, as in Excel."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta


class FormulaError(Exception):
    """A formula that cannot be read (shown to the administrator before publishing)."""


class EvalError(Exception):
    """A formula that cannot be worked out for one row: #DIV/0!, #VALUE!, #REF!."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


FUNCTIONS = {
    "ROUND": (1, 2), "ROUNDUP": (1, 2), "ROUNDDOWN": (1, 2), "ABS": (1, 1),
    "SUM": (1, 99), "AVERAGE": (1, 99), "AVG": (1, 99), "MIN": (1, 99), "MAX": (1, 99), "COUNT": (1, 99),
    "IF": (2, 3), "IFERROR": (2, 2), "AND": (1, 99), "OR": (1, 99), "NOT": (1, 1), "ISBLANK": (1, 1),
    "DAYS": (2, 2), "TODAY": (0, 0), "DATE": (3, 3), "YEAR": (1, 1), "MONTH": (1, 1), "DAY": (1, 1),
    "CONCAT": (1, 99), "LEN": (1, 1), "UPPER": (1, 1), "LOWER": (1, 1), "PERCENT": (2, 2),
    "COLSUM": (1, 1), "COLAVG": (1, 1), "COLMIN": (1, 1), "COLMAX": (1, 1), "COLCOUNT": (1, 1),
}
COLUMN_FUNCTIONS = {"COLSUM", "COLAVG", "COLMIN", "COLMAX", "COLCOUNT"}
HELP = [
    ("ROUND(x, digits)", "Round to the given number of decimals"),
    ("SUM(a, b, …)", "Add values"), ("AVERAGE(a, b, …)", "Average of values"),
    ("MIN(a, b, …) / MAX(a, b, …)", "Smallest / largest value"),
    ("IF(condition, then, else)", "Choose a value, e.g. IF([Status] = \"Completed\", 100, [Progress %])"),
    ("AND(…) / OR(…) / NOT(x)", "Combine conditions"), ("IFERROR(x, fallback)", "Use fallback when x has an error"),
    ("DAYS(end, start)", "Days between two dates (same as end - start)"), ("TODAY()", "Today's date"),
    ("ISBLANK(x)", "TRUE when the cell is empty"), ("PERCENT(part, whole)", "part ÷ whole × 100"),
    ("COLSUM([Col]) / COLAVG / COLMIN / COLMAX / COLCOUNT", "Total of the whole column (all rows)"),
    ("[Col]@3 / [Col]@PREV", "Value of row 3 / of the row above"),
    ("CONCAT(a, b) or a & b", "Join text"),
]


# ------------------------------------------------------------------ tokenizer
@dataclass
class Tok:
    kind: str  # num str ref name op end
    value: object
    pos: int


OPS2 = ("<=", ">=", "<>", "!=")
OPS1 = set("+-*/^%&(),=<>@")


def tokenize(text: str) -> list[Tok]:
    out, i, n = [], 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
            continue
        if c.isdigit() or (c == "." and i + 1 < n and text[i + 1].isdigit()):
            j = i
            while j < n and (text[j].isdigit() or text[j] == "."):
                j += 1
            raw = text[i:j]
            if raw.count(".") > 1:
                raise FormulaError(f"Invalid number '{raw}' at position {i + 1}")
            out.append(Tok("num", float(raw), i))
            i = j
            continue
        if c == '"':
            j, buf = i + 1, []
            while True:
                if j >= n:
                    raise FormulaError(f"Text starting at position {i + 1} has no closing quote (\")")
                if text[j] == '"':
                    if j + 1 < n and text[j + 1] == '"':
                        buf.append('"')
                        j += 2
                        continue
                    break
                buf.append(text[j])
                j += 1
            out.append(Tok("str", "".join(buf), i))
            i = j + 1
            continue
        if c == "[":
            j = text.find("]", i)
            if j < 0:
                raise FormulaError(f"Column reference at position {i + 1} has no closing ']'")
            name = text[i + 1:j].strip()
            if not name:
                raise FormulaError(f"Empty column reference [] at position {i + 1}")
            out.append(Tok("ref", name, i))
            i = j + 1
            continue
        if c.isalpha() or c == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            out.append(Tok("name", text[i:j].upper(), i))
            i = j
            continue
        if text[i:i + 2] in OPS2:
            out.append(Tok("op", "<>" if text[i:i + 2] == "!=" else text[i:i + 2], i))
            i += 2
            continue
        if c in OPS1:
            out.append(Tok("op", c, i))
            i += 1
            continue
        raise FormulaError(f"Unexpected character '{c}' at position {i + 1}")
    out.append(Tok("end", None, n))
    return out


# ------------------------------------------------------------------ parser
class Parser:
    def __init__(self, text, resolve):
        self.toks = tokenize(text)
        self.i = 0
        self.resolve = resolve  # header text -> column key (raises FormulaError when unknown)

    def peek(self):
        return self.toks[self.i]

    def take(self):
        t = self.toks[self.i]
        self.i += 1
        return t

    def expect_op(self, op):
        t = self.take()
        if t.kind != "op" or t.value != op:
            raise FormulaError(f"Expected '{op}' at position {t.pos + 1}")
        return t

    def is_op(self, *ops):
        t = self.peek()
        return t.kind == "op" and t.value in ops

    def parse(self):
        if self.peek().kind == "op" and self.peek().value == "=":
            self.take()  # allow a leading "=" as in Excel
        if self.peek().kind == "end":
            raise FormulaError("The formula is empty")
        node = self.comparison()
        t = self.peek()
        if t.kind != "end":
            raise FormulaError(f"Unexpected '{t.value}' at position {t.pos + 1}")
        return node

    def comparison(self):
        node = self.concat()
        while self.is_op("=", "<>", "<", ">", "<=", ">="):
            op = self.take().value
            node = ("bin", op, node, self.concat())
        return node

    def concat(self):
        node = self.additive()
        while self.is_op("&"):
            self.take()
            node = ("bin", "&", node, self.additive())
        return node

    def additive(self):
        node = self.term()
        while self.is_op("+", "-"):
            op = self.take().value
            node = ("bin", op, node, self.term())
        return node

    def term(self):
        node = self.power()
        while self.is_op("*", "/"):
            op = self.take().value
            node = ("bin", op, node, self.power())
        return node

    def power(self):
        node = self.unary()
        if self.is_op("^"):
            self.take()
            node = ("bin", "^", node, self.power())
        return node

    def unary(self):
        if self.is_op("-"):
            self.take()
            return ("neg", self.unary())
        if self.is_op("+"):
            self.take()
            return self.unary()
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while self.is_op("%"):
            self.take()
            node = ("pct", node)
        return node

    def primary(self):
        t = self.take()
        if t.kind == "num":
            return ("num", t.value)
        if t.kind == "str":
            return ("str", t.value)
        if t.kind == "ref":
            key = self.resolve(t.value)
            row = None
            if self.is_op("@"):
                self.take()
                r = self.take()
                if r.kind == "num" and float(r.value).is_integer() and r.value >= 1:
                    row = int(r.value)
                elif r.kind == "name" and r.value == "PREV":
                    row = "PREV"
                else:
                    raise FormulaError(f"After '@' write a row number or PREV (position {r.pos + 1})")
            return ("ref", key, row)
        if t.kind == "name":
            if t.value in ("TRUE", "FALSE") and not self.is_op("("):
                return ("bool", t.value == "TRUE")
            if t.value not in FUNCTIONS:
                raise FormulaError(f"Unknown function '{t.value}' at position {t.pos + 1}. "
                                   "Column names must be written in square brackets, e.g. [Approved Cost]")
            self.expect_op("(")
            args = []
            if not self.is_op(")"):
                args.append(self.comparison())
                while self.is_op(","):
                    self.take()
                    args.append(self.comparison())
            self.expect_op(")")
            lo, hi = FUNCTIONS[t.value]
            if not lo <= len(args) <= hi:
                want = f"{lo}" if lo == hi else f"{lo} to {hi}"
                raise FormulaError(f"{t.value} takes {want} argument(s), {len(args)} given")
            if t.value in COLUMN_FUNCTIONS and (args[0][0] != "ref" or args[0][2] is not None):
                raise FormulaError(f"{t.value} needs one column reference, e.g. {t.value}([Approved Cost])")
            return ("call", t.value, args)
        if t.kind == "op" and t.value == "(":
            node = self.comparison()
            self.expect_op(")")
            return node
        if t.kind == "end":
            raise FormulaError("The formula ends too early: a value is missing")
        raise FormulaError(f"Unexpected '{t.value}' at position {t.pos + 1}")


@dataclass
class Compiled:
    text: str
    ast: tuple
    deps: set = field(default_factory=set)


def compile_formula(text: str, headers: dict[str, str]) -> Compiled:
    """headers: lower-cased header text (and column key) -> column key."""
    if len(text or "") > 2000:
        raise FormulaError("The formula is too long (2000 characters at most)")

    def resolve(name):
        key = headers.get(name.strip().lower())
        if not key:
            raise FormulaError(f"Column [{name}] does not exist in this table")
        return key

    ast = Parser(text or "", resolve).parse()
    deps: set = set()

    def walk(n):
        if n[0] == "ref":
            deps.add(n[1])
        elif n[0] == "bin":
            walk(n[2])
            walk(n[3])
        elif n[0] in ("neg", "pct"):
            walk(n[1])
        elif n[0] == "call":
            for a in n[2]:
                walk(a)

    walk(ast)
    return Compiled(text, ast, deps)


def order_formulas(formulas: dict[str, set]) -> list[str]:
    """Calculation order of formula columns (key -> referenced keys); raises on a circular reference."""
    order, state = [], {}

    def visit(k, path):
        if state.get(k) == 2:
            return
        if state.get(k) == 1:
            raise FormulaError("Circular reference: " + " → ".join(path + [k]))
        state[k] = 1
        for d in formulas[k]:
            if d in formulas:
                visit(d, path + [k])
        state[k] = 2
        order.append(k)

    for k in formulas:
        visit(k, [])
    return order


# ------------------------------------------------------------------ evaluation
def _num(v):
    if v is None or v == "":
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            raise EvalError("#NUM!")
        return float(v)
    if isinstance(v, (date, datetime)):
        raise EvalError("#VALUE!")
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        raise EvalError("#VALUE!")


def _text(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(round(v, 10))
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, list):
        return ", ".join(map(_text, v))
    return str(v)


def _truthy(v):
    if v is None or v == "":
        return False
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    if isinstance(v, str):
        if v.upper() in ("TRUE", "YES"):
            return True
        if v.upper() in ("FALSE", "NO"):
            return False
        raise EvalError("#VALUE!")
    return True


def _day(v):
    return v.date() if isinstance(v, datetime) else v


def _compare(op, a, b):
    if isinstance(a, (date, datetime)) or isinstance(b, (date, datetime)):
        blank_a, blank_b = a in (None, ""), b in (None, "")
        if blank_a or blank_b:
            if blank_a and blank_b:
                return op in ("=", "<=", ">=")
            return op == "<>"
        if not isinstance(a, (date, datetime)) or not isinstance(b, (date, datetime)):
            raise EvalError("#VALUE!")
        a, b = _day(a), _day(b)
    elif isinstance(a, str) or isinstance(b, str):
        if isinstance(a, (int, float)) and not isinstance(a, bool) or isinstance(b, (int, float)) and not isinstance(b, bool):
            try:
                a, b = _num(a), _num(b)
            except EvalError:
                a, b = _text(a).lower(), _text(b).lower()
        else:
            a, b = _text(a).lower(), _text(b).lower()
    else:
        a, b = _num(a), _num(b)
    return {"=": a == b, "<>": a != b, "<": a < b, ">": a > b, "<=": a <= b, ">=": a >= b}[op]


def _flatten(values):
    for v in values:
        if isinstance(v, list):
            yield from v
        else:
            yield v


class Context:
    """What a formula can read: this row, other rows by number, whole columns, today."""

    def __init__(self, rows: list[dict], today: date):
        self.rows = rows  # each: column key -> python value (date objects for dates)
        self.today = today

    def cell(self, index, key):
        if index < 0 or index >= len(self.rows):
            raise EvalError("#REF!")
        return self.rows[index].get(key)

    def column(self, key):
        return [r.get(key) for r in self.rows]


def evaluate(node, ctx: Context, index: int):
    kind = node[0]
    if kind in ("num", "str", "bool"):
        return node[1]
    if kind == "ref":
        _, key, row = node
        if row is None:
            return ctx.cell(index, key)
        target = index - 1 if row == "PREV" else row - 1
        if row == "PREV" and target < 0:
            return None
        return ctx.cell(target, key)
    if kind == "neg":
        return -_num(evaluate(node[1], ctx, index))
    if kind == "pct":
        return _num(evaluate(node[1], ctx, index)) / 100.0
    if kind == "bin":
        op = node[1]
        a = evaluate(node[2], ctx, index)
        b = evaluate(node[3], ctx, index)
        if op == "&":
            return _text(a) + _text(b)
        if op in ("=", "<>", "<", ">", "<=", ">="):
            return _compare(op, a, b)
        a_date, b_date = isinstance(a, (date, datetime)), isinstance(b, (date, datetime))
        if a_date or b_date:
            if op == "-" and a_date and b_date:
                return float((_day(a) - _day(b)).days)
            if op == "-" and a_date:
                return _day(a) - timedelta(days=int(_num(b)))
            if op == "+" and (a_date != b_date):
                d, n = (a, b) if a_date else (b, a)
                return _day(d) + timedelta(days=int(_num(n)))
            if (a_date and b in (None, "")) or (b_date and a in (None, "")):
                return None  # a date minus an empty date: no answer yet
            raise EvalError("#VALUE!")
        x, y = _num(a), _num(b)
        if op == "+":
            return x + y
        if op == "-":
            return x - y
        if op == "*":
            return x * y
        if op == "/":
            if y == 0:
                raise EvalError("#DIV/0!")
            return x / y
        if op == "^":
            try:
                r = x ** y
            except (OverflowError, ZeroDivisionError):
                raise EvalError("#NUM!")
            if isinstance(r, complex):
                raise EvalError("#NUM!")
            return float(r)
    if kind == "call":
        return _call(node[1], node[2], ctx, index)
    raise EvalError("#VALUE!")


def _round(x, digits, mode):
    digits = int(digits)
    factor = 10 ** digits
    if mode == "up":
        return math.copysign(math.ceil(abs(x) * factor - 1e-9) / factor, x)
    if mode == "down":
        return math.copysign(math.floor(abs(x) * factor + 1e-9) / factor, x)
    # Excel rounds halves away from zero (Python's round() does banker's rounding).
    return math.copysign(math.floor(abs(x) * factor + 0.5 + 1e-9) / factor, x)


def _call(name, args, ctx, index):
    ev = lambda n: evaluate(n, ctx, index)  # noqa: E731
    if name == "IF":
        if _truthy(ev(args[0])):
            return ev(args[1])
        return ev(args[2]) if len(args) > 2 else False
    if name == "IFERROR":
        try:
            return ev(args[0])
        except EvalError:
            return ev(args[1])
    if name in COLUMN_FUNCTIONS:
        values = [v for v in ctx.column(args[0][1]) if v not in (None, "")]
        if name == "COLCOUNT":
            return float(len(values))
        nums = [_num(v) for v in values if not isinstance(v, (date, datetime))]
        if name == "COLSUM":
            return float(sum(nums))
        if not nums:
            return None
        return {"COLAVG": sum(nums) / len(nums), "COLMIN": min(nums), "COLMAX": max(nums)}[name]
    if name == "TODAY":
        return ctx.today
    values = [ev(a) for a in args]
    if name in ("ROUND", "ROUNDUP", "ROUNDDOWN"):
        digits = _num(values[1]) if len(values) > 1 else 0
        return _round(_num(values[0]), digits, {"ROUND": "half", "ROUNDUP": "up", "ROUNDDOWN": "down"}[name])
    if name == "ABS":
        return abs(_num(values[0]))
    if name in ("SUM", "AVERAGE", "AVG", "MIN", "MAX", "COUNT"):
        flat = [v for v in _flatten(values) if v not in (None, "")]
        if name == "COUNT":
            return float(len(flat))
        nums = [_num(v) for v in flat]
        if name == "SUM":
            return float(sum(nums))
        if not nums:
            return None
        return {"AVERAGE": lambda: sum(nums) / len(nums), "AVG": lambda: sum(nums) / len(nums),
                "MIN": lambda: min(nums), "MAX": lambda: max(nums)}[name]()
    if name == "AND":
        return all(_truthy(v) for v in values)
    if name == "OR":
        return any(_truthy(v) for v in values)
    if name == "NOT":
        return not _truthy(values[0])
    if name == "ISBLANK":
        return values[0] in (None, "") or values[0] == []
    if name == "DAYS":
        end, start = values
        if end in (None, "") or start in (None, ""):
            return None
        if not isinstance(end, (date, datetime)) or not isinstance(start, (date, datetime)):
            raise EvalError("#VALUE!")
        return float((_day(end) - _day(start)).days)
    if name == "DATE":
        try:
            return date(int(_num(values[0])), int(_num(values[1])), int(_num(values[2])))
        except ValueError:
            raise EvalError("#NUM!")
    if name in ("YEAR", "MONTH", "DAY"):
        d = values[0]
        if d in (None, ""):
            return None
        if not isinstance(d, (date, datetime)):
            raise EvalError("#VALUE!")
        return float({"YEAR": d.year, "MONTH": d.month, "DAY": d.day}[name])
    if name == "CONCAT":
        return "".join(_text(v) for v in values)
    if name == "LEN":
        return float(len(_text(values[0])))
    if name == "UPPER":
        return _text(values[0]).upper()
    if name == "LOWER":
        return _text(values[0]).lower()
    if name == "PERCENT":
        whole = _num(values[1])
        if whole == 0:
            raise EvalError("#DIV/0!")
        return _num(values[0]) / whole * 100.0
    raise EvalError("#NAME?")
