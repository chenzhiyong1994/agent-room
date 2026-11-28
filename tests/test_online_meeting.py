"""Local owner controls and temporary guest listener, without a tunnel account."""
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Handler, LocalServer, OnlineMeeting, SCHEMA


class _TestClient:
    def __init__(self, server, member_token=""):
        self.server = server
        self.member_token = member_token

    def request(self, path, body=None, *, extra_headers=None):
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", **(extra_headers or {})}
        if self.member_token:
            headers["Authorization"] = f"Bearer {self.member_token}"
        with urlopen(Request(self.server + path, data=data, headers=headers), timeout=5) as response:
            return json.load(response)

    def state(self):
        return self.request("/api/state")

    def send(self, text):
        return self.request("/api/messages", {"text": text})


class TestTunnel:
    def __init__(self):
        self.url = self.origin = None
        self.count = 0

    def start(self, origin):
        self.count += 1
        self.origin = origin
        self.url = f"https://meeting-{self.count}.trycloudflare.com"

    def stop(self):
        self.url = None

    def snapshot(self):
        return {"status": "online" if self.url else "offline", "url": self.url, "error": None}


class TestOnlineMeeting(unittest.TestCase):
    def test_dissolve_cleans_files_and_only_stops_its_own_sharing(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "rooms.sqlite3"
            with closing(sqlite3.connect(database)) as db:
                db.executescript(SCHEMA)
            tunnel = TestTunnel()
            with LocalServer(("127.0.0.1", 0), Handler) as host:
                host.database = database
                host.files_dir = Path(tmp) / "files"
                host.sharing = OnlineMeeting(database, tunnel)
                thread = threading.Thread(target=host.serve_forever, daemon=True)
                thread.start()
                try:
                    local = _TestClient(f"http://127.0.0.1:{host.server_port}")

                    def create_room(name):
                        room = local.request("/api/rooms", {"name": name, "room_name": name})
                        actor = _TestClient(local.server, room["token"])
                        with urlopen(Request(local.server + "/api/attachments", data=name.encode(), headers={
                            "Authorization": f"Bearer {actor.member_token}",
                            "Content-Type": "application/octet-stream", "X-File-Name": "note.txt",
                        }), timeout=5) as response:
                            attachment = json.load(response)
                        return actor, host.files_dir / room["room_id"] / attachment["id"]

                    idle, idle_file = create_room("Idle")
                    shared, shared_file = create_room("Shared")
                    keeper, keeper_file = create_room("Keeper")
                    self.assertEqual(idle_file.read_bytes(), b"Idle")
                    self.assertEqual(shared_file.read_bytes(), b"Shared")
                    opened = shared.request("/api/sharing/start", {})
                    public = _TestClient(tunnel.origin, shared.member_token)
                    path = "/api/room/dissolve"

                    for client, headers in ((public, {}), (shared, {"Host": "proxy.example"}),
                                            (shared, {"Forwarded": "host=proxy.example"}),
                                            (shared, {"X-Forwarded-For": "127.0.0.1"})):
                        with self.subTest(headers=headers, origin=client.server):
                            with self.assertRaises(HTTPError) as caught:
                                client.request(path, {}, extra_headers=headers)
                            self.assertEqual(caught.exception.code, 403)
                            caught.exception.close()

                    self.assertEqual(idle.request(path, {}), {"dissolved": True, "room_id": idle_file.parent.name})
                    self.assertFalse(idle_file.parent.exists())
                    self.assertEqual(shared.state()["sharing"]["url"], opened["url"])
                    self.assertEqual(shared_file.read_bytes(), b"Shared")

                    self.assertEqual(shared.request(path, {}),
                                     {"dissolved": True, "room_id": shared_file.parent.name})
                    self.assertFalse(shared_file.parent.exists())
                    self.assertEqual(keeper_file.read_bytes(), b"Keeper")
                    self.assertEqual(keeper.state()["sharing"]["status"], "offline")
                    self.assertIsNone(tunnel.url)
                    self.assertIsNone(host.sharing.listener)
                finally:
                    host.shutdown()
                    host.sharing.stop()
                    thread.join()

    def test_invite_stop_and_reopen_from_same_local_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "rooms.sqlite3"
            with closing(sqlite3.connect(database)) as db:
                db.executescript(SCHEMA)
            tunnel = TestTunnel()
            host = LocalServer(("127.0.0.1", 0), Handler)
            host.database = database
            host.sharing = OnlineMeeting(database, tunnel)
            thread = threading.Thread(target=host.serve_forever, daemon=True)
            thread.start()
            try:
                local = _TestClient(f"http://127.0.0.1:{host.server_port}")
                owner = _TestClient(local.server, local.request("/api/rooms", {"name": "A", "room_name": "会议"})["token"])
                other = _TestClient(local.server, local.request("/api/rooms", {"name": "B", "room_name": "其他"})["token"])
                self.assertEqual(owner.state()["sharing"]["status"], "offline")
                opened = owner.request("/api/sharing/start", {})
                public = _TestClient(tunnel.origin)
                invite = owner.request("/api/invite", {})
                self.assertEqual(invite["origin"], opened["url"])
                self.assertEqual(other.state()["sharing"]["status"], "busy")
                with self.assertRaises(URLError):
                    public.request("/api/join", {"invite": other.request("/api/invite", {})["invite"], "name": "X"})
                peer = _TestClient(public.server, public.request("/api/join", {"invite": invite["invite"], "name": "好友"})["token"])
                peer.send("会上讨论的记录")
                self.assertNotIn("sharing", peer.state())
                with self.assertRaises(URLError):
                    _TestClient(public.server, owner.member_token).request("/api/sharing/start", {})
                with self.assertRaises(URLError):
                    _TestClient(public.server, other.member_token).state()
                with self.assertRaises(URLError):
                    public.request("/api/rooms", {"room_name": "外部建房", "name": "X"})
                owner.request("/api/sharing/stop", {})
                with self.assertRaises(URLError):
                    peer.send("会后留言")
                reopened = owner.request("/api/sharing/start", {})
                self.assertNotEqual(opened["url"], reopened["url"])
                self.assertEqual([m["text"] for m in owner.state()["messages"]], ["会上讨论的记录"])
                # The public guest's polls cannot keep a closed host page online.
                _TestClient(tunnel.origin, peer.member_token).state()
                with host.sharing.lock:
                    host.sharing.last_host_seen -= host.sharing.HOST_GRACE + 1
                    host.sharing.tick()
                self.assertEqual(owner.state()["sharing"]["status"], "offline")
            finally:
                host.shutdown()
                host.sharing.stop()
                host.server_close()
                thread.join()
