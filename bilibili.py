"""Independent, single-writer Bilibili subscriptions for hanser."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from monitor import deliver, save_state

MID = 11073
ROOM = 48743
LIVE = "https://live.bilibili.com/255"
SPACE = f"https://space.bilibili.com/{MID}/dynamic"
FEED = "https://api.bilibili.com/x/polymer/web-dynamic/v1/feed/space?"


def read(url, referer):
    if referer == SPACE and os.environ.get("HANSER_FEED_FILE"):
        snapshot = json.loads(Path(os.environ["HANSER_FEED_FILE"]).read_text())
        if not 0 <= time.time() - snapshot["fetched"] <= 150:
            raise RuntimeError("No fresh browser feed")
        return snapshot
    args = ["curl", "-q", "-s", "--max-time", "20", "--max-filesize", "8000000",
            "-e", referer, "-w", "\n%{http_code}", url]
    if referer == SPACE and os.environ.get("BILI_COOKIE_FILE"):
        args.extend(["--cookie", str(Path(os.environ["BILI_COOKIE_FILE"]).resolve())])
    raw = subprocess.check_output(args, timeout=25)
    body, status = raw.rsplit(b"\n", 1)
    if status != b"200":
        raise RuntimeError(f"HTTP {int(status)}")
    result = json.loads(body)
    if result["code"] != 0:
        raise RuntimeError(f"Bilibili code {int(result['code'])}")
    return result["data"]


def live(old, now):
    room = read("https://api.live.bilibili.com/room/v1/Room/get_info?room_id=255", LIVE)
    if (room["uid"], room["room_id"]) != (MID, ROOM) or room["live_status"] not in (0, 1, 2):
        raise ValueError("unexpected room")
    active = room["live_status"] == 1
    start = room.get("live_time") if active else None
    if start and start.startswith("0000"):
        start = None
    new = {"active": active, "start": start or (old.get("start") if active else None)}
    messages = []
    if old and active and (not old["active"] or (start and old.get("start") and start != old["start"])):
        messages.append(["hanser 在 B 站开播了", [room["title"], start or "正在直播", LIVE]])
    return new, messages


def format_item(item):
    modules = item["modules"]
    author = modules["module_author"]
    dynamic = modules["module_dynamic"]
    major = dynamic.get("major") or {}
    video = major.get("archive") or {}
    text = (dynamic.get("desc") or {}).get("text")
    stamp = datetime.fromtimestamp(author["pub_ts"], ZoneInfo("Asia/Shanghai"))
    return [stamp.strftime("北京时间 %Y-%m-%d %H:%M:%S"),
            *[v for v in (video.get("title"), text) if v],
            "https://t.bilibili.com/" + item["id_str"], ""]


def dynamic(old, now):
    since = old.get("since", now)
    known = set(old.get("seen", []))
    seen = known.copy()
    fresh = {}
    query = {"host_mid": MID}
    for _ in range(10):
        data = read(FEED + urlencode(query), SPACE)
        if not data["items"]:
            raise ValueError("empty feed")
        reached = False
        for item in data["items"]:
            key = item["id_str"]
            modules = item["modules"]
            author = modules["module_author"]
            author["pub_ts"] = int(author["pub_ts"])
            if author["mid"] != MID or not key.isdecimal() or author["pub_ts"] <= 0:
                raise ValueError("invalid item")
            if not modules.get("module_tag") and (key in known or author["pub_ts"] < since):
                reached = True
            if old and key not in seen and author["pub_ts"] >= since and item["type"] not in (
                    "DYNAMIC_TYPE_LIVE", "DYNAMIC_TYPE_LIVE_RCMD"):
                fresh[key] = format_item(item)
            seen.add(key)
        if not old or reached or not data["has_more"]:
            break
        if not data["offset"] or data["offset"] == query.get("offset"):
            raise ValueError("invalid cursor")
        query["offset"] = data["offset"]
    else:
        raise ValueError("pagination limit")
    messages = []
    if fresh:
        lines = [line for key in sorted(fresh, key=int) for line in fresh[key]]
        messages.append([f"hanser 有 {len(fresh)} 条 B 站新动态", lines])
    return {"since": since, "seen": sorted(seen, key=int)}, messages


def run(source, path, now):
    record = json.loads(path.read_text()) if path.exists() else {"source": source, "pending": []}
    if record["source"] != source:
        raise ValueError("wrong state file")
    failed = False
    if now >= record.get("retry", 0):
        try:
            state, messages = {"live": live, "dynamic": dynamic}[source](record.get("state", {}), now)
        except Exception as exc:
            delay = min(record.get("delay", 30 if source == "live" else 300) * 2,
                        300 if source == "live" else 3600)
            record.update(delay=delay, retry=now + delay)
            save_state(path, record)
            print(f"{source} read failed, retry in {delay}s",
                  str(exc) if type(exc) is RuntimeError else type(exc).__name__, flush=True)
            failed = True
        else:
            record.update(state=state, last_success=now, retry=0)
            record.pop("delay", None)
            record["pending"].extend(messages)
            save_state(path, record)
            print(f"{source} OK, {len(messages)} new notification(s)")
    while record["pending"]:
        deliver(*record["pending"][0])
        record["pending"].pop(0)
        save_state(path, record)
    if failed:
        raise RuntimeError("read failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", choices=["live", "dynamic"])
    parser.add_argument("--directory", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        run(args.source, args.directory / f"bili-{args.source}.json", int(time.time()))
    except Exception as error:
        print("Monitor failed:", type(error).__name__, file=sys.stderr)
        sys.exit(1)
