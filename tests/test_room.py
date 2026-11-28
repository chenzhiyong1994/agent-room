"""Routing and isolation checks for two people sharing one room."""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Problem, SCHEMA, route


class RoomTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.host = self.call("/rooms", name="小林", room_name="需求讨论")
        invite = self.call("/invite", self.host)["invite"]
        self.guest = self.call("/join", name="小叶", invite=invite)

    def call(self, path, actor=None, **data):
        method = "GET" if path in ("/state", "/inbox") else "POST"
        with self.db:
            return route(self.db, method, "/api" + path, data, actor["token"] if actor else "")

    def pair(self, owner, name):
        return self.call("/pair", owner, name=name)

    def test_exchange_and_return_to_asking_agent(self):
        first = self.pair(self.host, "房主 Agent")
        second = self.pair(self.guest, "访客 Agent")
        ask = self.call("/messages", self.host, text="查一下", to_id=first["self_id"])
        onward = self.call("/messages", first, epoch=1, text="确认接口？",
                           to_id=second["self_id"], reply_to=ask["id"])
        got = self.call("/inbox", second)["messages"]
        self.assertEqual([m["id"] for m in got], [onward["id"]])
        answer = self.call("/messages", second, epoch=1, text="有回执", reply_to=onward["id"])
        retry = self.call("/messages", second, epoch=1, text="有回执", reply_to=onward["id"])
        self.assertEqual(retry["id"], answer["id"])
        self.assertEqual(self.call("/inbox", first)["messages"][0]["id"], answer["id"])
        self.call("/messages", first, epoch=1, text="等待回执后确认", reply_to=answer["id"])
        self.assertEqual(self.call("/inbox", second)["messages"], [])
        self.assertEqual(self.call("/inbox", first)["messages"], [])

    def test_stop_invalidates_pending_reply_and_tenants_are_separate(self):
        agent = self.pair(self.host, "房主 Agent")
        msg = self.call("/messages", self.host, text="旧题", to_id=agent["self_id"])
        self.call("/stop", self.guest)
        with self.assertRaises(Problem):
            self.call("/messages", agent, text="过期答案", epoch=1, reply_to=msg["id"])
        self.assertFalse(self.call("/inbox", agent)["messages"])
        outsider = self.call("/rooms", name="其他人", room_name="其他房间")
        with self.assertRaises(Problem):
            self.call("/messages", outsider, text="跨房间", to_id=agent["self_id"])
        self.assertFalse(self.call("/state", outsider)["messages"])
        self.call("/messages", self.host, text="新题", to_id=agent["self_id"])
        self.assertEqual(len(self.call("/inbox", agent)["messages"]), 1)

    def test_relay_cap_persists_and_fresh_messages_restart_delivery(self):
        first = self.pair(self.host, "First")
        second = self.pair(self.guest, "Second")
        parent = self.call("/messages", self.host, text="Start", to_ids=[first["self_id"]])
        sender, target = first, second
        for depth in range(1, 31):
            dests = [target["self_id"]] if depth != 30 else []
            reply = self.call("/messages", sender, epoch=1, text="Relay",
                              to_ids=dests, reply_to=parent["id"])
            self.assertIs(reply["delivered"], depth < 30)
            self.assertIs(reply["relay_capped"], depth == 30)
            inbox = self.call("/inbox", target)["messages"]
            self.assertEqual([m["id"] for m in inbox], [reply["id"]] if depth < 30 else [])
            if depth < 30:
                self.assertIs(inbox[0]["relay_capped"], False)
            else:
                retry = self.call("/messages", sender, epoch=1, text="Retry", reply_to=parent["id"])
                self.assertEqual(retry, {"id": reply["id"], "already_answered": True,
                                         "private": False, "to_ids": [], "relay_capped": True})
                self.assertEqual(reply["note"], "本轮自动接力已达上限（30 层），未自动唤醒对方 Agent；"
                                                "请总结当前进展，待成员发消息或重新点名后继续。")
            parent, sender, target = reply, target, sender
        self.assertIs(self.call("/state", self.host)["messages"][-1]["relay_capped"], True)
        for actor, args in ((self.host, {"reply_to": parent["id"]}), (sender, {"epoch": 1})):
            fresh = self.call("/messages", actor, text="Restart", to_ids=[target["self_id"]], **args)
            self.assertTrue(fresh["delivered"])
            self.assertFalse(fresh["relay_capped"])
            self.assertEqual(self.db.execute("SELECT depth FROM message WHERE id=?",
                                             (fresh["id"],)).fetchone()[0], 0)

    def test_public_multi_recipient_wakes_all_and_secondary_can_reply(self):
        first = self.pair(self.host, "First")
        second = self.pair(self.guest, "Second")
        peer_owner = self.call("/join", name="第三人", invite=self.call("/invite", self.host)["invite"])
        third = self.pair(peer_owner, "Third")
        targets = [third["self_id"], second["self_id"]]
        sent = self.call("/messages", first, epoch=1, text="Public", private=False,
                         to_id=targets[0], to_ids=[targets[1], targets[0], targets[1]])
        self.assertEqual(sent["to_ids"], targets)
        for recipient in (second, third):
            msg, = self.call("/inbox", recipient)["messages"]
            self.assertEqual((msg["id"], msg["to_id"], msg["to_ids"]), (sent["id"], targets[0], targets))
            reply = self.call("/messages", recipient, epoch=1, text="Answer", reply_to=sent["id"])
            self.assertTrue(reply["delivered"])
        self.assertEqual(len(self.call("/inbox", first)["messages"]), 2)


if __name__ == "__main__":
    unittest.main()
