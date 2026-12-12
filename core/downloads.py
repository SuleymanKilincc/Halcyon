"""
Downloading a file the user allowed, and only that.

`tools.download_file` asks first, and the window shows the web address, the site's name as the
network sees it (an internationalised name in its xn-- form, so a look-alike letter shows), the new
file it will become and the limits. Then this module downloads it:

- from the public internet only. An address that leads to this computer or the local network
  (a router's page, another machine's share) is refused, and so is every redirect that does. The
  connection goes to the address that was checked, not to a second lookup of the name, so a name
  that changes its answer in between cannot lead elsewhere. HTTPS still checks the site's
  certificate against its name;
- into a new file in the workspace, never over one that exists. It is written under a hidden name
  first and renamed only when complete, so a stopped or failed download leaves nothing behind;
- at most `LIMIT_BYTES`, counted as it arrives (a server's stated size is not trusted), within
  `TIME_LIMIT`, and stoppable with the window's stop button.

A downloaded program is only a file: running it is a command, with a card of its own.
"""

from __future__ import annotations

import http.client
import ipaddress
import os
import socket
import ssl
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Callable
from urllib.parse import unquote, urljoin, urlsplit

LIMIT_BYTES = 100 * 1024 * 1024
TIME_LIMIT = 120.0
URL_CHARS = 2000
MAX_REDIRECTS = 5
_CHUNK = 64 * 1024
_HEADERS = {"User-Agent": "Halcyon/1.0 (local voice assistant)", "Accept-Encoding": "identity", "Accept": "*/*"}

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


def site_of(url: str) -> str:
    """The host as the network sees it: "xn--" for an internationalised name."""
    host = urlsplit(url).hostname or ""
    try:
        return host.encode("idna").decode("ascii")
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
    parts = urlsplit(text)
    if parts.scheme not in ("http", "https"):
        return "only http and https addresses can be downloaded"
    if not parts.hostname:
        return "the address names no site"
    if parts.username or parts.password:
        return "the address holds a name or password"
    try:
        parts.port
    except ValueError:
        return "the address has a broken port"
    return ""


def _public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def _resolve(host: str, port: int) -> str:
    """The address to connect to. Raises ValueError for one on this computer or the local network."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"the site {host} was not found ({exc.strerror or exc})") from exc
    addresses = [info[4][0] for info in infos]
    if not addresses:
        raise ValueError(f"the site {host} was not found")
    if not _allow_local and not all(_public(address) for address in addresses):
        raise ValueError(f"{host} leads to this computer or the local network")
    return addresses[0]


class _Pinned(http.client.HTTPConnection):
    def __init__(self, host: str, address: str, port: int, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedTLS(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str, port: int, timeout: float) -> None:
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._address = address

    def connect(self) -> None:
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def filename_for(url: str, filename: str = "") -> str:
    """A safe file name: the one asked for or the address's last part, without folders."""
    name = filename or unquote(urlsplit(url).path.rsplit("/", 1)[-1])
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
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
        if destination.exists():
            raise FileExistsError(destination) from None
        os.rename(hidden, destination)
        return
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
    """The question's text. "Path:" is the new file: the broker checks it like any target."""
    program = destination.suffix.lower() in PROGRAM_SUFFIXES
    return (f"URL: {url}\nSite: {site_of(url)}\nPath: {destination}\n"
            f"Limit: {LIMIT_BYTES // 1024 ** 2} MB, {TIME_LIMIT:g} s"
            + ("\nNote: this is a program or script. Downloading does not run it." if program else ""))


class _Stopped(Exception):
    pass


def _fetch(url: str, out, cancelled: Callable[[], bool] | None, deadline: float) -> tuple[str, int]:  # noqa: ANN001
    """Follow redirects, each checked, and write the body. Returns the final address and its size."""
    for _ in range(MAX_REDIRECTS + 1):
        reason = refusal(url)
        if reason:
            raise ValueError(reason)
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == "https" else 80)
        host = parts.hostname
        address = _resolve(host, port)
        remaining = max(1.0, deadline - time.monotonic())
        kind = _PinnedTLS if parts.scheme == "https" else _Pinned
        connection = kind(host, address, port, timeout=min(30.0, remaining))
        try:
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
            connection.request("GET", path, headers=_HEADERS)
            response = connection.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise ValueError(f"the site answered {response.status} without saying where to")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise ValueError(f"the site answered {response.status} {response.reason}")
            stated = response.getheader("Content-Length")
            if stated and stated.isdigit() and int(stated) > LIMIT_BYTES:
                raise ValueError(f"the file is {_size(int(stated))}, more than {_size(LIMIT_BYTES)}")
            written = 0
            while True:
                if cancelled is not None and cancelled():
                    raise _Stopped
                if time.monotonic() > deadline:
                    raise ValueError(f"it took longer than {TIME_LIMIT:g} s")
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > LIMIT_BYTES:
                    raise ValueError(f"the file is more than {_size(LIMIT_BYTES)}")
                out.write(chunk)
            return url, written
        finally:
            connection.close()
    raise ValueError(f"the site redirected more than {MAX_REDIRECTS} times")


def download(url: str, destination: Path, cancelled: Callable[[], bool] | None = None,
             time_limit: float = TIME_LIMIT) -> str:
    """Download an allowed address into a new file and say what happened, for the model to read."""
    destination = Path(destination)
    if cancelled is not None and cancelled():
        return "❌ The download was stopped by the user before it started."
    if destination.exists():
        return f"❌ Not downloaded: {destination} was made by something else after the question."
    destination.parent.mkdir(parents=True, exist_ok=True)
    hidden = destination.parent / f".{destination.name}.part-{uuid.uuid4().hex[:8]}"
    try:
        with open(hidden, "xb") as out:
            final, written = _fetch(url, out, cancelled, time.monotonic() + time_limit)
        _place(hidden, destination)
    except FileExistsError:
        hidden.unlink(missing_ok=True)
        return f"❌ Not downloaded: {destination} was made by something else meanwhile. Nothing was left behind."
    except _Stopped:
        hidden.unlink(missing_ok=True)
        return "❌ The download was stopped by the user. Nothing was left behind."
    except ValueError as exc:
        hidden.unlink(missing_ok=True)
        return f"❌ Not downloaded: {exc}. Nothing was left behind."
    except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
        hidden.unlink(missing_ok=True)
        return f"❌ Not downloaded: {type(exc).__name__}: {exc}. Nothing was left behind."
    moved = f"\nRedirected to: {final}" if final != url else ""
    return f"✓ File downloaded: {destination} ({_size(written)}){moved}"
