"""Tolerant repair of almost-valid JSON written by a language model.

Fixes what models actually get wrong: code fences or a sentence around the object, raw line breaks inside strings, an unescaped
double quote inside a string, a missing comma between items, mismatched or missing closing brackets, and an answer cut short.
It never invents content: it only inserts, drops or escapes punctuation."""
from __future__ import annotations

import json
import re

OPEN = {"{": "}", "[": "]"}
VALUE_START = set('"{[-0123456789tfn')


def _strip(text: str) -> str:
    text = re.sub(r"```(?:json)?", "", text).strip()
    a = text.find("{")
    return text[a:] if a >= 0 else text


def repair(text: str) -> str:
    s = _strip(text)
    out: list[str] = []
    stack: list[str] = []          # expected closers
    state: list[str] = []          # per container: object -> key|colon|value|comma ; array -> value|comma
    i, n = 0, len(s)

    def next_sig(j: int) -> str:
        while j < n and s[j] in " \t\r\n":
            j += 1
        return s[j] if j < n else ""

    def after_value():
        if state:
            state[-1] = "comma"

    while i < n:
        ch = s[i]
        if ch in " \t\r\n":
            out.append(ch)
            i += 1
            continue
        # a value (or key) is about to start where a comma is expected: insert it
        if state and state[-1] == "comma" and ch in VALUE_START and ch not in "tfn" or (state and state[-1] == "comma" and ch in "tfn" and s[i:i + 4] in ("true", "fals", "null")):
            out.append(",")
            state[-1] = "key" if stack[-1] == "}" else "value"
        if ch == '"':
            j = i + 1
            buf = ['"']
            while j < n:
                c = s[j]
                if c == "\\" and j + 1 < n:
                    buf.append(s[j:j + 2]); j += 2; continue
                if c in "\r\n":
                    buf.append(" "); j += 1; continue
                if c == '"':
                    nxt = next_sig(j + 1)
                    if nxt in (",", ":", "}", "]", ""):      # a real closing quote
                        break
                    if nxt == '"':                           # another string follows: missing comma, unless it is an inner quote
                        k = j + 1
                        while k < n and s[k] != '"':
                            k += 1
                        k += 1
                        while k < n and s[k] != '"' or (k < n and s[k - 1] == "\\"):
                            k += 1
                        if next_sig(k + 1) in (",", ":", "}", "]", ""):
                            break
                    buf.append('\\"'); j += 1; continue      # an inner quote: escape it
                buf.append(c); j += 1
            buf.append('"')
            out.append("".join(buf))
            i = j + 1
            if state and stack[-1] == "}" and state[-1] == "key":
                state[-1] = "colon"
            else:
                after_value()
            continue
        if ch in OPEN:
            out.append(ch); stack.append(OPEN[ch]); state.append("key" if ch == "{" else "value"); i += 1
            continue
        if ch in "}]":
            if not stack:
                i += 1; continue                              # extra closer
            if ch in stack:
                while stack and stack[-1] != ch:              # missing closers before this one
                    out.append(stack.pop()); state.pop()
                out.append(stack.pop()); state.pop(); i += 1
                after_value()
            else:
                i += 1                                        # closer that matches nothing: drop it
            continue
        if ch == ",":
            if state and state[-1] == "comma":
                out.append(","); state[-1] = "key" if stack[-1] == "}" else "value"
            i += 1
            continue
        if ch == ":":
            out.append(":"); 
            if state and state[-1] == "colon":
                state[-1] = "value"
            i += 1
            continue
        m = re.match(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null", s[i:])
        if m:
            out.append(m.group(0)); i += len(m.group(0)); after_value()
            continue
        i += 1                                                # anything else is noise
    res = "".join(out).rstrip()
    res = re.sub(r"[,:]\s*$", "", res)                        # a cut-off answer: no dangling comma or colon
    while stack:
        res += stack.pop()
    return res


def loads(text: str):
    """json.loads with a repair pass. Returns (data, repaired: bool)."""
    try:
        return json.loads(text), False
    except json.JSONDecodeError:
        pass
    return json.loads(repair(text)), True
