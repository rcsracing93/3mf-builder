#!/usr/bin/env python3
"""scripts/bambu3mf/data/strength.json (2.0.0-alpha.3, design 5.3; test t15): schema 1; every source tag a row names is in "sources";
every maker_pct is [low, high] with low <= high (or null); public URLs only, no private file name; the [C2] values the head checked.
Run: python3 -I tests/test_strength_data.py"""
import json
import os
import re
import sys

H = os.path.dirname(os.path.abspath(__file__))
P = os.path.join(os.path.dirname(H), "scripts", "bambu3mf", "data", "strength.json")
fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" - " + str(extra)[:300]) if (extra and not cond) else ""))
    if not cond:
        fails.append(name)


check("t15 strength.json exists", os.path.isfile(P), P)
if os.path.isfile(P):
    text = open(P, encoding="utf-8").read()
    d = json.loads(text)
    check("t15 schema 1", d.get("schema") == 1, d.get("schema"))
    src = d.get("sources") or {}
    check("t15 every source is an https URL", src and all(isinstance(u, str) and u.startswith("https://") for u in src.values()), src)
    rows = dict(d.get("types") or {}, generic=d.get("generic") or {})
    check("t15 rows: generic and 8 types", len(rows) == 9, sorted(rows))
    for name, row in sorted(rows.items()):
        tags = list(row.get("sources") or []) + ([row["sheet"]] if row.get("sheet") else [])
        check("t15 %s: every source tag is in sources" % name, all(t in src for t in tags), tags)
        mp = row.get("maker_pct")
        check("t15 %s: maker_pct is null or [low, high], 0 < low <= high <= 100" % name,
              mp is None or (isinstance(mp, list) and len(mp) == 2 and all(isinstance(v, int) for v in mp) and 0 < mp[0] <= mp[1] <= 100), mp)
        check("t15 %s: maker_pct and sources agree (data needs a source)" % name, (mp is None) == (not row.get("sources")), row)
    check("t15 generic has a maker range", (d.get("generic") or {}).get("maker_pct") is not None)
    want = {"PLA": [55, 67], "PETG": [33, 58], "ASA": [29, 35]}           # research 4.1; [C2] checked by the head (BUILD Strength line)
    check("t15 PLA, PETG, ASA maker ranges as BUILD says", all((d["types"].get(k) or {}).get("maker_pct") == v for k, v in want.items()),
          {k: (d["types"].get(k) or {}).get("maker_pct") for k in want})
    check("t15 no private file name or local path",
          not re.search(r"private|/Users/|\\\\Users\\\\|Cowork|\.md\b|@[A-Za-z0-9-]+\.[a-z]{2,}", text), re.findall(r"private|/Users/|Cowork", text))
print("%d failed" % len(fails) if fails else "all ok")
sys.exit(1 if fails else 0)
