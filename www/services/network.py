"""The Wood Wild Web: peer discovery with mDNS and JSON-only sharing on the local network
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


def _campus_blocks(nets: list) -> list:
    """The /16 around each public subnet we're on. University Wi-Fi such as eduroam hands out public
    addresses and spreads people over many small subnets (143.167.108.0/22, 143.167.116.0/22, ...),
    so a classmate in the same building is often on a neighbouring subnet of the same /16."""
    return [n.supernet(new_prefix=16) for n in nets
            if n.version == 4 and n.prefixlen > 16 and not (n.is_private or n.is_link_local or n.is_loopback)]


def own_subnets() -> list:
    if time.time() - _SUBNETS["t"] > 30:
        nets = _own_subnets()
        _SUBNETS["nets"], _SUBNETS["t"] = nets + _campus_blocks(nets), time.time()
    return _SUBNETS["nets"]


def is_local_address(ip: str) -> bool:
    """Private, link-local, loopback, or on this device's own network (NET-09): its subnets, plus the
    whole /16 when that network uses public addresses, as university Wi-Fi does."""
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


class _PeerServer(ThreadingHTTPServer):
    # On Windows, SO_REUSEADDR lets a second program bind a port that is already in use, and requests
    # then go to either one. Without it, a second copy of the app moves on to the next free port.
    allow_reuse_address = not sys.platform.startswith("win")
    daemon_threads = True


HEARTBEAT_S = 5      # how often each classmate is checked, and this laptop's own network
MISSES_TO_DROP = 2    # unanswered checks in a row before a classmate is removed (~10 s)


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
        self.offline = False  # sharing is on, but this laptop isn't on a network right now
        self._gen = 0  # bumped on every start/stop, so a slow background mDNS start can tell it's stale
        self._svc_ids: dict[str, str] = {}  # mDNS service name -> classmate id, to handle "removed" events
        self._watch_stop: Optional[threading.Event] = None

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
        self._ensure_watcher()  # keeps checking, so sharing resumes by itself when the network returns
        if self.server is not None:
            return
        self.ip = local_ip()
        if self.ip == "127.0.0.1":
            self.offline = True
            raise FriendlyError("You're not connected to a network. Sharing will start by itself when you join "
                                "a Wi-Fi network or a phone hotspot.")
        self.offline = False
        handler = _make_handler(self)
        last_exc: Optional[Exception] = None
        for port in range(config.DEFAULT_PORT, config.DEFAULT_PORT + 10):
            try:
                self.server = _PeerServer((self.ip, port), handler)  # bind to the LAN interface only
                self.port = port
                break
            except OSError as exc:
                last_exc = exc
        if self.server is None:
            raise FriendlyError("Couldn't open a port for sharing.") from last_exc
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True, name="www-http").start()
        self._gen += 1
        # mDNS registration waits ~1-2 s for the network; on the UI thread it froze the window and
        # often timed out (EventLoopBlocked), so discovery silently failed. Run it in the background.
        threading.Thread(target=self._start_mdns, args=(self._gen,), daemon=True, name="www-mdns").start()

    def _start_mdns(self, gen: int) -> None:
        if Zeroconf is None:
            self.discovery_error = "Discovery isn't installed; use Connect by IP."
            self.post(self.on_peers_changed)
            return
        try:
            zc = Zeroconf(interfaces=[self.ip], ip_version=IPVersion.V4Only)
        except Exception as exc:  # noqa: BLE001
            log.warning("mDNS failed to start: %r", exc)
            self.discovery_error = "This network blocks discovery (common on eduroam). Use Connect by IP."
            self.post(self.on_peers_changed)
            return
        if gen != self._gen:  # sharing stopped or restarted while we were starting
            zc.close()
            return
        self.zc = zc
        self.browser = ServiceBrowser(zc, config.SERVICE_TYPE, handlers=[self._on_service])  # find others
        for attempt in range(3):  # and let others find us
            if gen != self._gen:
                return
            try:
                info = self._service_info()
                zc.register_service(info, allow_name_change=True)
                self.info = info
                self.discovery_error = None
                break
            except Exception as exc:  # noqa: BLE001
                log.warning("mDNS register failed (try %d): %r", attempt + 1, exc)
                time.sleep(1)
        else:
            self.discovery_error = ("Classmates may not find you automatically on this network. "
                                    "You can still find them, or use Connect by IP.")
        self.post(self.on_peers_changed)

    def _service_info(self):
        st = self.economy.state()
        name = f"{self.display_name()[:40]}-{self.instance}.{config.SERVICE_TYPE}"
        return ServiceInfo(
            config.SERVICE_TYPE, name, addresses=[socket.inet_aton(self.ip)], port=self.port,
            properties={"name": self.display_name()[:60], "stage": st.stage_name, "gp": str(st.growth_points),
                        "id": self.instance, "v": __version__},
        )

    def refresh_advert(self) -> None:
        """Keep the advertised name and tree stage up to date (classmates' checks also pick it up)."""
        zc, info = self.zc, self.info
        if not (zc and info):
            return
        new = self._service_info()  # reads the database, so built here on the calling thread
        new.name = info.name

        def update():  # waits on the network, so off the UI thread
            try:
                zc.update_service(new)
                if self.zc is zc:
                    self.info = new
            except Exception as exc:  # noqa: BLE001
                log.info("mDNS update failed: %r", exc)
        threading.Thread(target=update, daemon=True, name="www-mdns-update").start()

    def stop(self) -> None:
        """Sharing switched off (or the app closing): stop everything, including the checks."""
        if self._watch_stop is not None:
            self._watch_stop.set()
            self._watch_stop = None
        self.offline = False
        self._shutdown()

    def _shutdown(self) -> None:
        """Close the server and discovery, and forget every classmate: with no server we can't talk to them."""
        self._gen += 1  # a discovery start still in progress will notice and give up
        zc, info = self.zc, self.info
        self.zc = self.browser = self.info = None
        if zc:
            def goodbye():  # tells everyone we've left; slow, so off the UI thread
                try:
                    if info:
                        zc.unregister_service(info)
                except Exception as exc:  # noqa: BLE001
                    log.info("mDNS goodbye failed: %r", exc)
                try:
                    zc.close()
                except Exception:  # noqa: BLE001
                    pass
            threading.Thread(target=goodbye, daemon=True, name="www-mdns-bye").start()
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        self.server = None
        with self.peers_lock:
            self.peers = {}
            self._svc_ids = {}
        self.post(self.on_peers_changed)

    # ------------------------------------------------------------ keeping the list true
    def _ensure_watcher(self) -> None:
        if self._watch_stop is None:
            self._watch_stop = threading.Event()
            threading.Thread(target=self._watch, args=(self._watch_stop,), daemon=True, name="www-peers").start()

    def _watch(self, stop: threading.Event) -> None:
        while not stop.wait(HEARTBEAT_S):
            try:
                self.check_now()
            except Exception as exc:  # noqa: BLE001
                log.info("peer check failed: %s", exc)

    def check_now(self) -> None:
        """Follow this laptop's own network, then ask every classmate "are you still there?".
        Mesh discovery only says goodbye when an app closes cleanly; a laptop that loses Wi-Fi or
        sleeps just goes quiet. So anyone who misses MISSES_TO_DROP checks in a row is removed,
        on every device, and the list matches who can actually be reached."""
        ip = local_ip()
        if self.server is not None and ip != self.ip:  # Wi-Fi dropped or switched networks
            log.info("network changed (%s -> %s): restarting sharing", self.ip, ip)
            self._shutdown()
        if self.server is None:
            was_offline = self.offline
            self.offline = self.sharing_enabled() and ip == "127.0.0.1"
            if self.sharing_enabled() and ip != "127.0.0.1":
                try:
                    self.start()
                except FriendlyError:
                    pass
            if self.offline != was_offline or self.server is not None:
                self.post(self.on_peers_changed)  # the status line changed: offline, or back on
            return
        with self.peers_lock:
            peers = list(self.peers.values())
        changed = False
        for p in peers:
            hello = hello_from(p["address"], p["port"])
            with self.peers_lock:
                cur = self.peers.get(p["key"])
                if cur is None:
                    continue
                # still the same app at that address (an old version without an id is taken on trust)
                alive = hello is not None and hello.get("id", cur["key"]) == cur["key"]
                if alive:
                    name = str(hello.get("name", cur["name"]))[:60]
                    stage = str(hello.get("stage", cur["stage"]))[:30]
                    changed |= (name, stage) != (cur["name"], cur["stage"])
                    cur.update(name=name, stage=stage, last_seen=time.time(), misses=0)
                else:
                    cur["misses"] = cur.get("misses", 0) + 1
                    if cur["misses"] >= MISSES_TO_DROP:
                        log.info("dropping %s: no answer", cur["name"])
                        del self.peers[p["key"]]
                        self._svc_ids = {n: i for n, i in self._svc_ids.items() if i != p["key"]}
                        changed = True
        if changed:
            self.post(self.on_peers_changed)

    def _add_peer(self, key: str, hello: dict, address: str, port: int, manual: bool) -> None:
        with self.peers_lock:
            self.peers[key] = {"key": key, "name": str(hello.get("name", "Someone"))[:60],
                               "stage": str(hello.get("stage", "?"))[:30], "address": address, "port": port,
                               "last_seen": time.time(), "misses": 0, "manual": manual}
        self.post(self.on_peers_changed)

    # ------------------------------------------------------------ discovery
    def _on_service(self, zeroconf, service_type, name, state_change) -> None:
        if state_change is ServiceStateChange.Removed:
            with self.peers_lock:
                key = self._svc_ids.pop(name, None)
                if key:
                    self.peers.pop(key, None)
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
            hello = hello_from(addrs[0], info.port)  # only list classmates who actually answer
            if not hello or hello.get("id") == self.instance:
                return
            key = str(hello.get("id") or props.get("id") or name)
            with self.peers_lock:
                self._svc_ids[name] = key
            self._add_peer(key, hello, addrs[0], info.port, manual=False)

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
            raise FriendlyError("Only addresses on your own network are allowed: home Wi-Fi addresses "
                                "(like 192.168.x.x) or ones on the same university network as you.")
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
        if not hello or hello.get("app") != "woodwildweb":
            raise FriendlyError("No Wood Wild Web app answered at that address. Check sharing is on there.") from last
        if hello.get("id") == self.instance:
            raise FriendlyError("That's this laptop's own address. Type the address shown on the other laptop.")
        key = str(hello.get("id") or f"manual:{host}:{port_i}")
        self._add_peer(key, hello, host, port_i, manual=True)
        try:  # so they see us too, even when discovery is blocked
            post_json(host, port_i, "/introduce", json.dumps({"port": self.port}).encode(), timeout=3)
        except Exception as exc:  # noqa: BLE001
            log.info("introduce failed: %s", exc)
        with self.peers_lock:
            return dict(self.peers[key])

    def learn_peer(self, address: str, port: int) -> None:
        """A classmate connected to us by IP: check they really answer at that address, then list them."""
        hello = hello_from(address, port)
        if hello and hello.get("id") != self.instance:
            self._add_peer(str(hello.get("id") or f"manual:{address}:{port}"), hello, address, port, manual=True)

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
        raise FriendlyError("Wood Wild Web only talks to devices on your local network.")


def hello_from(host: str, port: int) -> Optional[dict]:
    """The classmate's /hello answer, or None if nothing (or something else) answers in 2 seconds."""
    try:
        hello = fetch_json(host, port, "/hello", timeout=2)
    except Exception:  # noqa: BLE001
        return None
    return hello if isinstance(hello, dict) and hello.get("app") == "woodwildweb" else None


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
        server_version = "WoodWildWeb"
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
                    self._json(200, {"app": "woodwildweb", "name": svc.display_name(), "stage": st.stage_name,
                                     "version": __version__, "id": svc.instance})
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
                elif path == "/introduce":  # someone connected to us by IP: list them back
                    try:
                        port = int(json.loads(raw.decode())["port"])
                    except Exception:  # noqa: BLE001
                        return self._json(400, {"error": "invalid"})
                    threading.Thread(target=svc.learn_peer, args=(addr, port), daemon=True).start()
                    self._json(202, {"message": "Hello!"})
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
