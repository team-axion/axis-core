"""정기 재생성 설정 → crontab 한 줄 / launchd plist. 데몬은 없다(출력만, 설치는 사람이).

pipeline.json "schedule": {"cadence": hourly|daily|weekly|cron, "cron": "분 시 일 월 요일", "command": 선택}
cadence가 hourly/daily/weekly면 cron 칸의 분/시/요일을 그대로 쓰되 주기만 맞춘다:
  hourly = "<분> * * * *", daily = "<분> <시> * * *", weekly = "<분> <시> * * <요일>", cron = cron 칸 그대로.
"""
from __future__ import annotations

import shlex
import sys
from xml.sax.saxutils import escape
from pathlib import Path

from axis.build._paths import ROOT


def cron_expr(sch: dict) -> str:
    f = sch["cron"].split()
    if len(f) != 5:
        raise ValueError(f"schedule.cron은 5칸이어야 함: {sch['cron']!r}")
    mi, hr, _, _, wd = f
    c = sch["cadence"]
    if c == "hourly":
        return f"{mi} * * * *"
    if c == "daily":
        return f"{mi} {hr} * * *"
    if c == "weekly":
        return f"{mi} {hr} * * {wd}"
    if c == "cron":
        return sch["cron"]
    raise ValueError(f"모르는 cadence {c!r} (hourly|daily|weekly|cron)")


def command(cfg: dict, maps_root: Path) -> str:
    sch = cfg["schedule"]
    if sch.get("command"):
        return sch["command"]
    if not cfg.get("url"):
        raise ValueError("pipeline.json에 url이 없음 (run에 쓸 시작 URL)")
    return " ".join(shlex.quote(x) for x in [sys.executable, "-m", "axis.pipeline", "run", "--site", cfg["site"],
                                              "--url", cfg["url"], "--out", str(Path(maps_root).resolve())])


def cron_line(cfg: dict, maps_root: Path) -> str:
    log = Path(maps_root).resolve() / cfg["site"] / "pipeline" / "cron.log"
    line = f"cd {shlex.quote(str(ROOT))} && {command(cfg, maps_root)} >> {shlex.quote(str(log))} 2>&1"
    return f"{cron_expr(cfg['schedule'])} " + line.replace("%", "\\%")     # crontab에서 %는 줄바꿈이라 이스케이프


def launchd_plist(cfg: dict, maps_root: Path) -> str:
    """macOS launchd. StartCalendarInterval은 숫자 칸만 넣는다('*'는 빼면 매번). 범위/목록(1-5, */2)은 지원 안 함."""
    mi, hr, dom, mon, wd = cron_expr(cfg["schedule"]).split()
    keys = {"Minute": mi, "Hour": hr, "Day": dom, "Month": mon, "Weekday": wd}
    bad = [v for v in keys.values() if v != "*" and not v.isdigit()]
    if bad:
        raise ValueError(f"launchd로는 숫자/'*'만: {bad} (crontab을 쓰거나 cron 칸을 단순하게)")
    cal = "".join(f"<key>{k}</key><integer>{v}</integer>" for k, v in keys.items() if v != "*")
    log = Path(maps_root).resolve() / cfg["site"] / "pipeline" / "cron.log"
    label = f"kr.axis.pipeline.{cfg['site']}"
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>{escape(label)}</string>
<key>ProgramArguments</key><array><string>/bin/sh</string><string>-c</string><string>{escape("cd " + shlex.quote(str(ROOT)) + " && " + command(cfg, maps_root))}</string></array>
<key>StartCalendarInterval</key><dict>{cal}</dict>
<key>StandardOutPath</key><string>{log}</string><key>StandardErrorPath</key><string>{log}</string>
</dict></plist>
<!-- 설치: ~/Library/LaunchAgents/{label}.plist 로 저장 후 launchctl load (사람이 직접) -->"""
