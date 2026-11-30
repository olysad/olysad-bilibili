import asyncio, json, struct, zlib, time, sys
from collections import Counter
import aiohttp, brotli
H=struct.Struct(">IHHII")
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
def pack(op,b=b""): return H.pack(H.size+len(b),H.size,1,op,1)+b
def unzip(d):
    out=[];o=0
    while o+H.size<=len(d):
        pl,hl,ver,op,_=H.unpack_from(d,o)
        if pl<hl or o+pl>len(d): break
        b=d[o+hl:o+pl]
        if ver==2: out.extend(unzip(zlib.decompress(b)))
        elif ver==3: out.extend(unzip(brotli.decompress(b)))
        else:
            try: out.append((op,json.loads(b) if b else None))
            except: out.append((op,None))
        o+=pl
    return out
# 换更热闹的：颜值区/虚拟主播/游戏区头部
ROOMS=[1712257674,1775719573,1962114200,1982729771,1746709913,1919212636,27632810,545068]
secs=int(sys.argv[1]) if len(sys.argv)>1 else 120
GIFT_CMDS={"SEND_GIFT","COMBO_SEND","GUARD_BUY","USER_TOAST_MSG","SUPER_CHAT_MESSAGE"}
allc=Counter(); hits=[]
async def one(sess,rid):
    try:
        async with sess.get(f"https://api.live.bilibili.com/room/v1/Danmu/getConf?room_id={rid}&platform=pc&player=web",headers={"User-Agent":UA,"Referer":f"https://live.bilibili.com/{rid}"}) as r:
            conf=(await r.json())["data"]
        h=conf["host_server_list"][0]
        ws=await sess.ws_connect(f"wss://{h['host']}:{h['wss_port']}/sub",timeout=aiohttp.ClientWSTimeout(ws_close=8))
    except Exception as e:
        print(f"  房间{rid}: 失败 {type(e).__name__}"); return
    try:
        await ws.send_bytes(pack(7,json.dumps({"uid":0,"roomid":rid,"protover":3,"platform":"web","type":2,"key":conf["token"]}).encode()))
        t0=time.time(); last=0
        while time.time()-t0<secs:
            if time.time()-last>20: await ws.send_bytes(pack(2)); last=time.time()
            try: m=await ws.receive(timeout=max(0.5,secs-(time.time()-t0)))
            except asyncio.TimeoutError: continue
            if m.type==aiohttp.WSMsgType.BINARY:
                for op,js in unzip(m.data):
                    if op!=5 or not isinstance(js,dict): continue
                    c=js.get("cmd","").split(":")[0]
                    allc[c]+=1
                    if c in GIFT_CMDS: hits.append({"room":rid,"cmd":c,"d":js})
            elif m.type in (aiohttp.WSMsgType.CLOSED,aiohttp.WSMsgType.ERROR): break
    finally: await ws.close()
async def main():
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False)) as s:
        await asyncio.gather(*[one(s,r) for r in ROOMS])
    print(f"\n=== 8房间×{secs}秒 全部命令类型 top25 ===")
    for c,n in allc.most_common(25): print(f"  {c:<28}{n:>6}")
    print("\n=== 打赏类 ===")
    gc=Counter(h['cmd'] for h in hits)
    if not gc: print("  无")
    for c,n in gc.items(): print(f"  {c:<24}{n}")
    json.dump(hits,open('gifts2.json','w',encoding='utf-8'),ensure_ascii=False,indent=1)
    # 打印每种一条
    for cmd in GIFT_CMDS:
        it=[h for h in hits if h['cmd']==cmd]
        if not it: continue
        d=it[0]['d']; inner=d.get('data',d)
        print(f"\n===== {cmd} 样式 =====")
        if cmd in ('SEND_GIFT','COMBO_SEND'):
            for k in ('uname','giftName','num','price','coin_type','total_coin','discount_price','combo_num','combo_total_coin','action','timestamp'):
                if k in inner: print(f"  {k} = {inner[k]}")
        elif cmd in ('GUARD_BUY','USER_TOAST_MSG'):
            for k in ('username','uname','guard_level','num','price','unit','role_name','gift_name'):
                if k in inner: print(f"  {k} = {inner[k]}")
        else:
            print("  ", json.dumps(inner,ensure_ascii=False)[:300])
asyncio.run(main())
