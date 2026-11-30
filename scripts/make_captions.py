#!/usr/bin/env python3
# 生成字幕卡：每个字单独一帧，用 ffmpeg drawtext 渲染
# 用法: python3 make_captions.py <timeline.json> <输出目录> <视频素材目录>
import json, os, subprocess, sys

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]

def find_font():
    for f in FONT_CANDIDATES:
        if os.path.exists(f):
            return f
    out = subprocess.run(["fc-match", "-f", "%{file}", "Noto Sans CJK SC:bold"],
                         capture_output=True, text=True)
    p = out.stdout.strip()
    return p if p and os.path.exists(p) else None

def esc(s):
    return (s.replace("\\", "\\\\").replace(":", "\\:")
             .replace("'", "\\'").replace("%", "\\%"))

def render_caption(text, lines, fps, W, H, font, fontsize, outdir, tag):
    """把一个句子拆成逐字出现的帧序列，返回生成的帧数"""
    # 去掉标点后按行切，逐字推进
    total_chars = len(text)
    fontsize = fontsize
    line_h = int(fontsize * 1.9)
    total_h = line_h * (len(lines) - 1) + fontsize
    base_y = int((H - total_h) / 2)

    frames = 0
    n = 0
    for li, line in enumerate(lines):
        y = base_y + li * line_h
        # 逐字：第 n 个字出现时，显示整行里前 n 个字
        PUNCT = set("，。、；：！？「」『』（）——…·,.;:!?\"' ")
        ci = 0
        while ci < len(line):
            ci += 1
            # 如果下一个字符是标点，一次性带出来，不单独停一帧
            while ci < len(line) and line[ci] in PUNCT:
                ci += 1
            shown = line[:ci]
            out = os.path.join(outdir, f"{tag}_{n:05d}.png")
            dt = (
                f"drawtext=fontfile={font}:text='{esc(shown)}':"
                f"fontcolor=white:fontsize={fontsize}:"
                f"x=(w-text_w)/2:y={y}"
            )
            cmd = [
                "ffmpeg", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", f"color=c=black:s={W}x{H}:d=1",
                "-vf", dt, "-frames:v", "1", out,
            ]
            subprocess.run(cmd, check=True)
            frames += 1
            n += 1
    return frames

def main():
    cfg = json.load(open(sys.argv[1], encoding="utf-8"))
    outdir = sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    font = find_font()
    if not font:
        print("ERR 找不到中文字体", file=sys.stderr)
        sys.exit(1)
    print(f"[font] {font}")

    fps = cfg.get("fps", 25)
    W, H = cfg["width"], cfg["height"]
    fontsize = cfg.get("fontSize", 92)

    # 每段有自己的帧率倍数，这里只记录每段要有多少帧
    plan = []
    for i, item in enumerate(cfg["timeline"]):
        tag = f"t{i:02d}"
        if item["type"] == "clip":
            plan.append({"type": "clip", "tag": tag, "file": item["file"], "frames": item["frames"]})
            continue
        cf = item.get("framesPerChar", 12)
        hold = cfg.get("holdAfterLastChar", 55)
        frames = render_caption(
            item["text"], item["lines"], fps, W, H, font, fontsize, outdir, tag
        )
        plan.append({
            "type": "caption", "tag": tag, "frames": frames,
            "framesPerChar": cf, "hold": hold,
            "totalFrames": frames * cf + hold,
        })
    json.dump(plan, open(os.path.join(outdir, "plan.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    total = sum(p.get("totalFrames", p.get("frames", 0)) for p in plan)
    print(f"[plan] {len(plan)} 段, 共 {total} 帧 = {total/fps:.1f} 秒")

if __name__ == "__main__":
    main()
