"""M2: real Raspberry Pi config.txt parser for evidence collection.

Implements model filters (including inherited model filters), [all], [none],
board-type, serial, EDID, GPIO, tryboot and boot-variable expression filters;
sequential filter combination where same-type replaces; dtparam/dtoverlay
comma splitting with quotes; and recursive include with cycle, depth and
base-directory containment enforcement.  Unsupported or unresolved filters
are typed refusals, never silently ignored.
"""
import hashlib
import posixpath
import re

from .safeio import EvidenceRefused

_SCHEMA = "root-m001/boot-config/v1"
_KEY_RE = re.compile(r"^[A-Za-z0-9_]+$")
_PARAM_KEY_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_OVERLAY_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_UINT_RE = re.compile(r"^(0x[0-9a-fA-F]+|[0-9]+)$")

# Effective filter contents for each actual model (docs: Raspberry Pi
# documentation, computers/config_txt/conditional.adoc).
MODEL_EFFECTIVE = {
    "pi1": frozenset({"pi1"}),
    "cm1": frozenset({"pi1", "cm1"}),
    "pi2": frozenset({"pi2"}),
    "pi3": frozenset({"pi3"}),
    "pi3+": frozenset({"pi3", "pi3+"}),
    "cm3": frozenset({"pi3", "cm3"}),
    "cm3+": frozenset({"pi3", "pi3+", "cm3+"}),
    "pi4": frozenset({"pi4"}),
    "pi400": frozenset({"pi4", "pi400"}),
    "cm4": frozenset({"pi4", "cm4"}),
    "cm4s": frozenset({"pi4", "cm4s"}),
    "pi5": frozenset({"pi5"}),
    "pi500": frozenset({"pi5", "pi500"}),
    "cm5": frozenset({"pi5", "cm5"}),
    "pi0": frozenset({"pi0"}),
    "pi0w": frozenset({"pi0", "pi0w"}),
    "pi02": frozenset({"pi0", "pi0w", "pi02"}),
    "cm0": frozenset({"pi0", "pi0w", "pi02", "cm0"}),
}
MODEL_FILTER_TAGS = frozenset().union(*MODEL_EFFECTIVE.values())
_BOOTVARS = frozenset(
    {"boot_arg1", "bootvar0", "boot_count", "boot_partition", "partition"})
_CUST_OTP_RE = re.compile(r"^cust_otp([0-7])$")
_BOARD_TYPE_RE = re.compile(r"^board-type=(0x[0-9a-fA-F]+|[0-9]+)$", re.I)
_SERIAL_RE = re.compile(r"^(?:serial=)?(0x[0-9a-fA-F]+|[0-9a-fA-F]{8,16})$", re.I)
_GPIO_RE = re.compile(r"^gpio([0-9]{1,2})=([01])$", re.I)
_EXPR_RE = re.compile(
    r"^([a-z][a-z0-9_]*)(?:(&)(0x[0-9a-f]+|[0-9]+)(?:=(0x[0-9a-f]+|[0-9]+))?"
    r"|(=|<|>)(0x[0-9a-f]+|[0-9]+))$")


def _refuse(code, detail=""):
    raise EvidenceRefused(code, detail)


def _parse_uint(token, bits=32):
    if type(token) is int:
        value = token
    elif type(token) is str and _UINT_RE.match(token):
        value = int(token, 0)
    else:
        _refuse("BOOT_CONFIG_FILTER_SYNTAX", str(token)[:60])
    if value < 0 or value >= (1 << bits):
        _refuse("BOOT_CONFIG_FILTER_SYNTAX", str(token)[:60])
    return value


def _strip_comment(line):
    out = []
    quote = None
    escaped = False
    for ch in line:
        if escaped:
            out.append(ch)
            escaped = False
            continue
        if ch == "\\":
            out.append(ch)
            escaped = True
            continue
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            out.append(ch)
            quote = ch
            continue
        if ch == "#":
            break
        out.append(ch)
    if quote or escaped:
        _refuse("BOOT_CONFIG_SYNTAX", "unterminated quote or escape")
    return "".join(out).strip()


def _unquote_single_value(raw, *, what):
    raw = raw.strip()
    if raw == "":
        _refuse("BOOT_CONFIG_SYNTAX", "%s: empty value" % what)
    if raw[0] not in ("'", '"'):
        if any(ch in raw for ch in (" ", "\t", "'", '"')):
            _refuse("BOOT_CONFIG_SYNTAX", "%s: invalid unquoted value" % what)
        return raw
    quote = raw[0]
    out = []
    i = 1
    closed = False
    while i < len(raw):
        ch = raw[i]
        if ch == "\\":
            i += 1
            if i >= len(raw):
                _refuse("BOOT_CONFIG_SYNTAX", "%s: dangling escape" % what)
            out.append(raw[i])
            i += 1
            continue
        if ch == quote:
            closed = True
            i += 1
            break
        out.append(ch)
        i += 1
    if not closed or raw[i:].strip():
        _refuse("BOOT_CONFIG_SYNTAX", "%s: unterminated or trailing quote" % what)
    value = "".join(out)
    if value == "":
        _refuse("BOOT_CONFIG_SYNTAX", "%s: empty quoted value" % what)
    return value


def _split_params(raw):
    segments = []
    current = []
    quote = None
    escaped = False
    for ch in raw:
        if escaped:
            current.append(ch)
            escaped = False
            continue
        if ch == "\\":
            current.append(ch)
            escaped = True
            continue
        if quote:
            current.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            current.append(ch)
            continue
        if ch == ",":
            segment = "".join(current).strip()
            if not segment:
                _refuse("BOOT_CONFIG_PARAM_SYNTAX", "empty comma segment")
            segments.append(segment)
            current = []
            continue
        current.append(ch)
    if quote or escaped:
        _refuse("BOOT_CONFIG_PARAM_SYNTAX", "unterminated quote")
    segment = "".join(current).strip()
    if not segments and not segment:
        _refuse("BOOT_CONFIG_PARAM_SYNTAX", "empty parameter list")
    if segment:
        segments.append(segment)
    elif segments:
        _refuse("BOOT_CONFIG_PARAM_SYNTAX", "trailing comma")
    return segments


def _parse_param(segment):
    if "=" not in segment:
        if not _PARAM_KEY_RE.match(segment):
            _refuse("BOOT_CONFIG_PARAM_SYNTAX", segment[:60])
        return segment, True
    key, raw = segment.split("=", 1)
    key = key.strip()
    if not _PARAM_KEY_RE.match(key):
        _refuse("BOOT_CONFIG_PARAM_SYNTAX", key[:60])
    return key, _unquote_single_value(raw, what="param %s" % key)


def _parse_filters(header, model_effective):
    if not header or header != header.strip():
        _refuse("BOOT_CONFIG_SECTION_SYNTAX", header[:80])
    if "[" in header or "]" in header or "," in header:
        _refuse("BOOT_CONFIG_SECTION_SYNTAX", header[:80])
    low = header.lower() if header.lower() in ("all", "none") else header
    if low == "all":
        return {"all": True}
    if low == "none":
        return {"none": True}
    tag = header
    if tag in MODEL_FILTER_TAGS:
        return {"model": tag}
    m = _BOARD_TYPE_RE.match(header)
    if m:
        value = _parse_uint(m.group(1), 32)
        return {"board_type": value}
    m = _SERIAL_RE.match(header)
    if m:
        token = m.group(1)
        if token.lower().startswith("0x"):
            value = _parse_uint(token, 32)
        else:
            if len(token) not in (8, 16) and not token.lower().startswith("0x"):
                # A bare 32-bit serial is usually written 0x........
                if len(token) != 8 and not (len(token) == 16):
                    _refuse("BOOT_CONFIG_FILTER_SYNTAX", header[:80])
            value = int(token, 16) & 0xFFFFFFFF
        return {"serial": value}
    if header == "tryboot":
        return {"tryboot": True}
    if header.upper().startswith("EDID="):
        value = header[5:]
        if not value:
            _refuse("BOOT_CONFIG_FILTER_SYNTAX", "EDID empty")
        return {"edid": value}
    m = _GPIO_RE.match(header)
    if m:
        pin = int(m.group(1))
        if pin > 53:
            _refuse("BOOT_CONFIG_FILTER_SYNTAX", header[:80])
        return {"gpio%d" % pin: int(m.group(2))}
    m = _EXPR_RE.match(header)
    if m:
        var = m.group(1)
        if var not in _BOOTVARS and not _CUST_OTP_RE.match(var):
            _refuse("BOOT_CONFIG_UNKNOWN_FILTER", header[:80])
        if m.group(2):  # & form
            mask = _parse_uint(m.group(3), 32)
            target = _parse_uint(m.group(4), 32) if m.group(4) else None
            return {"expr": (var, "&", mask, target)}
        op = m.group(5)
        value = _parse_uint(m.group(6), 32)
        return {"expr": (var, op, value, None)}
    _refuse("BOOT_CONFIG_UNKNOWN_FILTER", header[:80])


def _apply_filter(state, parsed):
    if "all" in parsed:
        state.clear()
        return
    if "none" in parsed:
        state.clear()
        state["none"] = True
        return
    if state.get("none"):
        return
    for key, value in parsed.items():
        state[key] = value


def _state_active(state, ctx, where):
    if state.get("none"):
        return False
    for key, pred in state.items():
        if key == "model":
            model = ctx.get("model")
            if model is None:
                _refuse("BOOT_CONFIG_FILTER_UNRESOLVED",
                        "%s: model filter without model context" % where)
            if pred not in MODEL_EFFECTIVE[model]:
                return False
        elif key == "board_type":
            actual = ctx.get("board_type")
            if actual is None:
                _refuse("BOOT_CONFIG_FILTER_UNRESOLVED",
                        "%s: board-type context unavailable" % where)
            if type(actual) is not int or actual < 0:
                _refuse("BOOT_CONFIG_FILTER_CONTEXT_INVALID", "board_type")
            if actual != pred:
                return False
        elif key == "serial":
            actual = ctx.get("serial")
            if actual is None:
                _refuse("BOOT_CONFIG_FILTER_UNRESOLVED",
                        "%s: serial context unavailable" % where)
            if type(actual) is int:
                actual_value = actual & 0xFFFFFFFF
            elif type(actual) is str:
                actual_value = int(actual, 16) & 0xFFFFFFFF
            else:
                _refuse("BOOT_CONFIG_FILTER_CONTEXT_INVALID", "serial")
            if actual_value != pred:
                return False
        elif key == "tryboot":
            actual = ctx.get("tryboot")
            if actual is None:
                _refuse("BOOT_CONFIG_FILTER_UNRESOLVED",
                        "%s: tryboot context unavailable" % where)
            if type(actual) is not bool:
                _refuse("BOOT_CONFIG_FILTER_CONTEXT_INVALID", "tryboot")
            if actual is not True:
                return False
        elif key == "edid":
            actual = ctx.get("edid")
            if actual is None:
                _refuse("BOOT_CONFIG_FILTER_UNRESOLVED",
                        "%s: EDID context unavailable" % where)
            if type(actual) is not str:
                _refuse("BOOT_CONFIG_FILTER_CONTEXT_INVALID", "edid")
            if actual != pred:
                return False
        elif key.startswith("gpio"):
            gpio = ctx.get("gpio")
            if gpio is None:
                _refuse("BOOT_CONFIG_FILTER_UNRESOLVED",
                        "%s: GPIO context unavailable" % where)
            if type(gpio) is not dict:
                _refuse("BOOT_CONFIG_FILTER_CONTEXT_INVALID", "gpio")
            pin = int(key[4:])
            if pin not in gpio and str(pin) not in gpio:
                _refuse("BOOT_CONFIG_FILTER_UNRESOLVED",
                        "%s: GPIO %d context unavailable" % (where, pin))
            actual = gpio.get(pin, gpio.get(str(pin)))
            if actual not in (0, 1) or type(actual) is bool:
                _refuse("BOOT_CONFIG_FILTER_CONTEXT_INVALID", "gpio")
            if actual != pred:
                return False
        elif key == "expr":
            var, op, a, b = pred
            bootvars = ctx.get("bootvars")
            if bootvars is None or var not in bootvars:
                _refuse("BOOT_CONFIG_FILTER_UNRESOLVED",
                        "%s: boot variable %s unavailable" % (where, var))
            raw = bootvars[var]
            if type(raw) is not int or raw < 0:
                _refuse("BOOT_CONFIG_FILTER_CONTEXT_INVALID", "bootvars")
            actual = _parse_uint(raw, 32)
            if op == "=":
                ok = actual == a
            elif op == "<":
                ok = actual < a
            elif op == ">":
                ok = actual > a
            elif op == "&":
                ok = (actual & a) != 0
            else:  # "&="
                ok = (actual & a) == (b if b is not None else 0)
            if not ok:
                return False
    return True


def _resolve_include(current_path, include_raw, base_dir):
    value = _unquote_single_value(include_raw, what="include")
    if value.startswith("/"):
        resolved = posixpath.normpath(value)
    else:
        resolved = posixpath.normpath(posixpath.join(
            posixpath.dirname(current_path), value))
    if not resolved.startswith("/"):
        _refuse("BOOT_CONFIG_INCLUDE_INVALID", value[:80])
    if base_dir != "/" and not (resolved == base_dir or
                                resolved.startswith(base_dir + "/")):
        _refuse("BOOT_CONFIG_INCLUDE_OUTSIDE_BASE", resolved[:80])
    if resolved == base_dir:
        _refuse("BOOT_CONFIG_INCLUDE_INVALID", resolved[:80])
    return resolved


def parse_boot_config(text, *, path="/boot/firmware/config.txt", files=None,
                      reader=None, model=None, board_type=None, serial=None,
                      tryboot=None, edid=None, gpio=None, bootvars=None,
                      max_include_depth=8):
    """Parse config.txt for the supplied hardware context.

    files: mapping virtual path -> str/bytes for pure parsing (including
    includes).  reader: callable(virtual_path) -> str/bytes for real evidence
    reads (must itself be a safe reader).  Includes are confined to the base
    directory of the root config file (for firmware config, /boot/firmware).
    """
    if type(text) is str:
        root_bytes = text.encode("utf-8")
    elif isinstance(text, (bytes, bytearray)):
        root_bytes = bytes(text)
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError:
            _refuse("BOOT_CONFIG_ENCODING_INVALID", str(path)[:80])
    else:
        _refuse("BOOT_CONFIG_TYPE", "text must be str or bytes")
    if type(path) is not str or not path.startswith("/"):
        _refuse("BOOT_CONFIG_PATH_INVALID", str(path)[:80])
    path = posixpath.normpath(path)
    if files is None:
        files = {}
    if type(files) is not dict:
        _refuse("BOOT_CONFIG_FILES_INVALID", "files must be dict")
    if reader is not None and not callable(reader):
        _refuse("BOOT_CONFIG_READER_INVALID", "reader must be callable")
    if files and reader is not None:
        _refuse("BOOT_CONFIG_READER_CONFLICT", "pass files or reader, not both")
    if model is not None:
        if type(model) is not str or model not in MODEL_EFFECTIVE:
            _refuse("BOOT_CONFIG_MODEL_UNKNOWN", str(model)[:80])
    if type(max_include_depth) is not int or max_include_depth <= 0:
        _refuse("BOOT_CONFIG_DEPTH_INVALID", str(max_include_depth))
    base_dir = posixpath.dirname(path)
    ctx = {"model": model, "board_type": board_type, "serial": serial,
           "tryboot": tryboot, "edid": edid, "gpio": gpio, "bootvars": bootvars}
    state = {}
    dtparams = {}
    dtparam_sources = {}
    dtparam_entries = []
    dtoverlays = []
    directives = []
    sections = []
    includes = []
    active_files = set()

    def _read_include(target):
        if target in active_files:
            _refuse("BOOT_CONFIG_INCLUDE_CYCLE", target[:80])
        if files:
            if target not in files:
                _refuse("BOOT_CONFIG_INCLUDE_MISSING", target[:80])
            raw = files[target]
        elif reader is not None:
            try:
                raw = reader(target)
            except EvidenceRefused:
                raise
            except Exception:
                _refuse("BOOT_CONFIG_INCLUDE_READ_FAILED", target[:80])
        else:
            _refuse("BOOT_CONFIG_INCLUDE_UNAVAILABLE", target[:80])
        if type(raw) is bytes:
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                _refuse("BOOT_CONFIG_ENCODING_INVALID", target[:80])
        if type(raw) is not str:
            _refuse("BOOT_CONFIG_TYPE", "include content must be str/bytes")
        return raw

    def _process(content, source, depth):
        active_files.add(source)
        try:
            for line_no, raw_line in enumerate(content.splitlines(), 1):
                where = "%s:%d" % (source, line_no)
                if "\x00" in raw_line:
                    _refuse("BOOT_CONFIG_SYNTAX", "%s: nul" % where)
                stripped = _strip_comment(raw_line)
                if not stripped:
                    continue
                if stripped.startswith("["):
                    if not stripped.endswith("]"):
                        _refuse("BOOT_CONFIG_SECTION_SYNTAX", where)
                    header = stripped[1:-1]
                    parsed = _parse_filters(header, MODEL_EFFECTIVE)
                    _apply_filter(state, parsed)
                    sections.append({
                        "line": line_no, "source": source, "filter": header,
                        "active": _state_active(state, ctx, where)})
                    continue
                if "=" not in stripped:
                    split = stripped.split(None, 1)
                    if len(split) == 2 and split[0].lower() == "include":
                        stripped = "include=" + split[1]
                    else:
                        key_only = stripped.strip()
                        if not _KEY_RE.match(key_only):
                            _refuse("BOOT_CONFIG_SYNTAX", where)
                        continue
                key_raw, value_raw = stripped.split("=", 1)
                key = key_raw.strip().lower()
                if not _KEY_RE.match(key):
                    _refuse("BOOT_CONFIG_SYNTAX", where)
                if key not in ("dtparam", "dtoverlay", "include"):
                    continue
                active = _state_active(state, ctx, where)
                if key == "include":
                    target = _resolve_include(source, value_raw, base_dir)
                    if not active:
                        directives.append({"kind": "include", "line": line_no,
                                           "source": source, "path": target,
                                           "active": False})
                        continue
                    if depth >= max_include_depth:
                        _refuse("BOOT_CONFIG_INCLUDE_DEPTH", target[:80])
                    includes.append({"line": line_no, "source": source,
                                     "path": target})
                    directives.append({"kind": "include", "line": line_no,
                                       "source": source, "path": target,
                                       "active": True})
                    _process(_read_include(target), target, depth + 1)
                    continue
                if key == "dtparam":
                    items = [_parse_param(seg) for seg in _split_params(value_raw)]
                    entry = {"kind": "dtparam", "line": line_no,
                             "source": source, "active": active, "params": {}}
                    for pkey, pvalue in items:
                        entry["params"][pkey] = pvalue
                        if active:
                            dtparams[pkey] = pvalue
                            dtparam_sources[pkey] = {
                                "line": line_no, "source": source,
                                "value": pvalue}
                            dtparam_entries.append({
                                "line": line_no, "source": source,
                                "key": pkey, "value": pvalue})
                    directives.append(entry)
                else:  # dtoverlay
                    segments = _split_params(value_raw)
                    name = segments[0]
                    if "=" in name or not _OVERLAY_RE.match(name):
                        _refuse("BOOT_CONFIG_OVERLAY_SYNTAX", where)
                    params = {}
                    for seg in segments[1:]:
                        pkey, pvalue = _parse_param(seg)
                        params[pkey] = pvalue
                    entry = {"kind": "dtoverlay", "line": line_no,
                             "source": source, "active": active,
                             "name": name, "params": params}
                    directives.append(entry)
                    if active:
                        dtoverlays.append({"name": name, "params": params,
                                           "line": line_no, "source": source})
        finally:
            active_files.discard(source)

    _process(text, path, 0)
    return {
        "schema": _SCHEMA,
        "path": path,
        "sha256": hashlib.sha256(root_bytes).hexdigest(),
        "context": {"model": model, "board_type": board_type,
                    "serial_present": serial is not None,
                    "tryboot": tryboot, "edid": edid,
                    "bootvars": bootvars},
        "dtparams": dtparams,
        "dtparam_sources": dtparam_sources,
        "dtparam_entries": dtparam_entries,
        "dtoverlays": dtoverlays,
        "directives": directives,
        "sections": sections,
        "includes": includes,
    }
