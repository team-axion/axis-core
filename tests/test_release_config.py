#!/usr/bin/env python3
"""배포 설정 검사 (docs/server-bundle.md §8): 확장 test 플래그는 배포 길(검사/zip)로 못 나간다, 비밀은 레포/이미지에 못 들어간다.

    python -m tests.test_release_config          # 몇 초, 브라우저/LLM 없음

 a 지금 레포: scripts/check_release.py OK(확장 config에 test 칸 없음, 권한 좁음, 사본 동기화, 비밀 파일 없음, .dockerignore)
 b 테스트 도우미와 같은 방식으로 test: true를 넣은 사본(tests/test_demo_e2e.ext_copy) → 검사 실패, pack_extension은 zip을 안 만듦
 c 다른 모양의 test 켜기(따옴표 키, 코드로 넣기, !0)도 실패, 주석 속 'test: true'는 괜찮음
 d manifest 넓히기(<all_urls>, 와일드카드 호스트, externally_connectable, all_frames, 권한 추가, 다른 서버) → 실패
 e loopback이 아닌 http 서버 주소 → 실패(https만)
 f 비밀: Dockerfile/compose에 박힌 토큰, 추적되는 *.key/.env/secrets/, .dockerignore 빠짐 → 실패
 g 번들 기본: 관리 API 꺼짐, 스케줄러 꺼짐, LLM 꺼짐(엔드포인트 없이 LLM 옵션 켜면 설정 오류), 요청문 안 남김, 127.0.0.1에만
"""
from __future__ import annotations

import io
import re
import contextlib
import json
import shutil
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from axis.bundle.release import check_all, check_extension, check_secrets  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="axis-release-test-"))
RESULTS: dict = {}


def ext_copy(name: str) -> Path:
    d = TMP / name
    shutil.copytree(ROOT / "extension", d)
    return d


def pack(ext: Path, out: Path) -> tuple[int, str]:
    sys.path.insert(0, str(ROOT / "scripts"))
    import pack_extension
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = pack_extension.main(["--ext", str(ext), "--out", str(out)])
    return rc, buf.getvalue()


def test_a_repo_ok():
    errs = check_all(ROOT)
    assert errs == [], errs
    rc, out = pack(ROOT / "extension", TMP / "dist-ok")
    zips = list((TMP / "dist-ok").glob("*.zip"))
    assert rc == 0 and len(zips) == 1, out
    names = zipfile.ZipFile(zips[0]).namelist()
    cs = zipfile.ZipFile(zips[0]).read("cs.js").decode()
    assert "test: false" in cs and "c.test === true" not in cs, "배포 zip의 cs.js가 테스트 훅을 끄지 않음"   # 리뷰 L1
    cfg = zipfile.ZipFile(zips[0]).read("config.js").decode()
    assert "config.js" in names and "manifest.json" in names and all("/" not in n for n in names), names
    assert not check_extension(ROOT / "extension")
    RESULTS["a"] = {"zip_files": len(names), "zip_has_test_key": "test:" in cfg}


def test_b_test_true_blocked():
    d = ext_copy("ext-test")
    c = (d / "config.js").read_text()
    (d / "config.js").write_text(c.replace("  lang: 'ko',", "  lang: 'ko',\n  test: true,"))   # tests/test_demo_e2e.ext_copy와 같은 줄
    errs = check_extension(d)
    assert any("test 칸" in e for e in errs), errs
    rc, out = pack(d, TMP / "dist-bad")
    assert rc == 1 and not list((TMP / "dist-bad").glob("*.zip")) and "zip 안 만듦" in out, out
    RESULTS["b"] = {"errors": errs, "pack_rc": rc}


def test_c_other_spellings():
    base = (ROOT / "extension" / "config.js").read_text()
    variants = {"quoted": base.replace("  lang: 'ko',", "  lang: 'ko', 'test': true,"),
                "dquoted": base.replace("  lang: 'ko',", '  lang: \'ko\', "test": !0,'),
                "assign": base + "\nglobalThis.AXIS_EXT_CONFIG.test = true;\n",
                "index": base + "\nglobalThis.AXIS_EXT_CONFIG['test'] = 1;\n",
                "false_still_banned": base.replace("  lang: 'ko',", "  lang: 'ko', test: false,"),
                # 리뷰 L1: 이름을 숨기는 길
                "defineProperty": base + "\nObject.defineProperty(globalThis.AXIS_EXT_CONFIG, 'te' + 'st', {value: true});\n",
                "unicode_escape": base.replace("  lang: 'ko',", "  lang: 'ko', t\\u0065st: true,"),
                "concat_index": base + "\nglobalThis.AXIS_EXT_CONFIG['te' + 'st'] = true;\n",
                "assign": base + "\nObject.assign(globalThis.AXIS_EXT_CONFIG, JSON.parse('{\"te\\u0073t\": true}'));\n"}
    out = {}
    for k, src in variants.items():
        d = ext_copy(f"ext-{k}")
        (d / "config.js").write_text(src)
        out[k] = bool(check_extension(d))
    d = ext_copy("ext-comment")
    (d / "config.js").write_text(base.replace("// lang:", "// test: true 는 쓰지 말 것. lang:"))
    out["comment_ok"] = not check_extension(d)
    assert all(out.values()), out
    RESULTS["c"] = out


def test_d_manifest_widening():
    out = {}
    cases = {"all_urls_host": lambda m: m["host_permissions"].append("<all_urls>"),
             "wildcard_host": lambda m: m["host_permissions"].append("https://*.example.com/*"),
             "other_server": lambda m: m["host_permissions"].append("https://evil.example/*"),
             "externally_connectable": lambda m: m.update(externally_connectable={"matches": ["https://*.gov.uk/*"]}),
             "all_frames": lambda m: m.update(content_scripts=[{"matches": ["https://a.example/*"], "js": ["cs.js"], "all_frames": True}]),
             "cs_all_urls": lambda m: m.update(content_scripts=[{"matches": ["<all_urls>"], "js": ["cs.js"]}]),
             "more_perms": lambda m: m["permissions"].extend(["tabs", "webRequest"]),
             "optional_hosts_wider": lambda m: m["optional_host_permissions"].append("<all_urls>")}
    for k, f in cases.items():
        d = ext_copy(f"man-{k}")
        m = json.loads((d / "manifest.json").read_text())
        f(m)
        (d / "manifest.json").write_text(json.dumps(m))
        out[k] = check_extension(d)
    bad = [k for k, v in out.items() if not v]
    assert not bad, bad
    RESULTS["d"] = {k: v[0] for k, v in out.items()}


def test_d2_dev_sites_blocked():
    d = ext_copy("ext-devsites")
    c = (d / "config.js").read_text()
    (d / "config.js").write_text(c.replace("sites: []", "sites: [{ origin: 'http://127.0.0.1:8000', site: 'mini-admin' }]"))
    errs = check_extension(d)
    assert any("sites" in e for e in errs), errs
    RESULTS["d2"] = {"error": errs[0]}


def test_e_http_server():
    d = ext_copy("ext-http")
    srv = re.search(r"server:\s*'([^']+)'", (d / "config.js").read_text()).group(1)
    (d / "config.js").write_text((d / "config.js").read_text().replace(srv, "http://axis.example.org"))
    errs = check_extension(d)
    assert any("https" in e for e in errs), errs
    d2 = ext_copy("ext-https")
    (d2 / "config.js").write_text((d2 / "config.js").read_text().replace(srv, "https://axis.example.org"))
    m = json.loads((d2 / "manifest.json").read_text())
    m["host_permissions"] = ["https://axis.example.org/*"]
    (d2 / "manifest.json").write_text(json.dumps(m))
    assert check_extension(d2) == [], check_extension(d2)
    RESULTS["e"] = {"http_non_loopback": errs[0], "https_ok": True}


def test_f_secrets():
    r = TMP / "repo"
    r.mkdir()
    (r / "Dockerfile").write_text("FROM python:3.12-slim\nENV AXIS_ADMIN_TOKEN=supersecretvalue\n")
    (r / "compose.yaml").write_text("services:\n  a:\n    environment:\n      AXIS_SESSION_KEY: abcdef\n      AXIS_ADMIN_TOKEN: \"${AXIS_ADMIN_TOKEN}\"\n")
    (r / ".dockerignore").write_text("*\n!axis/\n")
    (r / "secrets").mkdir()
    (r / "secrets" / "admin_token").write_text("x")
    (r / "session.key").write_text("00")
    errs = check_secrets(r)
    want = ["Dockerfile:2 AXIS_ADMIN_TOKEN", "compose.yaml:4 AXIS_SESSION_KEY", "secrets/admin_token", "session.key", ".dockerignore가 안 뺌"]
    miss = [w for w in want if not any(w in e for e in errs)]
    assert not miss, (miss, errs)
    assert not any("compose.yaml:5" in e for e in errs), errs          # ${...} 치환은 괜찮음
    RESULTS["f"] = {"errors": len(errs)}


def test_g_bundle_defaults():
    from axis.bundle.config import from_env
    c = from_env({"AXIS_DATA_DIR": str(TMP / "d")})
    assert (c.admin, c.scheduler, c.demo_sites, c.llm_url, c.llm_rerank, c.store_text, c.host, c.admin_bind[0], c.proxy_hops) == \
        (False, False, False, None, False, False, "127.0.0.1", "127.0.0.1", 0), c
    bad = {}
    for env in ({"AXIS_LLM_RERANK": "1"}, {"AXIS_CORS_ORIGINS": "https://*.example.com"}, {"AXIS_CORS_ORIGINS": "*"},
                {"AXIS_ALLOWED_HOSTS": "*"}, {"AXIS_CORS_ORIGINS": "https://a.example/path"}, {"AXIS_PROXY_HOPS": "9"}):
        try:
            from_env({"AXIS_DATA_DIR": str(TMP / "d"), **env})
            bad[json.dumps(env)] = "accepted"
        except ValueError:
            pass
    assert not bad, bad
    from axis.bundle.keys import admin_token
    try:
        admin_token({"AXIS_ADMIN_TOKEN": "short"})
        raise AssertionError("짧은 관리 토큰을 받음")
    except ValueError:
        pass
    assert admin_token({}) is None
    try:                                                               # 리뷰 M3: 관리 리스너를 loopback 밖에 묶으면 명시 필요
        from_env({"AXIS_DATA_DIR": str(TMP / "d"), "AXIS_ADMIN_BIND": "0.0.0.0:8766"})
        raise AssertionError("0.0.0.0 관리 리스너를 그냥 받음")
    except ValueError:
        pass
    assert from_env({"AXIS_DATA_DIR": str(TMP / "d"), "AXIS_ADMIN_BIND": "0.0.0.0:8766", "AXIS_ADMIN_BIND_ANY": "1"}).admin_bind_any
    RESULTS["g"] = "defaults off; risky configs rejected"


def main() -> int:
    tests = [test_a_repo_ok, test_b_test_true_blocked, test_c_other_spellings, test_d_manifest_widening, test_d2_dev_sites_blocked, test_e_http_server,
             test_f_secrets, test_g_bundle_defaults]
    passed = 0
    for t in tests:
        print(f"- {t.__name__}", flush=True)
        t0 = time.time()
        try:
            t()
            passed += 1
            print(f"    ok ({time.time() - t0:.1f}s)")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            print("    FAILED")
    print(json.dumps(RESULTS, ensure_ascii=False, indent=1, default=str))
    print(f"\n{passed}/{len(tests)} passed (tmp: {TMP})")
    return 0 if passed == len(tests) else 1


if __name__ == "__main__":
    sys.exit(main())
