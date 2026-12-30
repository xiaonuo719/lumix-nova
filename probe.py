"""Optional local media metadata adapter. Writes a JSON array to stdout."""

import json
import subprocess
import sys
from pathlib import Path


def inspect(file):
    path = file.resolve(strict=True)
    if not path.is_file():
        raise ValueError("请选择本地普通文件")
    ext = path.suffix.lower()
    if ext in {".jpg", ".jpeg", ".rw2"}:
        args = [
            "exiftool",
            "-j",
            "-n",
            "-FileType",
            "-ImageWidth",
            "-ImageHeight",
            "-Orientation",
        ]
    elif ext in {".mov", ".mp4"}:
        args = [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,codec_name,duration,avg_frame_rate",
            "-of",
            "json",
        ]
    else:
        raise ValueError("不支持该类型")
    result = json.loads(
        subprocess.check_output(
            [*args, str(path)], timeout=15, stderr=subprocess.DEVNULL
        )
    )
    if isinstance(result, list):
        result = result[0]
        result.pop("SourceFile", None)
    return {"file": file.name, "metadata": result}


if __name__ == "__main__":
    print(
        json.dumps(
            [inspect(Path(name)) for name in sys.argv[1:]], ensure_ascii=False, indent=2
        )
    )
