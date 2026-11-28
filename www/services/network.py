"""The Wood Wide Web: peer discovery with mDNS and JSON-only sharing on the local network
(NET-01..13). Nothing is sent unless sharing is switched on, and only private/link-local
addresses are ever contacted or answered (NET-09)."""
from __future__ import annotations

import ipaddress
import json
import logging
import socket
import sys
import threading
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Optional

from .. import __version__, config
from ..workers import FriendlyError
from . import studypack

log = logging.getLogger(__name__)

try:
    from zeroconf import IPVersion, ServiceBrowser, ServiceInfo, ServiceStateChange, Zeroconf
except Exception:  # noqa: BLE001
    Zeroconf = None  # type: ignore[assignment]


def local_ip() -> str:
    """The address of the interface used for the local network. A UDP connect sends no packets."""
    for probe in ("10.254.254.254", "192.168.254.254", "172.31.254.254"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect((probe, 1))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127.") and ip != "0.0.0.0":
                return ip
        except OSError:
            continue
        finally:
            s.close()
    return "127.0.0.1"


def network_connected() -> bool:
    """Is the device on any network right now? (SET-03) — checked locally, no traffic."""
    return local_ip() != "127.0.0.1"


def _own_subnets() -> list:
    """Subnets this device is on, read from the interfaces (no traffic). Falls back to the /16
    around our address — university networks often use public ranges for the local LAN."""
    nets = []
    try:
        import subprocess
        if sys.platform.startswith("win"):
            raise OSError("no ifconfig on Windows")  # use the /16 fallback below
        out = subprocess.run(["ifconfig"], capture_output=True, text=True, timeout=2).stdout
        import re as _re
        for m in _re.finditer(r"inet (\d+\.\d+\.\d+\.\d+) netmask (0x[0-9a-f]+)", out):
            mask = int(m.group(2), 16)
            prefix = bin(mask).count("1")
            if not m.group(1).startswith("127."):
                nets.append(ipaddress.ip_network(f"{m.group(1)}/{prefix}", strict=False))
    except Exception:  # noqa: BLE001
        pass
    if not nets:
        ip = local_ip()
        if ip != "127.0.0.1":
            nets.append(ipaddress.ip_network(f"{ip}/16", strict=False))
    return nets


_SUBNETS: dict = {"t": 0.0, "nets": []}


def own_subnets() -> list:
    if time.time() - _SUBNETS["t"] > 30:
        _SUBNETS["nets"], _SUBNETS["t"] = _own_subnets(), time.time()
    return _SUBNETS["nets"]


def is_local_address(ip: str) -> bool:
    """Private, link-local, loopback, or on one of this device's own subnets (NET-09)."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if a.is_unspecified or a.is_multicast:
        return False
    if a.is_private or a.is_link_local or a.is_loopback:
        return True
    return any(a in n for n in own_subnets())


class GroupQuizHost:
    """NET-11: one host sends a quiz; peers answer at the same time; a shared score."""

    def __init__(self, title: str, questions: list[dict], host_name: str):
        self.title = title
        self.questions = questions
        self.host_name = host_name
        self.index = 0
        self.revealed = False
        self.scores: dict[str, int] = {host_name: 0}
        self.answers: dict[str, int] = {}
        self.finished = False
        self.lock = threading.Lock()

    def state(self) -> dict:
        with self.lock:
            q = self.questions[self.index]
            st = {"active": not self.finished, "title": self.title, "host": self.host_name,
                  "index": self.index, "total": len(self.questions), "stem": q["stem"],
                  "options": q["options"], "revealed": self.revealed, "scores": dict(self.scores),
                  "team_score": sum(self.scores.values()), "answered": sorted(self.answers)}
            if self.revealed:
                st["correct_index"] = q["correct_index"]
                st["explanation"] = q["explanation"]
            return st

    def answer(self, name: str, index: int, choice: int) -> bool:
        with self.lock:
            if self.finished or index != self.index or self.revealed or name in self.answers:
                return False
            self.answers[name] = choice
            self.scores.setdefault(name, 0)
            if choice == self.questions[self.index]["correct_index"]:
                self.scores[name] += 1
            return True

    def reveal(self) -> None:
        with self.lock:
            self.revealed = True

    def next(self) -> bool:
        with self.lock:
            if self.index + 1 >= len(self.questions):
                self.finished = True
                return False
            self.index += 1
            self.revealed = False
            self.answers = {}
            return True


class NetworkService:
    def __init__(self, repo, economy, packs: studypack.StudyPacks, post: Callable[[Callable[[], None]], None]):
        self.repo = repo
        self.economy = economy
        self.packs = packs
        self.post = post  # run a callback on the UI thread
        self.peers: dict[str, dict] = {}
        self.peers_lock = threading.Lock()
        self.server: Optional[ThreadingHTTPServer] = None
        self.zc = None
        self.browser = None
        self.info = None
        self.ip = "127.0.0.1"
        self.port = config.DEFAULT_PORT
        self.instance = self.repo.get_setting("instance_id") or uuid.uuid4().hex[:8]
        self.repo.set_setting("instance_id", self.instance)
        self.group_host: Optional[GroupQuizHost] = None
        # UI hooks
        self.on_peers_changed: Callable[[], None] = lambda: None
        self.on_incoming_pack: Callable[[dict, dict, str], None] = lambda pack, desc, addr: None
        self.on_group_invite: Callable[[dict, str], None] = lambda invite, addr: None
        self.on_group_answer: Callable[[], None] = lambda: None
        self.discovery_error: Optional[str] = None

    # ------------------------------------------------------------- settings
    def sharing_enabled(self) -> bool:
        return self.repo.get_setting("sharing", "0") == "1"

    def offered_decks(self) -> set[int]:
        try:
            return set(json.loads(self.repo.get_setting("offered_decks", "[]")))
        except json.JSONDecodeError:
            return set()

    def set_offered(self, deck_id: int, offered: bool) -> None:
        s = self.offered_decks()
        (s.add if offered else s.discard)(deck_id)
        self.repo.set_setting("offered_decks", json.dumps(sorted(s)))

    def display_name(self) -> str:
        return self.repo.get_setting("display_name", "A student")

    # ------------------------------------------------------------ lifecycle
    def set_sharing(self, on: bool) -> None:
        """NET-06: invisible on the network unless sharing is on."""
        self.repo.set_setting("sharing", "1" if on else "0")
        if on:
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        if self.server is not None:
            return
        self.ip = local_ip()
        if self.ip == "127.0.0.1":
            raise FriendlyError("You're not connected to a network. Join a Wi-Fi network or a phone hotspot "
                                "to find classmates.")
        handler = _make_handler(self)
        last_exc: Optional[Exception] = None
        for port in range(config.DEFAULT_PORT, config.DEFAULT_PORT + 10):
            try:
                self.server = ThreadingHTTPServer((self.ip, port), handler)  # bind to the LAN interface only
                self.port = port
                break
            except OSError as exc:
                last_exc = exc
        if self.server is None:
            raise FriendlyError("Couldn't open a port for sharing.") from last_exc
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True, name="www-http").start()
        self._start_mdns()

    def _start_mdns(self) -> None:
        if Zeroconf is None:
            self.discovery_error = "Discovery isn't installed; use Connect by IP."
            return
        try:
            self.zc = Zeroconf(interfaces=[self.ip], ip_version=IPVersion.V4Only)
            self.info = self._service_info()
            self.zc.register_service(self.info, allow_name_change=True)
            self.browser = ServiceBrowser(self.zc, config.SERVICE_TYPE, handlers=[self._on_service])
            self.discovery_error = None
        except Exception as exc:  # noqa: BLE001
            log.warning("mDNS failed: %s", exc)
            self.discovery_error = "This network blocks discovery (common on eduroam). Use Connect by IP."

    def _service_info(self):
        st = self.economy.state()
        name = f"{self.display_name()[:40]}-{self.instance}.{config.SERVICE_TYPE}"
        return ServiceInfo(
            config.SERVICE_TYPE, name, addresses=[socket.inet_aton(self.ip)], port=self.port,
            properties={"name": self.display_name()[:60], "stage": st.stage_name, "gp": str(st.growth_points),
                        "id": self.instance, "v": __version__},
        )

    def refresh_advert(self) -> None:
        """Keep the advertised tree stage up to date."""
        if self.zc and self.info:
            try:
                new = self._service_info()
                new.name = self.info.name
                self.zc.update_service(new)
                self.info = new
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        if self.zc:
            try:
                if self.info:
                    self.zc.unregister_service(self.info)
                self.zc.close()
            except Exception:  # noqa: BLE001
                pass
        self.zc = self.browser = self.info = None
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        self.server = None
        with self.peers_lock:
            self.peers = {k: v for k, v in self.peers.items() if v.get("manual")}
        self.post(self.on_peers_changed)

    # ------------------------------------------------------------ discovery
    def _on_service(self, zeroconf, service_type, name, state_change) -> None:
        if state_change is ServiceStateChange.Removed:
            with self.peers_lock:
                self.peers.pop(name, None)
            self.post(self.on_peers_changed)
            return

        def resolve():
            info = zeroconf.get_service_info(service_type, name, timeout=3000)
            if not info:
                return
            props = {k.decode(): (v.decode() if isinstance(v, bytes) else v) for k, v in info.properties.items()}
            if props.get("id") == self.instance:
                return  # that's us
            addrs = [a for a in info.parsed_addresses(IPVersion.V4Only) if is_local_address(a)]
            if not addrs:
                return
            with self.peers_lock:
                self.peers[name] = {"key": name, "name": props.get("name", "Someone"),
                                    "stage": props.get("stage", "?"), "address": addrs[0], "port": info.port,
                                    "last_seen": time.time(), "manual": False}
            self.post(self.on_peers_changed)

        threading.Thread(target=resolve, daemon=True).start()

    def peer_list(self) -> list[dict]:
        with self.peers_lock:
            return sorted(self.peers.values(), key=lambda p: p["name"].lower())

    def connect_manual(self, address: str) -> dict:
        """NET-10: connect by IP (optionally ip:port) when mDNS is blocked."""
        address = address.strip()
        host, _, port = address.partition(":")
        port_i = int(port) if port.isdigit() else config.DEFAULT_PORT
        if not is_local_address(host):
            raise FriendlyError("Only addresses on your own local network are allowed.")
        hello = None
        last = None
        ports = [port_i] if port else list(range(config.DEFAULT_PORT, config.DEFAULT_PORT + 10))
        for p in ports:
            try:
                hello = fetch_json(host, p, "/hello", timeout=2)
                port_i = p
                break
            except Exception as exc:  # noqa: BLE001
                last = exc
        if not hello or hello.get("app") != "woodwideweb":
            raise FriendlyError("No Wood Wide Web app answered at that address. Check sharing is on there.") from last
        peer = {"key": f"manual:{host}:{port_i}", "name": str(hello.get("name", "Someone"))[:60],
                "stage": str(hello.get("stage", "?"))[:30], "address": host, "port": port_i,
                "last_seen": time.time(), "manual": True}
        with self.peers_lock:
            self.peers[peer["key"]] = peer
        self.post(self.on_peers_changed)
        return peer

    # --------------------------------------------------------------- client
    def peer_tree(self, peer: dict) -> dict:
        """NET-07: fetch only seed, growth, health and accessories; draw it locally."""
        return studypack.validate_tree(fetch_json(peer["address"], peer["port"], "/tree"))

    def peer_decks(self, peer: dict) -> list[dict]:
        data = fetch_json(peer["address"], peer["port"], "/decks")
        if not isinstance(data, list):
            raise FriendlyError("That classmate's deck list was malformed.")
        out = []
        for d in data[:200]:
            if isinstance(d, dict) and isinstance(d.get("id"), int):
                out.append({"id": d["id"], "title": str(d.get("title", ""))[:200],
                            "subject": str(d.get("subject", ""))[:60], "questions": int(d.get("questions", 0) or 0)})
        return out

    def pull_pack(self, peer: dict, deck_id: int) -> dict:
        raw = fetch_raw(peer["address"], peer["port"], f"/pack/{int(deck_id)}")
        return studypack.decode(raw)

    def send_pack(self, peer: dict, pack: dict) -> str:
        raw = studypack.encode(pack)
        if len(raw) > config.MAX_PACK_BYTES:
            raise FriendlyError("That study pack is over the 5 MB limit.")
        resp = post_json(peer["address"], peer["port"], "/offer", raw)
        return resp.get("message", "Sent.")

    # ----------------------------------------------------------- group quiz
    def host_group_quiz(self, title: str, questions: list[dict], peers: list[dict]) -> list[str]:
        if not self.server:
            raise FriendlyError("Turn sharing on first.")
        self.group_host = GroupQuizHost(title, questions, self.display_name())
        invited = []
        body = json.dumps({"title": title, "host": self.display_name(), "port": self.port,
                           "total": len(questions)}).encode()
        for p in peers:
            try:
                post_json(p["address"], p["port"], "/group/invite", body)
                invited.append(p["name"])
            except Exception as exc:  # noqa: BLE001
                log.info("invite failed for %s: %s", p["name"], exc)
        return invited

    def group_state(self, host: str, port: int) -> dict:
        st = fetch_json(host, port, "/group/state")
        if not isinstance(st, dict) or "stem" not in st:
            return {"active": False}
        opts = st.get("options")
        if not isinstance(opts, list) or len(opts) != 4:
            return {"active": False}
        return {"active": bool(st.get("active")), "title": str(st.get("title", ""))[:200],
                "host": str(st.get("host", ""))[:60], "index": int(st.get("index", 0)),
                "total": int(st.get("total", 0)), "stem": str(st["stem"])[:400],
                "options": [str(o)[:200] for o in opts], "revealed": bool(st.get("revealed")),
                "correct_index": st.get("correct_index") if isinstance(st.get("correct_index"), int) else None,
                "explanation": str(st.get("explanation", ""))[:500],
                "scores": {str(k)[:60]: int(v) for k, v in (st.get("scores") or {}).items() if isinstance(v, int)},
                "team_score": int(st.get("team_score", 0)), "answered": [str(a)[:60] for a in st.get("answered", [])][:50]}

    def group_answer(self, host: str, port: int, index: int, choice: int) -> None:
        post_json(host, port, "/group/answer",
                  json.dumps({"name": self.display_name(), "index": index, "choice": choice}).encode())


# ------------------------------------------------------------------ HTTP
def _check_host(host: str) -> None:
    if not is_local_address(host):
        raise FriendlyError("Wood Wide Web only talks to devices on your local network.")


def fetch_raw(host: str, port: int, path: str, timeout: float = 5) -> bytes:
    _check_host(host)
    with urllib.request.urlopen(f"http://{host}:{int(port)}{path}", timeout=timeout) as r:  # noqa: S310
        data = r.read(config.MAX_PACK_BYTES + 1)
    if len(data) > config.MAX_PACK_BYTES:
        raise FriendlyError("The response was larger than the 5 MB limit.")
    return data


def fetch_json(host: str, port: int, path: str, timeout: float = 5) -> Any:
    try:
        return json.loads(fetch_raw(host, port, path, timeout).decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FriendlyError("That device sent something that wasn't valid JSON.") from exc


def post_json(host: str, port: int, path: str, body: bytes, timeout: float = 10) -> dict:
    _check_host(host)
    req = urllib.request.Request(f"http://{host}:{int(port)}{path}", data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
        data = r.read(64 * 1024)
    try:
        out = json.loads(data.decode("utf-8") or "{}")
        return out if isinstance(out, dict) else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


def _make_handler(svc: NetworkService):
    class Handler(BaseHTTPRequestHandler):
        server_version = "WoodWideWeb"
        sys_version = ""

        def log_message(self, fmt, *args):  # keep the console quiet
            log.debug("peer %s: " + fmt, self.client_address[0], *args)

        def _json(self, code: int, obj: Any) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _allowed(self) -> bool:
            if not is_local_address(self.client_address[0]) or not svc.sharing_enabled():
                self._json(403, {"error": "forbidden"})
                return False
            return True

        def _body(self) -> Optional[bytes]:
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            if n < 0 or n > config.MAX_PACK_BYTES:  # NET-05: refuse before reading
                self._json(413, {"error": "too large", "message": "Study packs are limited to 5 MB."})
                return None
            return self.rfile.read(n)

        def do_GET(self):  # noqa: N802
            if not self._allowed():
                return
            path = self.path.split("?")[0]
            try:
                if path == "/hello":
                    st = svc.economy.state()
                    self._json(200, {"app": "woodwideweb", "name": svc.display_name(), "stage": st.stage_name,
                                     "version": __version__})
                elif path == "/tree":
                    self._json(200, svc.economy.state().to_public())
                elif path == "/decks":
                    offered = svc.offered_decks()
                    decks = [{"id": d["id"], "title": d["title"], "subject": d["subject"],
                              "questions": d["question_count"]} for d in svc.repo.list_decks() if d["id"] in offered]
                    self._json(200, decks)
                elif path.startswith("/pack/"):
                    try:
                        deck_id = int(path.rsplit("/", 1)[1])
                    except ValueError:
                        return self._json(404, {"error": "not found"})
                    if deck_id not in svc.offered_decks():
                        return self._json(404, {"error": "not offered"})
                    self._json(200, svc.packs.build(deck_id, include_source=None))
                elif path == "/group/state":
                    if not svc.group_host:
                        return self._json(404, {"active": False})
                    self._json(200, svc.group_host.state())
                else:
                    self._json(404, {"error": "not found"})
            except Exception as exc:  # noqa: BLE001
                log.warning("peer GET failed: %s", exc)
                self._json(500, {"error": "server error"})

        def do_POST(self):  # noqa: N802
            if not self._allowed():
                return
            path = self.path.split("?")[0]
            raw = self._body()
            if raw is None:
                return
            addr = self.client_address[0]
            try:
                if path == "/offer":
                    try:
                        pack = studypack.decode(raw)  # validated, never executed (NET-05, NFR-16)
                    except studypack.PackError as exc:
                        return self._json(400, {"error": "invalid", "message": str(exc)})
                    desc = svc.packs.describe(pack)
                    svc.post(lambda: svc.on_incoming_pack(pack, desc, addr))  # user must accept (NET-04)
                    self._json(202, {"message": f"Delivered. Waiting for {svc.display_name()} to accept."})
                elif path == "/group/invite":
                    try:
                        inv = json.loads(raw.decode())
                        invite = {"title": str(inv.get("title", ""))[:200], "host": str(inv.get("host", ""))[:60],
                                  "port": int(inv.get("port")), "total": int(inv.get("total", 0))}
                    except Exception:  # noqa: BLE001
                        return self._json(400, {"error": "invalid"})
                    svc.post(lambda: svc.on_group_invite(invite, addr))
                    self._json(202, {"message": "Invite delivered."})
                elif path == "/group/answer":
                    if not svc.group_host:
                        return self._json(404, {"error": "no quiz"})
                    try:
                        a = json.loads(raw.decode())
                        ok = svc.group_host.answer(str(a["name"])[:60], int(a["index"]), int(a["choice"]))
                    except Exception:  # noqa: BLE001
                        return self._json(400, {"error": "invalid"})
                    svc.post(svc.on_group_answer)
                    self._json(200, {"accepted": ok})
                else:
                    self._json(404, {"error": "not found"})
            except Exception as exc:  # noqa: BLE001
                log.warning("peer POST failed: %s", exc)
                self._json(500, {"error": "server error"})

    return Handler
