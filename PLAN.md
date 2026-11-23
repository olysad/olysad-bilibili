# 总体方案

> 写这份文档的时候，代码一行都还没有。所以这里区分两种句子：**「已决定」** 是讨论后敲定的，**「待验证」** 是猜的、必须跑过才敢写死的。

## 一、目标

一个常驻的直播间：一只大肥鱼在画面里，动作和神态连续，观众发弹幕她真的会接，能自己说话；不需要人天天守着。

不做的事：多形象、多直播间、训练模型权重、长期养成线（这些的结论都在讨论里，理由是不划算或做不到）。

## 二、整体架构

```
观众弹幕 / 礼物 / SC / 上舰
        │  B 站消息服务（长连接）
        ▼
  Arcana World ──────────────────────────────┐
  （扫码登录、开播、取推流地址与密钥、          │ 弹幕 JSON
    把弹幕通过 WebSocket 广播出去）             │
        │                                     ▼
        │ 推流地址 + 密钥               AI 回路（LLM）
        ▼                                     │
   FFmpeg ◀─── MediaRecorder 流 ──── 无头 Chromium   │
        │        （canvas + AudioContext）    │ 台词 / 表情 / 动作
        │                                     ▼
        │ RTMP                           状态机 + TTS
        ▼                                     │
    B 站直播间 ◀──────────────────────────────┘
```

四段职责，互不越界：

1. **登录与开播**：Arcana World 扫码登录 B 站、开播、拿到推流地址。它只干这个和弹幕广播。
2. **画面与声音**：无头 Chromium 里跑一个页面，canvas 画形象，AudioContext 混音，合成为一条 MediaStream。
3. **编码与推流**：MediaRecorder 出流，FFmpeg 吃掉推到 RTMP。**优先让 MediaRecorder 直接出 H.264，FFmpeg 只 `-c:v copy`，不转码。**
4. **大脑**：弹幕进 LLM，出来的东西分两类——台词（进 TTS）和表情/动作指令（进状态机）。

## 三、技术选型与理由

| 环节 | 选择 | 备选 | 理由 |
| --- | --- | --- | --- |
| 画面渲染 | 无头 Chromium + `canvas.captureStream()` | Node 直接生成帧 | 能用现成的网页、WebGL、Live2D 素材；省掉重写渲染器。**但只有画面真的是网页时才值** |
| 音画合成 | `AudioContext` + `MediaStreamDestination` | 音视频两条流分开推 | 合进同一条流，MediaRecorder 负责对齐，不会越播越漂 |
| 编码 | MediaRecorder 直出 H.264（`video/x-matroska;codecs=avc1`） | VP8/VP9 再转码 | 2 核转一道 H.264 就是一半 CPU，能省则省 |
| 推流 | FFmpeg → `rtmp://live-push.bilivideo.com/live-bvc/` | OBS | OBS 要有图形栈，2G 上装 Xvfb 是灾难 |
| 登录/开播 | Arcana World（Go，支持 Linux，约 40MB） | 自己实现 B 站登录 | 轮子现成，还白送弹幕 WebSocket 广播 |
| TTS | 云端（豆包 / Edge TTS） | 本地 MeloTTS/Piper | 本地 TTS 在 2C2G 上抢 CPU，还会拖慢整个管线 |
| 模型 | DeepSeek API | — | 成本最低，延迟够用 |

## 四、为什么不用 OBS

OBS 是桌面软件，无头服务器上要拖一套 Xvfb + 一堆 Qt 依赖，内存起步就是几百 MB，还要处理虚拟显示器的奇怪问题。而我们需要的只是「把一条流推到 RTMP」，FFmpeg 一条命令就够。

唯一的损失是 OBS 的「场景/滤镜/转场」——但我们的画面本来就是页面渲染出来的，不需要 OBS 那层。

## 五、部署形态

- 服务器：原 qqbot 的腾讯云香港轻量（2C2G / 40G / 20–30M 峰值带宽）。
- **先降规格验证**：2C2G 上跑 540p 空壳，量出真实内存峰值和 CPU 占用，再决定升到 2 核 4G 还是 4 核 8G。理由见 `COST.md`。
- 进程管理用 systemd，看门狗沿用 qqbot 那套思路（监测 + 重启 + 告警），但**不再有「必须人工登录」的分支**——这是本项目最大的进步。

## 六、待验证清单

这些不验证完，不能算方案成立：

- [ ] 无头 Chromium 在无声卡环境下 AudioContext 能否正常出音（假设备 + 放开自动播放）
- [ ] MediaRecorder 能否稳定输出 H.264/mkv 并被 FFmpeg `-c:v copy` 接受
- [ ] 540p 在 2C2G 上的内存峰值与 CPU 占用
- [ ] 香港 → B 站国内推流节点的实际延迟、丢包、花屏情况
- [ ] Arcana World 当前版本在无人值守下的开播/断流表现（它文档里「自动取推流直链并开播」还挂在 TODO 上）
- [ ] 第一次开播会不会弹人脸核验
