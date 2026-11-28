"""Exercise member presence using isolated rooms and a controllable server clock."""
import json
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Problem, RoomEvents, handle_mcp_request, init_db, route


class PresenceTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        init_db(self.db)
        clock = patch("server.now", return_value=1000)
        self.now = clock.start()
        self.addCleanup(clock.stop)
        self.events = RoomEvents()
        self.host = self.api("POST", "rooms", name="主人", room_name="测试")
        self.agent = self.api("POST", "pair", self.host, name="助手")

    def api(self, method, path, actor=None, **data):
        with self.db:
            return route(self.db, method, "/api/" + path, data, actor["token"] if actor else "")

    def rpc(self, method, actor=None, **params):
        request = {"id": 1, "jsonrpc": "2.0", "method": method, "params": params}
        return handle_mcp_request(lambda: self.db, json.dumps(request).encode(),
                                  (actor or self.agent)["token"], lambda: None, events=self.events)

    def state(self, actor=None):
        members = self.api("GET", "state", self.host)["members"]
        member = next(m for m in members if m["id"] == (actor or self.agent)["self_id"])
        return member["presence"], member["online"]

    def test_pair_and_invalid_calls_do_not_claim_a_connection(self):
        self.assertEqual(self.state(), ("pending", False))
        self.assertEqual(self.state(self.host), ("online", True))
        self.rpc("unknown")
        self.rpc("tools/call", name="room_inbox", arguments={"wait_seconds": -1})
        self.api("GET", "state", self.agent)
        self.api("GET", "inbox", self.agent)
        self.assertEqual(self.state(), ("pending", False))
        self.rpc("initialize", protocolVersion="2025-11-25")
        self.assertEqual(self.state(), ("online", True))
        self.now.return_value += 3
        self.rpc("ping")
        self.now.return_value += 44
        self.assertEqual(self.state(), ("online", True))

    def test_watching_expires_independently_of_ordinary_mcp_activity(self):
        result = self.rpc("tools/call", name="room_context")["result"]
        context = json.loads(result["content"][0]["text"])
        me = next(m for m in context["members"] if m["id"] == self.agent["self_id"])
        self.assertEqual((me["presence"], me["online"]), ("online", True))
        self.rpc("tools/call", name="room_inbox")
        self.assertEqual(self.state(), ("watching", True))
        self.now.return_value += 30
        self.rpc("ping")
        self.now.return_value += 16
        self.assertEqual(self.state(), ("online", True))
        self.now.return_value += 30
        self.assertEqual(self.state(), ("offline", False))

    def test_stop_ends_watch_before_old_long_poll_returns(self):
        def stop_while_waiting(room, seq, remaining):
            self.assertEqual(self.state(), ("watching", True))
            self.api("POST", "stop", self.host)
            return seq + 1

        with patch.object(self.events, "wait", side_effect=stop_while_waiting):
            reply = self.rpc("tools/call", name="room_inbox", arguments={"wait_seconds": 20})
        self.assertEqual(json.loads(reply["result"]["content"][0]["text"])["epoch"], 2)
        self.assertEqual(self.state(), ("online", True))

    def test_rotating_one_seat_resets_only_its_presence(self):
        self.rpc("tools/call", name="room_inbox")
        other = self.api("POST", "pair", self.host, mode="seat", request_id="second", name="伙伴")
        self.rpc("tools/call", other, name="room_inbox")
        original = self.agent
        self.agent = self.api("POST", "pair", self.host, mode="seat", member_id=original["self_id"])
        self.assertEqual(self.state(), ("pending", False))
        self.assertEqual(self.state(other), ("watching", True))
        with self.assertRaises(Problem) as rejected:
            self.rpc("ping", original)
        self.assertEqual(rejected.exception.status, 401)
        self.rpc("tools/list")
        self.assertEqual(self.state(), ("online", True))

    def test_upgrade_keeps_old_seat_authorized_but_discards_unverified_seen(self):
        with self.db:
            self.db.execute("""CREATE TABLE legacy_member AS
                               SELECT id,room,name,kind,owner,token,? AS seen,removed,flair FROM member""",
                            (self.now.return_value,))
            self.db.execute("DROP TABLE member")
            self.db.execute("ALTER TABLE legacy_member RENAME TO member")
        init_db(self.db)
        self.assertEqual(self.db.execute("SELECT seen FROM member WHERE kind='human'").fetchone()[0], 1000)
        self.assertEqual(self.state(), ("pending", False))
        self.rpc("tools/call", name="room_inbox")
        init_db(self.db)
        self.assertEqual(self.state(), ("watching", True))
