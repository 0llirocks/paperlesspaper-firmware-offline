"""Checks the Immich support of the firmware against a real Immich server, without a device.

The HTTP requests are made here exactly as loadImageFromImmich() in src/main.cpp makes them (same
paths, headers, bodies, order and fallbacks). Every step without network (request bodies, reading
the answers, drawing the album, choosing the picture) runs the firmware's own code from
src/immich.cpp, built for the Mac as immich_cli.

Settings in .immich.env in the repository root (not .env: set_env.py compiles every line of .env
into the firmware):
    IMMICH_URL=http://192.168.1.10:2283
    IMMICH_API_KEY=...
    IMMICH_ALBUM_IDS=<uuid>,<uuid>

Run from the repository root:  .venv/bin/python .claude-local/tools/immich_check/immich_check.py
Only reads from the server. Downloaded previews land in .claude-local/tools/immich_check/out/.
"""

import json
import os
import random
import ssl
import subprocess
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
BUILD = os.path.join(HERE, "build")
OUT = os.path.join(HERE, "out")
CLI = os.path.join(BUILD, "immich_cli")

MAX_JSON_SIZE = 24576  # Immich::MAX_JSON_SIZE
MAX_DOWNLOAD_SIZE = 0x600000  # main.cpp, less if the flash is fuller
# The display as the viewer sees it (IMG_WIDTH x IMG_HEIGHT, turned: swapped)
VIEWS = [("7,3\" wie gebaut", 800, 480), ("7,3\" gedreht", 480, 800), ("13,3\" wie gebaut", 1200, 1600), ("13,3\" gedreht", 1600, 1200)]

results = []  # (level, text)


def report(level, text):
    results.append((level, text))
    print(f"[{level}] {text}")


def build_cli():
    os.makedirs(BUILD, exist_ok=True)
    json_src = os.path.join(REPO, ".pio", "libdeps", "native", "ArduinoJson", "src")
    if not os.path.isdir(json_src):
        sys.exit("ArduinoJson fehlt: erst `.venv/bin/pio test -e native` ausführen.")
    cmd = ["clang++", "-std=gnu++17", "-O1", "-Wall", "-I", os.path.join(REPO, "src"), "-I", json_src,
           os.path.join(REPO, "src", "immich.cpp"), os.path.join(HERE, "immich_cli.cpp"), "-o", CLI]
    subprocess.run(cmd, check=True)


def cli(*args):
    r = subprocess.run([CLI, *map(str, args)], capture_output=True, text=True)
    return r.returncode, r.stdout.strip()


def load_settings():
    path = os.path.join(REPO, ".immich.env")
    if not os.path.isfile(path):
        sys.exit(f"{path} fehlt (IMMICH_URL, IMMICH_API_KEY, IMMICH_ALBUM_IDS).")
    values = {}
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            values[k.strip()] = v.strip().strip('"').strip("'")
    missing = [k for k in ("IMMICH_URL", "IMMICH_API_KEY", "IMMICH_ALBUM_IDS") if not values.get(k)]
    if missing:
        sys.exit(f"In .immich.env fehlt: {', '.join(missing)}")
    return values


# The firmware does not check certificates (WiFiClientSecure::setInsecure)
INSECURE = ssl.create_default_context()
INSECURE.check_hostname = False
INSECURE.verify_mode = ssl.CERT_NONE


def request(method, url, key, body=None, accept="application/json", limit=None):
    """(status, headers, bytes). status < 0: no answer."""
    headers = {"x-api-key": key, "Accept": accept}
    data = None
    if body is not None:
        data = body.encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10, context=INSECURE) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:  # noqa: BLE001
        print(f"      keine Antwort: {e}")
        return -1, {}, b""


def status_text(code):
    return {401: "API-Key ungültig", 403: "dem API-Key fehlt ein Recht (asset.read, asset.view, asset.statistics)",
            400: "Anfrage abgelehnt (Album-ID ungültig oder Suchform unbekannt)", -1: "keine Antwort"}.get(code, f"HTTP {code}")


def save_answer(name, data):
    path = os.path.join(OUT, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def post_json(base, path, body, key, what):
    code, _, data = request("POST", base + path, key, body)
    size = len(data)
    if code == 200 and size > MAX_JSON_SIZE:
        report("FEHLER", f"{what}: Antwort {size} Bytes, die Firmware liest höchstens {MAX_JSON_SIZE}")
    return code, data


def legacy_search(base, albums, key, optional=False):
    """immichLegacySearch(): album drawn by its number of pictures. optional: only a check of the
    fallback, a missing permission (asset.statistics) is no error."""
    album = 0
    if len(albums) > 1:
        counts = []
        for a in albums:
            code, data = post_json(base, "/api/search/statistics", cli("body-stats", a)[1], key, "Statistik")
            rc, total = cli("stats", save_answer(f"stats_{a}.json", data)) if code == 200 else (1, "")
            if code != 200 or rc != 0:
                report("INFO" if optional else "FEHLER", f"Bilder zählen in Album {a}: {status_text(code)}" + (" (nur für Immich vor 3.2 nötig)" if optional else ""))
                counts = []
                break
            counts.append(int(total))
        if counts:
            print(f"      Bilder je Album: {dict(zip(albums, counts))}")
            if sum(counts) == 0:
                report("FEHLER", "Die Alben enthalten keine Bilder")
                return 200, b"[]"
            album = int(cli("pick", random.getrandbits(64), *counts)[1])
        else:
            album = random.randrange(len(albums))
    print(f"      Album {album + 1} von {len(albums)}: {albums[album]}")
    return post_json(base, "/api/search/random", cli("body-legacy-random", albums[album])[1], key, "Zufallssuche (alt)")


def jpeg_info(data):
    """(kind, width, height) of a JPEG; kind 'baseline' or 'progressiv'."""
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            i += 1 if marker == 0xFF else 2
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h = int.from_bytes(data[i + 5:i + 7], "big")
            w = int.from_bytes(data[i + 7:i + 9], "big")
            return ("progressiv" if marker in (0xC2, 0xC6, 0xCA, 0xCE) else "baseline"), w, h
        i += 2 + length
    return None


def choose(answer_file, last, w, h):
    rc, out = cli("choose", answer_file, last or "-", w, h)
    if rc != 0:
        return None, []
    lines = out.splitlines()
    chosen = int(lines[0].split()[1])
    assets = [(p[1], int(p[2]), int(p[3]), p[4] == "1") for p in (l.split() for l in lines[1:])]
    return chosen, assets


def main():
    os.makedirs(OUT, exist_ok=True)
    build_cli()
    s = load_settings()
    key = s["IMMICH_API_KEY"]
    rc, joined = cli("albums", s["IMMICH_ALBUM_IDS"])
    if rc != 0:
        sys.exit("IMMICH_ALBUM_IDS: die Firmware würde diese Album-Liste ablehnen.")
    albums = joined.split(",")
    base = cli("base", s["IMMICH_URL"])[1]
    print(f"Server {base}, {len(albums)} Album/Alben: {joined}\n")

    # 0. Server version (only for the report)
    code, _, data = request("GET", base + "/api/server/version", key)
    if code == 200:
        v = json.loads(data)
        print(f"Immich-Version {v.get('major')}.{v.get('minor')}.{v.get('patch')}\n")

    # 1. Wrong key: the firmware reports HTTP 401
    print("1. Falscher API-Key")
    code, _ = post_json(base, "/api/search/random", cli("body-random", joined)[1], "kein-gueltiger-key", "Zufallssuche")
    report("OK" if code == 401 else "WARNUNG", f"Falscher Key -> {status_text(code)} (erwartet: HTTP 401)")

    # 2. Search in the shape of Immich 3.2+, fallback to the old search on 400 (as the firmware)
    print("\n2. Zufallssuche wie die Firmware (neue Form, bei HTTP 400 die alte)")
    code, data = post_json(base, "/api/search/random", cli("body-random", joined)[1], key, "Zufallssuche")
    shape = "neu (filter, Immich 3.2+)"
    if code == 400:
        print(f"      neue Form abgelehnt: {data[:200]!r}")
        shape = "alt (vor Immich 3.2)"
        code, data = legacy_search(base, albums, key)
    if code != 200:
        report("FEHLER", f"Zufallssuche: {status_text(code)}: {data[:300]!r}")
        return 1
    answer = save_answer("random.json", data)
    report("OK", f"Zufallssuche ({shape}): {len(data)} Bytes, Grenze der Firmware {MAX_JSON_SIZE}")

    # 3. The old search as well (only used by servers before 3.2; checked once so both paths ran)
    print("\n3. Alte Suchform zusätzlich (Rückfallpfad)")
    lcode, ldata = legacy_search(base, albums, key, optional=True)
    if lcode == 200:
        rc, _ = cli("choose", save_answer("random_legacy.json", ldata), "-", 800, 480)
        report("OK" if rc == 0 else "FEHLER", f"Alte Suchform: {len(ldata)} Bytes, {'lesbar' if rc == 0 else 'nicht lesbar'}")
    else:
        report("INFO", f"Alte Suchform: {status_text(lcode)} (unwichtig, wenn die neue Form geht)")

    # 4. Choice of the picture for every display and way of hanging
    print("\n4. Bildauswahl je Display (Code der Firmware: parseAssets, chooseAsset)")
    chosen, assets = choose(answer, "", 800, 480)
    if chosen is None:
        report("FEHLER", "Antwort der Zufallssuche nicht lesbar (parseAssets)")
        return 1
    if not assets:
        report("FEHLER", "Die Alben enthalten keine Bilder")
        return 1
    unknown = sum(1 for a in assets if a[1] == 0 or a[2] == 0)
    report("OK" if unknown == 0 else "WARNUNG", f"{len(assets)} Zufallsbilder gelesen, {unknown} ohne Größe (Immich hat sie noch nicht ausgewertet)")
    for name, w, h in VIEWS:
        c, a = choose(answer, "", w, h)
        fits = sum(1 for x in a if x[3])
        pick = a[c]
        print(f"      {name:18} {w}x{h}: {fits}/{len(a)} passen, gewählt {pick[0]} ({pick[1]}x{pick[2]}){'' if pick[3] else ', nur das nächstliegende'}")

    # 5. Several wake-ups in a row: never the same picture twice in a row
    print("\n5. Fünf Aufwach-Vorgänge hintereinander (7,3\" wie gebaut)")
    last, shown, repeat = "", [], False
    for n in range(5):
        code, data = post_json(base, "/api/search/random", cli("body-random", joined)[1], key, "Zufallssuche") if shape.startswith("neu") else legacy_search(base, albums, key)
        if code != 200:
            report("FEHLER", f"Aufwachen {n + 1}: {status_text(code)}")
            break
        c, a = choose(save_answer(f"wake_{n + 1}.json", data), last, 800, 480)
        pick = a[c][0]
        repeat |= pick == last and len(a) > 1
        shown.append(pick)
        last = pick
    report("OK" if not repeat else "FEHLER", f"Gezeigt: {len(set(shown))} verschiedene von {len(shown)}, nie zweimal hintereinander: {not repeat}")

    # 6. Preview download as downloadAndSaveFile() (x-api-key, no ETag)
    print("\n6. Vorschau laden und prüfen")
    for i, pid in enumerate(dict.fromkeys(shown[:3])):
        code, headers, data = request("GET", base + cli("path", pid)[1], key, accept="*/*")
        ctype = headers.get("Content-Type", headers.get("content-type", ""))
        if code != 200:
            report("FEHLER", f"Vorschau {pid}: {status_text(code)}")
            continue
        path = save_answer(f"preview_{i + 1}_{pid}.jpg", data)
        info = jpeg_info(data)
        if "webp" in ctype:
            report("FEHLER", f"Vorschau {pid}: WebP, die Firmware kann nur JPEG (Immich: Administration > Einstellungen > Bild)")
        elif info is None:
            report("FEHLER", f"Vorschau {pid}: kein JPEG ({ctype})")
        else:
            kind, w, h = info
            level = "OK" if kind == "baseline" and len(data) <= MAX_DOWNLOAD_SIZE else "FEHLER" if len(data) > MAX_DOWNLOAD_SIZE else "WARNUNG"
            extra = ", progressives JPEG zeigt die Firmware nur in 1/8 Auflösung" if kind == "progressiv" else ""
            report(level, f"Vorschau {pid}: {ctype}, JPEG {kind}, {w}x{h}, {len(data) // 1024} KB{extra} -> {os.path.relpath(path, REPO)}")

    print("\nZusammenfassung:")
    for level in ("FEHLER", "WARNUNG", "OK"):
        print(f"  {level}: {sum(1 for l, _ in results if l == level)}")
    return 1 if any(l == "FEHLER" for l, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
