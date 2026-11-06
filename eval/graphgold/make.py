"""정답 스펙(specs/<site>.py) → eval/graphgold/<site>.json.

    python -m eval.graphgold.make [--sites mini-admin,shop-site]
"""
from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.graphgold.dsl import write  # noqa: E402

GOLD_DIR = Path(__file__).resolve().parent
SPECS = {"mini-admin": "mini_admin", "mini-admin-ko": "mini_admin_ko", "shop-site": "shop_site",
         "saesol-gov": "saesol_gov", "riverside-lib": "riverside_lib"}


def gold_path(site: str) -> Path:
    return GOLD_DIR / f"{site}.json"


def build(site: str) -> dict:
    mod = importlib.import_module(f"eval.graphgold.specs.{SPECS[site]}")
    return mod.build().to_json(ROOT)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sites", default=",".join(SPECS))
    a = ap.parse_args(argv)
    for site in a.sites.split(","):
        try:
            g = build(site)
        except ModuleNotFoundError as e:
            print(f"{site}: spec 없음 ({e.name})")
            continue
        write(g, gold_path(site))
        print(f"{site}: {g['gold_version']} states {g['counts']['states']} (core {g['counts']['core_states']}), "
              f"transitions {g['counts']['transitions']} -> {gold_path(site).relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
