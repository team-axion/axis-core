"""위젯 빌드: widget/axis-widget.src.js + widget/axis-widget.css -> widget/axis-widget.js (+ extension 사본).

    python tools/build_widget.py            # 한 번 빌드
    python tools/build_widget.py --watch    # 파일을 고칠 때마다 자동 빌드(디자인 작업용, 서버는 새로고침만 하면 됨)
    python tools/build_widget.py --check    # 빌드 결과가 최신이 아니면 exit 1 (테스트가 씀)

고치는 곳: 모양은 axis-widget.css, 동작과 마크업은 axis-widget.src.js. axis-widget.js와 extension/axis-widget.js는 만들어진 파일이라 직접 고치지 않는다.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "widget" / "axis-widget.src.js"
CSS = ROOT / "widget" / "axis-widget.css"
OUT = ROOT / "widget" / "axis-widget.js"
MARK = "'__AXIS_CSS__'"


def minify(css: str) -> str:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)             # 주석 제거
    css = "".join(line.strip() for line in css.split("\n"))      # 줄 합치기(선언 하나가 한 줄)
    return css.replace(";}", "}")


def render() -> str:
    src = SRC.read_text(encoding="utf-8")
    if src.count(MARK) != 1:
        raise SystemExit(f"{SRC.name}에 {MARK} 자리가 하나여야 한다")
    css = json.dumps(minify(CSS.read_text(encoding="utf-8")), ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return src.replace(MARK, css)


def stale() -> bool:
    return not OUT.exists() or OUT.read_text(encoding="utf-8") != render()


def build() -> None:
    OUT.write_text(render(), encoding="utf-8")
    sys.path.insert(0, str(ROOT / "tools"))
    import sync_extension
    sync_extension.sync()


def _stamp() -> tuple:
    try:
        return (CSS.stat().st_mtime_ns, SRC.stat().st_mtime_ns)
    except OSError:                    # 편집기가 저장하면서 파일을 잠깐 바꿔치는 순간
        return (-1, -1)


def watch() -> None:
    last = None
    print("watching widget/axis-widget.css, axis-widget.src.js (Ctrl-C로 끝)", flush=True)
    while True:
        cur = _stamp()
        if cur != last and cur != (-1, -1):
            last = cur
            try:
                build()
                print(time.strftime("%H:%M:%S"), "built", OUT.name, f"{OUT.stat().st_size} bytes", flush=True)
            except BaseException as e:    # 고치는 중 문법이 깨져도 감시는 계속(SystemExit 포함)
                if isinstance(e, KeyboardInterrupt):
                    raise
                print(time.strftime("%H:%M:%S"), "build failed:", e, flush=True)
        time.sleep(0.3)


if __name__ == "__main__":
    if "--check" in sys.argv:
        bad = stale()
        print("axis-widget.js is stale (run tools/build_widget.py)" if bad else "axis-widget.js up to date")
        sys.exit(1 if bad else 0)
    if "--watch" in sys.argv:
        watch()
    else:
        build()
        print("built", OUT)
