"""
Extracting archives (core/archives.py) and downloading files (core/downloads.py), and asking first.

No internet: downloads come from a server on 127.0.0.1, which only these tests may reach
(`downloads._allow_local`); the real check refuses it, and that is tested too.
"""

from __future__ import annotations

import json
import tarfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import config
from core import archives, downloads
from core.approval import NO, YES, Approvals, AuditLog


@pytest.fixture(autouse=True)
def nothing_left_behind():
    yield
    config.set_approval_callback(None)
    config.set_cancel_check(None)


def leftovers(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


# ------------------------------------------------------------------ archives

def make_zip(path: Path, files: dict) -> Path:
    with zipfile.ZipFile(path, "w") as zipped:
        for name, data in files.items():
            zipped.writestr(name, data)
    return path


def test_an_archive_is_listed_shown_and_extracted_into_a_new_folder(tmp_path):
    archive = make_zip(tmp_path / "report.zip", {"a.txt": "one", "docs/b.txt": "two", "docs/": ""})
    members, reason = archives.inspect(archive)
    assert reason == "" and leftovers(tmp_path) == ["report.zip"]      # reading the list wrote nothing
    workspace = tmp_path / "w"
    destination = archives.destination_for(archive, workspace)
    assert destination == workspace / "report"
    details = archives.details_of(archive, destination, members)
    assert f"Path: {destination}" in details and "Files: 2 (6 bytes unpacked)" in details and "  docs/b.txt" in details
    said = archives.extract(archive, destination)
    assert said.startswith(f"✓ Archive extracted: 2 files (6 bytes) into {destination}")
    assert (destination / "docs" / "b.txt").read_text() == "two"
    assert leftovers(workspace) == ["report"]                           # no hidden folder left


def test_a_taken_folder_name_gets_a_number(tmp_path):
    (tmp_path / "report").mkdir()
    (tmp_path / "report (2)").mkdir()
    assert archives.destination_for(Path("x/report.tar.gz"), tmp_path) == tmp_path / "report (3)"
    assert archives.destination_for(Path("x/report.zip"), tmp_path, "C:/elsewhere/out") == tmp_path / "out"


@pytest.mark.parametrize("name", ["../evil.txt", "a/../../evil.txt", "/etc/evil", "C:/evil.txt", "..\\evil.txt",
                                  "con.txt", "a/nul", "bad\u202etxt.exe", "trailing. ", "x:stream"])
def test_names_that_leave_the_folder_or_windows_cannot_hold_are_refused(tmp_path, name):
    archive = make_zip(tmp_path / "evil.zip", {"fine.txt": "ok", name: "bad"})
    members, reason = archives.inspect(archive)
    assert reason.startswith("it holds a")
    said = archives.extract(archive, tmp_path / "w" / "evil")
    assert said.startswith("❌ Not extracted") and leftovers(tmp_path / "w") == []
    assert not (tmp_path / "evil.txt").exists()


def test_links_are_refused_in_zip_and_tar(tmp_path):
    zipped = tmp_path / "link.zip"
    with zipfile.ZipFile(zipped, "w") as out:
        info = zipfile.ZipInfo("link")
        info.external_attr = (0o120777 << 16)
        out.writestr(info, "/etc/passwd")
    assert "link" in archives.inspect(zipped)[1]
    for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
        tarred = tmp_path / f"link{kind!r}.tar"
        with tarfile.open(tarred, "w") as out:
            info = tarfile.TarInfo("x")             # not named "link": the reason must say it
            info.type, info.linkname = kind, "/etc/passwd"
            out.addfile(info)
        assert archives.inspect(tarred)[1] == "it holds a link (x)"


def test_a_device_in_a_tar_is_refused(tmp_path):
    tarred = tmp_path / "dev.tar"
    with tarfile.open(tarred, "w") as out:
        info = tarfile.TarInfo("pipe")
        info.type = tarfile.FIFOTYPE
        out.addfile(info)
    assert "special file" in archives.inspect(tarred)[1]


def test_too_many_files_or_too_many_bytes_are_refused_before_asking(tmp_path, monkeypatch):
    monkeypatch.setattr(archives, "LIMIT_FILES", 3)
    archive = make_zip(tmp_path / "many.zip", {f"{i}.txt": "x" for i in range(5)})
    assert "5 files, more than 3" in archives.inspect(archive)[1]
    monkeypatch.setattr(archives, "LIMIT_BYTES", 100)
    archive = make_zip(tmp_path / "big.zip", {"big.txt": "x" * 500})
    assert "more than 100 bytes" in archives.inspect(archive)[1]


def test_an_archive_that_lies_about_its_size_stops_at_the_limit(tmp_path, monkeypatch):
    """A "zip bomb": the size is counted as it is written, not taken from the archive."""
    archive = make_zip(tmp_path / "bomb.zip", {"a.txt": "x" * 5000})
    real = archives._members
    monkeypatch.setattr(archives, "_members", lambda path, kind: [
        archives.Member(m.name, 1, m.folder) for m in real(path, kind)])
    monkeypatch.setattr(archives, "LIMIT_BYTES", 1000)
    said = archives.extract(archive, tmp_path / "w" / "bomb")
    assert "more than it said" in said and "Nothing was left behind" in said
    assert leftovers(tmp_path / "w") == []


def test_the_same_name_twice_is_refused(tmp_path):
    archive = tmp_path / "twice.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("a.txt", "one")
        out.writestr("A.TXT", "two")            # one file on Windows: the second would replace the first
    assert "same name twice" in archives.inspect(archive)[1]


def test_tar_gz_and_7z_are_extracted_too(tmp_path):
    py7zr = pytest.importorskip("py7zr")
    source = tmp_path / "src"
    source.mkdir()
    (source / "n.txt").write_text("içerik", encoding="utf-8")
    tarred = tmp_path / "t.tar.gz"
    with tarfile.open(tarred, "w:gz") as out:
        out.add(source / "n.txt", arcname="n.txt")
    seven = tmp_path / "s.7z"
    with py7zr.SevenZipFile(seven, "w") as out:
        out.write(source / "n.txt", "n.txt")
    for archive in (tarred, seven):
        destination = archives.destination_for(archive, tmp_path / "w")
        assert archives.extract(archive, destination).startswith("✓ Archive extracted: 1 files")
        assert (destination / "n.txt").read_text(encoding="utf-8") == "içerik"


def test_an_encrypted_7z_is_refused(tmp_path):
    py7zr = pytest.importorskip("py7zr")
    (tmp_path / "n.txt").write_text("secret")
    seven = tmp_path / "locked.7z"
    with py7zr.SevenZipFile(seven, "w", password="pw") as out:
        out.write(tmp_path / "n.txt", "n.txt")
    assert archives.inspect(seven)[1] == "it is encrypted"


def test_what_is_not_an_archive_is_refused(tmp_path):
    (tmp_path / "notes.zip").write_text("not a zip")
    (tmp_path / "notes.rar").write_bytes(b"Rar!")
    assert "cannot be read as an archive" in archives.inspect(tmp_path / "notes.zip")[1]
    assert "not a ZIP, TAR or 7z" in archives.inspect(tmp_path / "notes.rar")[1]


def test_a_stopped_extraction_leaves_nothing(tmp_path):
    archive = make_zip(tmp_path / "a.zip", {"a.txt": "x" * 10})
    assert "before it started" in archives.extract(archive, tmp_path / "w" / "a", cancelled=lambda: True)
    calls = iter([False, True])          # stopped after the start, during the first file
    said = archives.extract(archive, tmp_path / "w" / "a", cancelled=lambda: next(calls, True))
    assert "stopped by the user" in said and leftovers(tmp_path / "w") == []


def test_a_folder_made_after_the_question_is_not_written_into(tmp_path):
    archive = make_zip(tmp_path / "a.zip", {"a.txt": "x"})
    (tmp_path / "w" / "a").mkdir(parents=True)
    assert "made by something else" in archives.extract(archive, tmp_path / "w" / "a")


# ------------------------------------------------------------------ the archive tool asks first

def real_tools():
    pytest.importorskip("langchain")
    pytest.importorskip("py7zr")
    pytest.importorskip("bs4")
    import tools
    return tools


def test_the_extract_tool_shows_the_files_and_extracts_only_on_yes(tmp_path, monkeypatch):
    tools = real_tools()
    workspace = tmp_path / "w"
    monkeypatch.setattr(config, "WORKSPACE_DIR", workspace)
    archive = make_zip(tmp_path / "pack.zip", {"a.txt": "one"})
    asked, answers = [], iter([NO, YES])
    config.set_approval_callback(Approvals(lambda request: asked.append(request) or next(answers),
                                           AuditLog(tmp_path / "audit.jsonl")))
    declined = tools.extract_archive.invoke({"archive_path": str(archive)})
    assert declined.startswith("❌ Operation cancelled by user") and leftovers(workspace) == []
    assert tools.extract_archive.invoke({"archive_path": str(archive)}).startswith("✓ Archive extracted")
    assert asked[0]["operation"] == "Extract Archive"
    assert f"Path: {workspace / 'pack'}" in asked[0]["details"] and "  a.txt" in asked[0]["details"]
    assert (workspace / "pack" / "a.txt").read_text() == "one"


def test_a_refused_archive_is_shown_without_asking_and_recorded(tmp_path, monkeypatch):
    tools = real_tools()
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "w")
    archive = make_zip(tmp_path / "evil.zip", {"../evil.txt": "x"})
    asked, told = [], []
    config.set_approval_callback(Approvals(lambda request: asked.append(request) or YES,
                                           AuditLog(tmp_path / "audit.jsonl"), tell=told.append))
    said = tools.extract_archive.invoke({"archive_path": str(archive)})
    assert said.startswith("❌ Not extracted, and not asked: it holds a name that climbs out")
    assert asked == [] and told[0]["refused"] and told[0]["operation"] == "Extract Archive"
    entry = json.loads((tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert entry["event"] == "refused"


# ------------------------------------------------------------------ downloads: a local server

class Site(BaseHTTPRequestHandler):
    routes: dict = {}

    def do_GET(self):  # noqa: N802
        status, headers, body = self.routes.get(self.path, (404, {}, b"missing"))
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        if "Content-Length" not in headers and status == 200 and not headers.get("_no_length"):
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if callable(body):
            body(self.wfile)
        else:
            self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def site():
    Site.routes = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}", Site.routes
    server.shutdown()
    server.server_close()


@pytest.fixture
def local(monkeypatch):
    monkeypatch.setattr(downloads, "_allow_local", True)


def test_a_file_is_downloaded_into_a_new_file(tmp_path, site, local):
    base, routes = site
    routes["/files/notes.txt?x=1"] = (200, {}, "merhaba".encode("utf-8"))
    url = f"{base}/files/notes.txt?x=1"
    destination = downloads.destination_for(tmp_path, downloads.filename_for(url))
    assert destination == tmp_path / "notes.txt"
    said = downloads.download(url, destination)
    assert said.startswith(f"✓ File downloaded: {destination}")
    assert destination.read_text(encoding="utf-8") == "merhaba" and leftovers(tmp_path) == ["notes.txt"]


def test_this_computer_and_the_local_network_are_refused(tmp_path, site):
    base, routes = site
    routes["/a.txt"] = (200, {}, b"inside")
    said = downloads.download(f"{base}/a.txt", tmp_path / "a.txt")
    assert "leads to this computer or the local network" in said and leftovers(tmp_path) == []


@pytest.mark.parametrize("address, public", [
    ("127.0.0.1", False), ("10.1.2.3", False), ("192.168.1.1", False), ("172.16.0.1", False),
    ("169.254.169.254", False), ("0.0.0.0", False), ("::1", False), ("::ffff:127.0.0.1", False),
    ("fe80::1", False), ("fc00::1", False), ("224.0.0.1", False), ("100.64.0.1", False),
    ("8.8.8.8", True), ("2606:4700:4700::1111", True),
])
def test_which_addresses_count_as_the_public_internet(address, public):
    assert downloads._public(address) is public


def test_every_redirect_is_checked_again(tmp_path, site, local, monkeypatch):
    base, routes = site
    routes["/old"] = (302, {"Location": "/new.txt"}, b"")
    routes["/new.txt"] = (200, {}, b"moved")
    looked_up = []
    real = downloads._resolve
    monkeypatch.setattr(downloads, "_resolve", lambda host, port: looked_up.append(host) or real(host, port))
    said = downloads.download(f"{base}/old", tmp_path / "old")
    assert said.startswith("✓ File downloaded") and f"Redirected to: {base}/new.txt" in said
    assert looked_up == ["127.0.0.1", "127.0.0.1"]
    routes["/loop"] = (302, {"Location": "/loop"}, b"")
    assert "redirected more than 5 times" in downloads.download(f"{base}/loop", tmp_path / "loop")
    routes["/away"] = (302, {"Location": "file:///etc/passwd"}, b"")
    assert "only http and https" in downloads.download(f"{base}/away", tmp_path / "away")


def test_a_redirect_into_the_local_network_is_refused(tmp_path, monkeypatch):
    """A public site that redirects to the router's page: the second hop is refused."""
    hops = []

    def resolve(host, port):
        hops.append(host)
        if host == "public.example":
            return "93.184.216.34"
        raise ValueError(f"{host} leads to this computer or the local network")

    class Response:
        status, reason = 302, "Found"

        def getheader(self, name, default=None):
            return "http://192.168.1.1/admin" if name == "Location" else default

    class Connection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(downloads, "_resolve", resolve)
    monkeypatch.setattr(downloads, "_Pinned", Connection)
    said = downloads.download("http://public.example/file", tmp_path / "file")
    assert "local network" in said and hops == ["public.example", "192.168.1.1"]
    assert leftovers(tmp_path) == []


def test_the_connection_goes_to_the_checked_address_not_a_new_lookup(site):
    base, routes = site
    routes["/x"] = (200, {}, b"pinned")
    port = int(base.rsplit(":", 1)[1])
    connection = downloads._Pinned("name-that-does-not-resolve.invalid", "127.0.0.1", port, timeout=5)
    connection.request("GET", "/x", headers={"Host": "name-that-does-not-resolve.invalid"})
    assert connection.getresponse().read() == b"pinned"
    connection.close()


def test_the_size_limit_is_counted_not_taken_from_the_server(tmp_path, site, local, monkeypatch):
    base, routes = site
    monkeypatch.setattr(downloads, "LIMIT_BYTES", 1000)
    routes["/stated"] = (200, {}, b"x" * 5000)
    # refused on the stated size, before reading the body
    assert "the file is 4.9 KB, more than" in downloads.download(f"{base}/stated", tmp_path / "stated")
    routes["/silent"] = (200, {"_no_length": "1", "Connection": "close"}, b"x" * 5000)
    said = downloads.download(f"{base}/silent", tmp_path / "silent")
    assert "the file is more than" in said and "Nothing was left behind" in said
    assert leftovers(tmp_path) == []


def test_errors_and_stops_leave_nothing(tmp_path, site, local):
    base, routes = site
    assert "answered 404" in downloads.download(f"{base}/nothing", tmp_path / "n")
    routes["/slow"] = (200, {}, b"x" * 300_000)
    assert "before it started" in downloads.download(f"{base}/slow", tmp_path / "s", cancelled=lambda: True)
    calls = iter([False, False, True])
    said = downloads.download(f"{base}/slow", tmp_path / "s", cancelled=lambda: next(calls, True))
    assert "stopped by the user" in said and leftovers(tmp_path) == []


def test_a_file_that_appears_meanwhile_is_not_overwritten(tmp_path, site, local):
    base, routes = site
    routes["/a.txt"] = (200, {}, b"new")
    (tmp_path / "a.txt").write_text("mine")
    assert "made by something else" in downloads.download(f"{base}/a.txt", tmp_path / "a.txt")
    assert (tmp_path / "a.txt").read_text() == "mine"
    assert downloads.destination_for(tmp_path, "a.txt") == tmp_path / "a (2).txt"


def test_a_file_made_during_the_download_is_not_overwritten(tmp_path, site, local):
    base, routes = site
    target = tmp_path / "b.txt"

    def body(out):
        target.write_text("mine")              # appears while the download runs
        out.write(b"new")

    routes["/b.txt"] = (200, {"Content-Length": "3"}, body)
    said = downloads.download(f"{base}/b.txt", target)
    assert "made by something else meanwhile" in said
    assert target.read_text() == "mine" and leftovers(tmp_path) == ["b.txt"]


@pytest.mark.parametrize("url, filename, name", [
    ("https://x.org/a/report.pdf", "", "report.pdf"),
    ("https://x.org/a/r%C3%BCya.txt?x=1", "", "rüya.txt"),
    ("https://x.org/", "", "download"),
    ("https://x.org/f", "../../evil.exe", "evil.exe"),
    ("https://x.org/f", "C:\\Windows\\x.dll", "x.dll"),
    ("https://x.org/f", "con.txt", "_con.txt"),
    ("https://x.org/f", "a\u202etxt.exe", "atxt.exe"),
    ("https://x.org/f", "what?.txt", "what.txt"),
])
def test_file_names_are_made_safe(url, filename, name):
    assert downloads.filename_for(url, filename) == name


@pytest.mark.parametrize("url, part", [
    ("", "empty"), ("ftp://x.org/a", "only http"), ("https://user:pw@x.org/a", "name or password"),
    ("https://x.org/a b", "cannot show"), ("https://x.org/a\u202eb", "cannot show"),
    ("https:///nohost", "names no site"), ("https://x.org:99999/a", "broken port"),
    ("https://x.org/" + "a" * 3000, "more than a card"),
])
def test_addresses_refused_before_asking(url, part):
    assert part in downloads.refusal(url)


def test_the_card_shows_the_site_as_the_network_sees_it_and_warns_about_programs(tmp_path):
    details = downloads.details_of("https://\u0430pple.com/setup.exe", tmp_path / "setup.exe")
    assert "Site: xn--pple-43d.com" in details                     # a Cyrillic "а", not "apple.com"
    assert "this is a program or script" in details and f"Path: {tmp_path / 'setup.exe'}" in details
    assert "program" not in downloads.details_of("https://x.org/a.pdf", tmp_path / "a.pdf")


# ------------------------------------------------------------------ the download tool asks first

def test_the_download_tool_asks_and_downloads_only_on_yes(tmp_path, site, local, monkeypatch):
    tools = real_tools()
    base, routes = site
    routes["/a.txt"] = (200, {}, b"content")
    workspace = tmp_path / "w"
    monkeypatch.setattr(config, "WORKSPACE_DIR", workspace)
    asked, answers = [], iter([NO, YES])
    config.set_approval_callback(Approvals(lambda request: asked.append(request) or next(answers),
                                           AuditLog(tmp_path / "audit.jsonl")))
    declined = tools.download_file.invoke({"url": f"{base}/a.txt"})
    assert declined.startswith("❌ Operation cancelled by user") and leftovers(workspace) == []
    assert tools.download_file.invoke({"url": f"{base}/a.txt"}).startswith("✓ File downloaded")
    question = asked[0]
    assert question["operation"] == "Download File"
    assert f"URL: {base}/a.txt" in question["details"] and f"Path: {workspace / 'a.txt'}" in question["details"]
    assert (workspace / "a.txt").read_bytes() == b"content"


def test_a_refused_address_is_shown_without_asking(tmp_path, monkeypatch):
    tools = real_tools()
    monkeypatch.setattr(config, "WORKSPACE_DIR", tmp_path / "w")
    asked, told = [], []
    config.set_approval_callback(Approvals(lambda request: asked.append(request) or YES,
                                           AuditLog(tmp_path / "audit.jsonl"), tell=told.append))
    said = tools.download_file.invoke({"url": "ftp://x.org/a"})
    assert said.startswith("❌ Not downloaded, and not asked") and asked == [] and told[0]["refused"]


def test_a_download_in_a_spoken_turn_is_answered_on_the_screen():
    from core.approval import SCREEN_ONLY, spoken_question

    assert "Download File" in SCREEN_ONLY and "Extract Archive" not in SCREEN_ONLY
    assert spoken_question({"operation": "Download File"}, "tr") == \
        "Bir dosya indirmek istiyorum. Adresi ekranda okuyup oradan onaylayın."
    question = spoken_question({"operation": "Extract Archive", "details": "Archive: a.zip\nPath: C:/w/pack"}, "tr")
    assert question == "Arşivi pack klasörüne açayım mı? Evet ya da hayır deyin."

