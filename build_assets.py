import json, shutil, re
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import xml.etree.ElementTree as ET
from PIL import Image

SRC_GFX = Path("extracted/gfxdata")
SRC_GAME = Path("extracted/gamedata")
SRC_SFX = Path("extracted/sfxdatahigh")
OUT_GFX = Path("public/gfx")
OUT_SFX = Path("public/sfx")
OUT_DATA = Path("public/data")

for d in (OUT_GFX, OUT_SFX, OUT_DATA):
    d.mkdir(parents=True, exist_ok=True)

def read_xml(path: Path):
    if not path.exists():
        return None
    raw = path.read_bytes()
    for enc in ("utf-16", "utf-8-sig", "utf-8", "cp1251", "latin1"):
        try:
            text = raw.decode(enc)
            text = re.sub(r'^[^<]+', '', text)
            return ET.fromstring(text)
        except Exception:
            continue
    return None

def convert_tga(tga_path: Path):
    rel = tga_path.relative_to(SRC_GFX).with_suffix(".webp")
    dst = OUT_GFX / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        with Image.open(tga_path) as im:
            im.save(dst, "WEBP", quality=90, method=4)
    return str(rel).replace("\\", "/")

def parse_pair(s):
    if not s or "/" not in s:
        return [0, 0]
    a, b = s.split("/", 1)
    return [int(a), int(b)]

def parse_gfxdata(xml_path: Path):
    root = read_xml(xml_path)
    res = {}
    if root is None:
        return res
    for obj in root.findall(".//object"):
        name = obj.attrib.get("name", "")
        files = []
        for f in obj.findall(".//file"):
            img = f.attrib.get("image", "").replace("\\", "/")
            if img.lower().endswith(".tga"):
                img = img[:-4] + ".webp"
            files.append({"image": img, "offset": parse_pair(f.attrib.get("offset", "0/0"))})
        res[name] = files
    return res

def parse_anims(xml_path: Path):
    root = read_xml(xml_path)
    res = {}
    if root is None:
        return res
    for obj in root.findall(".//object"):
        name = obj.attrib.get("name", "")
        reg = obj.find("region")
        region = {"pos": parse_pair(reg.attrib.get("position", "0/0")), "size": parse_pair(reg.attrib.get("size", "0/0"))} if reg is not None else None
        anims = {}
        for anim in obj.findall("animation"):
            aname = anim.attrib.get("name", "")
            frames = []
            for fr in anim.findall("frame"):
                g = fr.attrib.get("gfx", "").replace("\\", "/")
                if g.lower().endswith(".tga"):
                    g = g[:-4] + ".webp"
                frames.append(g)
            anims[aname] = {"type": anim.attrib.get("type", "loop"), "frames": frames}
        res[name] = {"region": region, "anims": anims}
    return res

def parse_strings(xml_path: Path):
    root = read_xml(xml_path)
    res = {}
    if root is None:
        return res
    for st in root.findall(".//string"):
        key = f"{st.attrib.get('name', '')}:{st.attrib.get('category', '')}"
        res[key] = st.attrib.get("text", "")
    return res

def parse_level_dir(lvl_dir: Path):
    data = {
        "id": lvl_dir.name, "gfx": parse_gfxdata(lvl_dir / "gfxdata.xml"),
        "anims": parse_anims(lvl_dir / "anims.xml"), "strings": parse_strings(lvl_dir / "strings.xml"),
        "rooms": [], "house_objects": [], "objects": {}, "actors": {},
        "inventory": [], "combinations": [], "triggers": [], "quotas": {}
    }
    lvl_root = read_xml(lvl_dir / "level.xml")
    if lvl_root is not None:
        data["size"] = parse_pair(lvl_root.attrib.get("size", "1428/796"))
        data["angrytime"] = int(lvl_root.attrib.get("angrytime", "280"))
        for obj in lvl_root.findall("object"):
            data["house_objects"].append({"name": obj.attrib.get("name", ""), "layer": int(obj.attrib.get("layer", "0")), "position": parse_pair(obj.attrib.get("position", "0/0")), "visible": obj.attrib.get("visible", "true") == "true"})
        for rm in lvl_root.findall("room"):
            data["rooms"].append({
                "name": rm.attrib.get("name", ""), "offset": parse_pair(rm.attrib.get("offset", "0/0")),
                "path1": parse_pair(rm.attrib.get("path1", "0/0")), "path2": parse_pair(rm.attrib.get("path2", "0/0")),
                "floors": [{"offset": parse_pair(fl.attrib.get("offset", "0/0")), "size": parse_pair(fl.attrib.get("size", "0/0")), "wall": fl.attrib.get("wall", "false") == "true", "hotspot": parse_pair(fl.attrib.get("hotspot", "0/0")) if "hotspot" in fl.attrib else None} for fl in rm.findall("floor")],
                "objects": [{"name": ob.attrib.get("name", ""), "layer": int(ob.attrib.get("layer", "1")), "position": parse_pair(ob.attrib.get("position", "0/0")), "visible": ob.attrib.get("visible", "true") == "true"} for ob in rm.findall("object")],
                "doors": [{"name": dr.attrib.get("name", ""), "layer": int(dr.attrib.get("layer", "1")), "position": parse_pair(dr.attrib.get("position", "0/0")), "visible": dr.attrib.get("visible", "true") == "true"} for dr in rm.findall("door")],
                "neighbors": [{"name": nb.attrib.get("name", ""), "costs": int(nb.attrib.get("costs", "1000")), "doorin": nb.attrib.get("doorin", ""), "doorout": nb.attrib.get("doorout", "")} for nb in rm.findall("neighbor")],
                "actors": [{"name": ac.attrib.get("name", ""), "layer": int(ac.attrib.get("layer", "3")), "position": parse_pair(ac.attrib.get("position", "0/0"))} for ac in rm.findall("actor")]
            })
    obj_root = read_xml(lvl_dir / "objects.xml")
    if obj_root is not None:
        for inv in obj_root.findall("inventar"):
            imgs = {}
            for im in inv.findall("image"):
                g = im.attrib.get("gfx", "").replace("\\", "/")
                if g.lower().endswith(".tga"):
                    g = g[:-4] + ".webp"
                imgs[im.attrib.get("name", "std")] = g
            data["inventory"].append({"name": inv.attrib.get("name", ""), "images": imgs})
        for tag in ("object", "door", "actor"):
            for el in obj_root.findall(tag):
                oname = el.attrib.get("name", "")
                std = el.find("stdaction")
                entry = {
                    "kind": tag, "gfx": el.attrib.get("gfx", oname),
                    "hotspot": [{"name": h.attrib.get("name", ""), "offset": parse_pair(h.attrib.get("offset", "0/0"))} for h in el.findall("hotspot")],
                    "stdaction": std.attrib.get("name", "") if std is not None else "",
                    "actions": [dict(a.attrib) for a in el.findall("action")],
                    "flags": [f.attrib.get("name", "") for f in el.findall("flag")]
                }
                if tag == "actor":
                    data["actors"][oname] = entry
                else:
                    data["objects"][oname] = entry
    comb_root = read_xml(lvl_dir / "combine.xml")
    if comb_root is not None:
        for cb in comb_root.findall("combination"):
            data["combinations"].append({"result": cb.attrib.get("name", ""), "trick": cb.attrib.get("trick", "false") == "true", "wrong": cb.attrib.get("wrong", "false") == "true", "layer": int(cb.attrib.get("layer", "1")), "ingredients": [{"name": i.attrib.get("name", ""), "remove": i.attrib.get("remove", "true") == "true"} for i in cb.findall("ingredient")]})
    trig_root = read_xml(lvl_dir / "trigger.xml")
    if trig_root is not None:
        for ac in trig_root.findall("actor"):
            aname = ac.attrib.get("name", "")
            for bh in ac.findall("behavior"):
                data["triggers"].append({"actor": aname, "behavior": bh.attrib.get("name", ""), "triggers": [dict(t.attrib) for t in bh.findall("trigger")]})
    trk_root = read_xml(lvl_dir / "tricks.xml")
    if trk_root is not None:
        tk = trk_root.find(".//trick")
        if tk is not None:
            data["quotas"] = {k: int(v) for k, v in tk.attrib.items() if k.startswith("quota")}
    return data

if __name__ == "__main__":
    tgas = list(SRC_GFX.rglob("*.tga"))
    print(f"Converting {len(tgas)} TGA images to WebP...")
    with ProcessPoolExecutor() as ex:
        list(ex.map(convert_tga, tgas))
    sfx_files = [p for p in SRC_SFX.rglob("*") if p.is_file()]
    print(f"Copying {len(sfx_files)} audio files...")
    for sf in sfx_files:
        rel = sf.relative_to(SRC_SFX)
        dst = OUT_SFX / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists():
            shutil.copy2(sf, dst)
    ld_root = read_xml(SRC_GAME / "leveldata.xml")
    campaign = []
    if ld_root is not None:
        for st in ld_root.findall("set"):
            campaign.append({"id": st.attrib.get("name", ""), "nextset": st.attrib.get("nextset", ""), "levels": [{"id": lv.attrib.get("name", ""), "minquota": int(lv.attrib.get("minquota", "50")), "time": int(lv.attrib.get("time", "0"))} for lv in st.findall("level")]})
    (OUT_DATA / "campaign.json").write_text(json.dumps(campaign, ensure_ascii=False, indent=2))
    for d in sorted(SRC_GAME.iterdir()):
        if d.is_dir() and d.name != "dialogs":
            (OUT_DATA / f"{d.name}.json").write_text(json.dumps(parse_level_dir(d), ensure_ascii=False))
    print("DONE!")
