"""SC3 (.scx) reader/writer.

Format reference: fengberd/MagesTools MagesLib (SCX.cs / SCXReader.cs /
SCXWriter.cs / SCXString.cs / Tokens/*.cs).

Layout
------
  0x00  "SC3\0"
  0x04  u32 StringTableOffset
  0x08  u32 ReturnAddressTableOffset
  0x0C..string_table          bytecode
  string_table                u32 * count   absolute offsets of each string
  return_address_table .. EOF string data (each a token stream ended by 0xFF)

There is *no* count prefix in the string table; the count is
(ReturnAddressTableOffset - StringTableOffset) // 4.
"""
import struct

T_LINEBREAK = 0x00
T_CHARACTER_NAME = 0x01
T_DIALOGUE_LINE = 0x02
T_PRESENT = 0x03
T_SET_COLOR = 0x04
T_PRESENT_UNKNOWN_05 = 0x05
T_PRESENT_RESET_ALIGN = 0x08
T_RUBY_BASE = 0x09
T_RUBY_TEXT_START = 0x0A
T_RUBY_TEXT_END = 0x0B
T_SET_FONT_SIZE = 0x0C
T_PARALLEL = 0x0E
T_ALIGN_CENTER = 0x0F
T_SET_TOP_MARGIN = 0x11
T_SET_LEFT_MARGIN = 0x12
T_HARDCODED_VALUE = 0x13
T_EVAL_EXPR = 0x15
T_PRESENT_UNKNOWN_18 = 0x18
T_AUTO_FORWARD = 0x19
T_AUTO_FORWARD_1A = 0x1A
T_RUBY_CENTER_PER_CHAR = 0x1E
T_ALT_LINEBREAK = 0x1F
T_TEXT_MASK = 0x80
T_TERMINATOR = 0xFF

# Token classes are taken verbatim from CommitteeOfZero/sc3tools src/sc3.rs
# `StringToken::decode`, which is the authoritative reader for this format
# (note 0x19: bare, *not* a short token -- MagesTools' enum disagrees, but its
# reading of the following bytes only works by accident).
BARE_TOKENS = frozenset({
    T_LINEBREAK, T_CHARACTER_NAME, T_DIALOGUE_LINE, T_PRESENT,
    T_PRESENT_UNKNOWN_05, T_PRESENT_RESET_ALIGN, T_RUBY_BASE,
    T_RUBY_TEXT_START, T_RUBY_TEXT_END, T_PARALLEL, T_ALIGN_CENTER,
    T_PRESENT_UNKNOWN_18, T_AUTO_FORWARD, T_AUTO_FORWARD_1A,
    T_RUBY_CENTER_PER_CHAR, T_ALT_LINEBREAK,
})
# u16 payload, big-endian (sc3tools `parse(i, be_u16, ...)`).
SHORT_TOKENS = frozenset({
    T_SET_FONT_SIZE, T_SET_TOP_MARGIN, T_SET_LEFT_MARGIN, T_HARDCODED_VALUE,
})
EXPR_TOKENS = frozenset({T_SET_COLOR, T_EVAL_EXPR})


class Token:
    """A control token. value is int for short tokens, bytes for expressions."""

    __slots__ = ("type", "value")

    def __init__(self, type_, value=None):
        self.type = type_
        self.value = value

    def __repr__(self):
        if self.value is None:
            return "Token(0x%02X)" % self.type
        return "Token(0x%02X,%r)" % (self.type, self.value)


class TextToken:
    """A raw text run that gets replaced by the localisation.

    text is a str; "\n" means the LineBreak token (0x00).
    """

    __slots__ = ("type", "text")

    def __init__(self, text):
        self.type = T_TEXT_MASK
        self.text = text

    def __repr__(self):
        return "Text(%r)" % (self.text,)


def _read_expr(buf, pos):
    out = bytearray()
    while True:
        nxt = struct.unpack_from("<b", buf, pos)[0]
        pos += 1
        if nxt == 0:
            break
        out.append(nxt & 0xFF)
        out.append(buf[pos])
        pos += 1
        if nxt > 0:
            continue
        case = nxt & 0x60
        if case == 0x20:
            out.append(buf[pos]); pos += 1
        elif case == 0x40:
            out.extend(buf[pos:pos + 2]); pos += 2
        elif case == 0x60:
            out.extend(buf[pos:pos + 4]); pos += 4
    return bytes(out), pos


_CONST_EXTRA = {0x00: 0, 0x20: 1, 0x40: 2, 0x60: 4}


def reparse_expr(value):
    """Validate a bare expression payload the way _read_expr would walk it.

    Each token is a 2-byte operator (or 2..6-byte constant); the payload stops
    short of the whole-expression terminator, which encode_string re-adds.
    """
    pos, n = 0, len(value)
    while pos < n:
        op = value[pos]
        if pos + 2 > n:
            raise ValueError("expression ends inside the token at +%d" % pos)
        pos += 2
        if op >= 0x80:
            pos += _CONST_EXTRA[op & 0x60]
            if pos > n:
                raise ValueError("constant 0x%02X runs past the end" % op)
    return value


def merge_text_runs(tokens):
    """Fold TextTokens across a bare 0x00 back into one run.

    The binary format spells an inner newline as the one-byte 0x00, which is the
    very same token as a top-level linebreak, so reading gives runs already
    split at every newline. Tagged text needs one canonical spelling for both
    cases; that is a "\\n" inside a single TextToken, which encode_string
    writes back out as 0x00.
    """
    out = []
    for tok in tokens:
        if not out:
            out.append(tok)
            continue
        last = out[-1]
        if isinstance(last, TextToken) and last.text.endswith("\n"):
            if isinstance(tok, Token) and tok.type == T_LINEBREAK:
                last.text += "\n"
                continue
            if isinstance(tok, TextToken):
                last.text += tok.text
                continue
        out.append(tok)
    return out


def read_string(buf, pos, charset):
    """Parse one token stream starting at pos; returns (tokens, end_pos)."""
    tokens = []
    n = len(buf)
    while pos < n:
        t = buf[pos]
        if t in BARE_TOKENS:
            tokens.append(Token(t)); pos += 1
        elif t in SHORT_TOKENS:
            tokens.append(Token(t, struct.unpack_from(">H", buf, pos + 1)[0]))
            pos += 3
        elif t in EXPR_TOKENS:
            val, pos = _read_expr(buf, pos + 1)
            tokens.append(Token(t, val))
        elif t == T_TERMINATOR:
            pos += 1
            break
        else:
            if t == T_LINEBREAK or (t & T_TEXT_MASK):
                chars = []
                while True:
                    b = buf[pos]
                    if b == T_LINEBREAK:
                        chars.append("\n"); pos += 1; continue
                    if b == T_TERMINATOR or (b & T_TEXT_MASK) == 0:
                        break
                    idx = ((b & 0x7F) << 8) | buf[pos + 1]
                    if idx >= len(charset):
                        raise ValueError("glyph id 0x%04X out of range (%d) at 0x%X"
                                         % (idx, len(charset), pos))
                    chars.append(charset[idx])
                    pos += 2
                tokens.append(TextToken("".join(chars)))
            else:
                raise ValueError("unexpected token 0x%02X at 0x%X" % (t, pos))
    return merge_text_runs(tokens), pos


def has_text(tokens):
    return any(isinstance(t, TextToken) for t in tokens)


def same_tokens(a, b):
    """Structural comparison: same token types in the same order, same payloads."""
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if type(x) is not type(y) or x.type != y.type:
            return False
        if isinstance(x, TextToken):
            if x.text != y.text:
                return False
        elif x.value != y.value:
            return False
    return True


def encode_string(tokens, charmap, strict=True):
    """Serialise a token list back into SC3 bytes (without the string table)."""
    out = bytearray()
    for t in tokens:
        if isinstance(t, TextToken):
            for c in t.text:
                if c == "\n":
                    out.append(T_LINEBREAK)
                    continue
                idx = charmap.get(c)
                if idx is None:
                    if strict:
                        raise ValueError("char %r (U+%04X) not in charset" % (c, ord(c)))
                    continue
                out.append((idx >> 8) | T_TEXT_MASK)
                out.append(idx & 0xFF)
        elif t.value is None:
            out.append(t.type)
        elif t.type in SHORT_TOKENS:
            out.append(t.type)
            out.extend(struct.pack(">H", t.value))
        else:
            out.append(t.type)
            out.extend(t.value)
            out.append(0)
    out.append(T_TERMINATOR)
    return bytes(out)


class Scx:
    """A parsed SCX file."""

    def __init__(self, buf, charset):
        if buf[:3] != b"SC3" or buf[3] != 0:
            raise ValueError("bad SC3 header")
        self.raw = buf
        self.charset = charset
        self.string_table, self.return_table = struct.unpack_from("<II", buf, 4)
        if self.return_table < self.string_table:
            raise ValueError("return table before string table")
        span = self.return_table - self.string_table
        if span % 4:
            raise ValueError("string table size %d not a multiple of 4" % span)
        self.count = span // 4
        self.string_offsets = list(struct.unpack_from("<%dI" % self.count, buf, self.string_table))
        self.strings = []
        for off in self.string_offsets:
            toks, _ = read_string(buf, off, charset)
            self.strings.append(toks)
        # Between the return-address table and the first string there may be a
        # blob of return addresses (all u32 pointing into the bytecode). It is
        # unrelated to the string data, so preserve it verbatim on rebuild.
        first = min(self.string_offsets) if self.string_offsets else len(buf)
        self.return_table_extra = bytes(buf[self.return_table:first])
        # Unreferenced string data after the last string (leftovers of the
        # original localisation). Keep it so untouched files stay identical.
        last = max((read_string(buf, off, charset)[1]
                    for off in self.string_offsets), default=first)
        self.trailing = bytes(buf[last:])

    def text_tokens(self, idx):
        return [t for t in self.strings[idx] if isinstance(t, TextToken)]

    def rebuild(self, charmap):
        """Serialise a fresh file: header+bytecode, new string table, new data."""
        head = self.raw[:self.string_table]
        count = len(self.strings)
        data_start = self.string_table + 4 * count + len(self.return_table_extra)
        body = bytearray()
        offsets = []
        for toks in self.strings:
            offsets.append(data_start + len(body))
            body.extend(encode_string(toks, charmap))
        out = bytearray(head)
        out.extend(struct.pack("<%dI" % count, *offsets))
        out.extend(self.return_table_extra)
        out.extend(body)
        out.extend(self.trailing)
        return bytes(out)


def build_charmap(charset):
    """char -> glyph id; first occurrence wins (matches SCXWriter.WriteChar)."""
    m = {}
    for i, c in enumerate(charset):
        m.setdefault(c, i)
    return m


# --------------------------------------------------------------------------
# Tagged text, the format CommitteeOfZero/sc3tools writes: one string is one
# line holding both its words and its control codes, e.g.
#
#     [name]紅莉栖[line]「……そういうことか」[%p]
#
# Names and attribute syntax are taken verbatim from sc3tools src/coz.rs
# (`Tag::from_tag` / `get_attr` / `u16_attr` / `expr_attr`), so a file exported
# here reads the same way as a chlcc .txt dump.
#
# Token type -> (tag, attribute, value kind). "hex" values are the whole
# expression byte string in upper-case hex; "dec" values are a decimal u16.
# --------------------------------------------------------------------------
RENDER = {
    T_LINEBREAK: ("linebreak", None, None),
    T_CHARACTER_NAME: ("name", None, None),
    T_DIALOGUE_LINE: ("line", None, None),
    T_PRESENT: ("%p", None, None),
    T_SET_COLOR: ("color", "index", "hex"),
    T_PRESENT_UNKNOWN_05: ("%05", None, None),
    T_PRESENT_RESET_ALIGN: ("%e", None, None),
    T_RUBY_BASE: ("ruby-base", None, None),
    T_RUBY_TEXT_START: ("ruby-text-start", None, None),
    T_RUBY_TEXT_END: ("ruby-text-end", None, None),
    T_SET_FONT_SIZE: ("font", "size", "dec"),
    T_PARALLEL: ("parallel", None, None),
    T_ALIGN_CENTER: ("center", None, None),
    T_SET_TOP_MARGIN: ("margin", "top", "dec"),
    T_SET_LEFT_MARGIN: ("margin", "left", "dec"),
    T_HARDCODED_VALUE: ("hardcoded-value", "index", "dec"),
    T_EVAL_EXPR: ("evaluate", "expr", "hex"),
    T_PRESENT_UNKNOWN_18: ("%18", None, None),
    T_AUTO_FORWARD: ("auto-forward", None, None),
    T_AUTO_FORWARD_1A: ("auto-forward-1a", None, None),
    T_RUBY_CENTER_PER_CHAR: ("ruby-center-per-char", None, None),
    T_ALT_LINEBREAK: ("alt-linebreak", None, None),
}

# tag -> {attribute name: (token type, value kind)}; {} for an attribute-less tag
PARSE = {}
_TAG_TYPES = {}
for _type, _spec in RENDER.items():
    _tag, _attr, _kind = _spec
    _TAG_TYPES[_tag] = _type
    if _attr is None:
        PARSE[_tag] = {}
    else:
        PARSE.setdefault(_tag, {})[_attr] = (_type, _kind)
del _type, _spec, _tag, _attr, _kind

_HEX_DIGITS = frozenset("0123456789ABCDEF")

# A literal bracket or backslash in the text can never be confused with a tag.
# The glyph-table strings of _SYSTEM.SCX are the only text carrying brackets.
_TEXT_ESCAPES = {"\\": "\\\\", "[": "\\[", "]": "\\]", "\t": "\\t"}
_TEXT_UNESCAPES = {"\\": "\\", "[": "[", "]": "]", "t": "\t"}


def _escape_text(text):
    return "".join(_TEXT_ESCAPES.get(c, c) for c in text)


def _format_value(tok, kind):
    if kind == "hex":
        # sc3tools' `Expr::parse` ends on the terminator and keeps it, so the
        # hex it writes covers the whole expression including the final 0x00.
        return (tok.value + b"\x00").hex().upper()
    return str(tok.value)


def render_tokens(tokens):
    """Serialise a token list into one tagged line."""
    out = []
    for tok in tokens:
        if isinstance(tok, TextToken):
            # A TextToken may straddle linebreaks; write those as tags so the
            # line itself stays single-line, exactly like a chlcc dump.
            parts = tok.text.split("\n")
            for i, part in enumerate(parts):
                if i:
                    out.append("[linebreak]")
                if part:
                    out.append(_escape_text(part))
            continue
        spec = RENDER.get(tok.type)
        if spec is None:
            raise ValueError("token 0x%02X has no tag name" % tok.type)
        tag, attr, kind = spec
        if attr is None:
            out.append("[%s]" % tag)
        else:
            out.append('[%s %s="%s"]' % (tag, attr, _format_value(tok, kind)))
    return "".join(out)


def _parse_tag(body, lineno=None):
    """Turn the inside of a [...] into a Token."""
    where = "" if lineno is None else "line %d: " % lineno
    if " " in body:
        tag, rest = body.split(" ", 1)
        if '="' not in rest or not rest.endswith('"'):
            raise ValueError("%sbad attribute in [%s]; expected attr=\"value\""
                             % (where, body))
        attr, raw = rest[:-1].split('="', 1)
    else:
        tag, attr, raw = body, None, None

    if tag not in PARSE:
        raise ValueError("%sunknown tag [%s] (use \\[ for a literal bracket)"
                         % (where, tag))
    attrs = PARSE[tag]
    if not attrs:
        if attr is not None:
            raise ValueError("%s[%s] takes no attribute" % (where, tag))
        return Token(_TAG_TYPES[tag])

    if attr is None:
        raise ValueError("%s[%s] needs %s" % (
            where, tag, " or ".join('"%s="' % a for a in attrs)))
    if attr not in attrs:
        raise ValueError("%s[%s] has no attribute %r (expected %s)"
                         % (where, tag, attr, ", ".join(sorted(attrs))))
    token_type, kind = attrs[attr]

    if kind == "hex":
        if len(raw) % 2 or not _HEX_DIGITS.issuperset(raw.upper()):
            raise ValueError('%s[%s %s="%s"] is not an even-length hex string'
                             % (where, tag, attr, raw))
        value = bytes.fromhex(raw)
        # sc3tools writes the trailing terminator; encode_string re-adds it, so
        # accept it on input but never keep it in the token payload.
        if value.endswith(b"\x00"):
            value = value[:-1]
        if not value:
            raise ValueError('%s[%s %s=""] is empty' % (where, tag, attr))
        try:
            reparse_expr(value)
        except ValueError as e:
            raise ValueError('%s[%s %s="%s"]: %s' % (where, tag, attr, raw, e))
        return Token(token_type, value)

    if not raw.isdigit():
        raise ValueError('%s[%s %s="%s"] is not a decimal number'
                         % (where, tag, attr, raw))
    value = int(raw)
    if value > 0xFFFF:
        raise ValueError('%s[%s %s="%s"] exceeds 65535'
                         % (where, tag, attr, raw))
    return Token(token_type, value)


def parse_tagged(text, lineno=None):
    """Parse one tagged line back into a token list."""
    where = "" if lineno is None else "line %d: " % lineno
    tokens = []
    buf = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\":
            if i + 1 >= n:
                raise ValueError("%strailing backslash" % where)
            e = text[i + 1]
            if e not in _TEXT_UNESCAPES:
                raise ValueError("%sunknown escape \\%s" % (where, e))
            buf.append(_TEXT_UNESCAPES[e])
            i += 2
            continue
        if c != "[":
            buf.append(c)
            i += 1
            continue
        close = text.find("]", i + 1)
        if close < 0:
            raise ValueError("%s[ without ] at column %d" % (where, i + 1))
        if buf:
            tokens.append(TextToken("".join(buf)))
            buf = []
        token = _parse_tag(text[i + 1:close], lineno)
        if token.type == T_LINEBREAK and tokens and isinstance(tokens[-1], TextToken):
            tokens[-1].text += "\n"
        else:
            tokens.append(token)
        i = close + 1
    if buf:
        tokens.append(TextToken("".join(buf)))
    return merge_text_runs(tokens)