#!/usr/bin/env python3
# 把字幕卡序列 + 视频片段拼成完整片
# 用法: python3 assemble.py <plan.json> <cards目录> <素材目录> <输出>
import json, os, subprocess, sys, tempfile

def main():
    plan_file, cards_dir, clip_dir, out = sys.argv[1:5]
    plan = json.load(open(plan_file, encoding="utf-8"))
    work = tempfile.mkdtemp(prefix="asm_", dir="/tmp")

    # 1. 先把每段字幕卡展开成重复帧列表，生成 concat 文件
    seg_files = []
    idx = 0
    for item in plan:
        if item["type"] == "clip":
            src = os.path.join(clip_dir, item["file"])
            seg = os.path.join(work, f"seg_{idx:03d}.mp4")
            # 统一成 1920x1080 25fps，无声
            subprocess.run([
                "ffmpeg", "-loglevel", "error", "-y", "-i", src,
                "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,"
                       "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:black,fps=25,format=yuv420p",
                "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-t", str(item["frames"] / 25), seg,
            ], check=True)
            seg_files.append(seg)
        else:
            tag = item["tag"]
            frames = sorted(f for f in os.listdir(cards_dir) if f.startswith(tag + "_"))
            if not frames:
                print(f"ERR 没有 {tag} 的卡", file=sys.stderr); sys.exit(1)
            lst = os.path.join(work, f"list_{idx:03d}.txt")
            with open(lst, "w") as fh:
                for fr in frames:
                    p = os.path.join(cards_dir, fr)
                    for _ in range(item["framesPerChar"]):
                        fh.write(f"file '{p}'\nduration {1/25:.6f}\n")
                # 最后一张停 hold 帧
                p = os.path.join(cards_dir, frames[-1])
                fh.write(f"file '{p}'\nduration {item['hold']/25:.6f}\n")
            seg = os.path.join(work, f"seg_{idx:03d}.mp4")
            subprocess.run([
                "ffmpeg", "-loglevel", "error", "-y",
                "-f", "concat", "-safe", "0", "-i", lst,
                "-vf", "fps=25,format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-an", seg,
            ], check=True)
            seg_files.append(seg)
        idx += 1

    # 2. 合并所有段落
    concat_list = os.path.join(work, "all.txt")
    with open(concat_list, "w") as fh:
        for s in seg_files:
            fh.write(f"file '{s}'\n")
    subprocess.run([
        "ffmpeg", "-loglevel", "error", "-y",
        "-f", "concat", "-safe", "0", "-i", concat_list,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-pix_fmt", "yuv420p", "-an", out,
    ], check=True)
    sz = os.path.getsize(out)
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                          "format=duration", "-of", "csv=p=0", out],
                         capture_output=True, text=True).stdout.strip()
    print(f"OK {out} {sz} bytes 时长 {float(dur):.1f} 秒")

if __name__ == "__main__":
    main()
