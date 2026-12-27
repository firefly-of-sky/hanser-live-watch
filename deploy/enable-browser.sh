#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
install -m 644 bilibili.py browser_feed.py /opt/hanser-watch/
install -m 644 deploy/hanser-browser.service /etc/systemd/system/
dir=/etc/systemd/system/hanser-watch@dynamic.service.d
install -d "$dir"
install -m 644 deploy/browser.conf "$dir/"
systemctl daemon-reload
systemctl enable --now hanser-watch@dynamic.timer
