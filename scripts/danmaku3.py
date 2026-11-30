#!/usr/bin/env python3
"""B 站弹幕直连客户端 v2 —— 走 getConf 拿地址（绕开 getDanmuInfo 的 -352 风控）。

用法: python3 danmaku2.py <房间号>[,房间号...] [秒数]
"""
import asyncio
import json
import struct
import sys
import time
import zlib
from collections import Counter

import aiohttp
import brotli

H = struct.Struct(">IHHII")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# 我们关心的命令 -> 中文名
INTERESTING = {
    "DANMU_MSG": "弹幕",
    "SEND_GIFT": "礼物打赏",
    "COMBO_SEND": "连击礼物",
    "SUPER_CHAT_MESSAGE": "醒目留言SC",
    "SUPER_CHAT_MESSAGE_JPN": "SC日文",
    "GUARD_BUY": "上舰长",
    "USER_TOAST_MSG": "舰长提示",
    "INTERACT_WORD": "进场/关注",
    "ENTRY_EFFECT": "进场特效",
    "LIKE_INFO_V3_CLICK": "点赞",
    "LIKE_INFO_V3_UPDATE": "点赞总数",
    "WATCHED_CHANGE": "累计看过",
    "ONLINE_RANK_COUNT": "在线人数",
    "ONLINE_RANK_V2": "高能榜",
    "ONLINE_RANK_TOP3": "榜前三",
    "ANCHOR_LOT_AWARD": "天选时刻",
    "ANCHOR_LOT_START": "抽奖开始",
    "ROOM_REAL_TIME_MESSAGE_UPDATE": "粉丝数更新",
    "STOP_LIVE_ROOM_LIST": "停播列表",
    "LIVE": "开播",
    "PREPARING": "下播",
    "NOTICE_MSG": "全站广播",
    "POPULARITY_RED_POCKET_START": "红包",
    "POPULARITY_RED_POCKET_NEW": "红包发放",
    "RANK_CHANGED": "排行变化",
    "DM_INTERACTION": "互动",
}

stats = Counter()
token_map: dict = {}
BUVID = ""
samples: dict[str, list] = {}


def pack(op: int, body: bytes = b"") -> bytes:
    return H.pack(H.size + len(body), H.size, 1, op, 1) + body


def unzip(data: bytes):
    out = []
    o = 0
    while o + H.size <= len(data):
        plen, hlen, ver, op, _ = H.unpack_from(data, o)
        if plen < hlen or o + plen > len(data):
            break
        body = data[o + hlen:o + plen]
        if ver == 2:
            out.extend(unzip(zlib.decompress(body)))
        elif ver == 3:
            out.extend(unzip(brotli.decompress(body)))
        else:
            if body:
                try:
                    out.append((op, json.loads(body)))
                except Exception:
                    out.append((op, None))
            else:
                out.append((op, None))
        o += plen
    return out


async def get_conf(sess, room_id: int):
    """getConf 不要求 token，也没被 -352 拦"""
    url = f"https://api.live.bilibili.com/room/v1/Danmu/getConf?room_id={room_id}&platform=pc&player=web"
    async with sess.get(url, headers={"User-Agent": UA, "Referer": f"https://live.bilibili.com/{room_id}"}) as r:
        d = await r.json()
    if d.get("code") != 0:
        return None, d.get("code")
    data = d["data"]
    hosts = data.get("host_server_list") or [{"host": data.get("host"), "wss_port": 443}]
    return hosts, None


async def live_status(sess, room_id: int):
    url = (
        f"https://api.live.bilibili.com/xlive/web-room/v2/index/getRoomPlayInfo"
        f"?room_id={room_id}&protocol=0,1&format=0,1,2&codec=0,1&qn=10000"
        f"&platform=web&ptype=8&dolby=5&panorama=1"
    )
    try:
        async with sess.get(url, headers={"User-Agent": UA, "Referer": f"https://live.bilibili.com/{room_id}"}) as r:
            d = await r.json()
        dd = d.get("data") or {}
        return dd.get("live_status"), dd.get("room_id"), dd.get("uid")
    except Exception:
        return None, None, None


async def listen(sess, room_id: int, seconds: int, tag: str):
    hosts, err = await get_conf(sess, room_id)
    if err:
        return f"getConf 失败 code={err}"
    async with sess.get(f"https://api.live.bilibili.com/room/v1/Danmu/getConf?room_id={room_id}&platform=pc&player=web",
                        headers={"User-Agent": UA, "Referer": f"https://live.bilibili.com/{room_id}"}) as r:
        token_map[room_id] = (await r.json())["data"]["token"]
    # 依次尝试 host
    ws = None
    used = ""
    seen=set()
    for h in hosts[:6]:
        host = h.get("host")
        if not host or host in seen:
            continue
        seen.add(host)
        for port, secure in ((h.get("wss_port", 443), True), (443, True)):
            url = f"wss://{host}:{port}/sub"
            try:
                ws = await sess.ws_connect(url, timeout=aiohttp.ClientWSTimeout(ws_close=10))
                used = url
                break
            except Exception:
                ws = None
        if ws:
            break
    if not ws:
        return "所有 host 都连不上"

    # 认证：必须带 getConf 返回的真 token
    token = token_map.get(room_id, "")
    auth = {"uid": 0, "roomid": room_id, "protover": 3, "platform": "web",
            "type": 2, "key": token,
            "buvid": BUVID}
    await ws.send_bytes(pack(7, json.dumps(auth).encode()))

    deadline = time.time() + seconds
    last_hb = 0.0
    got = 0
    try:
        while time.time() < deadline:
            if time.time() - last_hb > 20:
                await ws.send_bytes(pack(2))
                last_hb = time.time()
            try:
                msg = await ws.receive(timeout=max(0.5, deadline - time.time()))
            except asyncio.TimeoutError:
                continue
            if msg.type == aiohttp.WSMsgType.BINARY:
                for op, js in unzip(msg.data):
                    if op != 5 or not isinstance(js, dict):
                        continue
                    raw = js.get("cmd", "")
                    cmd = raw.split(":")[0] if ":" in raw else raw
                    if cmd in INTERESTING:
                        label = INTERESTING[cmd]
                        stats[(tag, label)] += 1
                        got += 1
                        if len(samples.get(label, [])) < 3:
                            samples.setdefault(label, []).append(
                                {"room": room_id, "cmd": raw, "data": js}
                            )
            elif msg.type in (
                aiohttp.WSMsgType.CLOSED,
                aiohttp.WSMsgType.CLOSING,
                aiohttp.WSMsgType.ERROR,
            ):
                break
    finally:
        await ws.close()
    return f"连上 {used.split('/')[2] if '//' in used else used}，收到 {got} 条"


async def main():
    rooms = [int(x) for x in sys.argv[1].split(",")]
    secs = int(sys.argv[2]) if len(sys.argv) > 2 else 30

    global BUVID
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False)) as sess:
        async with sess.get("https://api.bilibili.com/x/frontend/finger/spi", headers={"User-Agent": UA}) as r:
            BUVID = (await r.json())["data"]["b_3"]
        print("=== 房间状态 ===")
        for r in rooms:
            st, rid, uid = await live_status(sess, r)
            print(f"  房间 {r}: live_status={st} (1=直播中) uid={uid}")

        print(f"\n=== 并发监听 {len(rooms)} 个房间 × {secs} 秒 ===")
        results = await asyncio.gather(
            *[listen(sess, r, secs, f"房间{r}") for r in rooms]
        )
        for r, res in zip(rooms, results):
            print(f"  {r}: {res}")

    print("\n=== 按房间 × 类型 统计 ===")
    if not stats:
        print("  (什么都没收到)")
    else:
        rooms_seen = sorted({k[0] for k in stats})
        labels = [lbl for _, lbl in stats]
        order = Counter(labels).most_common()
        print(f"  {'类型':<12}" + "".join(f"{r[-6:]:>10}" for r in rooms_seen) + "   合计")
        for lbl, _ in order:
            row = "".join(f"{stats.get((r, lbl), 0):>10}" for r in rooms_seen)
            total = sum(stats.get((r, lbl), 0) for r in rooms_seen)
            print(f"  {lbl:<12}{row}{total:>7}")
        print("\n=== 合计 ===")
        for lbl, n in Counter(labels).most_common():
            print(f"  {lbl:<12}{n:>6}")

    with open("samples2.json", "w", encoding="utf-8") as f:
        json.dump(
            {"stats": {f"{k[0]}|{k[1]}": v for k, v in stats.items()}, "samples": samples},
            f,
            ensure_ascii=False,
            indent=1,
        )
    print(f"\n样例已存 samples2.json，共 {len(samples)} 种类型")


if __name__ == "__main__":
    asyncio.run(main())
