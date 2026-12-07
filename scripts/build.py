#!/usr/bin/env python3
"""iptv-playlists build tool.

data/channels.json is the single source of truth; every .m3u in this repo is generated
from it. Channels are verified before they are stored and re-verified on demand, so the
playlists do not silently rot.

Usage:
  build.py add    --country my --name "TV3" --url URL [--genre general] [--logo URL] [--referer URL]
  build.py remove --url URL
  build.py verify [--country my] [--genre news]
  build.py build                       # rewrite all .m3u from data/channels.json
  build.py list
"""
import argparse, json, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data", "channels.json")
UA = "Mozilla/5.0 (Linux; Android 10) Chrome/125 Mobile Safari/537.36"
TIMEOUT = 12

COUNTRY_NAMES = {
    "my": "Malaysia", "sg": "Singapore", "id": "Indonesia", "th": "Thailand",
    "bn": "Brunei", "vn": "Vietnam", "ph": "Philippines",
}
GENRES = ["news", "movies", "sports", "kids", "documentary", "music"]


# ---------------------------------------------------------------- verification
def _curl(url, referer="", ua="", rng=""):
    cmd = ["curl", "-s", "-m", str(TIMEOUT), "-L", "-A", ua or UA,
           "-w", "\n%{http_code}", "-o", "-"]
    if referer:
        cmd += ["-e", referer]
    if rng:
        cmd += ["-H", f"Range: {rng}"]
    cmd.append(url)
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT + 5)
        body = r.stdout.decode("utf-8", "replace")
        parts = body.rsplit("\n", 1)
        code = parts[-1].strip() if len(parts) > 1 else "000"
        return code, (parts[0] if len(parts) > 1 else "")
    except Exception:
        return "000", ""


def verify_channel(ch):
    """Return (ok, reason). Probes manifest and, for HLS, one variant's first segment."""
    url, ref, ua = ch["url"], ch.get("referer", ""), ch.get("user_agent", "")
    code, body = _curl(url, ref, ua)
    if code not in ("200", "206"):
        return False, f"http={code}"

    low = body.lower()
    if "widevine" in low or "sample-aes" in low:
        return False, "DRM protected"

    is_hls = url.split("?")[0].endswith(".m3u8") or "#EXTM3U" in body
    if not is_hls:
        if url.split("?")[0].endswith(".mpd") or "<MPD" in body:
            return True, "live (mpd)"
        return (len(body) > 0), ("live (direct)" if body else "empty")

    variant = None
    for ln in body.splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            variant = ln if ln.startswith("http") else url.rsplit("/", 1)[0] + "/" + ln
            break
    if not variant:
        return True, "live (manifest only)"

    c2, b2 = _curl(variant, ref, ua)
    if c2 not in ("200", "206"):
        return False, f"variant http={c2}"

    seg = None
    for ln in b2.splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            seg = ln if ln.startswith("http") else variant.rsplit("/", 1)[0] + "/" + ln
            break
    if seg:
        c3, _ = _curl(seg, ref, ua, rng="bytes=0-2048")
        if c3 in ("200", "206"):
            return True, "live (segment ok)"
        return False, f"segment http={c3}"
    return True, "live (variant only)"


# ---------------------------------------------------------------- store
def load():
    if not os.path.isfile(DATA):
        return {"updated": "", "channels": []}
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)


def save(db):
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    with open(DATA, "w", encoding="utf-8") as f:
        json.dump(db, f, indent=1, ensure_ascii=False)
    print(f"saved {len(db['channels'])} channels to {DATA}")


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-") or "other"


# ---------------------------------------------------------------- commands
def cmd_add(a):
    db = load()
    ch = {"name": a.name, "url": a.url, "country": a.country.lower(),
          "genre": slug(a.genre or "general"), "logo": a.logo or "", "referer": a.referer or ""}
    print(f"verifying {a.name} ...", end=" ", flush=True)
    ok, why = verify_channel(ch)
    print(why)
    if not ok:
        print("REFUSED: the stream is not live, so it was not stored.")
        return 1
    existing = [c for c in db["channels"] if c["url"] == a.url]
    if existing:
        existing[0].update(ch)
        print("updated existing entry")
    else:
        db["channels"].append(ch)
        print("added")
    save(db)
    cmd_build(None)
    return 0


def cmd_remove(a):
    db = load()
    before = len(db["channels"])
    db["channels"] = [c for c in db["channels"] if c["url"] != a.url]
    removed = before - len(db["channels"])
    if not removed:
        print("no channel with that URL")
        return 1
    print(f"removed {removed}")
    save(db)
    cmd_build(None)
    return 0


def cmd_verify(a):
    db = load()
    chans = db["channels"]
    if a.country:
        chans = [c for c in chans if c["country"] == a.country.lower()]
    if a.genre:
        chans = [c for c in chans if c["genre"] == slug(a.genre)]
    if not chans:
        print("no channels matched")
        return 1
    print(f"verifying {len(chans)} channels ...")
    with ThreadPoolExecutor(max_workers=24) as ex:
        results = list(ex.map(verify_channel, chans))
    dead = set()
    for c, (ok, why) in zip(chans, results):
        if not ok:
            dead.add(c["url"])
            print(f"  DEAD  {c['name']}  ({why})")
    db["channels"] = [c for c in db["channels"] if c["url"] not in dead]
    print(f"\n{len(results) - len(dead)} live, {len(dead)} dropped")
    save(db)
    cmd_build(None)
    return 0


def _write(path, items, title):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    seen = set()
    with open(path, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n# " + title + "\n")
        f.write("# Generated by scripts/build.py - do not edit by hand.\n")
        for it in items:
            if it["url"] in seen:
                continue
            seen.add(it["url"])
            f.write(f'#EXTINF:-1 tvg-id="{it.get("tvg_id","")}" tvg-logo="{it.get("logo","")}" '
                    f'group-title="{it.get("genre","")}",{it["name"]}\n')
            if it.get("referer"):
                f.write(f'#EXTVLCOPT:http-referrer={it["referer"]}\n')
            if it.get("user_agent"):
                f.write(f'#EXTVLCOPT:http-user-agent={it["user_agent"]}\n')
            f.write(it["url"] + "\n")
    return path


def cmd_build(_):
    db = load()
    chans = db["channels"]
    n = 0
    by_country, by_genre = {}, {}
    for c in chans:
        by_country.setdefault(c["country"], []).append(c)
        by_genre.setdefault(c["genre"], []).append(c)

    for code, items in by_country.items():
        cname = COUNTRY_NAMES.get(code, code.upper())
        _write(os.path.join(ROOT, "countries", code, "all.m3u"), items, f"{cname} - all channels")
        groups = {}
        for it in items:
            groups.setdefault(it["genre"], []).append(it)
        for g, gi in groups.items():
            _write(os.path.join(ROOT, "countries", code, f"{g}.m3u"), gi, f"{cname} - {g}")
        n += 1

    _write(os.path.join(ROOT, "countries", "all-countries.m3u"), chans, "All countries")

    for g in sorted(by_genre):
        _write(os.path.join(ROOT, "genres", f"{g}.m3u"), by_genre[g], f"{g.title()} - all channels")
    _write(os.path.join(ROOT, "genres", "all-genres.m3u"), chans, "All genres")
    _write(os.path.join(ROOT, "all.m3u"), chans, "Everything")

    print(f"rebuilt playlists: {len(chans)} channels, {len(by_country)} countries, {len(by_genre)} genres")
    return 0


def cmd_list(_):
    db = load()
    for c in sorted(db["channels"], key=lambda x: (x["country"], x["genre"], x["name"])):
        print(f'  {c["country"]:3} {c["genre"]:14} {c["name"]}')
    print(f"\n{len(db['channels'])} channels")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("add"); a.add_argument("--country", required=True)
    a.add_argument("--name", required=True); a.add_argument("--url", required=True)
    a.add_argument("--genre", default="general"); a.add_argument("--logo", default="")
    a.add_argument("--referer", default=""); a.set_defaults(fn=cmd_add)

    r = sub.add_parser("remove"); r.add_argument("--url", required=True); r.set_defaults(fn=cmd_remove)

    v = sub.add_parser("verify"); v.add_argument("--country"); v.add_argument("--genre")
    v.set_defaults(fn=cmd_verify)

    sub.add_parser("build").set_defaults(fn=cmd_build)
    sub.add_parser("list").set_defaults(fn=cmd_list)

    args = p.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
