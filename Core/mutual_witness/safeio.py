"""M2: safer evidence reader, strict os-release parser, pinned tool runner.

Every refusal is a typed EvidenceRefused carrying a stable code.  The reader
never follows an unlisted symlink and never opens a non-regular file.  The
tool runner hashes the exact inode it executes (no PATH/which swap window),
pins the version string, and always passes an explicit cwd and closed fds.
"""
import errno
import hashlib
import os
import posixpath
import re
import stat
import subprocess

from .errors import WitnessError

DEFAULT_ALLOWED_SYMLINKS = {"/etc/os-release": "/usr/lib/os-release"}
MAX_EVIDENCE_BYTES = 1024 * 1024
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class EvidenceRefused(WitnessError):
    code = "EVIDENCE_REFUSED"

    def __init__(self, code, detail=""):
        self.code = str(code)
        super().__init__(detail)


def _refuse(code, detail=""):
    raise EvidenceRefused(code, detail)


def _check_fd(fd, virtual_path, max_bytes):
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        _refuse("SAFE_READ_NOT_REGULAR", virtual_path)
    if st.st_size > max_bytes:
        _refuse("SAFE_READ_TOO_LARGE", virtual_path)


def _read_fd(fd, virtual_path, max_bytes):
    chunks = []
    total = 0
    while True:
        chunk = os.read(fd, min(65536, max_bytes + 1 - total))
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            _refuse("SAFE_READ_TOO_LARGE", virtual_path)
        chunks.append(chunk)
    return b"".join(chunks)


def _walk_open(root_fd, parts, virtual_path, max_bytes, allowed_symlinks,
               allow_final_symlink, depth=0):
    if depth > 2:
        _refuse("SAFE_READ_SYMLINK_LOOP", virtual_path)
    if not parts:
        _refuse("SAFE_READ_NOT_A_FILE", virtual_path)
    fd = os.dup(root_fd)
    try:
        for index, part in enumerate(parts):
            last = index == len(parts) - 1
            flags = os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW
            flags |= 0 if last else (os.O_DIRECTORY | os.O_NONBLOCK)
            if last:
                flags |= os.O_NONBLOCK
            try:
                nfd = os.open(part, flags, dir_fd=fd)
            except OSError as exc:
                if exc.errno in (errno.ELOOP, errno.EMLINK):
                    if not last:
                        _refuse("SAFE_READ_SYMLINK_COMPONENT", virtual_path)
                    if not allow_final_symlink:
                        _refuse("SAFE_READ_SYMLINK_REFUSED", virtual_path)
                    if virtual_path not in allowed_symlinks:
                        _refuse("SAFE_READ_SYMLINK_REFUSED", virtual_path)
                    try:
                        target = os.readlink(part, dir_fd=fd)
                    except OSError:
                        _refuse("SAFE_READ_SYMLINK_REFUSED", virtual_path)
                    if target.startswith("/"):
                        resolved = posixpath.normpath(target)
                    else:
                        resolved = posixpath.normpath(
                            posixpath.join(posixpath.dirname(virtual_path), target))
                    expected = allowed_symlinks[virtual_path]
                    if resolved != expected:
                        _refuse("SAFE_READ_SYMLINK_TARGET_UNLISTED", virtual_path)
                    if not resolved.startswith("/") or resolved == "/":
                        _refuse("SAFE_READ_SYMLINK_TARGET_UNLISTED", virtual_path)
                    os.close(fd)
                    fd = -1
                    tparts = [p for p in resolved.split("/") if p]
                    tfd = _walk_open(root_fd, tparts, resolved, max_bytes,
                                     allowed_symlinks, False, depth + 1)
                    return tfd
                if exc.errno == errno.ENOENT:
                    _refuse("SAFE_READ_NOT_FOUND", virtual_path)
                if exc.errno == errno.EACCES:
                    _refuse("SAFE_READ_DENIED", virtual_path)
                if exc.errno == errno.ENOTDIR:
                    _refuse("SAFE_READ_NOT_A_FILE", virtual_path)
                _refuse("SAFE_READ_OPEN_FAILED", virtual_path)
            if last:
                try:
                    _check_fd(nfd, virtual_path, max_bytes)
                    return nfd
                except BaseException:
                    os.close(nfd)
                    raise
            os.close(fd)
            fd = nfd
    finally:
        if fd >= 0:
            os.close(fd)


def safe_read(virtual_path, *, root="/", allowed_symlinks=None,
              max_bytes=MAX_EVIDENCE_BYTES, encoding="utf-8"):
    """Read one regular file via component-wise O_NOFOLLOW directory fds.

    The only symlink that may be followed is the owner-configured exact pair
    (by default /etc/os-release -> /usr/lib/os-release).  Returns text by
    default; pass encoding=None for bytes.
    """
    if type(virtual_path) is not str or not virtual_path.startswith("/"):
        _refuse("SAFE_READ_PATH_NOT_ABSOLUTE", str(virtual_path)[:80])
    if "\x00" in virtual_path:
        _refuse("SAFE_READ_PATH_INVALID", "nul byte")
    if type(max_bytes) is not int or max_bytes <= 0:
        _refuse("SAFE_READ_MAX_INVALID", str(max_bytes))
    norm = posixpath.normpath(virtual_path)
    if not norm.startswith("/") or norm == "/":
        _refuse("SAFE_READ_PATH_INVALID", virtual_path)
    if allowed_symlinks is None:
        allowed_symlinks = DEFAULT_ALLOWED_SYMLINKS
    if type(allowed_symlinks) is not dict:
        _refuse("SAFE_READ_POLICY_INVALID", "allowed_symlinks")
    for key, value in allowed_symlinks.items():
        if type(key) is not str or type(value) is not str:
            _refuse("SAFE_READ_POLICY_INVALID", "allowed_symlinks")
    if os.name != "posix":
        _refuse("SAFE_READ_UNSUPPORTED_PLATFORM", os.name)
    if type(root) is not str or not root:
        _refuse("SAFE_READ_ROOT_INVALID", str(root)[:80])
    try:
        root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError:
        _refuse("SAFE_READ_ROOT_INVALID", root)
    try:
        parts = [p for p in norm.split("/") if p]
        fd = _walk_open(root_fd, parts, norm, max_bytes, allowed_symlinks, True)
    finally:
        os.close(root_fd)
    try:
        data = _read_fd(fd, norm, max_bytes)
    finally:
        os.close(fd)
    if encoding is None:
        return data
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        _refuse("SAFE_READ_ENCODING_INVALID", norm)


def _decode_os_release_value(raw, line_no):
    if raw == "":
        return ""
    if "$(" in raw or "`" in raw:
        _refuse("OS_RELEASE_SYNTAX",
                "line %d: shell substitution is not allowed" % line_no)
    if raw[0] in ("'", '"'):
        quote = raw[0]
        out = []
        i = 1
        closed = False
        while i < len(raw):
            ch = raw[i]
            if ch == "\\" and quote == '"':
                i += 1
                if i >= len(raw):
                    _refuse("OS_RELEASE_SYNTAX", "line %d: dangling escape" % line_no)
                esc = raw[i]
                if esc not in '$"\\`':
                    _refuse("OS_RELEASE_SYNTAX",
                            "line %d: invalid double-quote escape" % line_no)
                out.append(esc)
                i += 1
                continue
            if ch == quote:
                closed = True
                i += 1
                break
            out.append(ch)
            i += 1
        if not closed:
            _refuse("OS_RELEASE_SYNTAX", "line %d: unterminated quote" % line_no)
        tail = raw[i:]
        if tail.strip() and not tail.lstrip().startswith("#"):
            _refuse("OS_RELEASE_SYNTAX", "line %d: trailing data" % line_no)
        return "".join(out)
    out = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch.isspace():
            tail = raw[i:].lstrip()
            if tail.startswith("#"):
                break
            _refuse("OS_RELEASE_SYNTAX", "line %d: unquoted whitespace" % line_no)
        if ch == "\\":
            i += 1
            if i >= len(raw):
                _refuse("OS_RELEASE_SYNTAX", "line %d: dangling escape" % line_no)
            out.append(raw[i])
            i += 1
            continue
        if ch in ("'", '"'):
            _refuse("OS_RELEASE_SYNTAX", "line %d: quote inside unquoted value" % line_no)
        out.append(ch)
        i += 1
    return "".join(out)


def parse_os_release(text, *, required=("ID",)):
    """Strict parser for os-release(5); duplicates last-win, no shell eval."""
    if type(text) is not str:
        _refuse("OS_RELEASE_TYPE", "text must be str")
    out = {}
    for line_no, line in enumerate(text.splitlines(), 1):
        if "\x00" in line:
            _refuse("OS_RELEASE_SYNTAX", "line %d: nul" % line_no)
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if line[:1].isspace():
            _refuse("OS_RELEASE_SYNTAX", "line %d: leading whitespace" % line_no)
        if "=" not in line:
            _refuse("OS_RELEASE_SYNTAX", "line %d: missing =" % line_no)
        key, raw = line.split("=", 1)
        if not _KEY_RE.match(key):
            _refuse("OS_RELEASE_SYNTAX", "line %d: invalid key" % line_no)
        if raw.startswith((" ", "\t")):
            _refuse("OS_RELEASE_SYNTAX", "line %d: whitespace after =" % line_no)
        out[key] = _decode_os_release_value(raw.rstrip("\r"), line_no)
    if type(required) not in (tuple, list):
        _refuse("OS_RELEASE_REQUIRED_INVALID", "required")
    for key in required:
        if key not in out:
            _refuse("OS_RELEASE_REQUIRED_KEY_MISSING", key)
    return out


def _hash_fd(fd, label):
    os.lseek(fd, 0, os.SEEK_SET)
    digest = hashlib.sha256()
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        digest.update(chunk)
    os.lseek(fd, 0, os.SEEK_SET)
    return digest.hexdigest()


def open_pinned_tool(path, expected_sha256):
    """Return (fd, sha256) for the exact executable inode already hashed."""
    if type(path) is not str or not path.startswith("/"):
        _refuse("TOOL_PATH_NOT_ABSOLUTE", str(path)[:80])
    if type(expected_sha256) is not str or not _SHA256_RE.match(expected_sha256):
        _refuse("TOOL_DIGEST_INVALID", "expected_sha256 must be lowercase hex64")
    if os.name != "posix":
        _refuse("TOOL_UNSUPPORTED_PLATFORM", os.name)
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            _refuse("TOOL_SYMLINK_REFUSED", path)
        _refuse("TOOL_OPEN_FAILED", path)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            _refuse("TOOL_NOT_REGULAR", path)
        if st.st_size > 64 * 1024 * 1024:
            _refuse("TOOL_TOO_LARGE", path)
        if not (st.st_mode & 0o111):
            _refuse("TOOL_NOT_EXECUTABLE", path)
        actual = _hash_fd(fd, path)
        if actual != expected_sha256:
            _refuse("TOOL_DIGEST_MISMATCH", path)
        return fd, actual
    except BaseException:
        os.close(fd)
        raise


def run_pinned_tool(path, expected_sha256, expected_version, args=(),
                    *, version_args=("--version",), timeout=10.0, cwd="/",
                    max_output=512 * 1024):
    """Execute the already-hashed inode through /proc/self/fd/N.

    The binary cannot be swapped between hash check and exec because the same
    open fd is executed, cwd is explicit, environment is minimal, fds are
    closed, and the pinned version must match exactly.  Returns a dict with
    the stable observations; every failure is a typed refusal.
    """
    if type(expected_version) is not str or not expected_version:
        _refuse("TOOL_VERSION_PIN_INVALID", "expected_version")
    if type(args) not in (tuple, list) or any(type(a) is not str for a in args):
        _refuse("TOOL_ARGS_INVALID", "args")
    if type(version_args) not in (tuple, list) or any(
            type(a) is not str for a in version_args):
        _refuse("TOOL_ARGS_INVALID", "version_args")
    if type(timeout) not in (int, float) or timeout <= 0:
        _refuse("TOOL_TIMEOUT_INVALID", str(timeout))
    if type(cwd) is not str or not cwd.startswith("/"):
        _refuse("TOOL_CWD_INVALID", str(cwd)[:80])
    if type(max_output) is not int or max_output <= 0:
        _refuse("TOOL_OUTPUT_LIMIT_INVALID", str(max_output))
    fd, actual = open_pinned_tool(path, expected_sha256)
    argv0 = "/proc/self/fd/%d" % fd
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "LANG": "C"}
    try:
        def _invoke(arglist):
            try:
                proc = subprocess.run(
                    [argv0] + list(arglist), pass_fds=(fd,), close_fds=True,
                    cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    timeout=timeout, shell=False, check=False)
            except subprocess.TimeoutExpired:
                _refuse("TOOL_TIMEOUT", path)
            except OSError:
                _refuse("TOOL_EXEC_FAILED", path)
            if len(proc.stdout) > max_output or len(proc.stderr) > max_output:
                _refuse("TOOL_OUTPUT_TOO_LARGE", path)
            try:
                out = proc.stdout.decode("utf-8")
                err = proc.stderr.decode("utf-8")
            except UnicodeDecodeError:
                _refuse("TOOL_OUTPUT_ENCODING_INVALID", path)
            return proc.returncode, out, err

        v_rc, v_out, v_err = _invoke(version_args)
        lines = [line.strip() for line in v_out.splitlines() if line.strip()]
        if v_rc != 0 or not lines or lines[0] != expected_version:
            _refuse("TOOL_VERSION_MISMATCH", path)
        rc, out, err = _invoke(args)
        return {
            "schema": "root-m001/tool-run/v1",
            "path": path,
            "sha256": actual,
            "version": expected_version,
            "cwd": cwd,
            "args": list(args),
            "returncode": rc,
            "stdout": out,
            "stderr": err,
        }
    finally:
        os.close(fd)
