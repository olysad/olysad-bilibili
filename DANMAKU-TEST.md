# 弹幕直连实测（2026-11-30）

> 这份文件只记**跑过的东西和真实数据**。没跑的不写，跑失败的照实写。
> 测试脚本在 `/root/workspace/tmp/live-test/`，可复跑的完整版是 `danmaku3.py`。

## 一、结论先行

| 问题 | 结论 |
| --- | --- |
| 能不能直连 B 站弹幕服务器 | **能**，不经过 arcana-world |
| 要不要登录 / 扫码 | **不用**，匿名也能收弹幕 |
| 能不能同时听多个房间 | 能，实测 24 房间并发无压力 |
| 普通礼物（`SEND_GIFT`）收得到吗 | **匿名直连收不到**。24 房间盯 150 秒，0 条。**但走登录态的工具能收到**，见下方补充 |
| 醒目留言 SC 收得到吗 | **收得到**，字段完整 |
| 弹幕用户名 | **被打码**（`长***`），uid 完整 |
| 香港服务器能用吗 | 能，和国内一样（`-352` 与地理位置无关） |

**一句话**：弹幕 / SC / 进场 / 在线人数都拿得到；**普通礼物要登录**。

> **2026-11-30 傍晚补充**：arcana-world 官方文档确认它的 **WebSocket 广播会转发 `SEND_GIFT`**（礼物），
> 因为它内部用的是带登录态的弹幕连接。也就是说「匿名直连收不到礼物」≠「所有方式都收不到礼物」。
> 详见 [`LIVE-TEST.md`](LIVE-TEST.md) 第六节。

## 二、最大的坑：`-352` 不是「被墙」

排查过程中曾误判成「香港 IP 被 B 站封了」，实际不是：

| 接口 | 未登录请求 | 湖南联通 | 香港腾讯云 |
| --- | --- | --- | --- |
| `xlive/web-room/v1/index/getDanmuInfo` | 返回 `{"code":-352}` | 同样 `-352` | 同样 `-352` |
| `room/v1/Danmu/getConf` | **正常返回** | 正常 | 正常 |

- `getDanmuInfo` 要想拿到 token，必须登录（带 SESSDATA 等 cookie）。加 UA、Referer、buvid3/buvid4、Origin **全都没用**。
- **`getConf>` 这个老接口不做这套校验**，直接返回 `token` 和 `host_server_list`，未登录就能用。
- 教训：**别拿一个接口的结论去套整个域名**。同一个 `api.live.bilibili.com` 下，有的接口拦、有的不拦。

## 三、正确的连接流程

```
1. GET  https://api.bilibili.com/x/frontend/finger/spi     → 拿 buvid3（b_3）
2. GET  https://api.live.bilibili.com/room/v1/Danmu/getConf?room_id=<房号>&platform=pc&player=web
        → data.token（216 字符）、data.host_server_list
3. WSS  wss://<host>:<wss_port>/sub                        → 连弹幕服务器
4. 发认证包：{"uid":0,"roomid":<房号>,"protover":3,"platform":"web","type":2,"key":"<token>"}
5. 每 20 秒发一次心跳包（op=2）
```

**关键点：认证包里必须带 getConf 拿到的真 token。** 不带 token 也能连上 WebSocket，但**一条广播都收不到**（连接会停在认证后无数据，容易误判成「连接被拒」）。

### 协议格式

包头 16 字节，大端：

| 偏移 | 长度 | 含义 |
| --- | --- | --- |
| 0 | 4 | 包总长度 uint32 BE |
| 4 | 2 | 头部长度 uint16 BE（固定 16） |
| 6 | 2 | 协议版本 uint16 BE |
| 8 | 4 | 操作码 uint32 BE |
| 12 | 4 | 序列号 uint32 BE |
| 16 | — | 正文 |

- 协议版本：`0`/`1` 明文 JSON，`2` zlib 压缩，`3` brotli 压缩。**发 `protover:3` 时收到的正文要 brotli 解压再拆包**（解压后往往还是一个完整的多包结构，要递归解析）。
- 操作码：`2` 心跳，`3` 心跳回复（人气值），`5` 通知（业务消息），`7` 认证，`8` 认证回复（`{"code":0}` 为成功）。

### 一个真实可用的 host

`zj-cn-live-comet.chat.bilibili.com:443`（wss）。`getConf` 会返回 6 个以上候选，前几个可能重复，依次尝试即可。

## 四、能拿到的消息类型

实测收到的（`protover=3`、匿名、热门房间）：

| 命令 | 中文 | 有没有 | 备注 |
| --- | --- | --- | --- |
| `DANMU_MSG` | 弹幕 | ✅ 大量 | 内容和 uid 完整，**用户名打码** |
| `SUPER_CHAT_MESSAGE` | 醒目留言 | ✅ | 字段最全，见下节 |
| `ENTRY_EFFECT` | 进场特效 | ✅ | **完整用户名** |
| `INTERACT_WORD_V2` | 进场/关注 | ✅ | 正文是 protobuf（`pb` 字段 base64），不是 JSON |
| `ONLINE_RANK_COUNT` | 在线人数 | ✅ | |
| `WATCHED_CHANGE` | 累计看过 | ✅ | |
| `LIKE_INFO_V3_UPDATE` / `_CLICK` | 点赞 | ✅ | |
| `ROOM_REAL_TIME_MESSAGE_UPDATE` | 粉丝数 | ✅ | |
| `UNIVERSAL_ASR_TEXT` | 主播语音转文字 | ✅ | 带完整用户名，部分房间有 |
| `UNIVERSAL_EVENT_GIFT_V2` | 连麦 | ✅ | **不是普通打赏**，别误读 |
| `SEND_GIFT` | 普通礼物 | ❌ | 匿名直连收不到；**登录态（arcana 广播）可以** |
| `COMBO_SEND` | 连击礼物 | ❌ | 同上 |
| `GUARD_BUY` | 上舰 | ❌ | 同上 |
| `USER_TOAST_MSG` | 舰长提示 | ❌ | 同上 |

## 五、SC（醒目留言）字段实录

真实抓到的一条（房间 545068，2026-11-30 10:34）：

```
用户：小鱼钓钓钓猫   uid 15759670
金额：price=30（元）
留言：算了嘛 警官
粉丝牌：德云色 48 级
时长：time=60（秒）
配色：background_color_start=#3171D2  end=#405D85
令牌：token=AF78DAF6（SC 唯一标识）
```

对直播有用、可直接上卡片的字段：

| 字段 | 路径 | 用途 |
| --- | --- | --- |
| 用户名 | `data.uinfo.base.name` | 卡片抬头 |
| 头像 | `data.uinfo.base.face` | 卡片头像 |
| 金额 | `data.price` | 显示金额 |
| 留言 | `data.message` | 卡片正文，**必读** |
| 停留时长 | `data.time` | 卡片显示多久 |
| 配色 | `data.background_color_start/end` | 卡片底色，直接用 B 站的 |
| 粉丝牌 | `data.medal_info.medal_name` / `medal_level` | 身份标识 |
| 唯一 id | `data.token` / `data.id` | 去重 |

## 六、数据降级（匿名 vs 登录）

| 项目 | 匿名 | 登录后 |
| --- | --- | --- |
| 弹幕内容 | ✅ | ✅ |
| 弹幕用户名 | ❌ 打码 `长***` | 应是完整（**未验证**） |
| 弹幕 uid | ✅ 完整数字 | ✅ |
| SC | ✅ 完整 | ✅ |
| 进场用户名 | ✅ 完整 | ✅ |
| 普通礼物 | ❌ | **未验证** |

- 匿名下**能用 uid 区分人**，做「来过几次 / 记住你」够用，只是没法念出名字。
- **例外**：SC 和进场特效给了完整名字，所以「念出打赏人的名字」这条路匿名也能走。

## 七、实测数据

### 7.1 三房间并发 45 秒

| 房间 | 收到条数 |
| --- | --- |
| 545068 | 54 |
| 27632810 | 7 |
| 1982729771 | 6 |

### 7.2 八房间并发 130 秒（消息类型分布）

```
UNIVERSAL_ASR_TEXT          61
INTERACT_WORD_V2            58
DANMU_MSG                   30
ONLINE_RANK_COUNT           18
STOP_LIVE_ROOM_LIST         12
WATCHED_CHANGE               9
LOG_IN_NOTICE                8
ONLINE_RANK_V3               8
ENTRY_EFFECT                 7
LIKE_INFO_V3_UPDATE          2
ROOM_REAL_TIME_MESSAGE_UPDATE 1
UNIVERSAL_EVENT_GIFT_V2      1
（SEND_GIFT 0 条）
```

### 7.3 房间状态查询

`xlive/web-room/v2/index/getRoomPlayInfo` **不受 `-352` 限制**，可拿 `live_status`（1=直播中）、`uid`、`room_id`，用来判断该房间能不能连。

### 7.4 热榜房间获取

`room/v1/room/get_user_recommend?page=1&page_size=30` 返回当前推荐房间，按 `online` 排序，可用于「找个人多的房间练手/测协议」。

## 八、对项目的意义

1. **弹幕回路可以完全脱离 arcana-world**：输入流和开播流程解耦，arcana-world 只管开播和取推流码。它哪天挂了，弹幕照收。
2. **没开播也能测**：拿别的直播间练协议，不用真开播。
3. **arcana-world 的 WebSocket 广播不是唯一解**。M0 时记的「弹幕通道可用」指的是它的面板广播；现在有了更直接的路子，且不依赖它的登录状态。
4. **打赏答谢要降级**：匿名状态下做不了普通礼物答谢，只能做 SC。ROADMAP M4/M5 里「礼物」相关的验收标准要按这个修正。

## 九、还没验证的

- [ ] 登录（带 SESSDATA）后能不能收到 `SEND_GIFT` / `GUARD_BUY`
- [ ] 登录后弹幕用户名是否变完整
- [ ] 长连接能撑多久不断（实测单次只跑到 150 秒）
- [ ] 断线重连策略（B 站会不会限速、要不要退避）
- [ ] 香港服务器长时间挂着的稳定性
- [ ] `INTERACT_WORD_V2` 的 protobuf 怎么解（目前只知道是 `pb` 字段 base64）
- [ ] 匿名 uid 能否稳定跨场识别同一个人（会不会每次连接变化）

## 十、可以直接用的脚本

`/root/workspace/tmp/live-test/danmaku3.py`：

```bash
python3 danmaku3.py "545068,1712257674" 60
```

参数是「房间号,房间号」和监听秒数，会打印房间状态、各房间收包数、按类型统计，并把样例存成 `samples2.json`。

依赖：`aiohttp`、`brotli`（本机已装）。`blivedm` 装不上（它的 brotli 依赖构建失败），所以是手写的协议解析。
