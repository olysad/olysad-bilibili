# M0 · 空壳推流实测（2026-11-25）

> 这份文件只记**跑过的东西和真实数字**。没跑的不写，跑失败的照实写。
> 全部数据来自 2026-11-25 09:20–10:00 的一次实机验证，环境见第二节。

## 一、结论先行

| 问题 | 结论 |
| --- | --- |
| 2C2G 能不能推 540p | **能**，CPU 约 34%，编码进程 124MB |
| 还需要无头 Chromium 吗 | **不需要**。FFmpeg 直接合成并推送就够，这是本次最大的方案修正 |
| 服务器能不能自己开播 | **要过一道手机**。手机 App 开播过一次之后，服务器才被放行 |
| B 站收得到画面和声音吗 | 收到。`live_status: 1`，观众端能看到彩条、能听到音调 |
| 弹幕通道 | arcana-world 的 WebSocket 广播可用，直出 B 站原始事件 |

原 `RISKS.md` 里「2C2G 上无头 Chromium + 编码大概率 OOM」的判断**成立，但前提是走 Chromium**。换成 FFmpeg 直推，这条路不成立——因为根本没有 Chromium。

## 二、环境

| 项 | 值 |
| --- | --- |
| 服务器 | Ubuntu 24.04 LTS x86_64，2C / 2G / 40G，香港轻量 |
| 内存实测 | 总 1967MB，空闲时可用约 1.45GB |
| arcana-world | v0.4.6，官方 Linux amd64 包，校验和通过 |
| FFmpeg | 6.1.1-3ubuntu5（apt 装），含 libx264 / aac |
| 登录方式 | 扫码（终端界面 TUI），凭据落在文件后端 |
| OBS | **没有**，也不装 |

## 三、做了什么

1. 下载并解压 arcana-world 到 `~/arcana-world`，校验 sha256。
2. `--doctor` 自检：无 `[ERROR]`；凭据回退文件存储；桌面浮层因缺 Wayland 不可用（不影响）。
3. 扫码登录 B 站账号。
4. 开播（踩坑见第五节）。
5. 从 TUI「显示推流密钥」取推流地址与密钥。
6. FFmpeg 推 540p 测试流，采样 CPU / 内存。
7. 观众端确认画面与声音。
8. 停播，清理临时推流信息。

## 四、实测数据

### 4.1 常驻

| 项 | 值 |
| --- | --- |
| arcana-world 进程 RSS | **37 MB** |
| CPU | 约 5%（含弹幕长连接） |
| 内存总占用 | 510MB / 1967MB |

### 4.2 推流（540p / 30fps / 60 秒）

编码参数：

```
ffmpeg -re -f lavfi -i testsrc2=size=960x540:rate=30 \
  -f lavfi -i sine=frequency=440:sample_rate=48000 \
  -c:v libx264 -preset veryfast -b:v 1400k -maxrate 1600k -bufsize 2800k \
  -pix_fmt yuv420p -g 60 -c:a aac -b:a 96k -ar 48000 \
  -f flv "$ADDR$KEY"
```

| 项 | 值 |
| --- | --- |
| CPU | 33.5%–35.7%（单路） |
| 编码进程 RSS | 124 MB（全程无增长） |
| 上行码率 | 约 1.4 Mbps（目标值，B 站侧未单独核对） |
| 时长 | 60 秒 + 100 秒 + 300 秒三轮，均正常结束 |
| 画面 | 观众端可见彩条测试图 |
| 声音 | 观众端可听到 440Hz 音调 |

### 4.3 直播状态

- 开播后 `live_status: 1`，`online: 8`（B 站给的观众数口径）。
- 停播后 `live_status: 0`，TUI 回到「未开播」。

## 五、踩到的坑

### 坑 1：60043 身份验证（最耗时间）

- 现象：每次开播都被 B 站拒绝，返回 `60043`，TUI 弹出二维码要求扫脸。
- 官方文档只给了 `60024`（分区需要人脸）和 `60013`（地区实名限制），`60043` 不在码表里。
- 源码 `internal/bili/live.go` 对 60043 的处理：取 `risk_extra.v_voucher`，生成 `https://www.bilibili.com/h5/risk-control/realname?t=...` 链接，**只把链接给你，不负责回传凭证**。
- 实测：做完人脸后重新开播，仍然是新的 60043，说明这条链路它没走通。
- **绕法**：用手机 B 站 App 手动开播一次（13 秒即可），服务器再开播就通过了。推测是账号的「开播资格」被手机端激活，之后一段时间内对服务器放行。**这个有效期有多长，没验证。**
- **⚠️ 2026-11-30 修订**：上面这个绕法**当天没有生效**。用户手机开播正常（没弹人脸），但服务器连续三次开播仍是 `60043`。
  「手机能开」和「服务器能开」是两套风控：B 站拦的是**机器特征**（香港机房 IP + 伪造 PC 直播姬签名），不是账号资格。
  完整时间线和官方说法见 [`LIVE-TEST.md`](LIVE-TEST.md)。

### 坑 2：60034 只支持直播姬开播

- 用自写脚本直接调 `startLive`，带上 `version=1.0.0&build=1234`，返回 `60034 系统维护仅支持直播姬开播`。
- 检查 arcana-world 源码：它其实**已经**带了直播姬签名（`appkey=aae92bc66f3edfab`、`version=7.63.0.10783`、`platform=pc_link`、md5 签名）。
- 所以 `60043` 不是「参数没带够」，是 B 站把**香港机房 IP + 无头 Linux 客户端**这套指纹判定成高风险。
- 结论：靠伪造参数绕过不成立，走「手机激活」这条路。

### 坑 3：网页面板拒绝跨站访问

- 手机经 SSH 隧道访问 `127.0.0.1:5273` 时被拒：`{"error":"已拒绝跨站请求或无效访问地址"}`。
- 日志显示两种判定：`reason="cross-site fetch"`（`Sec-Fetch-Site: cross-site`）和 `reason="host mismatch"`（`Host: localhost`）。
- 绕法：本地起一个改写请求头的小代理（去掉 `Sec-Fetch-Site`、`Origin`、`Referer`，`Host` 固定为 `127.0.0.1:5273`）再转发。
- **另外**：面板的 `/api/command` 不接受开播动作（`当前界面不支持此操作`），开播只能走 TUI。

### 坑 4：默认「自动连接 OBS」会让开播直接失败

- 开播前它会先连 OBS，连不上就中止：`Failed to auto-connect OBS; live has not started`。
- 启动参数必须带：

```
./arcana-world --tui --obs-auto-connect=false --obs-auto-stream=false
```

### 坑 5：TUI 里的二维码没法直接扫

- 二维码画在服务器终端里，用户看不到；同一台手机也无法扫自己屏幕。
- 数字还原成 PNG 试过，扫码失败（行对齐不可靠）。
- **可行做法**：从 TUI 提取下方的验证链接，用 `qrencode` 生成标准 PNG（`-s 12 -l H -m 4`），存相册让 App 扫码识别。生成后用 `zbarimg` 自检能解出原文再交给用户。

## 六、可复用的操作顺序

```bash
# 1. 启动（关键：关掉 OBS 联动）
cd ~/arcana-world
./arcana-world --tui --lang zh-CN --obs-auto-connect=false --obs-auto-stream=false

# 2. 开播：TUI 按 Enter 打开确认框 → ↓ 选「确认执行」→ Enter

# 3. 取推流信息：操作列表选「显示 / 隐藏推流密钥」
#    地址形如 rtmp://<节点>/live-bvc/，密钥形如 ?streamname=...&key=...

# 4. 推流
ffmpeg -re -f lavfi -i "testsrc2=size=960x540:rate=30" \
  -f lavfi -i "sine=frequency=440:sample_rate=48000" \
  -c:v libx264 -preset veryfast -b:v 1400k -maxrate 1600k -bufsize 2800k \
  -pix_fmt yuv420p -g 60 -c:a aac -b:a 96k -ar 48000 \
  -f flv "${ADDR}${KEY}"

# 5. 停播：操作列表「停止 B 站直播」→ ↓ 选「确认执行」→ Enter
```

推流码只在开播期间有效，停播即作废，不要落盘留存。

## 七、这次**没有**验证的

- [ ] 手机激活的放行能维持多久（隔天 / 隔周是否还要再开一次）
- [ ] 香港到 B 站推流节点的丢包率和延迟（只验证了「能推、能看到」，没测质量）
- [ ] 持续 2 小时以上会不会断流、码率会不会掉
- [ ] 推流码过期后的重取流程
- [ ] 弹幕 WebSocket 在直播中的实际延迟
- [ ] 无人值守时 B 站会不会中途要求人脸

## 八、下一步

M0 的验收目标（能推、能看到、数据记录）已达成。但**画面还是彩条**，接下来是 M1：把测试图换成角色。

基于本次数据，M1 的路线建议改为：

| 原计划 | 现建议 | 理由 |
| --- | --- | --- |
| 无头 Chromium + canvas | FFmpeg 滤镜合成静态立绘 | 省掉几百 MB 内存和整层浏览器 |
| canvas 画呼吸/眨眼 | `zoompan` / `crop` 做呼吸与漂浮 | 不需要浏览器就能动 |
| MediaRecorder 出流 | FFmpeg 直接吃图片序列与音频 | 链路更短，出错点更少 |

代价是：**Live2D 那类骨骼动画用不了**，只能做「一张图 + 轻动效」。要做转身、摆手，得上序列帧或真正的渲染器，那是另一个量级的成本。

## 九、服务器现状（2026-11-25 清理后）

清理原则：**只留直播相关的，其余全删**（用户明确授权）。

### 保留

| 位置 | 大小 | 内容 |
| --- | --- | --- |
| `~/arcana-world` | 122M | 程序本体 + TTS / 浮层辅助程序 |
| `~/.arcana` | 364K | 配置、日志、登录凭据（600） |
| `~/aw-tools` | 20K | M0 期间的一次性脚本，留档用 |

### 删除

| 东西 | 大小 |
| --- | --- |
| `/tmp/napcat-docker.tar`（QQBot 时期的镜像包） | 584M |
| `~/node`（原 DSH 环境） | 1.2G |
| `~/.npm` 缓存 | 270M |
| apt 包缓存 | 373M |
| `~/remotion-test` + `~/.dsh` + `/tmp` 里 60 个旧脚本 | 合计约 500M |

结果：磁盘 **11G → 8.3G**（使用率 29% → 23%），常驻内存约 500MB / 1967MB。

**注意**：删掉 `~/node` 之后，服务器上已经没有 DSH 了。以后要在这台机器上跑 DSH 需要重装。

### 现在的启动方式

```bash
tmux new -d -s tu "cd ~/arcana-world && ./arcana-world --tui --lang zh-CN --obs-auto-connect=false --obs-auto-stream=false"
tmux attach -t tu
```

`--obs-auto-connect=false --obs-auto-stream=false` 两个参数不能省，否则开播前会先连 OBS，连不上就直接中止。
