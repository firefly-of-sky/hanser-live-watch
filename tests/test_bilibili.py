import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bilibili as b


def room(status, start="2026-12-27 21:00:00"):
    return dict(uid=b.MID, room_id=b.ROOM, live_status=status, title="开播", live_time=start)


def post(key, stamp=101, pinned=False):
    return dict(id_str=str(key), type="DYNAMIC_TYPE_AV", modules={
        "module_author": {"mid": b.MID, "pub_ts": stamp},
        "module_tag": {"text": "置顶"} if pinned else None,
        "module_dynamic": {"major": {"archive": {"title": "新视频"}}}})


class TestBili(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "state.json"
        for name in ["deliver", "read"]:
            mock = patch.object(b, name)
            setattr(self, name, mock.start())
            self.addCleanup(mock.stop)

    def test_live(self):
        self.read.side_effect = [room(i) for i in [1, 1, 0, 2, 1, 1]] + [room(1, "2026-12-28 10:00:00")]
        for n, count in enumerate([0, 0, 0, 0, 1, 1, 2]):
            b.run("live", self.path, n)
            self.assertEqual(self.deliver.call_count, count)

    def test_queue_survives_end(self):
        self.read.side_effect = [room(2), room(1), room(0), room(0)]
        b.run("live", self.path, 1)
        self.deliver.side_effect = OSError()
        with self.assertRaises(OSError):
            b.run("live", self.path, 2)
        self.deliver.side_effect = None
        b.run("live", self.path, 3)
        b.run("live", self.path, 4)
        self.assertEqual(self.deliver.call_count, 2)
        self.assertEqual(json.loads(self.path.read_text())["pending"], [])

    def test_reject_wrong_room(self):
        self.read.return_value = dict(room(1), uid=1)
        with self.assertRaises(RuntimeError):
            b.run("live", self.path, 2)
        self.assertNotIn("state", json.loads(self.path.read_text()))

    def test_feed(self):
        first = {"items": [post(1, 10, True), post(2, 90)]}
        page = {"items": [post(1, 10, True), post(5, "101")], "has_more": True, "offset": "5"}
        self.read.side_effect = [first, page, {"items": [post(4), post(3, 80), post(2, 90)]}, page]
        for n in [100, 105, 110]:
            b.run("dynamic", self.path, n)
        self.deliver.assert_called_once()
        body = self.deliver.call_args.args[1]
        self.assertIn("新视频", body)
        self.assertIn("https://t.bilibili.com/4", body)
        self.assertIn("https://t.bilibili.com/5", body)
        self.assertNotIn("https://t.bilibili.com/3", body)

    def test_empty_feed_backoff(self):
        self.read.side_effect = [{"items": [post(1)]}, {"items": []}, {"items": [post(2), post(1)]}]
        b.run("dynamic", self.path, 100)
        with self.assertRaises(RuntimeError):
            b.run("dynamic", self.path, 110)
        b.run("dynamic", self.path, 120)
        self.assertEqual(self.read.call_count, 2)
        b.run("dynamic", self.path, 710)
        self.deliver.assert_called_once()


class BrowserSnapshot(unittest.TestCase):
    def test_fresh_and_stale(self):
        with tempfile.TemporaryDirectory() as folder:
            snap = Path(folder) / "posts.json"
            snap.write_text(json.dumps({"items": [post(1)], "fetched": 100, "has_more": False}))
            with patch.dict("os.environ", {"HANSER_FEED_FILE": str(snap)}):
                with patch("time.time", return_value=102):
                    self.assertEqual(b.dynamic({}, 102)[0]["seen"], ["1"])
                with patch("time.time", return_value=300), self.assertRaises(RuntimeError):
                    b.dynamic({}, 300)

    def test_expiration_retry_recovery_and_rearm(self):
        with tempfile.TemporaryDirectory() as folder:
            snap = Path(folder) / "posts.json"
            path = Path(folder) / "state.json"

            def check(status):
                data = {"fetched": 100, "logged_in": status}
                if status is True:
                    data.update(items=[post(1)], has_more=False)
                snap.write_text(json.dumps(data))
                b.run("dynamic", path, 100)

            with patch.dict("os.environ", {"HANSER_FEED_FILE": str(snap)}), \
                    patch("time.time", return_value=100), patch.object(b, "deliver") as send:
                check(True)
                baseline = json.loads(path.read_text())["state"]
                with self.assertRaises(RuntimeError):
                    check(None)
                send.assert_not_called()
                send.side_effect = OSError()
                with self.assertRaises(OSError):
                    check(False)
                send.side_effect = None
                check(False)
                check(False)
                self.assertEqual(send.call_count, 2)
                self.assertIn("重新扫码", send.call_args.args[0])
                self.assertEqual(json.loads(path.read_text())["state"], baseline)
                check(True)
                check(False)
                self.assertEqual(send.call_count, 3)
