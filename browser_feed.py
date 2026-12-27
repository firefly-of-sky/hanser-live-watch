"""Read the logged-in space page. Persist only fields used by the monitor."""
import json
import os
from pathlib import Path
import time
from urllib.parse import parse_qs, urlsplit

from selenium import webdriver
from selenium.webdriver.edge.service import Service

from bilibili import SPACE, MID
from monitor import save_state


def collect(driver):
    driver.set_page_load_timeout(60)
    driver.get(SPACE)
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        for entry in driver.get_log("performance"):
            event = json.loads(entry["message"])["message"]
            if event["method"] != "Network.responseReceived":
                continue
            response = event["params"]["response"]
            url = urlsplit(response["url"])
            if (url.hostname != "api.bilibili.com" or url.path != "/x/polymer/web-dynamic/v1/feed/space"
                    or parse_qs(url.query).get("host_mid") != [str(MID)]):
                continue
            if response["status"] != 200:
                raise RuntimeError(f"Feed HTTP {response['status']}")
            body = driver.execute_cdp_cmd("Network.getResponseBody", {"requestId": event["params"]["requestId"]})
            result = json.loads(body["body"])
            if result["code"] != 0:
                raise RuntimeError(f"Feed code {int(result['code'])}")
            items = result["data"]["items"]
            if not items or not driver.get_cookie("SESSDATA"):
                raise RuntimeError("Empty feed or login expired")
            return [select_fields(i) for i in items]
        time.sleep(1)
    raise RuntimeError("No space feed response")


def select_fields(item):
    m = item["modules"]
    a = m["module_author"]
    if a["mid"] != MID:
        raise ValueError("Unexpected author")
    d = m["module_dynamic"]
    video = (d.get("major") or {}).get("archive") or {}
    return {"type": item["type"], "id_str": item["id_str"], "modules": {
        "module_author": {"mid": MID, "pub_ts": a["pub_ts"]},
        "module_tag": bool(m.get("module_tag")),
        "module_dynamic": {"desc": {"text": (d.get("desc") or {}).get("text")},
                           "major": {"archive": {"title": video.get("title")}}}}}


if __name__ == "__main__":
    options = webdriver.EdgeOptions()
    options.add_argument("--user-data-dir=" + os.path.abspath("profile"))
    options.add_argument("--disable-dev-shm-usage")
    options.set_capability("ms:loggingPrefs", {"performance": "ALL"})
    with webdriver.Edge(options=options, service=Service(os.environ["EDGE_DRIVER"])) as browser:
        posts = collect(browser)
    target = Path(os.environ["FEED_FILE"])
    save_state(target, {"items": posts, "fetched": int(time.time()), "has_more": False})
    print("Read", len(posts), "items from hanser space")
