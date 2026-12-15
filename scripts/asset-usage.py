#!/usr/bin/env python3
"""Which of the game folder's assets Yume Nikki can actually load.

    python3 scripts/asset-usage.py [game_dir]

Reads the lcf2xml exports in build/inventory/xml/ (scripts/lcf-inventory.py
makes them) and follows every way the game data reaches a file:
  - map data: chipsets, terrain footsteps, panoramas, map-tree BGM;
  - events on maps and common events: every command that names a file,
    including move routes;
  - animations shown with ShowBattleAnimation, with their timing sounds;
  - the System section: graphics, BGM and SE.

Each reference gets a reach:
  game      can happen while playing (map, events, menus, title)
  battle    only in a battle (System2, monsters, battle BGM/SE, ...)
  vehicle   only with a boat/ship/airship
  gameover  only on a game over
  database  only from database entries nothing uses (skills, items, ...)

Some files are loaded by name: the port's own art (Title/title.png,
loadingsplash.png, the tutorial PNGs) and the engine's lookups.

Writes build/inventory/asset-usage.json, docs/asset-inventory.md and the keep
list assets/game-assets.json (what staging and the web installer ship).
"""
from __future__ import annotations

import collections
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
XML = ROOT / "build/inventory/xml"
GAME = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(os.environ.get(
    "GAME_SRC", Path.home() / ".local/share/Steam/steamapps/common/Yume Nikki/yumenikki"))

# EasyRPG's lookup order (filefinder.h): the first extension found wins.
IMG = [".bmp", ".png", ".xyz"]
SOUND_PSP = [".vag", ".wav", ".mp3"]
MUSIC_PSP = [".mp3"]

# Event commands whose string names a file (liblcf eventcommand.h).
CMD_FILE = {
    10130: "FaceSet",    # ChangeFaceGraphic (message face)
    10630: "CharSet",    # ChangeSpriteAssociation
    10640: "FaceSet",    # ChangeActorFace
    10650: "CharSet",    # ChangeVehicleGraphic
    10660: "Music",      # ChangeSystemBGM
    10670: "Sound",      # ChangeSystemSFX
    10680: "System",     # ChangeSystemGraphics
    10710: "Backdrop",   # EnemyEncounter (specified background)
    11110: "Picture",    # ShowPicture
    11510: "Music",      # PlayBGM
    11550: "Sound",      # PlaySound
    11560: "Movie",      # PlayMovie
    11720: "Panorama",   # ChangePBG
}
# Commands whose string is text, not a file.
CMD_TEXT = {10110, 20110, 12410, 22410, 10140, 20140, 20141, 10610, 10620, 12110,
            12120, 10120, 10150, 1008, 1009, 3020}
SHOW_BATTLE_ANIMATION = 11210
CHANGE_MAP_TILESET = 11710
ENEMY_ENCOUNTER = 10710
SHOP_INN = 10730
GAME_OVER = 12420
CHANGE_PARTY = 10330
MOVE_GRAPHIC, MOVE_SOUND = 34, 35


def text(el, tag, default=""):
    c = el.find(tag)
    return (c.text or "").strip() if c is not None and c.text else default


def sound_name(el):
    """The name of a <x><Sound|Music><name> element, or ''."""
    if el is None:
        return ""
    n = el.find("./*/name")
    name = (n.text or "").strip() if n is not None else ""
    return "" if name in ("", "(OFF)") else name


class Refs:
    def __init__(self):
        self.refs = collections.defaultdict(lambda: collections.defaultdict(set))
        self.counts = collections.Counter()
        self.unknown_strings = collections.Counter()

    def add(self, folder, name, reach, where):
        if name and name != "(OFF)":
            self.refs[folder][name.lower()].add((reach, where))


def commands(container):
    for c in container.iter("EventCommand"):
        params = [int(p) for p in text(c, "parameters").split()] if text(c, "parameters") else []
        yield int(text(c, "code")), (c.find("string").text or "") if c.find("string") is not None else "", params


def scan_events(refs, root, reach, where, found):
    """Commands and move routes under root."""
    for code, string, params in commands(root):
        found["codes"][code] += 1
        if code in CMD_FILE and string:
            r = "battle" if code == ENEMY_ENCOUNTER else reach
            refs.add(CMD_FILE[code], string, r, f"{where} cmd {code}")
        elif string and code not in CMD_TEXT:
            refs.unknown_strings[(code, string[:40])] += 1
        if code == SHOW_BATTLE_ANIMATION and params:
            found["animations"][params[0]].add(where)
        if code == CHANGE_MAP_TILESET and params:
            found["chipsets"][params[0]].add(where)
        if code == CHANGE_PARTY and len(params) >= 3 and params[0] == 0:
            found["party"].add(params[2] if params[1] == 0 else -1)
    for m in root.iter("MoveCommand"):
        cid = int(text(m, "command_id", "0"))
        s = text(m, "parameter_string")
        if cid == MOVE_GRAPHIC and s:
            refs.add("CharSet", s, reach, f"{where} move route")
        elif cid == MOVE_SOUND and s:
            refs.add("Sound", s, reach, f"{where} move route")


def main() -> int:
    if not (XML / "RPG_RT.edb").exists():
        print("run scripts/lcf-inventory.py first (it exports build/inventory/xml)", file=sys.stderr)
        return 1
    refs = Refs()
    found = {"codes": collections.Counter(),
             "animations": collections.defaultdict(set),
             "chipsets": collections.defaultdict(set),
             "party": set()}
    db = ET.parse(XML / "RPG_RT.edb").getroot()[0]
    tree = ET.parse(XML / "RPG_RT.emt").getroot()[0]

    # Map tree: BGM, battle backgrounds, random encounters, vehicles.
    encounters = []
    for m in tree.find("maps"):
        mid = int(m.get("id"))
        if text(m, "music_type") == "2":
            refs.add("Music", sound_name(m.find("music")), "game", f"map tree {mid:04d}")
        if text(m, "background_type") == "2":
            refs.add("Backdrop", text(m, "background_name"), "battle", f"map tree {mid:04d}")
        if m.find("encounters") is not None and len(m.find("encounters")):
            encounters.append(mid)
    start = tree.find("start/Start")
    vehicles_start = [v for v in ("boat", "ship", "airship") if text(start, f"{v}_map_id", "0") != "0"]

    # Maps.
    for path in sorted(XML.glob("Map*.emu")):
        where = path.stem
        m = ET.parse(path).getroot()[0]
        found["chipsets"][int(text(m, "chipset_id", "0"))].add(where)
        if text(m, "parallax_flag") == "T" or text(m, "parallax_name"):
            refs.add("Panorama", text(m, "parallax_name"), "game", f"{where} panorama")
        for page in m.iter("EventPage"):
            refs.add("CharSet", text(page, "character_name"), "game", f"{where} event graphic")
        scan_events(refs, m, "game", where, found)

    for ce in db.find("commonevents"):
        scan_events(refs, ce, "game", f"common event {int(ce.get('id'))}", found)
    for troop in db.find("troops"):
        scan_events(refs, troop, "battle", f"troop {int(troop.get('id'))}", found)

    # Chipsets the maps use, and the footsteps of their terrains.
    chipsets = {int(c.get("id")): c for c in db.find("chipsets")}
    terrains = {int(t.get("id")): t for t in db.find("terrains")}
    used_terrains = set()
    for cid, c in chipsets.items():
        reach = "game" if cid in found["chipsets"] else "database"
        refs.add("ChipSet", text(c, "chipset_name"), reach, f"chipset {cid}")
        if reach == "game":
            used_terrains |= {int(x) for x in text(c, "terrain_data").split()}
    for tid, t in terrains.items():
        reach = "game" if tid in used_terrains else "database"
        refs.add("Sound", sound_name(t.find("footstep")), reach, f"terrain {tid} footstep")
        for tag in ("background_name", "background_a_name", "background_b_name"):
            refs.add("Backdrop", text(t, tag), "battle", f"terrain {tid}")

    # Animations: shown on maps, or only from battle/database entries.
    for a in db.find("animations"):
        aid = int(a.get("id"))
        reach = "game" if aid in found["animations"] else "database"
        folder = "Battle2" if text(a, "large") == "T" else "Battle"
        refs.add(folder, text(a, "animation_name"), reach, f"animation {aid}")
        for timing in a.iter("AnimationTiming"):
            refs.add("Sound", sound_name(timing.find("se")), reach, f"animation {aid} timing")

    # Actors: the starting party (System) and any added by events.
    party = {int(x) for x in text(db.find("system/System"), "party").split()} | found["party"]
    for actor in db.find("actors"):
        aid = int(actor.get("id"))
        reach = "game" if aid in party or -1 in found["party"] else "database"
        refs.add("CharSet", text(actor, "character_name"), reach, f"actor {aid}")
        refs.add("FaceSet", text(actor, "face_name"), reach, f"actor {aid}")

    # Battle-only database entries.
    for e in db.find("enemies"):
        refs.add("Monster", text(e, "battler_name"), "battle", f"enemy {int(e.get('id'))}")
    for b in db.find("battleranimations"):
        for pose in b.iter("BattlerAnimationPose"):
            refs.add("BattleCharSet", text(pose, "battler_name"), "battle", f"battler animation {int(b.get('id'))}")
        for w in b.iter("BattlerAnimationWeapon"):
            refs.add("BattleWeapon", text(w, "weapon_name"), "battle", f"battler animation {int(b.get('id'))}")
    for tag in ("skills", "items"):
        for e in db.find(tag):
            refs.add("Sound", sound_name(e.find("sound_effect")), "database", f"{tag[:-1]} {int(e.get('id'))}")

    # System section.
    s = db.find("system/System")
    battles = bool(encounters) or found["codes"][ENEMY_ENCOUNTER] > 0
    vehicles = bool(vehicles_start) or found["codes"][10650] > 0 or found["codes"][10850] > 0
    gameover = found["codes"][GAME_OVER] > 0 or battles
    refs.add("Title", text(s, "title_name"), "game" if text(s, "show_title") == "T" else "database", "system title")
    refs.add("System", text(s, "system_name"), "game", "system graphic")
    refs.add("System2", text(s, "system2_name"), "battle", "system2 graphic")
    refs.add("GameOver", text(s, "gameover_name"), "gameover", "system gameover")
    refs.add("Frame", text(s, "frame_name"), "game" if text(s, "show_frame") == "T" else "database", "system frame")
    refs.add("Backdrop", text(s, "battletest_background"), "database", "battle test")
    for v in ("boat", "ship", "airship"):
        refs.add("CharSet", text(s, f"{v}_name"), "vehicle", f"system {v}")
        refs.add("Music", sound_name(s.find(f"{v}_music")), "vehicle", f"system {v} music")
    refs.add("Music", sound_name(s.find("title_music")), "game", "system title music")
    refs.add("Music", sound_name(s.find("battle_music")), "battle", "system battle music")
    refs.add("Music", sound_name(s.find("battle_end_music")), "battle", "system victory music")
    refs.add("Music", sound_name(s.find("inn_music")), "game" if found["codes"][SHOP_INN] else "database", "system inn music")
    refs.add("Music", sound_name(s.find("gameover_music")), "gameover", "system game over music")
    for se in ("cursor_se", "decision_se", "cancel_se", "buzzer_se", "item_se"):
        refs.add("Sound", sound_name(s.find(se)), "game", f"system {se}")
    for se in ("battle_se", "escape_se", "enemy_attack_se", "enemy_damaged_se",
               "actor_damaged_se", "dodge_se", "enemy_death_se"):
        refs.add("Sound", sound_name(s.find(se)), "battle", f"system {se}")

    # The port's own files, loaded by name (scene_title, scene_logo, game_pictures).
    for name in ("title", "loadingsplash", "1-howtoplay", "2-dreamworld", "3-dreamdiary"):
        refs.add("Title", name, "game", "PSP port (loaded by name)")

    # ------------------------------------------------------------ files --
    rank = {"game": 0, "battle": 1, "vehicle": 1, "gameover": 1, "database": 2}
    if not battles:
        pass  # reaches stay as recorded; the report says whether battles exist
    folders = sorted(p.name for p in GAME.iterdir() if p.is_dir())
    result = {"battles_possible": battles, "vehicles_possible": vehicles,
              "gameover_possible": gameover, "folders": {}}
    for folder in folders:
        files = sorted(p.name for p in (GAME / folder).iterdir() if p.is_file())
        stems = collections.defaultdict(list)
        for f in files:
            stems[Path(f).stem.lower()].append(f)
        order = SOUND_PSP if folder == "Sound" else MUSIC_PSP if folder == "Music" else IMG
        entries = {}
        for f in files:
            stem, ext = Path(f).stem.lower(), Path(f).suffix.lower()
            r = refs.refs.get(folder, {}).get(stem, set())
            best = min((x[0] for x in r), key=lambda k: rank[k], default="unused")
            # Shadowed: another file with the same name wins the lookup.
            siblings = [Path(x).suffix.lower() for x in stems[stem]]
            first = min((e for e in siblings if e in order), key=order.index, default=None)
            shadowed = folder not in ("Music",) and first is not None and ext in order and ext != first
            entries[f] = {"reach": best, "shadowed_by": first if shadowed else None,
                          "refs": sorted({w for _, w in r})[:6]}
        missing = sorted(n for n in refs.refs.get(folder, {})
                         if n not in stems and folder != "Title")
        result["folders"][folder] = {"files": entries, "missing": missing}
    result["referenced_but_missing"] = {
        f: sorted(n for n in names if not any(Path(x).stem.lower() == n for x in os.listdir(GAME / f)))
        for f, names in refs.refs.items() if (GAME / f).is_dir()}
    result["unknown_command_strings"] = [f"{c}: {s}" for (c, s), n in refs.unknown_strings.most_common(30)]
    result["animations_shown"] = sorted(found["animations"])
    result["chipsets_used"] = sorted(found["chipsets"])
    out = ROOT / "build/inventory/asset-usage.json"
    out.write_text(json.dumps(result, indent=1))
    write_keep_list(result)
    write_report(result)
    print(f"wrote {out}, docs/asset-inventory.md and assets/game-assets.json")
    return 0


def write_keep_list(result):
    """assets/game-assets.json: per asset folder, the names (without
    extension) the game can load. Staging (scripts/prune-assets.py,
    scripts/encode-bgm.py) and the web installer (web/js/install.js) ship
    only these; files in folders not listed are kept as they are."""
    import hashlib
    keep = {}
    for folder, data in result["folders"].items():
        names = {}
        for f, e in data["files"].items():
            if e["reach"] == "game" and not e["shadowed_by"]:
                names.setdefault(Path(f).stem.lower(), Path(f).stem)
        keep[folder] = sorted(names.values(), key=str.lower)
    out = {
        "about": "Generated by scripts/asset-usage.py: the files Yume Nikki can load, by "
                 "folder and name without extension (any case). Everything else in these "
                 "folders is left out of the PSP copy. Do not edit by hand.",
        "game": {"RPG_RT.ldb": hashlib.sha256((GAME / "RPG_RT.ldb").read_bytes()).hexdigest()},
        "folders": keep,
    }
    (ROOT / "assets/game-assets.json").write_text(json.dumps(out, indent="\t") + "\n")


def write_report(result):
    lines = ["# Asset inventory", "",
             "Generated by `scripts/asset-usage.py` from the game data (lcf2xml exports): which",
             "files in each folder Yume Nikki can load. Do not edit by hand.", "",
             f"- Battles possible: **{result['battles_possible']}** (random encounters or EnemyEncounter)",
             f"- Vehicles possible: **{result['vehicles_possible']}**",
             f"- Game over possible: **{result['gameover_possible']}**",
             f"- Animations shown on maps: {', '.join(map(str, result['animations_shown']))}", "",
             "| Folder | Files | game | battle/vehicle/gameover only | database only | unreferenced | shadowed |",
             "|---|---|---|---|---|---|---|"]
    for folder, data in result["folders"].items():
        c = collections.Counter()
        for f, e in data["files"].items():
            c["shadowed" if e["shadowed_by"] else e["reach"]] += 1
        lines.append(f"| {folder} | {len(data['files'])} | {c['game']} | "
                     f"{c['battle'] + c['vehicle'] + c['gameover']} | {c['database']} | {c['unused']} | {c['shadowed']} |")
    lines += ["", "*shadowed*: another file with the same name is found first (PNG before XYZ;",
              "VAG before WAV on the PSP), so this one is never opened.", ""]
    for folder, data in result["folders"].items():
        lines += [f"## {folder}", ""]
        groups = collections.defaultdict(list)
        for f, e in data["files"].items():
            key = f"shadowed by {e['shadowed_by']}" if e["shadowed_by"] else e["reach"]
            groups[key].append(f)
        for key in sorted(groups, key=lambda k: ["game", "battle", "vehicle", "gameover", "database", "unused"].index(k)
                          if k in ("game", "battle", "vehicle", "gameover", "database", "unused") else 9):
            names = groups[key]
            lines.append(f"**{key}** ({len(names)}): " + ", ".join(f"`{n}`" for n in names))
            lines.append("")
        missing = result["referenced_but_missing"].get(folder)
        if missing:
            lines.append(f"Referenced but not in the folder: " + ", ".join(f"`{n}`" for n in missing))
            lines.append("")
    (ROOT / "docs/asset-inventory.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
