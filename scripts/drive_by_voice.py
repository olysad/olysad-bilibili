#!/usr/bin/env python3
# 用 edge-tts 的时间戳驱动字幕卡节奏：每个字在声音说到它的时候出现
# 输入: voice/meta.json (每句的 boundaries) + timeline.json (时长比例与顺序)
# 输出: cards/plan_driven.json
import json, os, sys

def char_timeline(boundaries, line_text):
    """把 word boundaries 摊到字符级：返回 [(char, start_sec)]"""
    out = []
    for b in boundaries:
        w = b["text"]
        t0, d = b["t"], b["d"]
        if not w:
            continue
        step = d / max(len(w), 1)
        for i, ch in enumerate(w):
            out.append((ch, t0 + i * step))
    return out

def main():
    meta = json.load(open("voice/meta.json", encoding="utf-8"))
    cfg = json.load(open("timeline.json", encoding="utf-8"))
    fps = cfg["fps"]

    # 找出 timeline 里 caption 的顺序，和 meta 顺序一一对应
    caps = [it for it in cfg["timeline"] if it["type"] == "caption"]
    if len(caps) != len(meta):
        print(f"ERR caption 数量 {len(caps)} 和配音 {len(meta)} 对不上", file=sys.stderr)
        sys.exit(1)

    plan = []
    for cap, mv in zip(caps, meta):
        # 字符级时间轴（相对这句音频开头）
        ct = char_timeline(mv["boundaries"], cap["text"])
        speech_end = max((t for _, t in ct), default=0)
        if mv["boundaries"]:
            speech_end = max(b["t"] + b["d"] for b in mv["boundaries"])
        plan.append({
            "tag": cap.get("tag"),
            "text": cap["text"],
            "lines": cap["lines"],
            "chars": [{"ch": c, "t": round(t, 3)} for c, t in ct],
            "speechEnd": round(speech_end, 3),
            "silenceAfter": cap.get("silenceAfter", 2.0),
        })
    json.dump(plan, open("cards/plan_driven.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    total = sum(p["speechEnd"] + p["silenceAfter"] for p in plan)
    print(f"[driven] {len(plan)} 句, 语音总长约 {total:.1f} 秒 (+片段)")

if __name__ == "__main__":
    main()
