# tellyscope-devices

Per-model debloat lists for Android TVs, Google TV devices and projectors, in a form apps can read.
[Tellyscope](https://github.com/man15h/tellyscope) fetches `index.json` from here, matches the TV it is connected to, and
suggests that model's list. Matching happens on the phone; nothing about the TV is sent anywhere.

It also holds the lists anyone can improve without an app release: the launchers Tellyscope offers,
the names it shows for apps, and the streaming services the Remote has buttons for, with their logos.

The lists come from [cleanyourtv](https://github.com/Gathin23/cleanyourtv) (MIT), which has one
hand-checked `debloat.txt` per TV model. A daily sync turns them into JSON and opens a pull request
here. Nothing reaches apps until a maintainer merges it.

## Layout

| Path | Written by | What it is |
|---|---|---|
| `devices/<id>.json` | the sync | One TV model's list. `<id>` is the cleanyourtv folder name. |
| `match/<id>.json` | people | How to recognise that TV. The sync never writes here. |
| `index.json` | `tools/build.py index` | Every device, with its match rule or `null`: what an app downloads first. |
| `upstream.txt` | the sync | The cleanyourtv commit `devices/` was built from. |
| `lists/launchers.json` | people | Home screens Tellyscope can install, and the line it shows for each. |
| `lists/labels.json` | people | App names to show when the TV doesn't give one. |
| `lists/streaming.json` | people | Streaming services the Remote can have a button for. |
| `logos/<logo>.png` | people | Each service's logo, named in `streaming.json`. |
| `logos/SOURCES.md` | people | Where each logo came from, and its licence. |

A device with no `match/` file is still in the index, with `"match": null`: an app can't recognise it,
but the user can pick it. A match rule whose device is gone is skipped.

## How an app uses it

1. Download `index.json` (cache it, revalidate with the ETag).
2. Find the TV's list, as in [Finding the TV's list](#finding-the-tvs-list). Matching is done on the phone. With no
   list found, let the user pick their TV from the index by `name`.
3. Download only that entry's `file` and check it against `sha256`.
4. Show the list. Pre-tick only when the list was picked, matched by its rule, or found exact by values and passing
   the app check, and the TV's SDK equals `sdk`; and only packages that are installed, enabled and not marked
   `optional`. Lists to choose from, and anything weaker, are shown unticked.

An app that sees a `schema` it doesn't know shows no suggestions.

The files under `lists/` and `logos/` work the same way: the index gives each one's `file` and
`sha256`, so an app downloads one again only when its `sha256` changes.

`sha256` only catches a truncated or corrupt download. It comes from the same place as the file, so it
proves nothing about who wrote it. The protection is the review before merge, plus the app's own rules:
`keep` can only add to the packages an app refuses to touch, never remove from them, and an app acts
only on packages the TV itself lists.

### Finding the TV's list

This is what Tellyscope does; another app can do the same from the index alone.

**Read from the TV:** `ro.product.brand`, `ro.product.manufacturer`, `ro.product.model`, `ro.product.device`,
`ro.product.name` (the product), `ro.build.version.sdk`, and the device name (`settings get global device_name`).
The owner can change the device name, so it is never in a `match` rule.

**Compare squashed:** lowercase, letters and digits only, so `MiTV-AXFR0` equals `mitv axfr0`. A value agrees
when it equals one of the list's values squashed and is at least 3 characters (2 for a device or product equal to
the list's own `device` or `product`, like `R4`).

**Each list's maker.** The index has no maker field. It is the first word of `name`, unless no list's `id` starts
with that word (the part before the first `-`) and a later word of `name` equals the list's own id prefix:
"Chromecast with Google TV" (`google-…`) is Google's, "Skyworth Coocaa K3" stays Skyworth's.

**The TV's maker:** a list maker equal to the TV's brand, else to its manufacturer. Else the one maker of 3 letters
or more that is whole words of the brand or manufacturer ("Chengdu XGIMI Tech Co., Ltd." is XGIMI's, "Acerbis" is
not Acer's). The brand goes first: a Toshiba made by Hisense is Toshiba's. Only that maker's lists take part from
step 3 on; no maker, no list. A TV whose maker is Amazon is compared with every maker's lists, since a Fire TV another
maker builds can report "Amazon" as its manufacturer, as seen on an Insignia.

**In order, the first that gives a list wins:**

1. Picked by hand: that list.
2. A `match` rule fits: that list. It fits when, for every key in the rule, the TV's value for that key equals one
   of the rule's values, ignoring case; a key the TV doesn't report fails the rule.
3. Exact by values. `model`, `device`, `product`, `codes` and `names` below all sit under the list's `reports`. Per
   list, the fields that agree:
   - model: the TV's model with `reports.model` or `reports.codes`, or the model's core with the core of `name` or
     any of `reports.names`. A core is the words without the maker and without projector, tv, smart, android,
     google, box, streaming, stick, player, squashed, 3 characters or more.
   - device: with `reports.device` or `reports.codes`. product: with `reports.product` or `reports.codes`.
   - name: the device name's core with the core of `name` or `reports.names`.
   - A list with empty `reports` agrees only on a model or device name of 3 characters or more, squashed, that is
     whole consecutive words of its `name` (split on spaces) or of its `id` (split on `-`).

   Two rules decide:
   - **A differing code rules a list out:** the TV reports a device or product, and it is not one of the list's
     non-empty `reports.device` or `reports.product`. A value the TV leaves blank rules nothing out.
   - **A list loses only to one that agrees on a value it gives.** A beats B when A agrees on a field B does not
     and B gives that field: `name` always, `model` when B has a `reports.model` or no `reports` at all, `device`
     and `product` when B has them. When every list that agrees is beaten by another, none is dropped: all of
     them stay, and step 4 offers them.

   One list left of several that agree: exact. One list agreed at all: exact when it agrees on two fields, or no
   other list of the maker agrees on the same field (ruled out or not); otherwise it is offered alone.
4. Several fit: the lists left after step 3 are offered to choose from.
5. Near: nothing agrees, so offer the lists whose `name` or `names` are close: the TV's model or device name,
   without the maker, is whole consecutive words of the list's name, or the list's core is whole words of it.
6. None.

**Pre-tick** only a list from steps 1 or 2, or an exact one from step 3 when the TV has at least 75% of that list's
non-optional packages installed (on or off); a list with no non-optional packages passes. Below that, the exact list
is offered unticked instead. Then step 4 of [How an app uses it](#how-an-app-uses-it) applies.

## Use your own lists

1. Fork this repo and edit the lists.
2. Run `python3 tools/build.py index`, then `python3 tools/build.py check`, so `index.json` stays on
   schema 1 with fresh `sha256` values.
3. In Tellyscope 0.2.0 or later, open Settings → Debloat lists → Change and paste the address of the
   folder that holds `index.json`, like `https://raw.githubusercontent.com/<you>/tellyscope-devices/main/`.
   Reset to default switches back.

Apps the app protects itself stay protected whatever a list says. Your source supplies every list and
logo, `protected.json` included: leave it out and only the app's built-in protection is left; which
launchers may turn on an accessibility service is decided inside the app, never by a list.

## File format

All files are plain JSON (UTF-8, no comments). Keys can be added under schema 1, and a reader ignores keys it does
not know; a change an old reader would misread raises `schema`.
Under schema 1 these keys keep their name and type, as released apps need them: in `index.json`'s `devices`, `id`,
`name`, `file`, `sha256` (strings), `match` (null or an object of string arrays) and `sdk` (null or an integer); in a
device file, `schema`, `id`, `name` and `groups`. `check` fails on a row those apps would drop.

### `match/<id>.json`

| Field | Type | |
|---|---|---|
| `manufacturer` | list of strings, required | `ro.product.manufacturer`, compared case-insensitively |
| `model` | list of strings, required | `ro.product.model`, compared case-insensitively |
| `device` | list of strings, optional | `ro.product.device` (the codename); when present it must match too |

A TV matches when each field present has one value equal to the TV's property. Use the TV's own
`getprop` output, not the retail name.

### `devices/<id>.json`

| Field | Type | |
|---|---|---|
| `schema` | integer | `1` |
| `id` | string | the cleanyourtv folder name |
| `name` | string | from the list's first line |
| `tested.os`, `tested.sdk`, `tested.build` | string, integer, string, or `null` | the firmware the list was made on, read from the list's header |
| `launcher` | package name or `null` | the stock launcher, for display only: an app must ask the TV which app is Home |
| `keep` | list of entries | packages the list says must stay enabled on this model |
| `groups` | list of `{title, packages}` | the list itself, in its order and grouping |
| `reports` | object | what the list's TV reports about itself, read from its header and `tv.json`; see below |
| `source` | `{repo, path, commit}` | where the list came from; `commit` is the sync that last changed this file, so an unchanged list keeps its older commit (`upstream.txt` has the latest) |

An entry is `{"pkg": "<package>", "note": "<text>", "optional": true}`. `note` and `optional` appear
only when set. `optional` marks a line the list had commented out (untested, or kept on that unit): show
it, never pre-tick it. Every `pkg` matches `[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+`; `check` fails
otherwise.

`reports` holds only what the list states, each key a list and left out when the list gives none:

| Key | From | |
|---|---|---|
| `model` | `ro.product.model=…`, `model "…"`, `model …`, `reports as "…"`, a quoted name or an Amazon code (`AFT…`) in `tv.json` | `ro.product.model`; under three letters, a chip name and prose ("model says") are dropped |
| `device` | `ro.product.device=…`, `device …`, `codename …`, the fingerprint | `ro.product.device` |
| `product` | `ro.product.name=…`, `product …`, the fingerprint, the build flavor (`<product>-user 10`) | `ro.product.name` |
| `codes` | bare codes in `tv.json`'s brackets | one of model, device or product, the list doesn't say which |
| `names` | `"A / B"` in `tv.json`, "second unit …", "also sold as …", `device name "…"` | other retail names the list covers; a size, resolution or "1st gen" is dropped |

Only the header's first paragraph and `tv.json`'s `tv` line are read, skipping text about another list
(`examples/<id>` and a bracket after it or around it), which gives that TV's values. The headers are free text, so a
value can be missing or wrong; a hand rule in `match/` wins over anything here.

How a `debloat.txt` becomes a device file: blocks are split on blank lines and bare `#` lines. Prose
before the first package is the header. Each block's first comment line is its group title. A commented
package under a heading that says "do not disable", "keep" or "kept on purpose" goes to `keep`; any
other commented package is `optional`. Quirk notes are not copied: follow `source` to read them.

### `lists/launchers.json`

`{"schema": 1, "launchers": [{"package", "name", "about", "signers", "max_mb", "releases", "fire_os"}]}`.
`about` is optional: a launcher with one is offered in Install a home screen, in file order. No other
keys; in particular a list can't ask for an accessibility service.

The rest are optional too, and say how Tellyscope may install a launcher from an APK rather than the
Play Store. The app names no launcher itself; it reads all of this from here.

| Key | Value | Meaning |
|---|---|---|
| `signers` | list of SHA-256s, 64 lowercase hex | the certificates the APK must be signed with, and only those. Without it, the launcher is never installed from an APK |
| `max_mb` | whole number, 1 to 256; default 64 | a bigger file isn't this launcher, so it is refused without being read |
| `releases` | `https://github.com/<owner>/<repo>/releases` | the developer's own releases. The GitHub build downloads the latest APK from this repo only; the Play build only opens the page |
| `fire_os` | `true`, on one launcher at most; needs `signers` | the launcher Fire OS installs, since Fire OS has no Play Store. Without one, Fire OS is offered none |

An APK passes only if its package and every signer match the entry. Tellyscope can't vouch for the APK
beyond that, so with a list source other than this repo the install step shows the source and the
signer, and waits for an extra confirmation.

### `lists/labels.json`

`{"schema": 1, "groups": [{"name", "labels": {"<package>": "<name>"}}]}`. Groups are only for people
reading the file. A package appears once across all groups; `android` is allowed as well.

### `lists/streaming.json`

`{"schema": 1, "groups": [{"name", "services": [...]}]}`, one service per Remote button:

| Field | Type | |
|---|---|---|
| `name` | string | shown under the button |
| `packages` | list of package names | its TV apps, the usual one first; a package belongs to one service only |
| `color` | `#RRGGBB` | the button's brand colour |
| `color2` | `#RRGGBB`, optional | a gradient towards this colour |
| `dark` | `#RRGGBB`, optional | the fill in dark mode, for a colour that would sink into the dark sheet; needs 3:1 contrast against it (`#161D1D`) |
| `logo` | lowercase letters and digits | names `logos/<logo>.png` |

### `lists/protected.json`

`{"schema": 1, "groups": [{"name", "packages": {"<package>": "<reason>"}}]}`: packages only one
maker's TVs have that must never be stopped or disabled, one group per maker. The app protects them on
every TV, on top of its built-in list, and refuses a hand-picked Stop or Disable as well as Debloat.
The file can only add: leaving a package out, or giving a built-in one another reason, changes nothing.
A package appears once across all groups. `<reason>` picks the line the app shows and is one of
`system`, `settings`, `play_services`, `keyboard`, `tv_inputs_remote`, `setup_wizard` or `updates`.
Packages any Android TV, Google TV or Fire TV can have belong in the app's built-in list instead.

`warn` is optional: `[{"name", "packages": {"<package>": "<what breaks>"}}]`, packages that can be
turned off but take something with them. The app still lets them go, and shows the line wherever the
app appears, so a new entry needs no app release. `<what breaks>` is one line of at most 120
characters, shown as it is, like `TV sound may get quieter.` Any package may have one, on any maker's
TV; a package appears once across `warn`, and never in `groups` too (a protected app can't be turned
off). Groups are only for people reading the file. Apps older than this section ignore it.

### `logos/<logo>.png`

A PNG at four times its size in dp, at most 288 x 120 pixels (it has to fit the smallest button, 72 x
30 dp) and 64 KB. White or black on transparent reads best: the app recolours it on dark brand
colours. Every logo has a row in `logos/SOURCES.md`. Tellyscope's own `data/streaming.json` names
logos too, so a logo doesn't have to be used in `lists/streaming.json` here.

### `index.json`

`{"schema", "source": {"repo", "commit"}, "devices": [{"id", "name", "match", "reports", "sdk", "file", "sha256"}], "lists": {"<name>": {"file", "sha256"}}, "logos": {"<logo>": {"file", "sha256"}}}`,
one `devices` entry per device file, with `match` copied from `match/<id>.json` (`null` when there is
none), `reports` copied from the device file and `sdk` from `tested.sdk`; `lists` has `launchers`, `labels`, `streaming` and `protected`.
Each `devices` entry is one compact line; the rest is indented like the device files. It is still plain JSON.

## Contributing

- **A TV's debloat list is wrong or missing:** fix it in [cleanyourtv](https://github.com/Gathin23/cleanyourtv). The
  next sync brings it here.
- **Your TV isn't recognised automatically:** add `match/<id>.json` with its `getprop` values and run
  `python3 tools/build.py index`.
- **A streaming service, launcher or app name is missing:** add it to the file under `lists/` (and its
  logo under `logos/`) and run `python3 tools/build.py index`.
- **A new logo** needs a source that is CC0 (like [Simple Icons](https://simpleicons.org)) or tagged
  PD-textlogo on Wikimedia Commons, and a row in `logos/SOURCES.md` with its URL and licence. With
  neither, set the service's name in plain type instead. `check` fails on a logo without a row.
- Before a pull request: `python3 -m unittest discover -s tests` and `python3 tools/build.py check`.

The sync runs daily (and on demand from the Actions tab). It rebuilds `devices/` and opens or refreshes
one pull request from `sync/cleanyourtv`; it force-pushes that branch, so don't commit to it. A pull
request opened by Actions starts no workflows, so the sync starts `Check` on that branch itself.

## Credits

The package lists are derived from cleanyourtv by Gathin and its contributors. See `NOTICE`.

## License

MIT, see `LICENSE`. The upstream lists keep their own MIT notice in `NOTICE`.
