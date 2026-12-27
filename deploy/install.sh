#!/bin/sh
# Install as root from a reviewed checkout. Select the timers separately.
set -eu
cd "$(dirname "$0")/.."
getent passwd hanser-watch >/dev/null || useradd --system --home /var/lib/hanser-watch --shell /usr/sbin/nologin hanser-watch
install -d /opt/hanser-watch
install -d -m 0700 -o hanser-watch -g hanser-watch /var/lib/hanser-watch
test -e /etc/hanser-watch.env || install -m 0600 /dev/null /etc/hanser-watch.env
install -m 0644 monitor.py bilibili.py /opt/hanser-watch/
install -m 0644 deploy/hanser-watch@.* /etc/systemd/system/
for source in dynamic club; do
  dir=/etc/systemd/system/hanser-watch@$source.timer.d
  install -d "$dir"
  minutes=10
  if [ "$source" = club ]; then minutes=30; fi
  printf '[Timer]\nOnUnitActiveSec=\nOnBootSec=30s\nOnUnitActiveSec=%smin\n' "$minutes" > "$dir/interval.conf"
done
dir=/etc/systemd/system/hanser-watch@club.service.d
install -d "$dir"
printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 /opt/hanser-watch/monitor.py --mode monitor\n' > "$dir/club.conf"
systemctl daemon-reload
