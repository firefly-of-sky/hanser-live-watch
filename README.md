# hanserLIVE 动态与 B 站开播邮件提醒

[![离线测试](https://github.com/firefly-of-sky/hanser-live-watch/actions/workflows/test.yml/badge.svg)](https://github.com/firefly-of-sky/hanser-live-watch/actions/workflows/test.yml)

三个订阅统一在一台 Ubuntu VPS 上运行。systemd 定时启动检查任务，服务器通过 SMTP 发信，去重记录保存在本机。GitHub Actions 只运行[离线测试](.github/workflows/test.yml)，无需配置邮箱 Secrets。

| 订阅 | 检查间隔 | 邮件触发条件 |
| --- | --- | --- |
| [毛怪俱乐部](https://2550505.com/space/1) | 30 分钟 | hanserLIVE 发布新帖子 |
| [B 站直播间](https://live.bilibili.com/255) | 1 分钟 | hanser 开播或检测到新的直播场次。轮播、下播和改标题不通知 |
| [B 站空间](https://space.bilibili.com/11073/dynamic) | 10 分钟 | 新动态、转发、视频投稿，跳过直播卡片 |
| B 站登录状态 | 随空间动态检查 | 确认登录失效时提醒重新扫码，每次失效只提醒一次 |

各来源首次成功检查只记录当前状态，不补发历史邮件。同一来源在一轮中发现多条新动态时合并发信。跨平台独立去重，同一内容发在两个平台会收到两封邮件。

## 查看运行情况

在 VPS 上执行以下命令。三个定时器应分别显示下次运行时间。检查任务执行完就退出，判断是否正常时请查看定时器和最近的日志。

```sh
systemctl list-timers 'hanser-watch*' --all
sudo journalctl -u hanser-watch@club -u hanser-watch@live \
  -u hanser-browser -u hanser-watch@dynamic -n 40 --no-pager
```

日志中的 `Successful check`、`live OK`、`dynamic OK` 分别表示俱乐部、直播和动态检查成功。浏览器服务先读取空间首页，再将公开的帖子字段写入临时快照。监控拒绝使用超过 150 秒的快照。

## 首次部署

以下命令在 VPS 仓库根目录执行。基础环境需要 Python 3.10 或更新版本、systemd、curl 和时区数据。登录浏览器模式还需要 Microsoft Edge、匹配的 EdgeDriver、Selenium、Xvfb 和 xauth。

### 1. 安装服务并配置邮箱

```sh
sudo sh deploy/install.sh
sudoedit /etc/hanser-watch.env
```

配置文件仅允许 root 读写，每行填写一个值。默认使用 QQ 邮箱的 SMTP 授权码和 465 端口。

```ini
SMTP_USERNAME=sender@example.com
SMTP_PASSWORD=替换为邮箱授权码
MAIL_TO=recipient@example.com
```

其他邮箱可额外设置 `SMTP_HOST` 和 `SMTP_PORT`。端口 465 使用 TLS，其他端口使用 STARTTLS。每次检查都会重新加载配置。

以下命令发送一封测试邮件。日志显示 `SMTP accepted` 表示邮件服务器已接受，请在收件箱确认送达。

```sh
sudo systemd-run --wait --pipe --collect -p User=hanser-watch \
  -p EnvironmentFile=/etc/hanser-watch.env \
  /usr/bin/python3 /opt/hanser-watch/monitor.py --mode test-email
```

### 2. 启用俱乐部和直播监控

全新部署无需准备状态文件。迁移已有订阅时，先停用旧任务，再将备份的状态文件恢复到下方列出的目录，最后启动定时器。

```sh
sudo systemctl enable --now hanser-watch@club.timer hanser-watch@live.timer
```

### 3. 登录 B 站并启用动态监控

先核对 [浏览器服务配置](deploy/hanser-browser.service)。当前部署复用服务器上已有的 Python 环境和驱动。换机器时按实际情况调整以下设置。

| 配置 | 用途 |
| --- | --- |
| `User`、`WorkingDirectory` | 浏览器运行用户和登录目录，当前为 `ubuntu` 和 `/home/ubuntu/hanser-login` |
| `EDGE_DRIVER` | 与 Edge 版本匹配的 `msedgedriver` 可执行文件 |
| `ExecStart` | 通过 `xvfb-run` 调用装有 Selenium 的 Python 解释器 |

以浏览器运行用户在服务器图形会话中打开独立配置目录。无桌面的 VPS 可通过受保护的远程桌面完成这一步。

```sh
install -d -m 700 "$HOME/hanser-login"
cd "$HOME/hanser-login"
microsoft-edge --user-data-dir="$PWD/profile" https://passport.bilibili.com/login
```

使用 B 站 App 扫码确认。完全退出该浏览器后回到仓库根目录，执行以下命令。安装脚本会启用动态定时器并设置开机自启。

```sh
sudo sh deploy/enable-browser.sh
sudo systemctl start hanser-watch@dynamic.service
sudo journalctl -u hanser-browser -u hanser-watch@dynamic -n 15 --no-pager
```

## 登录失效后如何恢复

收到重新扫码邮件后，先执行 `sudo systemctl stop hanser-watch@dynamic.timer`，等待当前浏览器任务退出。按上面的登录步骤使用**同一个配置目录**重新扫码，退出浏览器后执行以下命令。

```sh
sudo systemctl start hanser-watch@dynamic.timer
sudo systemctl start hanser-watch@dynamic.service
sudo journalctl -u hanser-browser -u hanser-watch@dynamic -n 15 --no-pager
```

确认恢复登录后，下次失效会再次提醒。临时网络故障、HTTP 412 和空列表本身不会触发扫码邮件。浏览器无法启动时可能暂时无法判断登录状态。俱乐部和直播监控不依赖 B 站登录。

## 状态、备份和更新

| 服务器路径 | 内容 |
| --- | --- |
| `/opt/hanser-watch/` | 已安装的监控脚本 |
| `/etc/hanser-watch.env` | SMTP 设置和收件地址 |
| `/var/lib/hanser-watch/state.json` | 毛怪俱乐部去重记录 |
| `/var/lib/hanser-watch/bili-live.json` | 直播场次和待发提醒 |
| `/var/lib/hanser-watch/bili-dynamic.json` | 动态去重记录、待发提醒和登录提醒状态 |
| `/home/ubuntu/hanser-login/profile/` | 当前服务器的 B 站登录会话 |
| `/run/hanser-feed/posts.json` | 临时快照，无需备份 |

迁移前备份 `/var/lib/hanser-watch/`，恢复时保留 `hanser-watch` 用户和组的读写权限。不要将运行状态、授权码、二维码或浏览器配置提交到 Git。删除状态文件会重新建立基线，可能跳过尚未通知的内容。

推送代码不会自动更新 VPS。在服务器的仓库目录中更新代码后，核对浏览器服务路径，再执行以下命令。安装脚本保留原有邮箱配置和去重记录。

```sh
python3 -m unittest discover -s tests -v
sudo sh deploy/install.sh
sudo sh deploy/enable-browser.sh
sudo systemctl restart hanser-watch@club.timer hanser-watch@live.timer hanser-watch@dynamic.timer
```

两次检查之间开始又结束的短直播可能漏报。浏览器只读取动态首页，长时间停机后可能漏掉已翻页的帖子。邮件发送失败会重试，若 SMTP 已接受但状态未成功写入，下一轮可能重复通知。
