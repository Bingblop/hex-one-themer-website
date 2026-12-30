"""A small evaluator for the plain Kotlin the app's guide is written in.

The in-app guide is code: `GuideContent.chapters()` puts chapters together from string resources,
app constants, `if` choices and list builders. `build_guide.py` runs that code here instead of
copying its text by hand, so the website's User Guide always says what the app says and no Android
build is needed.

It covers objects, enums, data classes, functions, extension functions, lambdas, `if`, `when`, `for`
and the collection and string calls such code uses. It never guesses: anything it does not know
stops the run with the file and line (`KotlinError`), so a new pattern in the app is noticed
instead of quietly leaving text out.
"""

from __future__ import annotations

import re
from pathlib import Path


class KotlinError(Exception):
    """Something in the source this evaluator does not know, or a name it cannot find."""


# ---------------------------------------------------------------------------------------- lexer

class Token:
    __slots__ = ("kind", "value", "newline", "line")

    def __init__(self, kind, value, newline, line):
        self.kind, self.value, self.newline, self.line = kind, value, newline, line

    def __repr__(self):
        return f"{self.kind}:{self.value!r}@{self.line}"


OPERATORS = (
    "...", "===", "!==", "?.", "?:", "::", "->", "..", "==", "!=", "<=", ">=", "&&", "||", "!!",
    "+=", "-=", "++", "--", "{", "}", "(", ")", "[", "]", "<", ">", "=", "+", "-", "*", "/", "%",
    "!", "?", ":", ",", ".", ";", "@", "&", "|",
)
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "'": "'", '"': '"', "\\": "\\", "$": "$"}
NUMBER = re.compile(r"0[xX][0-9a-fA-F_]+[uUL]*|\d[\d_]*(\.\d[\d_]*)?([eE][+-]?\d+)?[fFLuU]*")
IDENTIFIER = re.compile(r"[^\W\d]\w*")


def tokenize(source: str, first_line: int = 1) -> list[Token]:
    tokens: list[Token] = []
    i, line, newline, end = 0, first_line, True, len(source)

    def add(kind, value, at):
        nonlocal newline
        tokens.append(Token(kind, value, newline, at))
        newline = False

    while i < end:
        c = source[i]
        if c == "\n":
            i, line, newline = i + 1, line + 1, True
        elif c.isspace():
            i += 1
        elif source.startswith("//", i):
            i = source.find("\n", i)
            i = end if i < 0 else i
        elif source.startswith("/*", i):
            depth, i = 1, i + 2
            while depth:
                if i >= end:
                    raise KotlinError(f"line {line}: a comment never ends")
                if source.startswith("/*", i):
                    depth, i = depth + 1, i + 2
                elif source.startswith("*/", i):
                    depth, i = depth - 1, i + 2
                else:
                    line += source[i] == "\n"
                    newline = newline or source[i] == "\n"
                    i += 1
        elif c == '"':
            at = line
            parts, i, line = _string(source, i, line)
            add("str", parts, at)
        elif c == "'":
            if source[i + 1] == "\\":
                if source[i + 2] == "u":
                    add("char", chr(int(source[i + 3:i + 7], 16)), line)
                    i += 8
                else:
                    add("char", ESCAPES[source[i + 2]], line)
                    i += 4
            else:
                add("char", source[i + 1], line)
                i += 3
        elif c == "`":
            stop = source.index("`", i + 1)
            add("id", source[i + 1:stop], line)
            i = stop + 1
        elif c.isdigit():
            match = NUMBER.match(source, i)
            add("num", match.group(), line)
            i = match.end()
        elif match := IDENTIFIER.match(source, i):
            add("id", match.group(), line)
            i = match.end()
        else:
            operator = next((op for op in OPERATORS if source.startswith(op, i)), None)
            if operator is None:
                raise KotlinError(f"line {line}: unexpected character {c!r}")
            add("op", operator, line)
            i += len(operator)
    newline = True
    add("eof", "", line)
    return tokens


class StringParts(list):
    """The value of a string token. It never equals an operator or a name."""

    __hash__ = object.__hash__


def _string(source, i, line):
    """The parts of the string literal at [i]: plain text, and token lists for `$x` and `${...}`."""
    raw = source.startswith('"""', i)
    quote = '"""' if raw else '"'
    i += len(quote)
    parts, plain = StringParts(), []

    def flush():
        if plain:
            parts.append("".join(plain))
            plain.clear()

    while not source.startswith(quote, i):
        c = source[i]
        if c == "\\" and not raw:
            if source[i + 1] == "u":
                plain.append(chr(int(source[i + 2:i + 6], 16)))
                i += 6
            else:
                plain.append(ESCAPES[source[i + 1]])
                i += 2
        elif c == "$" and source[i + 1] == "{":
            depth, j = 1, i + 2
            while depth:
                if source[j] == '"':
                    _, j, _ = _string(source, j, line)
                    continue
                if source[j] == "'":
                    j = source.index("'", j + (3 if source[j + 1] == "\\" else 2)) + 1
                    continue
                depth += {"{": 1, "}": -1}.get(source[j], 0)
                j += 1
            flush()
            parts.append(tokenize(source[i + 2:j - 1], line))
            i = j
        elif c == "$" and (match := IDENTIFIER.match(source, i + 1)):
            flush()
            parts.append(tokenize(match.group(), line))
            i = match.end()
        else:
            line += c == "\n"
            plain.append(c)
            i += 1
    flush()
    return parts, i + len(quote), line


# ----------------------------------------------------------------------------------- declarations

MODIFIERS = {
    "private", "internal", "public", "protected", "override", "open", "abstract", "final", "const",
    "lateinit", "inline", "suspend", "operator", "infix", "data", "enum", "sealed", "companion",
    "inner", "tailrec", "external", "value", "annotation", "vararg", "crossinline", "noinline",
}
CLOSERS = {"(": ")", "[": "]", "{": "}"}
CONTINUES = {".", "?.", "?:", "&&", "||", "else", "as", "->"}
WAITS = {"=", "+", "-", "*", "/", "%", "&&", "||", "?:", ".", "?.", ",", "->", "==", "!=", "<", ">", "<=", ">=", "else", "in", "to", "until", "or", "and", "xor", "shl", "shr", "ushr"}


class Param:
    def __init__(self, name, default, vararg, type_name=None):
        self.name, self.default, self.vararg, self.type_name = name, default, vararg, type_name


class Decl:
    """A function, property, class or object. Bodies stay token positions until they are needed."""

    def __init__(self, kind, name, source, **extra):
        self.kind, self.name, self.source = kind, name, source
        self.receiver = None
        self.params: list[Param] = []
        self.body = None
        self.block = False
        self.members: list[Decl] = []
        self.entries: list[tuple] = []
        self.modifiers: set[str] = set()
        self.composable = False
        self.owner = None
        self.__dict__.update(extra)

    def __repr__(self):
        return f"<{self.kind} {self.name}>"


class Parser:
    def __init__(self, tokens, source, at=0):
        self.tokens, self.source, self.at = tokens, source, at

    # -- basics
    @property
    def token(self):
        return self.tokens[self.at]

    def peek(self, ahead=1):
        return self.tokens[min(self.at + ahead, len(self.tokens) - 1)]

    def is_op(self, *values):
        return self.token.kind == "op" and self.token.value in values

    def is_id(self, *values):
        return self.token.kind == "id" and (not values or self.token.value in values)

    def take(self):
        token = self.token
        self.at += 1
        return token

    def accept(self, value):
        if self.token.kind in ("op", "id") and self.token.value == value:
            self.at += 1
            return True
        return False

    def expect(self, value):
        if not self.accept(value):
            self.fail(f"expected {value!r}, found {self.token.value!r}")

    def name(self):
        if self.token.kind != "id":
            self.fail(f"expected a name, found {self.token.value!r}")
        return self.take().value

    def fail(self, message):
        raise KotlinError(f"{self.source}:{self.token.line}: {message}")

    def skip_group(self):
        opener = self.take().value
        depth = 1
        while depth:
            token = self.take()
            if token.kind == "eof":
                self.at -= 1
                self.fail(f"{opener!r} is never closed")
            if token.kind == "op":
                depth += (token.value in CLOSERS) - (token.value in CLOSERS.values())

    def skip_type_arguments(self):
        depth = 0
        while True:
            token = self.take()
            if token.kind == "op":
                if token.value in ("(", "["):
                    self.at -= 1
                    self.skip_group()
                depth += {"<": 1, ">": -1}.get(token.value, 0)
                if depth == 0:
                    return
                if token.value not in ("<", ">", ",", ".", "?", "*", ":", "->", "(", "[", "&"):
                    self.at -= 1
                    self.fail("not type arguments")
            elif token.kind != "id":
                self.at -= 1
                self.fail("not type arguments")

    def skip_type(self):
        """Steps over a type and returns its last simple name."""
        while self.accept("@"):
            self.name()
        self.accept("suspend")
        last = None
        if self.is_op("("):
            self.skip_group()
        else:
            last = self.name()
            if self.is_op("<"):
                self.skip_type_arguments()
            while self.is_op(".") and self.peek().kind == "id":
                self.take()
                last = self.name()
                if self.is_op("<"):
                    self.skip_type_arguments()
        while self.accept("?"):
            pass
        if self.is_op(".") and self.peek().value == "(":
            self.take()
            self.skip_group()
        if self.accept("->"):
            self.skip_type()
        return last

    def annotation(self):
        self.expect("@")
        name = self.name()
        if self.accept(":"):
            if self.is_op("["):
                self.skip_group()
                return name
            name = self.name()
        while self.accept("."):
            name = self.name()
        if self.is_op("(") and not self.token.newline:
            self.skip_group()
        return name

    def modifiers(self):
        found, annotations = set(), set()
        while True:
            if self.is_op("@"):
                annotations.add(self.annotation())
            elif self.is_id(*MODIFIERS) and self.peek().kind in ("id",) or (
                self.is_id(*MODIFIERS) and self.peek().value == "@"
            ):
                found.add(self.take().value)
            else:
                return found, annotations

    def skip_expression(self, listed=False):
        """Steps over an expression body without understanding it. A comma ends it in a [listed] place."""
        first = True
        while True:
            token = self.token
            if token.kind == "eof" or (token.kind == "op" and token.value in (")", "]", "}", ";")):
                return
            if listed and token.kind == "op" and token.value == ",":
                return
            if not first and token.newline and token.value not in CONTINUES:
                before = self.tokens[self.at - 1]
                if not (before.kind in ("op", "id") and before.value in WAITS):
                    return
            first = False
            if token.kind == "op" and token.value in CLOSERS:
                self.skip_group()
            elif listed and self.is_op("<") and self.tokens[self.at - 1].kind == "id":
                start = self.at
                try:
                    self.skip_type_arguments()
                except KotlinError:
                    self.at = start + 1
            else:
                self.take()

    # -- declarations
    def params(self):
        """(params, names of the ones that are properties)"""
        self.expect("(")
        found = []
        while not self.accept(")"):
            flags, _ = self.modifiers()
            self.accept("val") or self.accept("var")
            name = self.name()
            self.expect(":")
            type_name = self.skip_type()
            default = None
            if self.accept("="):
                default = self.at
                self.skip_expression(listed=True)
            found.append(Param(name, default, "vararg" in flags, type_name))
            self.accept(",")
        return found

    def declarations(self, closing):
        found = []
        while not (self.token.kind == "eof" or (closing and self.is_op("}"))):
            decl = self.declaration()
            if decl is not None:
                found.append(decl)
        return found

    def declaration(self):
        if self.accept(";"):
            return None
        start = self.at
        flags, annotations = self.modifiers()
        if self.accept("fun"):
            if self.is_id("interface"):
                self.take()
                return self.type_body("class", self.name(), flags)
            decl = self.function(flags)
            decl.composable = "Composable" in annotations
            return decl
        if self.is_id("val", "var"):
            return self.property(flags)
        if self.accept("class") or self.accept("interface"):
            return self.type_body("enum" if "enum" in flags else "class", self.name(), flags)
        if self.accept("object"):
            name = self.name() if self.is_id() and not self.token.newline else "Companion"
            return self.type_body("object", name, flags)
        if self.accept("typealias"):
            self.name()
            if self.is_op("<"):
                self.skip_type_arguments()
            self.expect("=")
            self.skip_type()
            return None
        if self.accept("init"):
            self.skip_group()
            return None
        if self.accept("constructor"):
            decl = Decl("constructor", "constructor", self.source, modifiers=flags, tokens=self.tokens, delegate=None)
            decl.params = self.params()
            if self.accept(":"):
                target = self.take().value
                decl.delegate = (target, self.at)
                self.skip_group()
            if self.is_op("{"):
                decl.body, decl.block = self.at, True
                self.skip_group()
            return decl
        self.at = start
        self.fail(f"not a declaration: {self.token.value!r}")

    def receiver_and_name(self):
        if self.is_op("<"):
            self.skip_type_arguments()
        name, receiver = self.name(), None
        while True:
            if self.is_op("<"):
                self.skip_type_arguments()
            self.accept("?")
            if not (self.accept(".") or self.accept("?.")):
                return receiver, name
            receiver, name = name, self.name()

    def function(self, flags):
        receiver, name = self.receiver_and_name()
        decl = Decl("fun", name, self.source, receiver=receiver, modifiers=flags, tokens=self.tokens)
        decl.params = self.params()
        if self.accept(":"):
            self.skip_type()
        if self.is_id("where"):
            while not self.is_op("{", "="):
                self.take()
        if self.accept("="):
            decl.body = self.at
            self.skip_expression()
        elif self.is_op("{"):
            decl.body, decl.block = self.at, True
            self.skip_group()
        return decl

    def property(self, flags):
        self.take()
        if self.is_op("("):
            self.fail("destructuring is not known here")
        receiver, name = self.receiver_and_name()
        decl = Decl("val", name, self.source, receiver=receiver, modifiers=flags, tokens=self.tokens, getter=False, lazy=False)
        if self.accept(":"):
            self.skip_type()
        if self.accept("="):
            decl.body = self.at
            self.skip_expression()
        elif self.accept("by"):
            decl.lazy = self.is_id("lazy")
            decl.body = self.at + 1
            self.skip_expression()
        while True:
            start = self.at
            flags, _ = self.modifiers()
            if flags and self.accept("set") and not self.is_op("("):
                continue
            self.at -= self.at > start and self.tokens[self.at - 1].value == "set"
            if self.is_id("get", "set") and self.peek().value == "(":
                getter = self.take().value == "get"
                self.skip_group()
                if self.accept(":"):
                    self.skip_type()
                block = self.is_op("{")
                if not block:
                    self.expect("=")
                if getter:
                    decl.getter, decl.body, decl.block = True, self.at, block
                self.skip_group() if block else self.skip_expression()
            else:
                self.at = start
                return decl

    def type_body(self, kind, name, flags):
        decl = Decl(kind, name, self.source, modifiers=flags, tokens=self.tokens)
        if self.is_op("<"):
            self.skip_type_arguments()
        self.modifiers()
        self.accept("constructor")
        if self.is_op("("):
            decl.params = self.params()
        if self.accept(":"):
            while True:
                self.skip_type()
                if self.is_op("("):
                    self.skip_group()
                if self.accept("by"):
                    self.skip_expression()
                if not self.accept(","):
                    break
        if self.is_op("{"):
            self.take()
            if kind == "enum":
                self.enum_entries(decl)
            decl.members = self.declarations(closing=True)
            self.expect("}")
            for member in decl.members:
                member.owner = decl
        return decl

    def enum_entries(self, decl):
        while not self.is_op(";", "}"):
            self.modifiers()
            name, args = self.name(), None
            if self.is_op("("):
                args = self.at
                self.skip_group()
            if self.is_op("{"):
                self.skip_group()
            decl.entries.append((name, args))
            self.accept(",")
        self.accept(";")

    # -- expressions, as tuples (kind, line, ...)
    LEVELS = (("||",), ("&&",), ("==", "!=", "===", "!=="), ("<", ">", "<=", ">="))

    def expression(self, level=0):
        if level < len(self.LEVELS):
            left = self.expression(level + 1)
            while self.is_op(*self.LEVELS[level]) and not (self.token.newline and level > 1):
                token = self.take()
                left = ("binary", token.line, token.value, left, self.expression(level + 1))
            return left
        left = self.elvis()
        while not self.token.newline:
            line = self.token.line
            if self.is_id("in") or (self.is_op("!") and self.peek().value == "in"):
                negative = self.accept("!")
                self.take()
                left = ("in", line, negative, left, self.elvis())
            else:
                return left
        return left

    def elvis(self):
        left = self.infix()
        while self.is_op("?:"):
            line = self.take().line
            left = ("elvis", line, left, self.infix())
        return left

    def infix(self):
        left = self.range()
        while self.is_id("to", "until") and not self.token.newline:
            token = self.take()
            left = ("infix", token.line, token.value, left, self.range())
        return left

    def range(self):
        left = self.additive()
        while self.is_op(".."):
            line = self.take().line
            left = ("infix", line, "..", left, self.additive())
        return left

    def additive(self):
        left = self.multiplicative()
        while self.is_op("+", "-") and not self.token.newline:
            token = self.take()
            left = ("binary", token.line, token.value, left, self.multiplicative())
        return left

    def multiplicative(self):
        left = self.prefix()
        while self.is_op("*", "/", "%") and not self.token.newline:
            token = self.take()
            left = ("binary", token.line, token.value, left, self.prefix())
        return left

    def prefix(self):
        if self.is_op("!", "-"):
            token = self.take()
            return ("unary", token.line, token.value, self.prefix())
        value = self.postfix()
        while self.is_id("as") and not self.token.newline:
            self.take()
            self.accept("?")
            self.skip_type()
        return value

    def postfix(self):
        value = self.primary()
        while True:
            token = self.token
            if self.is_op(".", "?."):
                self.take()
                value = ("member", token.line, value, self.name(), token.value == "?.")
            elif self.is_op("!!"):
                self.take()
            elif self.is_op("::"):
                self.take()
                value = ("reference", token.line, value, self.name())
            elif self.is_op("[") and not token.newline:
                self.take()
                index = self.expression()
                self.expect("]")
                value = ("index", token.line, value, index)
            elif self.is_op("(") and not token.newline:
                value = ("call", token.line, value, self.arguments())
            elif self.is_op("<") and not token.newline and value[0] in ("name", "member"):
                start = self.at
                try:
                    self.skip_type_arguments()
                except KotlinError:
                    self.at = start
                    return value
                if not self.is_op("(") or self.token.newline:
                    self.at = start
                    return value
            elif self.is_op("{") and not token.newline and value[0] in ("name", "member", "call"):
                block = self.lambda_()
                if value[0] == "call" and not value[-1:] == ("closed",):
                    value = ("call", token.line, value[2], value[3] + [(None, block, False)], "closed")
                else:
                    value = ("call", token.line, value, [(None, block, False)], "closed")
            else:
                return value

    def arguments(self):
        self.expect("(")
        found = []
        while not self.accept(")"):
            name = None
            if self.is_id() and self.peek().kind == "op" and self.peek().value == "=":
                name = self.take().value
                self.take()
            spread = self.accept("*")
            found.append((name, self.expression(), spread))
            if not self.is_op(")"):
                self.expect(",")
        return found

    def lambda_(self):
        line = self.token.line
        self.expect("{")
        start, names = self.at, []
        try:
            while self.is_id() or self.is_op("("):
                if self.accept("("):
                    group = []
                    while not self.accept(")"):
                        group.append(self.name())
                        self.accept(",")
                    names.append(group)
                else:
                    names.append(self.name())
                    if self.accept(":"):
                        self.skip_type()
                if not self.accept(","):
                    break
            arrow = self.accept("->")
        except KotlinError:
            arrow = False
        if not arrow:
            self.at, names = start, None
        return ("lambda", line, names, self.statements())

    def statements(self):
        found = []
        while not self.accept("}"):
            if self.token.kind == "eof":
                self.fail("a block never ends")
            if not self.accept(";"):
                found.append(self.statement())
        return found

    def block(self):
        self.expect("{")
        return self.statements()

    def body(self):
        """The body of `if`, `else`, `for` or a `when` branch: a block, or one statement."""
        line = self.token.line
        return ("block", line, self.block() if self.is_op("{") else [self.statement()])

    def statement(self):
        line = self.token.line
        if self.is_id("val", "var") and self.peek().value == "(":
            self.take()
            self.take()
            names = []
            while not self.accept(")"):
                names.append(self.name())
                self.accept(",")
            self.expect("=")
            return ("destructure", line, names, self.expression())
        if self.is_id("val", "var"):
            self.take()
            name = self.name()
            if self.accept(":"):
                self.skip_type()
            self.expect("=")
            return ("val", line, name, self.expression())
        if self.is_id("fun"):
            self.take()
            return ("fun", line, self.function(set()))
        if self.is_id("for"):
            self.take()
            self.expect("(")
            if self.accept("("):
                name = []
                while not self.accept(")"):
                    name.append(self.name())
                    self.accept(",")
            else:
                name = self.name()
            self.expect("in")
            values = self.expression()
            self.expect(")")
            return ("for", line, name, values, self.body())
        value = self.expression()
        if self.is_op("=", "+=") and not self.token.newline:
            operator = self.take().value
            return ("assign", line, operator, value, self.expression())
        return value

    def primary(self):
        token = self.token
        line = token.line
        if token.kind == "num":
            self.take()
            digits = token.value.replace("_", "").rstrip("LuU")
            if digits.lower().startswith("0x"):
                return ("value", line, int(digits, 16))
            digits = digits.rstrip("fF")
            return ("value", line, float(digits) if re.search(r"[.eE]", digits) else int(digits))
        if token.kind == "char":
            self.take()
            return ("value", line, token.value)
        if token.kind == "str":
            self.take()
            parts = [
                part if isinstance(part, str) else Parser(part, self.source).expression()
                for part in token.value
            ]
            return ("string", line, parts)
        if self.accept("("):
            value = self.expression()
            self.expect(")")
            return ("group", line, value)
        if self.is_op("{"):
            return self.lambda_()
        if self.is_op("::"):
            self.take()
            return ("reference", line, None, self.name())
        if token.kind != "id":
            self.fail(f"unexpected {token.value!r}")
        if token.value in ("true", "false", "null"):
            self.take()
            return ("value", line, {"true": True, "false": False, "null": None}[token.value])
        if token.value == "this":
            self.take()
            return ("this", line)
        if token.value == "if":
            self.take()
            self.expect("(")
            condition = self.expression()
            self.expect(")")
            then, otherwise = self.body(), None
            if self.is_op(";") and self.peek().value == "else":
                self.take()
            if self.accept("else"):
                otherwise = self.body()
            return ("if", line, condition, then, otherwise)
        if token.value == "when":
            self.take()
            return self.when(line)
        if token.value == "return":
            self.take()
            if self.is_op("@"):
                self.take()
                self.name()
                return ("yield", line, None if self.token.newline or self.is_op("}") else self.expression())
            return ("return", line, None if self.token.newline or self.is_op("}") else self.expression())
        if token.value in ("try", "throw", "while", "do", "object", "is", "super"):
            self.fail(f"{token.value!r} is not known here")
        self.take()
        return ("name", line, token.value)

    def when(self, line):
        subject = None
        if self.accept("("):
            subject = self.expression()
            self.expect(")")
        self.expect("{")
        branches = []
        while not self.accept("}"):
            conditions = []
            if self.accept("else"):
                conditions = None
            else:
                while True:
                    if self.is_id("in") or (self.is_op("!") and self.peek().value == "in"):
                        negative = self.accept("!")
                        self.take()
                        conditions.append(("in", negative, self.expression()))
                    else:
                        conditions.append(("is", False, self.expression()))
                    if not self.accept(","):
                        break
                    if self.is_op("->"):
                        break
            self.expect("->")
            branches.append((conditions, self.body()))
            self.accept(";")
        return ("when", line, subject, branches)


# -------------------------------------------------------------------------------------- source tree

TOP_LEVEL = re.compile(
    r"^(?:@\w+(?:\([^)\n]*\))?\s+)*(?:(?:private|internal|public|data|enum|sealed|open|abstract|const|inline|"
    r"suspend|infix|operator|value|annotation|fun(?=\s+interface))\s+)*"
    r"(?:class|interface|object|fun|val|var)\s+(?:<[^>\n]*>\s*)?(?:[\w<>?, ]+\.)?(\w+)", re.M)


class SourceFile:
    def __init__(self, path, label, text):
        self.path, self.label = path, label
        package = re.search(r"^package\s+([\w.]+)", text, re.M)
        self.package = package.group(1) if package else ""
        self.imports = {}
        for target, alias in re.findall(r"^import\s+([\w.]+)(?:\s+as\s+(\w+))?", text, re.M):
            self.imports[alias or target.rsplit(".", 1)[1]] = target
        self.text = text
        self._decls = None

    @property
    def decls(self):
        if self._decls is None:
            tokens = tokenize(self.text)
            parser = Parser(tokens, self)
            while not parser.token.kind == "eof":
                if parser.is_id("package", "import"):
                    line = parser.take().line
                    while parser.token.line == line and parser.token.kind != "eof":
                        parser.take()
                elif parser.is_op("@") and parser.peek().value == "file":
                    parser.annotation()
                else:
                    break
            self._decls = parser.declarations(closing=False)
        return self._decls

    def __str__(self):
        return self.label


class SourceTree:
    """The Kotlin files of one build flavor. Files are read when a name in them is first needed."""

    def __init__(self, roots, base):
        self.by_name: dict[tuple[str, str], list[SourceFile]] = {}
        self.files: list[SourceFile] = []
        for root in roots:
            for path in sorted(Path(root).rglob("*.kt")):
                file = SourceFile(path, str(path.relative_to(base)), path.read_text(encoding="utf-8"))
                self.files.append(file)
                for name in set(TOP_LEVEL.findall(file.text)):
                    self.by_name.setdefault((file.package, name), []).append(file)

    def find(self, package, name):
        """The top-level declarations called [name] in [package]."""
        return [d for f in self.by_name.get((package, name), ()) for d in f.decls if d.name == name]


# ---------------------------------------------------------------------------------------- evaluator

class Instance:
    """An object made from a class of the source, or an entry of one of its enums."""

    def __init__(self, decl, fields, label=None):
        self.decl, self.fields, self.label = decl, fields, label

    def __eq__(self, other):
        if not isinstance(other, Instance):
            return False
        if self.label or other.label:
            return self is other
        return self.decl is other.decl and self.fields == other.fields

    __hash__ = object.__hash__

    def __getitem__(self, name):
        return self.fields[name]

    def __repr__(self):
        return f"{self.decl.name}.{self.label}" if self.label else f"{self.decl.name}({self.fields})"


class TypeRef:
    """`Name` where it stands for an object, an enum or a class's companion."""

    def __init__(self, decl):
        self.decl = decl


class Native:
    """A value the host program provides, with its members and calls in Python."""

    def __init__(self, name, members):
        self.name, self.members = name, members


class Scope:
    def __init__(self, file, owner=None, parent=None, receiver=None):
        self.file, self.owner, self.parent, self.receiver = file, owner, parent, receiver
        self.names, self.functions = {}, {}

    def child(self, receiver=None):
        return Scope(self.file, self.owner, self, receiver)


class Returned(Exception):
    def __init__(self, value):
        self.value = value


class Yielded(Returned):
    pass


MISSING = object()


def text_of(value):
    if value is None:
        return "null"
    if value is True or value is False:
        return str(value).lower()
    return value.label if isinstance(value, Instance) and value.label else str(value)


class Evaluator:
    def __init__(self, tree: SourceTree, natives: dict):
        self.tree, self.natives = tree, natives
        self.values: dict[int, object] = {}
        self.enums: dict[int, dict] = {}

    # -- entry point
    def call(self, package, object_name, function, *args):
        found = [d for d in self.tree.find(package, object_name) if d.kind == "object"]
        if not found:
            raise KotlinError(f"{package}.{object_name} is not in the sources")
        return self.invoke_member(TypeRef(found[0]), function, [(None, a) for a in args], None, 0)

    def fail(self, scope, line, message):
        raise KotlinError(f"{scope.file if scope else '?'}:{line}: {message}")

    # -- names
    def lookup(self, name, scope, line):
        value = self.find_value(name, scope)
        if value is MISSING:
            self.fail(scope, line, f"{name!r} is not known")
        return value

    def find_value(self, name, scope):
        at = scope
        while at is not None:
            if name in at.names:
                return at.names[name]
            if at.receiver is not None:
                value = self.member(at.receiver, name, scope, 0, MISSING)
                if value is not MISSING:
                    return value
            at = at.parent
        owner = scope.owner
        while owner is not None:
            value = self.static_member(owner, name)
            if value is not MISSING:
                return value
            owner = owner.owner
        for decl in self.top_level(name, scope.file):
            if decl.kind == "val" and decl.receiver is None:
                return self.property(decl, None)
            if decl.kind in ("object", "enum", "class"):
                return TypeRef(decl)
        return self.natives.get(name, MISSING)

    def top_level(self, name, file):
        found = [d for d in file.decls if d.name == name]
        if name in file.imports:
            package, _, simple = file.imports[name].rpartition(".")
            found += self.tree.find(package, simple)
        return found or self.tree.find(file.package, name)

    def scope_of(self, decl, receiver=None):
        return Scope(decl.source, decl.owner, None, receiver)

    def static_member(self, decl, name):
        """A property, entry or nested type of an object or a class's companion."""
        if decl.kind == "enum":
            entries = self.entries(decl)
            if name in entries:
                return entries[name]
            if name == "entries":
                return list(entries.values())
        for member in decl.members:
            if member.kind == "val" and member.name == name and not member.receiver and decl.kind == "object":
                return self.property(member, TypeRef(decl))
            if member.kind in ("object", "enum", "class") and member.name == name:
                return TypeRef(member)
            if member.kind == "object" and "companion" in member.modifiers:
                value = self.static_member(member, name)
                if value is not MISSING:
                    return value
        return MISSING

    def entries(self, decl):
        if id(decl) not in self.enums:
            entries = self.enums[id(decl)] = {}
            for name, at in decl.entries:
                scope = self.scope_of(decl)
                args = [] if at is None else self.arguments(Parser(decl.tokens, decl.source, at).arguments(), scope)
                fields = self.bind(decl, args, scope, 0).names
                entries[name] = Instance(decl, {**fields, "name": name, "ordinal": len(entries)}, name)
        return self.enums[id(decl)]

    def property(self, decl, receiver):
        shared = not decl.getter and not isinstance(receiver, Instance) and not decl.receiver
        if shared and id(decl) in self.values:
            return self.values[id(decl)]
        if decl.body is None:
            raise KotlinError(f"{decl.source}: {decl.name} has no value here")
        scope = self.scope_of(decl, receiver)
        parser = Parser(decl.tokens, decl.source, decl.body)
        if decl.block:
            value = self.run_function(("block", 0, parser.block()), scope)
        else:
            value = self.evaluate(parser.lambda_() if decl.lazy else parser.expression(), scope)
            if decl.lazy:
                value = value()
        if shared:
            self.values[id(decl)] = value
        return value

    # -- members
    def member(self, target, name, scope, line, default=None):
        if isinstance(target, Native):
            if name in target.members:
                return target.members[name]
        elif isinstance(target, Instance):
            if name in target.fields:
                return target.fields[name]
            for decl in target.decl.members:
                if decl.kind == "val" and decl.name == name and not decl.receiver:
                    return self.property(decl, target)
        elif isinstance(target, TypeRef):
            value = self.static_member(target.decl, name)
            if value is not MISSING:
                return value
        elif isinstance(target, (list, str, dict)) and name in ("size", "length", "indices", "keys", "values", "lastIndex"):
            if name in ("size", "length"):
                return len(target)
            if name in ("indices", "lastIndex"):
                return list(range(len(target))) if name == "indices" else len(target) - 1
            return list(target) if name == "keys" else list(target.values())
        elif isinstance(target, dict) and name == "entries":
            return list(target.items())
        elif isinstance(target, tuple) and name in ("first", "second", "key", "value"):
            return target[name in ("second", "value")]
        if default is MISSING:
            return MISSING
        for decl in self.extensions(name, scope, "val"):
            return self.property(decl, target)
        self.fail(scope, line, f"{name!r} is not known on {type_name(target)}")

    def extensions(self, name, scope, kind):
        owner = scope.owner
        while owner is not None:
            yield from (d for d in owner.members if d.kind == kind and d.name == name and d.receiver)
            owner = owner.owner
        yield from (d for d in self.top_level(name, scope.file) if d.kind == kind and d.receiver)

    def functions_named(self, decl, name):
        found = [d for d in decl.members if d.kind == "fun" and d.name == name and not d.receiver]
        if decl.kind != "object":
            for member in decl.members:
                if member.kind == "object" and "companion" in member.modifiers:
                    found += self.functions_named(member, name)
        return found

    def invoke_member(self, target, name, args, scope, line):
        if isinstance(target, Native) and name in target.members:
            return target.members[name](*[a for _, a in args])
        if isinstance(target, Instance):
            if name == "copy" and "data" in target.decl.modifiers:
                given = {}
                for (key, value), param in zip(args, target.decl.params):
                    given[key or param.name] = value
                for key, value in args:
                    if key:
                        given[key] = value
                known = {p.name for p in target.decl.params}
                if set(given) - known:
                    self.fail(scope, line, f"copy() has no {set(given) - known}")
                return Instance(target.decl, {**target.fields, **given})
            found = [d for d in target.decl.members if d.kind == "fun" and d.name == name and not d.receiver]
            if found:
                return self.invoke(self.overload(found, args, scope, line), args, target, scope, line)
        if isinstance(target, TypeRef):
            found = self.functions_named(target.decl, name)
            if found:
                chosen = self.overload(found, args, scope, line)
                return self.invoke(chosen, args, TypeRef(chosen.owner), scope, line)
            nested = self.static_member(target.decl, name)
            if nested is not MISSING:
                return self.invoke_value(nested, args, scope, line)
        at = scope
        while at is not None:
            if name in at.functions and at.functions[name][0].receiver:
                decl, home = at.functions[name]
                return self.invoke(decl, args, target, scope, line, home)
            at = at.parent
        found = list(self.extensions(name, scope, "fun")) if scope else []
        if found:
            return self.invoke(self.overload(found, args, scope, line), args, target, scope, line)
        builtin = BUILTIN_MEMBERS.get(name)
        if builtin is None:
            self.fail(scope, line, f"{name}() is not known on {type_name(target)}")
        try:
            return builtin(target, *[a for _, a in args], **{})
        except (TypeError, AttributeError) as error:
            self.fail(scope, line, f"{name}() on {type_name(target)}: {error}")

    # -- calls
    @staticmethod
    def _arg_fits(value, type_name):
        if value is None or type_name is None or type_name == "Any":
            return True
        if isinstance(value, Instance):
            return value.decl.name == type_name
        if isinstance(value, bool):
            return type_name == "Boolean"
        if isinstance(value, int):
            return type_name in ("Int", "Long", "Short", "Byte", "Number")
        if isinstance(value, float):
            return type_name in ("Float", "Double", "Number")
        if isinstance(value, str):
            # R.string / R.plurals ids are represented as strings even where Kotlin declares @StringRes Int.
            return type_name in ("String", "CharSequence", "Int")
        return True

    def _matches_types(self, decl, args):
        params = decl.params
        by_name = {p.name: p for p in params}
        position = 0
        for index, (key, value) in enumerate(args):
            if key:
                param = by_name.get(key)
                if param is None or not self._arg_fits(value, param.type_name):
                    return False
                continue
            trailing_block = callable(value) and index == len(args) - 1 and params and params[-1].name != key
            if position < len(params) and params[position].vararg and not (trailing_block and not params[-1].vararg):
                if not self._arg_fits(value, params[position].type_name):
                    return False
                continue
            if trailing_block and position < len(params) - 1:
                position = len(params) - 1
            if position >= len(params):
                return False
            if not self._arg_fits(value, params[position].type_name):
                return False
            position += 1
        return True

    def overload(self, found, args, scope, line):
        candidates = []
        for decl in found:
            if decl.composable:
                continue
            names = {p.name for p in decl.params}
            if any(key and key not in names for key, _ in args):
                continue
            if len(args) > len(decl.params) and not any(p.vararg for p in decl.params):
                continue
            named = {key for key, _ in args if key}
            free = [p for p in decl.params if p.name not in named]
            required = [p for p in free if p.default is None and not p.vararg]
            if sum(1 for key, _ in args if not key) >= len(required):
                candidates.append(decl)
        for decl in candidates:
            if self._matches_types(decl, args):
                return decl
        if candidates:
            return candidates[0]
        self.fail(scope, line, f"no {found[0].name}() takes these {len(args)} arguments")

    def bind(self, decl, args, scope, line):
        params = decl.params
        values = {}
        position = 0
        for index, (key, value) in enumerate(args):
            if key:
                values[key] = value
                continue
            trailing_block = callable(value) and index == len(args) - 1 and params and params[-1].name not in values
            if position < len(params) and params[position].vararg and not (trailing_block and not params[-1].vararg):
                values.setdefault(params[position].name, []).append(value)
                continue
            if trailing_block and position < len(params) - 1:
                position = len(params) - 1
            if position >= len(params):
                self.fail(scope, line, f"too many arguments for {decl.name}()")
            values[params[position].name] = value
            position += 1
        for param in params:
            if param.name in values:
                scope.names[param.name] = values[param.name]
            elif param.vararg:
                scope.names[param.name] = []
            elif param.default is not None:
                scope.names[param.name] = self.evaluate(Parser(decl.tokens, decl.source, param.default).expression(), scope)
            else:
                self.fail(scope, line, f"{decl.name}() needs {param.name!r}")
        return scope

    def invoke(self, decl, args, receiver, scope, line, home=None):
        if home is not None:
            inner = home.child(receiver)
        else:
            inner = self.scope_of(decl, receiver)
        self.bind(decl, args, inner, line)
        if decl.body is None:
            self.fail(scope, line, f"{decl.name}() has no body")
        parser = Parser(decl.tokens, decl.source, decl.body)
        if decl.block:
            return self.run_function(("block", line, parser.block()), inner, needs_return=True)
        return self.run_function(parser.expression(), inner)

    def run_function(self, body, scope, needs_return=False):
        try:
            value = self.evaluate(body, scope)
            return None if needs_return else value
        except Yielded:
            raise
        except Returned as result:
            return result.value

    def invoke_value(self, value, args, scope, line):
        if isinstance(value, TypeRef):
            if value.decl.kind != "class":
                self.fail(scope, line, f"{value.decl.name} cannot be called")
            ctors = [value.decl] + [m for m in value.decl.members if m.kind == "constructor"]
            chosen = self.overload(ctors, args, scope, line) if len(ctors) > 1 else value.decl
            if chosen is value.decl:
                made = self.scope_of(value.decl)
                return Instance(value.decl, dict(self.bind(value.decl, args, made, line).names))
            ctor_scope = self.scope_of(chosen)
            self.bind(chosen, args, ctor_scope, line)
            if not chosen.delegate or chosen.delegate[0] != "this":
                self.fail(scope, line, f"{value.decl.name} secondary constructor must delegate to this(...)")
            delegated = self.arguments(Parser(chosen.tokens, chosen.source, chosen.delegate[1]).arguments(), ctor_scope)
            made = self.scope_of(value.decl)
            return Instance(value.decl, dict(self.bind(value.decl, delegated, made, line).names))
        if callable(value):
            return value(*[a for _, a in args])
        self.fail(scope, line, f"{type_name(value)} cannot be called")

    def invoke_name(self, name, args, scope, line):
        at = scope
        while at is not None:
            if name in at.functions and not at.functions[name][0].receiver:
                decl, home = at.functions[name]
                return self.invoke(decl, args, None, scope, line, home)
            if name in at.names:
                return self.invoke_value(at.names[name], args, scope, line)
            if at.receiver is not None:
                receiver = at.receiver
                if isinstance(receiver, Instance) and (
                    name == "copy" or any(d.kind == "fun" and d.name == name for d in receiver.decl.members)
                ):
                    return self.invoke_member(receiver, name, args, scope, line)
                if isinstance(receiver, Builder) and name in ("add", "addAll"):
                    return getattr(receiver, name)(*[a for _, a in args])
            at = at.parent
        owner = scope.owner
        while owner is not None:
            found = self.functions_named(owner, name)
            if found:
                chosen = self.overload(found, args, scope, line)
                return self.invoke(chosen, args, TypeRef(chosen.owner), scope, line)
            nested = next((d for d in owner.members if d.kind == "class" and d.name == name), None)
            if nested:
                return self.invoke_value(TypeRef(nested), args, scope, line)
            owner = owner.owner
        top = self.top_level(name, scope.file)
        found = [d for d in top if d.kind == "fun" and not d.receiver]
        if found:
            return self.invoke(self.overload(found, args, scope, line), args, None, scope, line)
        if any(d.kind == "class" for d in top):
            return self.invoke_value(TypeRef(next(d for d in top if d.kind == "class")), args, scope, line)
        if name in self.natives:
            return self.invoke_value(self.natives[name], args, scope, line)
        if name in BUILTIN_FUNCTIONS:
            return BUILTIN_FUNCTIONS[name](*[a for _, a in args])
        at = scope
        while at is not None:
            if at.receiver is not None and name in BUILTIN_MEMBERS:
                return self.invoke_member(at.receiver, name, args, scope, line)
            at = at.parent
        self.fail(scope, line, f"{name}() is not known")

    def arguments(self, nodes, scope):
        found = []
        for name, node, spread in nodes:
            value = self.evaluate(node, scope)
            found += [(None, v) for v in value] if spread else [(name, value)]
        return found

    # -- expressions
    def evaluate(self, node, scope):
        return getattr(self, "on_" + node[0].rstrip("_"))(node, scope)

    def on_value(self, node, scope):
        return node[2]

    def on_group(self, node, scope):
        return self.evaluate(node[2], scope)

    def on_string(self, node, scope):
        return "".join(p if isinstance(p, str) else text_of(self.evaluate(p, scope)) for p in node[2])

    def on_name(self, node, scope):
        return self.lookup(node[2], scope, node[1])

    def on_this(self, node, scope):
        at = scope
        while at is not None:
            if at.receiver is not None:
                return at.receiver
            at = at.parent
        self.fail(scope, node[1], "'this' has no value here")

    def on_member(self, node, scope):
        target = self.evaluate(node[2], scope)
        if target is None:
            if node[4]:
                return None
            self.fail(scope, node[1], f"{node[3]!r} of null")
        return self.member(target, node[3], scope, node[1])

    def on_reference(self, node, scope):
        name, line = node[3], node[1]
        if node[2] is None:
            return lambda *a: self.invoke_name(name, [(None, x) for x in a], scope, line)
        target = self.evaluate(node[2], scope)
        if isinstance(target, TypeRef) and target.decl.kind != "object":
            def of_first(first, *rest):
                if rest or any(d.kind == "fun" and d.name == name for d in target.decl.members):
                    return self.invoke_member(first, name, [(None, x) for x in rest], scope, line)
                return self.member(first, name, scope, line)
            return of_first
        return lambda *a: self.invoke_member(target, name, [(None, x) for x in a], scope, line)

    def on_index(self, node, scope):
        target, key = self.evaluate(node[2], scope), self.evaluate(node[3], scope)
        if isinstance(target, dict):
            return target.get(key)
        return target[key]

    def on_call(self, node, scope):
        line, target = node[1], node[2]
        if target[0] == "member":
            receiver = self.evaluate(target[2], scope)
            if receiver is None and target[4]:
                return None
            if receiver is None and target[3] not in ("let", "also", "orEmpty", "isNullOrEmpty", "isNullOrBlank"):
                self.fail(scope, line, f"{target[3]}() of null")
            return self.invoke_member(receiver, target[3], self.arguments(node[3], scope), scope, line)
        args = self.arguments(node[3], scope)
        if target[0] == "name":
            return self.invoke_name(target[2], args, scope, line)
        return self.invoke_value(self.evaluate(target, scope), args, scope, line)

    def on_lambda(self, node, scope):
        return Lambda(self, node, scope)

    def on_block(self, node, scope):
        inner, value = scope.child(), None
        for statement in node[2]:
            value = self.evaluate(statement, inner)
        return value

    def on_val(self, node, scope):
        scope.names[node[2]] = self.evaluate(node[3], scope)

    def on_destructure(self, node, scope):
        scope.names.update(zip(node[2], self.evaluate(node[3], scope)))

    def on_fun(self, node, scope):
        scope.functions[node[2].name] = (node[2], scope)

    def on_assign(self, node, scope):
        _, line, operator, target, value = node
        value = self.evaluate(value, scope)
        if target[0] == "index" and operator == "=":
            self.evaluate(target[2], scope)[self.evaluate(target[3], scope)] = value
            return
        if target[0] == "name":
            at = scope
            while at is not None:
                if target[2] in at.names:
                    old = at.names[target[2]]
                    if operator == "=":
                        at.names[target[2]] = value
                    elif isinstance(old, list):
                        old += value if isinstance(value, list) else [value]
                    else:
                        at.names[target[2]] = self.add(old, value)
                    return
                at = at.parent
        self.fail(scope, line, "this assignment is not known")

    def on_for(self, node, scope):
        for item in self.evaluate(node[3], scope):
            inner = scope.child()
            inner.names.update(zip(node[2], item) if isinstance(node[2], list) else {node[2]: item})
            self.evaluate(node[4], inner)

    def on_if(self, node, scope):
        if self.truth(self.evaluate(node[2], scope), scope, node[1]):
            return self.evaluate(node[3], scope)
        return self.evaluate(node[4], scope) if node[4] else None

    def on_when(self, node, scope):
        subject = self.evaluate(node[2], scope) if node[2] else MISSING
        for conditions, body in node[3]:
            if conditions is None:
                return self.evaluate(body, scope)
            for kind, negative, condition in conditions:
                value = self.evaluate(condition, scope)
                if subject is MISSING:
                    hit = self.truth(value, scope, node[1])
                elif kind == "in":
                    hit = (subject in value) != negative
                else:
                    hit = value == subject
                if hit:
                    return self.evaluate(body, scope)
        return None

    def on_return(self, node, scope):
        raise Returned(self.evaluate(node[2], scope) if node[2] else None)

    def on_yield(self, node, scope):
        raise Yielded(self.evaluate(node[2], scope) if node[2] else None)

    def truth(self, value, scope, line):
        if value is not True and value is not False:
            self.fail(scope, line, f"a condition is {type_name(value)}, not true or false")
        return value

    def on_unary(self, node, scope):
        value = self.evaluate(node[3], scope)
        return not self.truth(value, scope, node[1]) if node[2] == "!" else -value

    def on_elvis(self, node, scope):
        value = self.evaluate(node[2], scope)
        return self.evaluate(node[3], scope) if value is None else value

    def on_in(self, node, scope):
        value, group = self.evaluate(node[3], scope), self.evaluate(node[4], scope)
        return (value in group) != node[2]

    def on_infix(self, node, scope):
        left, right = self.evaluate(node[3], scope), self.evaluate(node[4], scope)
        return (left, right) if node[2] == "to" else list(range(left, right + (node[2] == "..")))

    def on_binary(self, node, scope):
        operator, left = node[2], self.evaluate(node[3], scope)
        if operator in ("&&", "||"):
            left = self.truth(left, scope, node[1])
            if left == (operator == "||"):
                return left
            return self.truth(self.evaluate(node[4], scope), scope, node[1])
        right = self.evaluate(node[4], scope)
        try:
            return {
                "+": lambda: self.add(left, right),
                "-": lambda: [x for x in left if x not in (right if isinstance(right, list) else [right])]
                if isinstance(left, list) else left - right,
                "*": lambda: left * right,
                "/": lambda: int(left / right) if isinstance(left, int) and isinstance(right, int) else left / right,
                "%": lambda: left % right,
                "==": lambda: left == right, "===": lambda: left is right,
                "!=": lambda: left != right, "!==": lambda: left is not right,
                "<": lambda: left < right, ">": lambda: left > right,
                "<=": lambda: left <= right, ">=": lambda: left >= right,
            }[operator]()
        except TypeError as error:
            self.fail(scope, node[1], str(error))

    @staticmethod
    def add(left, right):
        if isinstance(left, str):
            return left + text_of(right)
        if isinstance(left, list):
            return left + (right if isinstance(right, list) else [right])
        if isinstance(left, dict):
            return {**left, **(right if isinstance(right, dict) else dict([right]))}
        return left + right


class Lambda:
    def __init__(self, evaluator, node, scope):
        self.evaluator, self.node, self.scope = evaluator, node, scope

    def run(self, args, receiver=None):
        inner = self.scope.child(receiver)
        names = self.node[2]
        if names is None:
            if args:
                inner.names["it"] = args[0]
        else:
            if len(names) > len(args) and len(args) == 1 and isinstance(args[0], tuple):
                args = args[0]
            for name, value in zip(names, args):
                inner.names.update(zip(name, value) if isinstance(name, list) else {name: value})
        value = None
        try:
            for statement in self.node[3]:
                value = self.evaluator.evaluate(statement, inner)
        except Yielded as result:
            return result.value
        return value

    def __call__(self, *args):
        return self.run(args)

    def on(self, receiver):
        return self.run((), receiver)


class Builder(list):
    """The list `buildList { ... }` fills."""

    def add(self, value):
        self.append(value)
        return True

    def addAll(self, values):  # noqa: N802 (the Kotlin name)
        self.extend(values)
        return True


def type_name(value):
    if isinstance(value, Instance):
        return value.decl.name
    if isinstance(value, TypeRef):
        return value.decl.name
    if isinstance(value, Native):
        return value.name
    return "null" if value is None else type(value).__name__


def unique(values):
    found = []
    for value in values:
        if value not in found:
            found.append(value)
    return found


def distinct_by(values, key):
    keys, found = [], []
    for value in values:
        if (k := key(value)) not in keys:
            keys.append(k)
            found.append(value)
    return found


def build_list(*args):
    built = Builder()
    args[-1].on(built)
    return list(built)


def join(values, separator=", ", prefix="", postfix="", *rest):
    if callable(separator):
        separator, rest = ", ", (separator,)
    change = rest[-1] if rest and callable(rest[-1]) else text_of
    return prefix + separator.join(text_of(change(v)) for v in values) + postfix


def keep(values, test, wanted=True):
    if isinstance(values, str):
        return "".join(c for c in values if test(c) == wanted)
    return [v for v in values if test(v) == wanted]


def also(value, block):
    block(value)
    return value


def apply(value, block):
    block.on(value)
    return value


def required(value, message=None):
    if value is None:
        raise KotlinError(f"a value the app needs is missing: {message() if message else 'no details'}")
    return value


BUILTIN_FUNCTIONS = {
    "checkNotNull": required,
    "requireNotNull": required,
    "listOf": lambda *a: list(a),
    "mutableListOf": lambda *a: list(a),
    "arrayOf": lambda *a: list(a),
    "intArrayOf": lambda *a: list(a),
    "emptyList": lambda: [],
    "listOfNotNull": lambda *a: [v for v in a if v is not None],
    "setOf": lambda *a: unique(a),
    "linkedSetOf": lambda *a: unique(a),
    "emptySet": lambda: [],
    "mapOf": lambda *a: dict(a),
    "mutableMapOf": lambda *a: dict(a),
    "linkedMapOf": lambda *a: dict(a),
    "emptyMap": lambda: {},
    "HashMap": lambda: {},
    "LinkedHashMap": lambda: {},
    "Pair": lambda a, b: (a, b),
    "buildList": build_list,
    "buildString": lambda block: "".join(build_list(block)),
}

BUILTIN_MEMBERS = {
    # any value
    "let": lambda v, f: f(v),
    "also": also,
    "apply": apply,
    "run": lambda v, f: f.on(v),
    "takeIf": lambda v, f: v if f(v) else None,
    "takeUnless": lambda v, f: None if f(v) else v,
    "toString": lambda v: text_of(v),
    "equals": lambda v, o: v == o,
    # lists
    "map": lambda v, f: [f(x) for x in (v.items() if isinstance(v, dict) else v)],
    "mapIndexed": lambda v, f: [f(i, x) for i, x in enumerate(v)],
    "mapNotNull": lambda v, f: [y for y in (f(x) for x in v) if y is not None],
    "flatMap": lambda v, f: [y for x in v for y in f(x)],
    "flatten": lambda v: [y for x in v for y in x],
    "filter": keep,
    "filterNot": lambda v, f: keep(v, f, False),
    "filterNotNull": lambda v: [x for x in v if x is not None],
    "forEach": lambda v, f: [f(x) for x in v] and None,
    "none": lambda v, *f: not any(f[0](x) for x in v) if f else not v,
    "any": lambda v, *f: any(f[0](x) for x in v) if f else bool(v),
    "all": lambda v, f: all(f(x) for x in v),
    "first": lambda v, *f: next(x for x in v if not f or f[0](x)),
    "firstOrNull": lambda v, *f: next((x for x in v if not f or f[0](x)), None),
    "last": lambda v: v[-1],
    "distinctBy": distinct_by,
    "sortedBy": lambda v, f: sorted(v, key=f),
    "filterKeys": lambda v, f: {k: x for k, x in v.items() if f(k)},
    "filterValues": lambda v, f: {k: x for k, x in v.items() if f(x)},
    "associateBy": lambda v, f: {f(x): x for x in v},
    "distinct": lambda v: unique(v),
    "sorted": lambda v: sorted(v),
    "take": lambda v, n: v[:n],
    "drop": lambda v, n: v[n:],
    "toList": lambda v: list(v),
    "toSet": lambda v: unique(v),
    "toTypedArray": lambda v: list(v),
    "joinToString": join,
    "add": lambda v, x: v.append(x) or True,
    "addAll": lambda v, x: v.extend(x) or True,
    "plus": Evaluator.add,
    "orEmpty": lambda v: "" if v is None else v,
    "isEmpty": lambda v: not v,
    "isNotEmpty": lambda v: bool(v),
    "isNullOrEmpty": lambda v: not v,
    "contains": lambda v, x: x in v,
    "containsKey": lambda v, x: x in v,
    "getValue": lambda v, k: v[k],
    "getOrDefault": lambda v, k, d: v.get(k, d),
    "associate": lambda v, f: dict(f(x) for x in v),
    "associateWith": lambda v, f: {x: f(x) for x in v},
    # text
    "lowercase": lambda v: v.lower(),
    "uppercase": lambda v: v.upper(),
    "trim": lambda v: v.strip(),
    "trimEnd": lambda v, *c: v.rstrip("".join(c) or None),
    "trimStart": lambda v, *c: v.lstrip("".join(c) or None),
    "isBlank": lambda v: not v.strip(),
    "isNotBlank": lambda v: bool(v.strip()),
    "isNullOrBlank": lambda v: not (v and v.strip()),
    "replace": lambda v, a, b: v.replace(a, b),
    "startsWith": lambda v, p: v.startswith(p),
    "endsWith": lambda v, p: v.endswith(p),
    "removePrefix": lambda v, p: v.removeprefix(p),
    "removeSuffix": lambda v, p: v.removesuffix(p),
    "substringBefore": lambda v, s: v.split(s, 1)[0],
    "substringAfter": lambda v, s: v.split(s, 1)[1] if s in v else v,
    "split": lambda v, s: v.split(s),
    "replaceFirstChar": lambda v, f: f(v[0]) + v[1:] if v else v,
}
