"""슬라이드 넘침/밖으로 나감 검사만: python slides/check.py (프로젝트 venv: playwright)

slides/deck/index.html을 1920x1080 print 미디어로 열어 slides/export.py와 같은 검사를 한다(파일은 안 씀).
문제 수를 찍고, 0이 아니면 종료 코드 1.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(do_export=False))
