"""
Downloading a file the user allowed, and only that.

`tools.download_file` asks first, and the window shows the web address, the site's name as the
network sees it (an internationalised name in its xn-- form, so a look-alike letter shows), the new
file it will become and the limits. Then this module downloads it:

- from the public internet only. An address that leads to this computer or the local network
  (a router's page, another machine's share, an address this computer holds itself) is refused.
  The connection goes to the addresses that were checked, not to a second lookup of the name, so a
  name that changes its answer in between cannot lead elsewhere. HTTPS still checks the site's
  certificate against its name;
- from the site on the card only. A redirect within the same site is followed and checked again;
  one to another site, or from https to plain http, is not followed: the model is told the new
  address, and downloading from there is a new question with a card of its own;
- into a new file in the workspace, never over one that exists. It is written under a hidden name
  first and given its name only when complete, so a stopped, failed or cut-off download leaves
  nothing behind;
- at most `LIMIT_BYTES`, counted as it arrives (a server's stated size is not trusted), within
  `TIME_LIMIT` from the first lookup to the last byte. The stop button and the time limit end it
  at once: the network work runs on a thread of its own, which is cut off.

A downloaded program is only a file: running it is a command, with a card of its own.
"""

from __future__ import annotations

import http.client
import ipaddress
import os
import re
import shutil
import socket
import ssl
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Callable
from urllib.parse import quote, unquote, urljoin, urlsplit

from core.approval import visible

LIMIT_BYTES = 100 * 1024 * 1024
TIME_LIMIT = 120.0
URL_CHARS = 2000
MAX_REDIRECTS = 5
_CHUNK = 64 * 1024
_POLL = 0.1                       # how often the stop button and the time limit are looked at
_HEADERS = {"User-Agent": "Halcyon/1.0 (local voice assistant)", "Accept-Encoding": "identity", "Accept": "*/*"}
# What may stay as it is in a request's path and query; anything else (a "ü", a space) is %-encoded.
_SAFE_PATH = "/%:@!$&'()*+,;=-._~"
_SAFE_QUERY = _SAFE_PATH + "?"

# Programs and scripts are only files here, but the card says so.
PROGRAM_SUFFIXES = (".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jar", ".scr", ".com", ".sh",
                    ".appx", ".msix", ".reg", ".lnk")

_DEVICES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}

# Tests run a server on 127.0.0.1; nothing else may turn this on.
_allow_local = False


def _hidden(text: str) -> str:
    for char in text:
        if char.isspace() or unicodedata.category(char) in ("Cc", "Cf", "Co", "Cs"):
            return f"U+{ord(char):04X}"
    return ""


def _ascii_host(host: str) -> str:
    """The host as the network sees it. Raises UnicodeError for a name that cannot be one."""
    return host.encode("idna").decode("ascii").lower()


def site_of(url: str) -> str:
    """The host as the network sees it: "xn--" for an internationalised name; "" when there is none."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return ""
    try:
        return _ascii_host(host)
    except UnicodeError:
        return host


def refusal(url: str) -> str:
    """Why an address is not even asked about, or "" (the network is checked when downloading)."""
    text = url or ""
    if not text:
        return "the address is empty"
    if len(text) > URL_CHARS:
        return f"the address is {len(text)} characters, more than a card can show to be read"
    hidden = _hidden(text)
    if hidden:
        return f"the address holds a character the card cannot show as itself ({hidden})"
    try:
        parts = urlsplit(text)
        host = parts.hostname
        port = parts.port
    except ValueError as exc:
        # "http://[abc", a broken port, a name that changes under Unicode normalisation (found in review)
        return "the address has a broken port" if "port" in str(exc).lower() else "the address is not valid"
    if parts.scheme not in ("http", "https"):
        return "only http and https addresses can be downloaded"
    if not host:
        return "the address names no site"
    if parts.username or parts.password:
        return "the address holds a name or password"
    if port == 0:
        return "the address has a broken port"
    try:
        _ascii_host(host)
    except UnicodeError:
        return "the site's name is not valid"
    return ""


def _redact(url: str) -> str:
    try:
        parts = urlsplit(url)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return url.split("://", 1)[0] + "://(address not kept)"
    netloc = f"[{host}]" if ":" in host else host
    if port:
        netloc += f":{port}"
    return (f"{parts.scheme}://{netloc}{parts.path}" + ("?…" if parts.query else "")
            + ("#…" if parts.fragment else ""))


_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]+")


def redacted(text: str) -> str:
    """Text for the audit log: each web address without its name, password, query and fragment."""
    return _URL.sub(lambda match: _redact(match.group(0)), str(text))


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _local_networks() -> list:
    """The networks this computer is on, and its own addresses: a public address can be one of them."""
    networks = []

    def add(address: str, mask: str | None = None) -> None:
        try:
            ip = ipaddress.ip_address(address.split("%")[0])
            bits = bin(int(ipaddress.ip_address(mask))).count("1") if mask else 0
            # A mask wider than /8 (or /16 for IPv6), as some VPN adapters report, would make the
            # whole internet "local": then only the address itself counts.
            if bits >= (8 if ip.version == 4 else 16):
                networks.append(ipaddress.ip_network(f"{ip}/{bits}", strict=False))
            else:
                networks.append(ipaddress.ip_network(ip))
        except ValueError:
            pass

    try:
        import psutil

        for addresses in psutil.net_if_addrs().values():
            for item in addresses:
                if item.family in (socket.AF_INET, socket.AF_INET6):
                    add(item.address, item.netmask)
    except Exception:  # noqa: BLE001 - psutil missing or failing: the computer's own addresses still count
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            add(info[4][0])
    except OSError:
        pass
    return networks


def _lookup(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"the site {host} was not found ({exc.strerror or exc})") from exc
    return list(dict.fromkeys(info[4][0] for info in infos))


def _resolve(host: str, port: int) -> list[str]:
    """The addresses to connect to, in order. Raises ValueError for this computer or the local network."""
    addresses = _lookup(host, port)
    if not addresses:
        raise ValueError(f"the site {host} was not found")
    if not _allow_local:
        networks = _local_networks()
        for address in addresses:
            ip = ipaddress.ip_address(address.split("%")[0])
            if not _public(address) or any(ip in network for network in networks if network.version == ip.version):
                raise ValueError(f"{host} leads to this computer or the local network")
    return addresses


def _connect(addresses: list[str], port: int, timeout: float) -> socket.socket:
    """The first checked address that answers (a site can have several; one may be down)."""
    failure: OSError | None = None
    for address in addresses:
        try:
            return socket.create_connection((address, port), timeout)
        except OSError as exc:
            failure = exc
    raise failure or OSError("no address to connect to")


class _Pinned(http.client.HTTPConnection):
    def __init__(self, host: str, addresses, port: int, timeout: float) -> None:  # noqa: ANN001
        super().__init__(host, port, timeout=timeout)
        self._addresses = [addresses] if isinstance(addresses, str) else list(addresses)
        self.raw_socket: socket.socket | None = None

    def connect(self) -> None:
        self.sock = self.raw_socket = _connect(self._addresses, self.port, self.timeout)


class _PinnedTLS(http.client.HTTPSConnection):
    def __init__(self, host: str, addresses, port: int, timeout: float) -> None:  # noqa: ANN001
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._addresses = [addresses] if isinstance(addresses, str) else list(addresses)
        self.raw_socket: socket.socket | None = None

    def connect(self) -> None:
        sock = _connect(self._addresses, self.port, self.timeout)
        # wrap_socket takes the socket over: the wrapped one is what can be cut.
        self.sock = self.raw_socket = self._context.wrap_socket(sock, server_hostname=self.host)


def filename_for(url: str, filename: str = "") -> str:
    """A safe file name: the one asked for or the address's last part, without folders."""
    if not filename:
        try:
            filename = unquote(urlsplit(url).path.rsplit("/", 1)[-1])
        except ValueError:
            filename = ""
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(char for char in name if not (unicodedata.category(char).startswith("C") or char in '<>:"|?*'))
    name = name.strip(" .")
    if not name:
        return "download"
    if name.split(".")[0].upper() in _DEVICES:
        name = "_" + name                      # "con.txt" is a device on Windows, not a file
    return name[:150]


def _place(hidden: Path, destination: Path) -> None:
    """Give the finished file its name, never over another (a rename replaces one on Linux)."""
    try:
        os.link(hidden, destination)
    except FileExistsError:
        raise
    except OSError:
        # No hard links here (a FAT drive, some shares): copy into a file made only if the name is
        # still free, which is as atomic as the link (found in review: a check, then a rename, was not).
        with open(hidden, "rb") as source:
            out = open(destination, "xb")      # FileExistsError: someone else's file, left alone
            try:
                with out:
                    shutil.copyfileobj(source, out)
            except BaseException:
                destination.unlink(missing_ok=True)
                raise
    hidden.unlink()


def destination_for(folder: Path, name: str) -> Path:
    """A new file in the folder: the name, or "name (2).ext" if it is taken."""
    candidate = folder / name
    stem, dot, suffix = name.rpartition(".")
    if not dot:
        stem, suffix = name, ""
    number = 2
    while candidate.exists():
        candidate = folder / (f"{stem} ({number}).{suffix}" if suffix else f"{stem} ({number})")
        number += 1
    return candidate


def _size(count: int) -> str:
    return f"{count / 1024 ** 2:.1f} MB" if count >= 1024 ** 2 else f"{count / 1024:.1f} KB"


def details_of(url: str, destination: Path) -> str:
    """The question's text. "Path:" is the new file: the broker checks it like any target.

    Every field is shown with its hidden characters visible, so a refused address cannot add a line
    of its own to the card (found in review).
    """
    text = url or ""
    shown = visible(text if len(text) <= URL_CHARS else text[:URL_CHARS] + "…")
    program = destination.suffix.lower() in PROGRAM_SUFFIXES
    return (f"URL: {shown}\nSite: {visible(site_of(text))}\nPath: {visible(destination)}\n"
            f"Limit: {LIMIT_BYTES // 1024 ** 2} MB, {TIME_LIMIT:g} s"
            + ("\nNote: this is a program or script. Downloading does not run it." if program else ""))


def _origin(parts) -> tuple[str, str, int]:  # noqa: ANN001
    return parts.scheme, _ascii_host(parts.hostname or ""), parts.port or (443 if parts.scheme == "https" else 80)


def _redirect_refusal(old: str, new: str) -> str:
    """Why a redirect is not followed, or "": it must stay on the site the user allowed (found in review)."""
    reason = refusal(new)
    if reason:
        return reason
    before, after = _origin(urlsplit(old)), _origin(urlsplit(new))
    if before[0] == "https" and after[0] == "http":
        return f"the site redirected from https to plain http ({new}); that was not followed"
    upgrade = before[0] == "http" and after[0] == "https" and before[2] == 80 and after[2] == 443
    if before[1] != after[1] or (before[2] != after[2] and not upgrade):
        return (f"the site sent the download on to another site, {new}. That was not contacted: "
                f"downloading from there needs its own question")
    return ""


def _target(parts) -> str:  # noqa: ANN001
    """The request's path and query in ASCII: a "ü" copied into an address is %-encoded (found in review)."""
    target = quote(parts.path or "/", safe=_SAFE_PATH)
    if parts.query:
        target += "?" + quote(parts.query, safe=_SAFE_QUERY)
    return target


class _Stopped(Exception):
    pass


def _cut(sock: socket.socket) -> None:
    """End a connection another thread may be waiting on."""
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    if os.name == "nt":
        # Windows does not wake a thread waiting in recv on shutdown; closing the handle does.
        # Detached first, so nothing closes the same number again later.
        try:
            handle = sock.detach()
            if handle is not None and handle >= 0:
                socket.close(handle)
        except OSError:
            pass


class _Fetch(threading.Thread):
    """
    The network work, on a thread of its own so that the stop button and the time limit end the
    download at once, wherever it is waiting: a lookup, a connection, a slow body (found in review).

    `stop()` marks it stopped and cuts its connection. From then on it makes no file and writes no
    byte, and it removes what it had written, even when it is noticed only later.
    """

    def __init__(self, url: str, hidden: Path, deadline: float) -> None:
        super().__init__(daemon=True, name="halcyon-download")
        self.url, self.hidden, self.deadline = url, hidden, deadline
        self.final, self.written = url, 0
        self.error: BaseException | None = None
        self._lock = threading.Lock()
        self._stopped = False
        self._made = False
        self._connection: http.client.HTTPConnection | None = None

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            connection = self._connection
        # The socket itself: once a response will close the connection, http.client lets go of
        # `connection.sock` while the body is still read through it.
        sock = getattr(connection, "raw_socket", None)
        if sock is not None:
            _cut(sock)

    def _check(self) -> None:
        if self._stopped:
            raise _Stopped

    def run(self) -> None:
        try:
            self._run()
        except BaseException as exc:  # noqa: BLE001 - handed to the caller, never lost
            self.error = exc
            if self._made:
                try:
                    self.hidden.unlink(missing_ok=True)
                except OSError:
                    pass

    def _run(self) -> None:
        url = self.url
        for _ in range(MAX_REDIRECTS + 1):
            reason = refusal(url)
            if reason:
                raise ValueError(reason)
            parts = urlsplit(url)
            host = _ascii_host(parts.hostname or "")
            port = parts.port or (443 if parts.scheme == "https" else 80)
            addresses = _resolve(host, port)
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError(f"it took longer than {TIME_LIMIT:g} s")
            kind = _PinnedTLS if parts.scheme == "https" else _Pinned
            # Longer than what is left: the time limit is the caller's to call, with its own message.
            connection = kind(host, addresses, port, timeout=min(30.0, remaining + 5.0))
            with self._lock:
                self._check()
                self._connection = connection
            try:
                connection.request("GET", _target(parts), headers=_HEADERS)
                response = connection.getresponse()
                self._check()
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader("Location")
                    if not location:
                        raise ValueError(f"the site answered {response.status} without saying where to")
                    new = urljoin(url, location)
                    reason = _redirect_refusal(url, new)
                    if reason:
                        raise ValueError(reason)
                    url = new
                    continue
                if response.status != 200:
                    raise ValueError(f"the site answered {response.status} {response.reason}")
                stated = response.getheader("Content-Length")
                expected = int(stated) if stated and stated.isdigit() else None
                if expected is not None and expected > LIMIT_BYTES:
                    raise ValueError(f"the file is {_size(expected)}, more than {_size(LIMIT_BYTES)}")
                self._body(response, expected)
                self.final = url
                return
            finally:
                connection.close()
        raise ValueError(f"the site redirected more than {MAX_REDIRECTS} times")

    def _body(self, response: http.client.HTTPResponse, expected: int | None) -> None:
        with self._lock:
            self._check()
            out = open(self.hidden, "xb")
            self._made = True
        written = 0
        read = getattr(response, "read1", response.read)     # what has arrived, without waiting for more
        with out:
            while True:
                self._check()
                chunk = read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > LIMIT_BYTES:
                    raise ValueError(f"the file is more than {_size(LIMIT_BYTES)}")
                out.write(chunk)
        if expected is not None and written != expected:
            # The server said how long the file is and the connection ended sooner (found in review).
            raise ValueError(f"the connection ended after {_size(written)} of {_size(expected)}")
        self.written = written


def _remove(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass                              # still open on its thread, which removes it itself


def download(url: str, destination: Path, cancelled: Callable[[], bool] | None = None,
             time_limit: float = TIME_LIMIT) -> str:
    """Download an allowed address into a new file and say what happened, for the model to read."""
    destination = Path(destination)
    if cancelled is not None and cancelled():
        return "❌ The download was stopped by the user before it started."
    reason = refusal(url)
    if reason:
        return f"❌ Not downloaded: {reason}."
    if destination.exists():
        return f"❌ Not downloaded: {destination} was made by something else after the question."
    destination.parent.mkdir(parents=True, exist_ok=True)
    hidden = destination.parent / f".{destination.name}.part-{uuid.uuid4().hex[:8]}"
    deadline = time.monotonic() + time_limit
    fetch = _Fetch(url, hidden, deadline)
    fetch.start()
    ended = ""
    while fetch.is_alive():
        fetch.join(_POLL)
        if not fetch.is_alive():
            break
        if cancelled is not None and cancelled():
            ended = "stopped"
        elif time.monotonic() > deadline:
            ended = "late"
        if ended:
            break
    if not ended and cancelled is not None and cancelled():
        ended = "stopped"                 # stopped as the last byte came: not given its name
    if ended:
        fetch.stop()
        fetch.join(1.0)                   # a lookup cannot be cut, but it has made no file yet
        _remove(hidden)
        if ended == "late":
            return f"❌ Not downloaded: it took longer than {time_limit:g} s. Nothing was left behind."
        return "❌ The download was stopped by the user. Nothing was left behind."
    error = fetch.error
    if error is not None:
        _remove(hidden)
        if isinstance(error, _Stopped):
            return "❌ The download was stopped by the user. Nothing was left behind."
        if isinstance(error, ValueError):
            return f"❌ Not downloaded: {error}. Nothing was left behind."
        return f"❌ Not downloaded: {type(error).__name__}: {error}. Nothing was left behind."
    try:
        _place(hidden, destination)
    except FileExistsError:
        _remove(hidden)
        return f"❌ Not downloaded: {destination} was made by something else meanwhile. Nothing was left behind."
    except OSError as exc:
        _remove(hidden)
        return f"❌ Not downloaded: {type(exc).__name__}: {exc}. Nothing was left behind."
    moved = f"\nRedirected to: {fetch.final}" if fetch.final != url else ""
    return f"✓ File downloaded: {destination} ({_size(fetch.written)}){moved}"
