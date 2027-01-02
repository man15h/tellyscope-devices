#!/usr/bin/env python3
"""Build the device lists and index.json. Python 3.9+, standard library only.

  tools/build.py sync <cleanyourtv checkout>   rewrite devices/ from its examples/, then index
  tools/build.py index                         rebuild index.json from devices/, match/, lists/ and logos/
  tools/build.py check                         fail if anything is invalid or index.json is stale

The file format is in README.md.
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

SCHEMA = 1
UPSTREAM = "Gathin23/cleanyourtv"
ROOT = Path(__file__).resolve().parent.parent

# Same pattern the app checks before a name goes into a `pm` shell line.
PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")
COMMENTED_PACKAGE = re.compile(r"#\s*(" + PACKAGE.pattern + r")\s*(?:#\s*(.*))?")
ACTIVE_PACKAGE = re.compile(r"(" + PACKAGE.pattern + r")\s*(?:#\s*(.*))?")
# A heading that marks its commented-out packages as load-bearing rather than merely untested.
KEEP_HEADING = re.compile(r"do not disable|don't disable|must stay|^keep\b|^kept on purpose", re.I)
UNCOMMENT = re.compile(r"uncomment", re.I)
MATCH_KEYS = ("manufacturer", "model", "device")
# The app-wide lists in lists/, by the name the index gives them.
LISTS = ("launchers", "labels", "streaming", "protected")
# What protected.json may give as a package's reason: the app's own reasons a list can claim.
PROTECT_REASONS = ("system", "settings", "play_services", "keyboard", "tv_inputs_remote", "setup_wizard", "updates")
# A protected.json warning is one line the app shows as it is.
WARN_MAX = 120
HEX = re.compile(r"#[0-9A-Fa-f]{6}")
# What a launcher in lists/launchers.json may carry. Install details only: a list never asks for an accessibility service.
LAUNCHER_KEYS = {"package", "name", "about", "signers", "max_mb", "releases", "fire_os"}
# A signing certificate's SHA-256, as the app computes it from the APK.
SIGNER = re.compile(r"[0-9a-f]{64}")
# The app downloads a launcher only from its own repo's GitHub releases.
# "." and ".." are not repo names; they would walk the URL out of the repo.
RELEASES = re.compile(r"https://github\.com/[A-Za-z0-9-]+/(?!\.\.?/)[A-Za-z0-9._-]+/releases")
MAX_MB = 256
# The Remote's sheet in dark mode; a service's `dark` fill replaces a colour that sinks into it.
DARK_SHEET = "#161D1D"
LOGO = re.compile(r"[a-z0-9]+")
# What released apps (0.15.1 to 0.18 alpha) need to keep an index row, from DeviceLists.kt at v0.17.0.
LIST_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
DEVICE_FILE = re.compile(r"devices/[A-Za-z0-9][A-Za-z0-9._-]*\.json")
SHA256 = re.compile(r"[0-9a-f]{64}")
INDEX_MAX_BYTES = 2 << 20
INDEX_MAX_DEPTH = 32
# The app's plainText drops these before it checks a name is not empty.
NOT_TEXT = re.compile("[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\u2028\u2029]")
PNG = b"\x89PNG\r\n\x1a\n"
# Logos are drawn at four times their size in dp and have to fit the smallest pill, 72 x 30 dp.
LOGO_MAX = (72 * 4, 30 * 4)
LOGO_BYTES = 64 * 1024

# What a list says its TV reports about itself, read from its header and tv.json (see reports()).
REPORT_KEYS = ("model", "device", "product", "codes", "names")
CODE = r"[A-Za-z0-9][A-Za-z0-9_.-]*[A-Za-z0-9]|[A-Za-z0-9]"
QUOTED = r"[\"“]([^\"”]{2,40})[\"”]"
# An unquoted value after "label:" runs to the next comma, bracket, sentence end or label.
UNQUOTED = r"([^\s,;()\"“”][^,;()\"“”]*?)(?=\s*(?:[,;()]|\.\s|\s{2}|\s+ro\.|\s+\w+:\s|$))"
CHIP_MAKER = r"(?:MediaTek|Realtek|Amlogic|HiSilicon|MStar|Rockchip|Allwinner|Novatek)"
CHIP = re.compile(r"\b(mt\d{4}\w*|m\d{4}\w*|rtd\d{4}\w*|rtk\d{4}\w*|s9\d\d\w*|t9\d\d\w*|hi\d{4}\w*|tcl\d{4}\w*)\b", re.I)
# ro.build.fingerprint is brand/product/device:version/...
FINGERPRINT = re.compile(r"\b[\w.-]+/([\w.-]+)/([\w.-]+):\d+(?:\.\d+)*/")
# TCL's persist.tcl.client_type, like TCL-EU-MT9221-01.
CLIENT_TYPE = re.compile(r"\b[A-Z]{3,4}-[A-Z]{2}-[A-Z0-9]{4,}-[A-Z0-9]{2}\b")
# Words that follow "model" or "device" in prose and are not a value.
NOT_A_VALUE = {"is", "and", "the", "a", "an", "of", "on", "in", "with", "name", "names", "number", "string", "year",
               "reports", "says", "itself", "family", "line", "page", "field", "list", "as", "for", "to", "no",
               "from", "it", "that", "this", "but", "or", "by", "was", "has", "type", "code", "id",
               "preferences", "settings", "info", "manager", "again", "here", "examples", "unconfirmed", "label",
               "not", "unknown", "properties", "are", "differs", "strings", "doc", "layer", "identity", "codename",
               "first", "second", "third", "same", "android"}
# The word before "model" makes it not the TV's model: "SoC model MT9676", "tested model: …",
# "2018 model Second" (a year, not "Android 12 model").
NOT_MODEL_BEFORE = r"(?<!SoC\s)(?<!chip\s)(?<!tested\s)(?<!(?:19|20)\d\d\s)"


def dump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def dump_index(index):
    """index.json as dump() lays it out, except each device is one compact line: a third of the bytes was layout."""
    rows = ",\n".join("    " + json.dumps(d, ensure_ascii=False, separators=(",", ":")) for d in index["devices"])
    return dump({**index, "devices": "@devices"}).replace('"@devices"', "[\n" + rows + "\n  ]" if rows else "[]", 1)


def parse_list(text):
    """One debloat.txt -> the parts of a device file that come from it."""
    # Blocks are separated by blank lines or a bare "#". Prose before the first package is the header.
    blocks, block = [], []
    for line in text.split("\n") + [""]:
        line = line.strip()
        if line and line != "#":
            block.append(line)
        elif block:
            blocks.append(block)
            block = []

    header, keep, groups, seen = [], [], [], set()
    for block in blocks:
        heading, packages = [], []
        for line in block:
            m = ACTIVE_PACKAGE.fullmatch(line) or COMMENTED_PACKAGE.fullmatch(line)
            if m:
                packages.append(entry(m, optional=line.startswith("#")))
            elif not packages:
                heading.append(line.lstrip("#").strip())
        title = heading[0].rstrip(":") if heading else ""
        # The first block opening with prose is the header, even when it names a commented package in passing:
        # "Factory-disabled on this unit:" followed by "#   com.google.android.youtube.tvmusic". An uncommented
        # line is a list entry, never a mention, so such a block stays a group.
        if not packages or (block is blocks[0] and len(heading) > 1 and all(p.get("optional") for p in packages)):
            if not groups and not keep:
                header += [line.lstrip("#").strip() for line in block]
            continue
        if KEEP_HEADING.search(title) and not UNCOMMENT.search(" ".join(heading)):
            keep += [p for p in packages if p.pop("optional", False)]
            packages = [p for p in packages if p not in keep]
        if packages:
            groups.append({"title": title, "packages": packages})

    keep_names = {p["pkg"] for p in keep}
    active = {p["pkg"] for g in groups for p in g["packages"] if not p.get("optional")}
    # Keep wins over a list entry, and an active entry over a commented copy wherever it sits;
    # otherwise a name listed twice keeps its first entry.
    for g in groups:
        unique = []
        for p in g["packages"]:
            name = p["pkg"]
            if name in keep_names or name in seen or (p.get("optional") and name in active):
                continue
            unique.append(p)
            seen.add(name)
        g["packages"] = unique
    groups = [g for g in groups if g["packages"]]

    prose = " ".join(header)
    sdk = re.search(r"\b(?:SDK|API)\s*(\d{2})\b", prose)
    os_ = re.search(r"\b((?:Google TV|Android TV|Fire OS|Android)\s+\d+(?:\.\d+)*)", prose)
    # The first "build <token>" whose token has a digit: "the build is the same" is prose, not an id.
    build = next((m for m in re.finditer(r"\bbuild\s+([A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9])", prose, re.I)
                  if re.search(r"\d", m.group(1))), None)
    launcher = re.search(r"Stock launcher:\s*(" + PACKAGE.pattern + r")", prose)
    name = re.split(r"\s\(|,", header[0], maxsplit=1)[0].strip() if header else ""
    return {
        "name": name,
        "tested": {
            "os": os_.group(1) if os_ else None,
            "sdk": int(sdk.group(1)) if sdk else None,
            "build": build.group(1) if build else None,
        },
        "launcher": launcher.group(1) if launcher else None,
        "keep": keep,
        "groups": groups,
    }


def entry(m, optional=False):
    e = {"pkg": m.group(1)}
    note = m.groups()[-1]
    if note:
        e["note"] = note.strip()
    if optional:
        e["optional"] = True
    return e


def first_paragraph(text):
    """The header's first paragraph: where a list names its TV."""
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if line in ("", "#"):
            if lines:
                break
            continue
        lines.append(line.lstrip("#").strip())
    return " ".join(lines)


def labelled(text, *labels, whole=False):
    """Values after a label: `label "a b"`, `label: a b` up to the next comma, or `label a` (one word).
    With `whole`, `label a` only where the value ends at `a`: "model XK03H and device", not "model Haier Android TV"."""
    found = []
    ends = r"(?![\w-]|\.\w)(?!\s+(?-i:[A-Z0-9]))" if whole else ""
    for label in labels:
        for m in re.finditer(r"(?<![\w.])" + label + r"(?:\s+is)?(?:\s*[=:]?\s*" + QUOTED + r"|\s*:\s*" + UNQUOTED
                             + r"|(?:\s*=\s*|\s+)(" + CODE + ")" + ends + ")", text, re.I):
            value = m.group(1) or m.group(2) or m.group(3)
            if value.lower() not in NOT_A_VALUE and not value.startswith("ro."):
                found.append(value)
    return found


def reports(text, tv):
    """What a list's TV reports about itself, from its debloat.txt header and tv.json, for an app to match on.
    Only labelled values ("model MoGo", "device xgimiapollo", a fingerprint), except the bare codes in
    tv.json's bracket, which go to `codes` because nothing says which property they are."""
    tv_name = (tv or {}).get("tv", "")
    # A sentence about examples/<other list> gives that TV's values ("Same family as examples/rca-ai-pont (device redwood)").
    # Also a bracket that names one: "Not the KM2 Plus (examples/mecool-km2-plus/, device YYC)".
    text = re.sub(r"\([^()]*examples/[^()]*\)|examples/[\w./-]+(?:\s*\([^)]*\))?", "", tv_name + " ; " + first_paragraph(text))
    # A chip's code name in quotes is not the model: MediaTek MT9655 ("merak").
    chip_alias = re.compile(r"(" + CHIP_MAKER + r"\s+(?:" + CODE + r"))\s*\(?\s*" + QUOTED + r"\)?", re.I)
    chip_names = {m.group(2) for m in chip_alias.finditer(text)}
    out = {}

    def add(key, values):
        for v in values:
            v = v.strip().strip(".")
            if v and not (key in ("model", "device", "product") and (v.lower() in NOT_A_VALUE or v.startswith("ro."))) and not re.search(r"\.(txt|md)\b|/\w+/", v) and v not in out.setdefault(key, []):
                out[key].append(v)

    add("model", re.findall(r"ro\.product\.model(?:\s+is)?\s*[=:]?\s*" + QUOTED, text)
        + re.findall(r"ro\.product\.model\s*[=:]\s*" + UNQUOTED, text)
        # Unquoted, the whole value up to a comma, bracket or slash ("Smart 2K ATV4"), or none: a cut model fits no TV.
        + [v for v in re.findall(r"ro\.product\.model\s+((?:" + CODE + r")(?:\s+(?:" + CODE + r")){0,3})(?=\s*(?:[,;()/]|\.\s|\.?$))",
                                 text) if v.split()[0].lower() not in NOT_A_VALUE]
        + labelled(text, NOT_MODEL_BEFORE + r"model(?:\s+string)?", r"customer\s+model", whole=True)
        + ["".join(m) for m in re.findall(r"reports(?:\s+as)?(?:\s+model)?\s+(?:" + QUOTED
                                          + r"|([A-Za-z0-9]*\d[\w.-]*))", text)])
    add("device", labelled(text, r"ro\.product\.device", r"device", r"code\s*name", r"codename"))
    add("product", labelled(text, r"ro\.product\.name", r"product"))
    # ro.build.flavor is the product and the build type: "BRAVIA_VH2_PA-user 10".
    add("product", re.findall(r"\b([\w.]+)-(?:user|userdebug|eng)\s+\d", text))
    for product, device in FINGERPRINT.findall(text):
        add("product", [product])
        add("device", [device])

    # tv.json's `tv`: "<name> / <sibling> (<what it reports>, ...), <region>; <other units>".
    m = re.fullmatch(r"(.*?)\s*\((.*)\)\s*,?\s*([^;()]*)(?:;.*)?", tv_name)
    name, bracket = m.groups()[:2] if m else (tv_name.split(",")[0], "")
    add("model", re.findall(QUOTED, bracket))
    # TCL's client type is not a code the app reads.
    known = {v.lower() for k in ("model", "device", "product") for v in out.get(k, [])} \
        | {v.lower() for v in CLIENT_TYPE.findall(text)}
    for piece in re.split(r"[,;/]|\bon\b|\band\b", re.sub(QUOTED, ",", bracket)):
        # A bracket nested in the bracket leaves "(G03_4K_GB" or "MT9676)": strip it before the filters see the word.
        piece = piece.strip(" ()")
        words = [w.strip("()") for w in piece.split()]
        for w in [piece] if re.fullmatch(CODE, piece) else [w for w in words if re.search(r"[\d_]", w)]:
            # Amazon's model codes (AFTKM, AFTDCT31) are what a Fire TV reports as ro.product.model, digit or not.
            if re.fullmatch(r"AFT[A-Z0-9]+", w):
                add("model", [w])
                continue
            if w.lower() in known or CHIP.fullmatch(w) or re.fullmatch(r"(19|20)\d\d|\d+[KkPp]|\d+(\.\d+)?", w) \
                    or re.match(r"(ro|persist)\.", w):
                continue
            if re.search(r"[\d_]", w) or re.fullmatch(r"[a-z]{3,}", w):
                add("codes", [w])

    # Other retail names the list covers: "MoGo 2 / MoGo 2 Pro", a second unit, the name in Settings > About.
    named = r"(?:the\s+)?((?:[A-Z][A-Za-z]+\s+)?[\w-]*\d[\w/.+-]*)"
    # "MoGo 2 / MoGo 2 Pro" names siblings; a list after a comma or "and" only where a part has a model number.
    first, *slashed = name.split(" / ")
    listed = [re.sub(r"^also\s+", "", n) for n in re.split(r", | and |; ", " / ".join([first] + slashed))[1:]]
    add("names", [n for n in slashed if len(n.split()) <= 4]
        + [n for n in listed if " / " not in n and len(n.split()) <= 4 and re.search(r"[A-Za-z]\w*\d|\d\w*[A-Za-z]", n)]
        + re.findall(r"device\s+name\s+" + QUOTED, text)
        + re.findall(r"(?i:second|third|fourth|another|other)\s+(?:tested\s+)?(?:unit|model|set)s?\s*[:,]?\s*(?:a\s+)?"
                     + named, text)
        + re.findall(r"[Aa]lso sold as " + named, text))
    # A model under three letters fits nothing in the app ("AI" cut from "AI PONT").
    out["model"] = [v for v in out.get("model", []) if len(v) >= 3 and not CHIP.fullmatch(v) and v not in chip_names]
    # A name carries a letter and is not a size, a resolution or a generation: "HD", "55", "1080P", "1st gen 2018".
    names = [re.sub(r"^likely\s+", "", n.strip("\"“” ").split(", ")[0]) for n in out.get("names", [])]
    out["names"] = list(dict.fromkeys(n for n in names if len(n) >= 3 and re.search(r"[A-Za-z]", n) and not re.fullmatch(r"\d+[KkPp]", n)
                                      and not re.search(r"\bgen(eration)?\b", n, re.I)))
    return {k: out[k] for k in REPORT_KEYS if out.get(k)}


def sync(upstream):
    upstream = Path(upstream)
    commit = subprocess.run(["git", "-C", str(upstream), "rev-parse", "HEAD"],
                            check=True, capture_output=True, text=True).stdout.strip()
    out = ROOT / "devices"
    out.mkdir(exist_ok=True)
    written = set()
    for folder in sorted((upstream / "examples").iterdir()):
        src = folder / "debloat.txt"
        if not src.is_file():
            continue
        device = {"schema": SCHEMA, "id": folder.name}
        text = src.read_text(encoding="utf-8")
        device.update(parse_list(text))
        tv = folder / "tv.json"
        device["reports"] = reports(text, json.loads(tv.read_text(encoding="utf-8")) if tv.is_file() else None)
        device["source"] = {"repo": UPSTREAM, "path": f"examples/{folder.name}/debloat.txt",
                            "commit": commit}
        df = out / f"{folder.name}.json"
        device = keep_commit(device, json.loads(df.read_text(encoding="utf-8")) if df.is_file() else None)
        df.write_text(dump(device), encoding="utf-8")
        written.add(f"{folder.name}.json")
    for stale in out.glob("*.json"):
        if stale.name not in written:
            stale.unlink()
    (ROOT / "upstream.txt").write_text(f"{UPSTREAM} {commit}\n", encoding="utf-8")


def keep_commit(device, old):
    """The device with the old file's source.commit when nothing else changed, so a sync's diff
    lists only new and changed lists. source.commit is then the commit the list last changed at, or older."""
    if old is None or "commit" not in old.get("source", {}):
        return device
    kept = {**device, "source": {**device["source"], "commit": old["source"]["commit"]}}
    return kept if kept == old else device


def build_index():
    upstream = (ROOT / "upstream.txt").read_text(encoding="utf-8").split() \
        if (ROOT / "upstream.txt").exists() else [UPSTREAM, None]
    devices = []
    for df in sorted((ROOT / "devices").glob("*.json")):
        device = json.loads(df.read_text(encoding="utf-8"))
        mf = ROOT / "match" / df.name
        devices.append({
            "id": device["id"],
            "name": device["name"],
            "match": json.loads(mf.read_text(encoding="utf-8")) if mf.is_file() else None,
            "reports": device.get("reports", {}),
            "sdk": device["tested"]["sdk"],
            "file": f"devices/{df.name}",
            "sha256": hashlib.sha256(df.read_bytes()).hexdigest(),
        })
    def file(path):
        return {"file": path, "sha256": hashlib.sha256((ROOT / path).read_bytes()).hexdigest()}

    return {"schema": SCHEMA, "source": {"repo": upstream[0], "commit": upstream[1]},
            "devices": devices,
            "lists": {name: file(f"lists/{name}.json") for name in LISTS},
            "logos": {f.stem: file(f"logos/{f.name}") for f in sorted((ROOT / "logos").glob("*.png"))}}


def png_size(data):
    """Width and height from a PNG's IHDR, or None if it isn't a PNG."""
    if len(data) < 24 or not data.startswith(PNG) or data[12:16] != b"IHDR":
        return None
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def contrast(a, b):
    """WCAG contrast between two #RRGGBB colours, as the app's RemoteButtons.contrast works it out."""
    def luminance(c):
        def ch(i):
            v = int(c[i:i + 2], 16) / 255
            return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * ch(1) + 0.7152 * ch(3) + 0.0722 * ch(5)
    x, y = luminance(a), luminance(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


def check_lists():
    """Errors in lists/ and logos/: the app drops what it can't read, so a bad entry would vanish quietly."""
    errors = []

    def load(name):
        path = ROOT / "lists" / f"{name}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            errors.append(f"lists/{name}.json: {e}")
            return None
        if data.get("schema") != SCHEMA:
            errors.append(f"lists/{name}.json: 'schema' must be {SCHEMA}")
            return None
        return data

    def package(where, name):
        if not (isinstance(name, str) and PACKAGE.fullmatch(name)):
            errors.append(f"{where}: not a package name: {name!r}")

    def text(where, obj, key, required=True):
        if key in obj or required:
            if not (isinstance(obj.get(key), str) and obj[key].strip()):
                errors.append(f"{where}: '{key}' must be a non-empty string")

    launchers = load("launchers")
    if launchers:
        seen, fire = set(), []
        for i, l in enumerate(launchers.get("launchers", [])):
            where = f"lists/launchers.json: launcher {i + 1}"
            if set(l) - LAUNCHER_KEYS:
                errors.append(f"{where}: unknown keys {sorted(set(l) - LAUNCHER_KEYS)}")
            package(where, l.get("package"))
            text(where, l, "name")
            text(where, l, "about", required=False)
            signers = l.get("signers")
            if "signers" in l and not (isinstance(signers, list) and signers
                                       and all(isinstance(s, str) and SIGNER.fullmatch(s) for s in signers)):
                errors.append(f"{where}: 'signers' must be a non-empty list of SHA-256s, 64 lowercase hex")
            if "max_mb" in l and not (type(l["max_mb"]) is int and 1 <= l["max_mb"] <= MAX_MB):
                errors.append(f"{where}: 'max_mb' must be a whole number from 1 to {MAX_MB}")
            if "releases" in l and not (isinstance(l["releases"], str) and RELEASES.fullmatch(l["releases"])):
                errors.append(f"{where}: 'releases' must be https://github.com/<owner>/<repo>/releases")
            if "fire_os" in l and l["fire_os"] is not True:
                errors.append(f"{where}: 'fire_os' can only be true; leave it out otherwise")
            if l.get("fire_os") is True:
                fire.append(l.get("package"))
                if "signers" not in l:
                    errors.append(f"{where}: 'fire_os' needs 'signers', or Fire OS has nothing to check the APK against")
            if l.get("package") in seen:
                errors.append(f"{where}: {l.get('package')} is listed twice")
            seen.add(l.get("package"))
        if len(fire) > 1:
            errors.append(f"lists/launchers.json: 'fire_os' is on {len(fire)} launchers; Fire OS installs one")

    labels = load("labels")
    if labels:
        seen = set()
        for g in labels.get("groups", []):
            for pkg, label in g.get("labels", {}).items():
                where = f"lists/labels.json: {g.get('name')!r}"
                if pkg != "android":
                    package(where, pkg)
                if not (isinstance(label, str) and label.strip()):
                    errors.append(f"{where}: {pkg} needs a name")
                if pkg in seen:
                    errors.append(f"{where}: {pkg} is listed twice")
                seen.add(pkg)

    protected = load("protected")
    if protected:
        seen = set()
        for g in protected.get("groups", []):
            where = f"lists/protected.json: {g.get('name')!r}"
            text(where, g, "name")
            for pkg, reason in g.get("packages", {}).items():
                package(where, pkg)
                if reason not in PROTECT_REASONS:
                    errors.append(f"{where}: {pkg}: reason must be one of {', '.join(PROTECT_REASONS)}")
                if pkg in seen:
                    errors.append(f"{where}: {pkg} is listed twice")
                seen.add(pkg)
        warned = set()
        for g in protected.get("warn", []):
            where = f"lists/protected.json: warn {g.get('name')!r}"
            text(where, g, "name")
            for pkg, line in g.get("packages", {}).items():
                package(where, pkg)
                if not (isinstance(line, str) and line.strip() and "\n" not in line and len(line) <= WARN_MAX):
                    errors.append(f"{where}: {pkg}: the warning must be one line of at most {WARN_MAX} characters")
                if pkg in seen:
                    errors.append(f"{where}: {pkg} is protected, so it can't be turned off to warn about")
                if pkg in warned:
                    errors.append(f"{where}: {pkg} is listed twice")
                warned.add(pkg)

    streaming = load("streaming")
    if streaming:
        names, packages = set(), set()
        for g in streaming.get("groups", []):
            for s in g.get("services", []):
                where = f"lists/streaming.json: {s.get('name')!r}"
                text(where, s, "name")
                if not (isinstance(s.get("packages"), list) and s["packages"]):
                    errors.append(f"{where}: 'packages' must list at least one package")
                for p in s.get("packages") or []:
                    package(where, p)
                    if p in packages:
                        errors.append(f"{where}: {p} belongs to another service too")
                    packages.add(p)
                for key in ("color", "color2", "dark"):
                    if (key == "color" or key in s) and not (isinstance(s.get(key), str) and HEX.fullmatch(s[key])):
                        errors.append(f"{where}: '{key}' must be #RRGGBB")
                dark = s.get("dark")
                if isinstance(dark, str) and HEX.fullmatch(dark) and contrast(dark, DARK_SHEET) < 3:
                    errors.append(f"{where}: 'dark' is {contrast(dark, DARK_SHEET):.2f}:1 against the dark sheet, under 3:1")
                logo = s.get("logo")
                if not (isinstance(logo, str) and LOGO.fullmatch(logo)):
                    errors.append(f"{where}: 'logo' must be lowercase letters and digits")
                elif not (ROOT / "logos" / f"{logo}.png").is_file():
                    errors.append(f"{where}: logos/{logo}.png is missing")
                if s.get("name") in names:
                    errors.append(f"{where}: listed twice")
                names.add(s.get("name"))

    sources = ROOT / "logos" / "SOURCES.md"
    rows = set(re.findall(r"^\| *([a-z0-9]+) *\|", sources.read_text(encoding="utf-8"), re.M)) if sources.is_file() else set()
    for f in sorted((ROOT / "logos").glob("*")):
        where = f"logos/{f.name}"
        if f.name == "SOURCES.md":
            continue
        if f.stem not in rows:
            errors.append(f"{where}: needs a row in logos/SOURCES.md with its source and licence")
        if f.suffix != ".png" or not LOGO.fullmatch(f.stem):
            errors.append(f"{where}: logos are <lowercase letters and digits>.png")
            continue
        data = f.read_bytes()
        size = png_size(data)
        if size is None:
            errors.append(f"{where}: not a PNG")
        elif size[0] > LOGO_MAX[0] or size[1] > LOGO_MAX[1]:
            errors.append(f"{where}: {size[0]}x{size[1]} is over {LOGO_MAX[0]}x{LOGO_MAX[1]}")
        if len(data) > LOGO_BYTES:
            errors.append(f"{where}: {len(data)} bytes is over {LOGO_BYTES}")
    return errors


def depth(text):
    """How deep JSON nests, brackets in strings not counted: the app's own count, before it parses."""
    deepest = level = 0
    in_string = escaped = False
    for c in text:
        if escaped:
            escaped = False
        elif in_string:
            escaped, in_string = c == "\\", c != '"'
        elif c == '"':
            in_string = True
        elif c in "{[":
            level += 1
            deepest = max(deepest, level)
        elif c in "}]":
            level -= 1
    return deepest


def check_reader(text):
    """What the released apps' reader drops or refuses in index.json: a row it drops is a TV it can't show."""
    errors = []
    if len(text.encode("utf-8")) > INDEX_MAX_BYTES:
        errors.append(f"index.json: over {INDEX_MAX_BYTES} bytes, the app refuses it")
    if depth(text) > INDEX_MAX_DEPTH:
        errors.append(f"index.json: nested over {INDEX_MAX_DEPTH} deep, the app refuses it")
    for i, row in enumerate(json.loads(text).get("devices", [])):
        where = f"index.json: devices row {i + 1}"
        for key, pattern in (("id", LIST_ID), ("file", DEVICE_FILE), ("sha256", SHA256)):
            if not (isinstance(row.get(key), str) and pattern.fullmatch(row[key])):
                errors.append(f"{where}: '{key}' is not one the app keeps: {row.get(key)!r}")
        if not (isinstance(row.get("name"), str) and NOT_TEXT.sub("", row["name"]).strip()):
            errors.append(f"{where}: 'name' must be a non-empty string")
        if not (row.get("sdk") is None or (isinstance(row["sdk"], int) and not isinstance(row["sdk"], bool))):
            errors.append(f"{where}: 'sdk' must be null or an integer")
        f = ROOT / str(row.get("file"))
        if not (isinstance(row.get("file"), str) and f.is_file()):
            continue
        device = json.loads(f.read_text(encoding="utf-8"))
        if device.get("schema") != SCHEMA or device.get("id") != row.get("id") \
                or not isinstance(device.get("name"), str) or not isinstance(device.get("groups"), list):
            errors.append(f"{row['file']}: the app needs 'schema' {SCHEMA}, 'id' {row.get('id')!r}, a string 'name' and a 'groups' array")
    return errors


def check():
    errors = []
    for mf in sorted((ROOT / "match").glob("*.json")):
        try:
            rule = json.loads(mf.read_text(encoding="utf-8"))
        except ValueError as e:
            errors.append(f"{mf.name}: {e}")
            continue
        if set(rule) - set(MATCH_KEYS):
            errors.append(f"match/{mf.name}: unknown keys {sorted(set(rule) - set(MATCH_KEYS))}")
        for key in ("manufacturer", "model"):
            if not rule.get(key):
                errors.append(f"match/{mf.name}: '{key}' is required")
        for key, values in rule.items():
            if not (isinstance(values, list) and values
                    and all(isinstance(v, str) and v.strip() for v in values)):
                errors.append(f"match/{mf.name}: '{key}' must be a list of non-empty strings")
    for df in sorted((ROOT / "devices").glob("*.json")):
        device = json.loads(df.read_text(encoding="utf-8"))
        # The app drops a list without a name from the index, so it could not be shown even by hand.
        if not (isinstance(device.get("name"), str) and device["name"].strip()):
            errors.append(f"devices/{df.name}: 'name' must be a non-empty string")
        names = [p["pkg"] for p in device["keep"]] + \
                [p["pkg"] for g in device["groups"] for p in g["packages"]]
        errors += [f"devices/{df.name}: not a package name: {n!r}"
                   for n in names if not PACKAGE.fullmatch(n)]
    errors += check_lists()
    index = ROOT / "index.json"
    if not index.is_file() or index.read_text(encoding="utf-8") != dump_index(build_index()):
        errors.append("index.json is stale: run tools/build.py index")
    if index.is_file():
        errors += check_reader(index.read_text(encoding="utf-8"))
    for e in errors:
        print(e, file=sys.stderr)
    return 1 if errors else 0


def main(argv):
    if argv == ["check"]:
        return check()
    if argv[:1] == ["sync"] and len(argv) == 2:
        sync(argv[1])
    elif argv != ["index"]:
        print(__doc__, file=sys.stderr)
        return 2
    (ROOT / "index.json").write_text(dump_index(build_index()), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
