#!/usr/bin/env python3
"""Build the Kodloki SMP CurseForge modpack and the k8s ConfigMap that serves it.

The pack is a "manifest only" CurseForge zip: it lists project + file IDs and
contains no jars, so it is fine to host publicly. The CurseForge app downloads
the mods itself on import; the server (itzg AUTO_CURSEFORGE) does the same.

Usage (needs the CurseForge API key; never printed):
    set -a; . ~/kodloki/.secrets/curseforge.env; set +a
    python3 pack/build_pack.py            # re-resolves newest NeoForge 1.21.1 files
    python3 pack/build_pack.py --frozen   # rebuild from pack/lock.json without re-resolving

Bump VERSION whenever the mod list or pinned files change, so players can tell
which pack they have.
"""
import base64
import hashlib
import json
import os
import pathlib
import re
import sys
import urllib.request
import zipfile

VERSION = "1.1.0"
NAME = "Kodloki SMP"
MC = "1.21.1"
NEOFORGE_LOADER_TYPE = 6  # CurseForge modLoaderType for NeoForge

# What we chose. Required dependencies are added automatically.
MODS = {
    1696193: "FPVCraft",                 # not redistributable: server copy is manual
    394468: "Sodium",                    # client only
    455508: "Iris Shaders",              # client only
    360438: "Lithium",
    429235: "FerriteCore",
    790626: "ModernFix",
    361579: "spark",
    238222: "Just Enough Items (JEI)",
    324717: "Jade",
    263420: "Xaero's Minimap",
    317780: "Xaero's World Map",
    248787: "AppleSkin",
    60089: "Mouse Tweaks",               # client only
    495267: "Inventory Profiles Next",   # client only
    245755: "Waystones",
    316582: "Corpse",
    328085: "Create",
    508933: "Distant Horizons",          # client only for now (server-side LOD gen is heavy)
    835847: "Controlify",                # client only: controller support
}

# Not installed on the server: client-only mods, and FPVCraft (no API
# downloads; its jar is copied by hand into /data/extra-mods).
SERVER_SKIP = {394468, 455508, 60089, 495267, 679177, 508933, 1696193,
               835847, 667299}  # Controlify + its YACL library

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOCK = ROOT / "pack" / "lock.json"
DIST = ROOT / "pack" / "dist"
WEB = ROOT / "web"
CM_OUT = ROOT / "k8s" / "pack-configmap.yaml"


def api(path):
    req = urllib.request.Request(
        "https://api.curseforge.com/v1/" + path,
        headers={"x-api-key": os.environ["CF_API_KEY"], "Accept": "application/json",
                 "User-Agent": "kodloki-pack-builder/1.0"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)["data"]


def neoforge_version():
    url = "https://maven.neoforged.net/releases/net/neoforged/neoforge/maven-metadata.xml"
    with urllib.request.urlopen(url) as r:
        xml = r.read().decode()
    prefix = "21.1."  # NeoForge line for Minecraft 1.21.1
    vs = [v.split("<")[0] for v in xml.split("<version>")[1:]]
    vs = [v for v in vs if v.startswith(prefix) and v[len(prefix):].isdigit()]
    return max(vs, key=lambda v: int(v[len(prefix):]))


def resolve():
    seen, queue = {}, list(MODS)
    while queue:
        pid = queue.pop(0)
        if pid in seen:
            continue
        files = api(f"mods/{pid}/files?gameVersion={MC}&modLoaderType={NEOFORGE_LOADER_TYPE}&pageSize=20")
        files = [f for f in files if f.get("releaseType") in (1, 2)] or files  # skip alphas
        if not files:
            sys.exit(f"no NeoForge {MC} file for project {pid}")
        f = files[0]
        mod = api(f"mods/{pid}")
        seen[pid] = {"name": mod["name"], "slug": mod["slug"], "fileID": f["id"],
                     "fileName": f["fileName"], "display": f["displayName"],
                     "distributable": bool(mod.get("allowModDistribution")),
                     "dependency": pid not in MODS}
        queue += [d["modId"] for d in f.get("dependencies", []) if d["relationType"] == 3]
    return {"version": VERSION, "minecraft": MC, "neoforge": neoforge_version(),
            "mods": {str(k): v for k, v in seen.items()}}


def build(lock):
    manifest = {
        "minecraft": {"version": lock["minecraft"],
                      "modLoaders": [{"id": "neoforge-" + lock["neoforge"], "primary": True}]},
        "manifestType": "minecraftModpack", "manifestVersion": 1,
        "name": NAME, "version": lock["version"], "author": "kodloki",
        "files": [{"projectID": int(pid), "fileID": m["fileID"], "required": True}
                  for pid, m in lock["mods"].items()],
        "overrides": "overrides",
    }
    DIST.mkdir(exist_ok=True)
    zpath = DIST / f"kodloki-smp-{lock['version']}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        z.writestr("modlist.html", "<ul>" + "".join(
            f"<li>{m['name']} ({m['display']})</li>" for m in lock["mods"].values()) + "</ul>")
        z.writestr("overrides/.keep", "")

    # ConfigMap: the pack zip (served by the web page and read by the server)
    # plus the web page itself, rendered with the current version.
    html = (WEB / "index.html").read_text().replace("{{VERSION}}", lock["version"]).replace(
        "{{MODLIST}}", "\n".join(
            f"          <li>{m['name']}</li>" for m in lock["mods"].values() if not m["dependency"]))
    server_files = ",".join(f"{pid}:{m['fileID']}" for pid, m in lock["mods"].items()
                            if int(pid) not in SERVER_SKIP)
    zb64 = base64.b64encode(zpath.read_bytes()).decode()
    indented_html = "\n".join("    " + line if line else "" for line in html.splitlines())
    CM_OUT.write_text(
        "# GENERATED by pack/build_pack.py: do not edit by hand.\n"
        "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: minecraft-pack\n  namespace: minecraft\n"
        f"  labels:\n    pack-version: \"{lock['version']}\"\n"
        f"data:\n  neoforge-version: \"{lock['neoforge']}\"\n"
        f"  curseforge-files: \"{server_files}\"\n"
        f"  index.html: |\n{indented_html}\n"
        f"binaryData:\n  kodloki-smp.zip: {zb64}\n")
    # Restart the server only when what it runs changes (NeoForge or its mod
    # files), not for client-only pack changes: the pod annotation is a hash.
    digest = hashlib.sha256(f"{lock['neoforge']}|{server_files}".encode()).hexdigest()[:12]
    dep = ROOT / "k8s" / "minecraft.yaml"
    dep.write_text(re.sub(r'kodloki.io/(pack-version|server-mods): "[^"]*"',
                          f'kodloki.io/server-mods: "{digest}"', dep.read_text()))
    print(f"built {zpath.name}: {len(lock['mods'])} mods, NeoForge {lock['neoforge']}")
    manual = [m["name"] for m in lock["mods"].values() if not m["distributable"]]
    if manual:
        print("server needs a manual copy of:", ", ".join(manual))


if __name__ == "__main__":
    if "--frozen" in sys.argv:
        lock = json.loads(LOCK.read_text())
    else:
        lock = resolve()
        LOCK.write_text(json.dumps(lock, indent=2) + "\n")
    build(lock)
