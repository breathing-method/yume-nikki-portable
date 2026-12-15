#!/usr/bin/env python3
"""Static inventory of the game's maps and events, for testing the port.

    python3 scripts/lcf-inventory.py [game_dir]

Exports the database, map tree and maps with lcf2xml into build/inventory/xml/
(never into the game folder: lcf2xml writes next to the working directory),
then writes:

  build/inventory/inventory.json   everything below, for other scripts
  docs/test-inventory.md           maps ranked by risk, random events
  dist/YN_TEST/sweep.txt           one sweep entry per map: map x y dir label

game_dir defaults to dist/YUME_NIKKI.
"""

import collections
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GAME = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, "dist", "YUME_NIKKI")
OUT = os.path.join(ROOT, "build", "inventory")
XML = os.path.join(OUT, "xml")

# Event command codes (liblcf lcf/rpg/eventcommand.h).
CMD = {
    "ShowMessage": 10110, "ControlSwitches": 10210, "ControlVars": 10220,
    "TimerOperation": 10230, "ChangeSystemGraphics": 10680,
    "ChangeScreenTransitions": 10690, "Teleport": 10810,
    "MemorizeLocation": 10820, "RecallToLocation": 10830,
    "ChangeEventLocation": 10860, "TradeEventLocations": 10870,
    "EraseScreen": 11010, "ShowScreen": 11020, "TintScreen": 11030,
    "FlashScreen": 11040, "ShakeScreen": 11050, "PanScreen": 11060,
    "WeatherEffects": 11070, "ShowPicture": 11110, "MovePicture": 11120,
    "ErasePicture": 11130, "ShowBattleAnimation": 11210,
    "PlayerVisibility": 11310, "FlashSprite": 11320, "MoveEvent": 11330,
    "Wait": 11410, "PlayBGM": 11510, "PlaySound": 11550, "PlayMovie": 11560,
    "KeyInputProc": 11610, "ChangeMapTileset": 11710, "ChangePBG": 11720,
    "TileSubstitution": 11750, "OpenSaveMenu": 11910, "OpenMainMenu": 11950,
    "ConditionalBranch": 12010, "CallEvent": 12330, "GameOver": 12420,
    "ReturntoTitleScreen": 12510,
}
NAME = {v: k for k, v in CMD.items()}

# Risk weights: what the PSP port changed or what is costly on the PSP
# (pictures and the UI layer, transitions, screen effects, panoramas, big
# maps). The score only orders the testing; it is not a bug prediction.
RISK = {
    "ShowPicture": 3, "MovePicture": 2, "EraseScreen": 3, "ShowScreen": 3,
    "ChangeScreenTransitions": 3, "TintScreen": 2, "FlashScreen": 2,
    "ShakeScreen": 2, "PanScreen": 3, "WeatherEffects": 3, "ChangePBG": 3,
    "ChangeMapTileset": 2, "TileSubstitution": 2, "KeyInputProc": 1,
    "ChangeSystemGraphics": 2, "ShowBattleAnimation": 2, "PlayMovie": 3,
}

COMPARE = ["==", ">=", "<=", ">", "<", "!="]
TRIGGER = ["action", "touch", "collision", "autorun", "parallel"]
CE_TRIGGER = {3: "autorun", 4: "parallel", 5: "call"}


def jp(s):
    """lcf2xml writes Shift-JIS strings as cp1252 text; undo that."""
    if not s:
        return ""
    raw = bytearray()
    for ch in s:
        try:
            raw += ch.encode("cp1252")
        except UnicodeEncodeError:
            if ord(ch) < 0x100:  # bytes cp1252 leaves undefined (0x81, 0x90, ...)
                raw.append(ord(ch))
            else:
                return s
    try:
        return raw.decode("shift_jis")
    except UnicodeDecodeError:
        return s


def export():
    os.makedirs(XML, exist_ok=True)
    files = ["RPG_RT.ldb", "RPG_RT.lmt"] + sorted(
        f for f in os.listdir(GAME) if f.startswith("Map") and f.endswith(".lmu"))
    for f in files:
        src = os.path.join(GAME, f)
        dst = os.path.join(XML, os.path.splitext(f)[0] + {
            ".ldb": ".edb", ".lmt": ".emt", ".lmu": ".emu"}[os.path.splitext(f)[1]])
        if os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(src):
            continue
        # lcf2xml writes into the working directory.
        subprocess.run(["lcf2xml", src], cwd=XML, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def text(e, tag, default=""):
    c = e.find(tag)
    return c.text if c is not None and c.text is not None else default


def params(cmd):
    p = text(cmd, "parameters").split()
    return [int(x) for x in p]


def scan_commands(cmds, ctx, acc):
    """Counts commands and collects teleports, random rolls and variable tests."""
    branches = {}   # indent -> (ConditionalBranch parameters, in the else part)
    for i, cmd in enumerate(cmds):
        code = int(text(cmd, "code", "0"))
        indent = int(text(cmd, "indent", "0"))
        if code in (CMD["ConditionalBranch"], 22010, 22011):
            if code == CMD["ConditionalBranch"]:
                branches[indent] = (params(cmd), False)
            elif code == 22010 and indent in branches:
                branches[indent] = (branches[indent][0], True)
            else:
                branches.pop(indent, None)
        name = NAME.get(code)
        if name:
            acc["counts"][name] += 1
        p = params(cmd)
        if code == CMD["Teleport"] and len(p) >= 3:
            # Pictures the same event shows after the teleport: they appear
            # on the new map only when the player arrives through this door.
            post_pics = [jp(text(c, "string")) for c in cmds[i + 1:]
                         if int(text(c, "code", "0")) == CMD["ShowPicture"]]
            acc["teleports"].append({"map": p[0], "x": p[1], "y": p[2],
                                     "dir": p[3] if len(p) > 3 else 0,
                                     "indent": indent, "needs": door_needs(branches, indent),
                                     "post_pics": post_pics, **ctx})
        elif code == CMD["ControlVars"] and len(p) >= 7 and p[4] == 3:
            # target: 0 single, 1 range, 2 indirect; operand 3 = random [p5, p6]
            if p[0] in (0, 1):
                for var in range(p[1], (p[2] if p[0] == 1 else p[1]) + 1):
                    acc["rolls"].append({"var": var, "min": min(p[5], p[6]),
                                         "max": max(p[5], p[6]), "op": p[3], **ctx})
        elif code == CMD["ConditionalBranch"] and len(p) >= 5 and p[0] == 1 and p[2] == 0:
            acc["tests"].append({"var": p[1], "value": p[3],
                                 "cmp": COMPARE[p[4]] if p[4] < len(COMPARE) else "?", **ctx})
        elif code == CMD["ConditionalBranch"] and len(p) >= 3 and p[0] == 0:
            acc["switch_tests"].add(p[1])
        elif code == CMD["ControlSwitches"] and len(p) >= 2:
            acc["switch_sets"].add(p[1])


def door_needs(branches, indent):
    """What the branches around a teleport require, as door-sweep tokens:
    sN=0/1 (switch), vN=K (variable equals), fD (player faces D: 0 up,
    1 right, 2 down, 3 left). Conditions it cannot set are left out."""
    needs = []
    for level in sorted(k for k in branches if k < indent):
        p, in_else = branches[level]
        if not p:
            continue
        if p[0] == 0 and len(p) >= 3:                       # switch is ON/OFF
            on = p[2] == 0
            needs.append(f"s{p[1]}={int(on != in_else)}")
        elif p[0] == 1 and len(p) >= 5 and p[2] == 0 and p[4] == 0 and not in_else:
            needs.append(f"v{p[1]}={p[3]}")                  # variable == constant
        elif p[0] == 6 and len(p) >= 3 and p[1] == 10001 and not in_else:
            needs.append(f"f{p[2]}")                         # hero facing
    return needs


def new_acc():
    return {"counts": collections.Counter(), "teleports": [], "rolls": [],
            "tests": [], "switch_tests": set(), "switch_sets": set()}


def scan_map(path, map_id):
    root = ET.parse(path).getroot().find("Map")
    w, h = int(text(root, "width")), int(text(root, "height"))
    info = {
        "id": map_id, "width": w, "height": h,
        "scroll_type": int(text(root, "scroll_type", "0")),
        "parallax": text(root, "parallax_flag") == "T",
        "parallax_name": jp(text(root, "parallax_name")),
        "chipset": int(text(root, "chipset_id", "0")),
    }
    acc = new_acc()
    pages = parallel = autorun = 0
    events = root.findall("./events/Event")
    for ev in events:
        eid = int(ev.get("id"))
        for page in ev.findall("./pages/EventPage"):
            pages += 1
            pid = int(page.get("id"))
            trig = int(text(page, "trigger", "0"))
            parallel += trig == 4
            autorun += trig == 3
            ctx = {"src_map": map_id, "event": eid, "page": pid,
                   "x": None, "y": None}
            ctx = {"src_map": map_id, "event": eid, "page": pid,
                   "ex": int(text(ev, "x", "0")), "ey": int(text(ev, "y", "0"))}
            cond = page.find("./condition/EventPageCondition")
            flags = cond.find("./flags/EventPageCondition_Flags") if cond is not None else None
            if flags is not None and text(flags, "variable") == "T":
                op = int(text(cond, "compare_operator", "1"))
                acc["tests"].append({"var": int(text(cond, "variable_id")),
                                     "value": int(text(cond, "variable_value")),
                                     "cmp": COMPARE[op] if op < len(COMPARE) else ">=",
                                     "page_condition": True, **ctx})
            scan_commands(page.findall("./event_commands/EventCommand"), ctx, acc)
    info.update(events=len(events), pages=pages, parallel=parallel, autorun=autorun)
    return info, acc


def size_class(m):
    if m["width"] <= 20 and m["height"] <= 15:
        return "Small"
    if m["width"] <= 40 and m["height"] <= 30:
        return "Medium"
    return "Large"


def risk(m):
    score = sum(RISK.get(k, 0) * min(v, 10) for k, v in m["counts"].items())
    score += {"Small": 0, "Medium": 5, "Large": 10}[m["size"]]
    score += 5 if m["looping"] else 0
    score += 5 if m["parallax"] else 0
    score += 2 * m["parallel"] + 2 * m["autorun"]
    score += m["events"] // 20
    return score


def main():
    export()
    tree = ET.parse(os.path.join(XML, "RPG_RT.emt")).getroot()
    names, parents = {}, {}
    for mi in tree.iter("MapInfo"):
        mid = int(mi.get("id"))
        names[mid] = jp(text(mi, "name"))
        parents[mid] = int(text(mi, "parent_map", "0"))

    db = ET.parse(os.path.join(XML, "RPG_RT.edb")).getroot()
    var_names = {int(v.get("id")): jp(text(v, "name")) for v in db.iter("Variable")}
    sw_names = {int(v.get("id")): jp(text(v, "name")) for v in db.iter("Switch")}

    maps, accs = {}, {}
    for f in sorted(os.listdir(XML)):
        if f.startswith("Map") and f.endswith(".emu"):
            mid = int(f[3:7])
            info, acc = scan_map(os.path.join(XML, f), mid)
            info["name"] = names.get(mid, "")
            maps[mid], accs[mid] = info, acc

    commons = []
    ce_acc = new_acc()
    for ce in db.iter("CommonEvent"):
        cid = int(ce.get("id"))
        trig = int(text(ce, "trigger", "5"))
        acc = new_acc()
        ctx = {"src_map": 0, "event": cid, "page": 0, "common": True, "ex": 0, "ey": 0}
        scan_commands(ce.findall("./event_commands/EventCommand"), ctx, acc)
        if sum(acc["counts"].values()) == 0:
            continue
        for k in ("teleports", "rolls", "tests"):
            ce_acc[k] += acc[k]
        commons.append({"id": cid, "name": jp(text(ce, "name")),
                        "trigger": CE_TRIGGER.get(trig, str(trig)),
                        "switch": int(text(ce, "switch_id", "0")) if text(ce, "switch_flag") == "T" else 0,
                        "counts": dict(acc["counts"])})

    # Arrivals: every teleport into each map.
    arrivals = collections.defaultdict(list)
    all_teleports = [t for a in accs.values() for t in a["teleports"]] + ce_acc["teleports"]
    for t in all_teleports:
        arrivals[t["map"]].append(t)

    for mid, m in maps.items():
        a = accs[mid]
        m["counts"] = dict(a["counts"])
        m["size"] = size_class(m)
        m["looping"] = m["scroll_type"] != 0
        m["risk"] = risk(m)
        arr = collections.Counter((t["x"], t["y"], t["dir"]) for t in arrivals.get(mid, []))
        m["arrivals"] = [{"x": x, "y": y, "dir": d, "uses": n} for (x, y, d), n in arr.most_common()]
        m["sources"] = sorted({t["src_map"] for t in arrivals.get(mid, [])})

    # Random events: each roll, and every test of the rolled variable.
    tests_by_var = collections.defaultdict(list)
    for a in list(accs.values()) + [ce_acc]:
        for t in a["tests"]:
            tests_by_var[t["var"]].append(t)
    rolls = [r for a in accs.values() for r in a["rolls"]] + ce_acc["rolls"]
    random_vars = {}
    for r in rolls:
        rv = random_vars.setdefault(r["var"], {
            "var": r["var"], "name": var_names.get(r["var"], ""), "rolls": [], "tests": []})
        rv["rolls"].append({k: r[k] for k in ("src_map", "event", "page", "min", "max", "op")}
                           | ({"common": True} if r.get("common") else {}))
    for var, rv in random_vars.items():
        seen = set()
        for t in tests_by_var.get(var, []):
            key = (t["src_map"], t["event"], t["page"], t["value"], t["cmp"], bool(t.get("page_condition")))
            if key in seen:
                continue
            seen.add(key)
            rv["tests"].append({k: t[k] for k in ("src_map", "event", "page", "value", "cmp")}
                               | {"page_condition": bool(t.get("page_condition")),
                                  "common": bool(t.get("common"))})

    inventory = {"maps": [maps[k] for k in sorted(maps)], "common_events": commons,
                 "random_vars": [random_vars[k] for k in sorted(random_vars)]}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "inventory.json"), "w") as f:
        json.dump(inventory, f, ensure_ascii=False, indent=1)

    write_sweep(maps)
    write_doors(maps, all_teleports)
    write_doc(maps, commons, random_vars)
    print(f"maps={len(maps)} common_events={len(commons)} random_vars={len(random_vars)} "
          f"teleports={len(all_teleports)} no_arrival={sum(1 for m in maps.values() if not m['arrivals'])}")


def write_sweep(maps):
    path = os.path.join(ROOT, "dist", "YN_TEST", "sweep.txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("# map x y dir label   (generated by scripts/lcf-inventory.py)\n")
        f.write("# dir: 0 keep, 1 up, 2 right, 3 down, 4 left. label +centre = no teleport arrives here.\n")
        for mid in sorted(maps):
            m = maps[mid]
            label = m["size"] + ("+loop" if m["looping"] else "")
            if m["arrivals"]:
                a = m["arrivals"][0]
                f.write(f"{mid} {a['x']} {a['y']} {a['dir']} {label}\n")
            else:
                f.write(f"{mid} {m['width'] // 2} {m['height'] // 2} 0 {label}+centre\n")


def write_doors(maps, teleports):
    """Door sweep: maps whose door shows pictures after the teleport, entered
    through that door (the test EBOOT runs the door event's page)."""
    path = os.path.join(ROOT, "dist", "YN_TEST", "doors.txt")
    best = {}
    for t in teleports:
        # Map0001 is the developers' test map, Map0002 the new-game intro
        # (which a new game has already played): not doors to replay.
        if not t["post_pics"] or t.get("common") or t["map"] not in maps or t["src_map"] in (1, 2):
            continue
        # Prefer the least nested teleport (fewest conditions in front of it).
        key = (t["indent"], t["src_map"], t["event"], t["page"])
        if t["map"] not in best or key < best[t["map"]][0]:
            best[t["map"]] = (key, t)
    with open(path, "w") as f:
        f.write("# map x y dir label src_map src_event src_page   (generated by scripts/lcf-inventory.py)\n")
        f.write("# Door sweep: the test EBOOT runs the door event that leads to each map.\n")
        f.write("# Then: at=X,Y the door's position on its map (the sweep goes there first), and what\n")
        f.write("# the door's branches need, set first: sN=0/1 switch, vN=K variable, fD facing.\n")
        for mid in sorted(best):
            t = best[mid][1]
            label = f"door{t['src_map']}.{t['event']}+pic"
            needs = " ".join([f"at={t['ex']},{t['ey']}"] + t["needs"])
            f.write(f"{mid} {t['x']} {t['y']} {t['dir']} {label} {t['src_map']} {t['event']} {t['page']}"
                    f"{' ' + needs if needs else ''}\n")
    print(f"doors.txt: {len(best)} maps")


def write_doc(maps, commons, random_vars):
    lines = ["# Test inventory", "",
             "Generated by `scripts/lcf-inventory.py` from the game data. It orders",
             "testing: maps first by risk (pictures, transitions, screen effects,",
             "panoramas, map size, parallel events), then the random events to force.",
             "", "## Summary", ""]
    sizes = collections.Counter(m["size"] for m in maps.values())
    lines.append(f"- Maps: {len(maps)} ({', '.join(f'{k} {v}' for k, v in sorted(sizes.items()))}; "
                 f"{sum(1 for m in maps.values() if m['looping'])} of them looping)")
    lines.append(f"- Maps no teleport arrives at: {sum(1 for m in maps.values() if not m['arrivals'])}")
    lines.append(f"- Common events with commands: {len(commons)}")
    lines.append(f"- Randomly rolled variables: {len(random_vars)}")
    total = collections.Counter()
    for m in maps.values():
        total.update(m["counts"])
    for c in commons:
        total.update(c["counts"])
    lines += ["", "Command use across the game:", "",
              "| Command | Uses |", "|---|---|"]
    for k, v in total.most_common():
        lines.append(f"| {k} | {v} |")

    lines += ["", "## Maps by risk", "",
              "| Map | Name | Size | WxH | Risk | Events | Par/Auto | Pictures | Transitions | Screen fx | Panorama | Arrivals |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for m in sorted(maps.values(), key=lambda m: -m["risk"]):
        c = m["counts"]
        pics = c.get("ShowPicture", 0) + c.get("MovePicture", 0)
        trans = c.get("EraseScreen", 0) + c.get("ShowScreen", 0) + c.get("ChangeScreenTransitions", 0)
        fx = sum(c.get(k, 0) for k in ("TintScreen", "FlashScreen", "ShakeScreen", "PanScreen", "WeatherEffects"))
        pano = (m["parallax_name"] or "") + (" +ChangePBG" if c.get("ChangePBG") else "")
        lines.append(f"| {m['id']:04d} | {m['name']} | {m['size']}{' loop' if m['looping'] else ''} | {m['width']}x{m['height']} | {m['risk']} "
                     f"| {m['events']} | {m['parallel']}/{m['autorun']} | {pics} | {trans} | {fx} | {pano} "
                     f"| {len(m['arrivals'])} |")

    lines += ["", "## Random events", "",
              "Each random roll, grouped by the map that rolls it, with the tests of",
              "that variable in the same map (and in common events). A variable rolled",
              "in several maps is a per-room scratch variable, so only same-map tests",
              "count; one rolled in a single place also lists tests elsewhere. The",
              "scenario menu will force each tested value.", "",
              "| Where | Variable | Roll | Tested values (events) |", "|---|---|---|---|"]
    rows = {}
    for var in sorted(random_vars):
        rv = random_vars[var]
        roll_maps = {r["src_map"] for r in rv["rolls"] if not r.get("common")}
        local = len(roll_maps) > 1
        for r in rv["rolls"]:
            if r.get("common"):
                where, sort_key = "common event", (9999, var)
            else:
                name = maps.get(r["src_map"], {}).get("name", "")
                where = f"Map{r['src_map']:04d} {name}"
                sort_key = (r["src_map"], var)
            op = ["=", "+=", "-=", "*=", "/=", "%="][r["op"]] if r["op"] < 6 else "?"
            tests = [t for t in rv["tests"]
                     if t["common"] or not local or t["src_map"] == r["src_map"] or r.get("common")]
            by_where = collections.defaultdict(lambda: (set(), set()))
            for t in tests:
                key = "CE" if t["common"] else (
                    "" if t["src_map"] == r["src_map"] else f"Map{t['src_map']:04d} ")
                by_where[key][0].add((t["cmp"], t["value"]))
                by_where[key][1].add(t["event"])
            parts = []
            for key, (vals, evs) in sorted(by_where.items()):
                v = ", ".join(f"{c}{x}" for c, x in sorted(vals, key=lambda cv: (cv[1], cv[0])))
                e = ",".join(map(str, sorted(evs)[:8])) + ("…" if len(evs) > 8 else "")
                parts.append(f"{key}{v} (ev {e})")
            # Identical rolls in one map (e.g. 30 events) make one row.
            key = sort_key + (r["min"], r["max"], op)
            row = rows.setdefault(key, {"where": where, "events": set(), "text":
                f"| {var:04d} {rv['name']} | `{op} rand({r['min']}..{r['max']})` "
                f"| {'; '.join(parts) if parts else 'not tested'} |"})
            row["events"].add(r["event"])
    for key in sorted(rows):
        row = rows[key]
        evs = sorted(row["events"])
        ev = ",".join(map(str, evs[:6])) + (f"… ({len(evs)})" if len(evs) > 6 else "")
        lines.append(f"| {row['where']} (ev {ev}) {row['text']}")
    with open(os.path.join(ROOT, "docs", "test-inventory.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
