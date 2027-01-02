import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import build  # noqa: E402

LIST = """\
# Acme Vision 55 projector (model AV55, device acmeone, MediaTek), Android TV 11 (SDK 30),
# build AV.1.2.3 release-keys.
#
# Stock launcher: com.google.android.tvlauncher. Notes that mention com.example.prose (in prose) stay out.
#
# DO NOT DISABLE on Acme (projector hardware):
# com.acme.keystone                    # keystone correction
# com.acme.hdmi

# Telemetry and feedback
com.acme.reporter                      # usage reporter
com.google.android.feedback
# com.acme.updater                     # firmware updater, kept

# Kept on this unit: uncomment if you don't use them
# com.netflix.ninja
com.acme.reporter                      # listed twice upstream by mistake
"""


class ParseList(unittest.TestCase):
    def setUp(self):
        self.d = build.parse_list(LIST)

    def test_header(self):
        self.assertEqual(self.d["name"], "Acme Vision 55 projector")
        self.assertEqual(self.d["tested"], {"os": "Android TV 11", "sdk": 30, "build": "AV.1.2.3"})
        self.assertEqual(self.d["launcher"], "com.google.android.tvlauncher")

    def test_keep_comes_from_a_do_not_disable_heading(self):
        self.assertEqual([p["pkg"] for p in self.d["keep"]], ["com.acme.keystone", "com.acme.hdmi"])
        self.assertEqual(self.d["keep"][0]["note"], "keystone correction")
        self.assertNotIn("optional", self.d["keep"][0])

    def test_groups(self):
        g = self.d["groups"][0]
        self.assertEqual(g["title"], "Telemetry and feedback")
        self.assertEqual(g["packages"], [
            {"pkg": "com.acme.reporter", "note": "usage reporter"},
            {"pkg": "com.google.android.feedback"},
            {"pkg": "com.acme.updater", "note": "firmware updater, kept", "optional": True},
        ])

    def test_commented_under_an_uncomment_heading_is_optional_not_keep(self):
        g = self.d["groups"][1]
        self.assertEqual(g["packages"], [{"pkg": "com.netflix.ninja", "optional": True}])

    def test_prose_never_becomes_a_package(self):
        names = [p["pkg"] for g in self.d["groups"] for p in g["packages"]]
        self.assertNotIn("com.example.prose", names)

    def test_a_name_listed_twice_keeps_its_first_entry(self):
        names = [p["pkg"] for g in self.d["groups"] for p in g["packages"]]
        self.assertEqual(names.count("com.acme.reporter"), 1)

    def test_an_active_entry_wins_over_a_commented_copy_above_it(self):
        d = build.parse_list("# T (SDK 30)\n\n# Removed before\n# com.a.b\n# com.c.d\n\n# Junk\ncom.a.b\n")
        self.assertEqual(d["groups"], [
            {"title": "Removed before", "packages": [{"pkg": "com.c.d", "optional": True}]},
            {"title": "Junk", "packages": [{"pkg": "com.a.b"}]},
        ])

    def test_two_commented_copies_keep_the_first(self):
        d = build.parse_list("# T (SDK 30)\n\n# First\n# com.a.b  # one\n\n# Second\n# com.a.b  # two\n")
        self.assertEqual(d["groups"], [{"title": "First", "packages": [{"pkg": "com.a.b", "note": "one", "optional": True}]}])

    def test_keep_wins_over_a_list_entry(self):
        d = build.parse_list("# T (SDK 30)\n\n# Do not disable:\n# com.a.b\n\n# Junk\ncom.a.b\ncom.c.d\n")
        self.assertEqual([p["pkg"] for p in d["keep"]], ["com.a.b"])
        self.assertEqual([p["pkg"] for g in d["groups"] for p in g["packages"]], ["com.c.d"])

    def test_build_is_an_id_not_the_next_word(self):
        for prose, want in [
            ("Android TV 14, firmware UKR1.260308 Build UKR1.260308, incremental 3272", "UKR1.260308"),
            ("Same board and firmware build as examples/tcl-c755-google-tv", None),
            ("the build is the same. Android 11 (SDK 30), build RP1A.200720.011", "RP1A.200720.011"),
            ("Android 9 (PPR1.180610.011), build date 20230208, locale zh-CN", None),
        ]:
            d = build.parse_list(f"# {prose}\n\n# Junk\ncom.a.b\n")
            self.assertEqual(d["tested"]["build"], want, prose)

    def test_a_package_named_in_the_header_leaves_it_the_header(self):
        # Like xiaomi-smart-projector-c025rgn, whose header lists what the factory left disabled.
        d = build.parse_list("# Acme P1 (model P1), Android 14 (SDK 34)\n# Factory-disabled on this unit:\n#   com.a.b\n\n# Junk\ncom.c.d\n")
        self.assertEqual(d["name"], "Acme P1")
        self.assertEqual(d["tested"]["sdk"], 34)
        self.assertEqual([g["title"] for g in d["groups"]], ["Junk"])
        self.assertEqual([p["pkg"] for g in d["groups"] for p in g["packages"]], ["com.c.d"])

    def test_an_uncommented_package_after_prose_stays_a_list_entry(self):
        d = build.parse_list("# Acme P1 (model P1)\n# Disable these:\ncom.a.b\ncom.a.c\n")
        self.assertEqual([p["pkg"] for g in d["groups"] for p in g["packages"]], ["com.a.b", "com.a.c"])
        self.assertEqual(d["name"], "")

    def test_shell_metacharacters_are_not_package_names(self):
        d = build.parse_list("# T\n\n# Bad\ncom.a.b;reboot\n$(reboot)\ncom.ok.one\n")
        self.assertEqual([p["pkg"] for g in d["groups"] for p in g["packages"]], ["com.ok.one"])
        for bad in ("com.a.b;reboot", "com.a b", "-x.y", "a", "com.a.b\n"):
            self.assertIsNone(build.PACKAGE.fullmatch(bad), bad)


class Reports(unittest.TestCase):
    MOGO = {"tv": "XGIMI MoGo 2 / MoGo 2 Pro projector (MoGo, xgimiapollo, pokemon)", "brand": "XGIMI"}
    MOGO_HEADER = """\
# XGIMI MoGo 2 projector (model MoGo, device xgimiapollo, product pokemon), Android TV 11 (SDK 30),
# build RTT0.211222.001 / 2.13.192 release-keys.
#
# Second unit (MoGo 2 Pro by its Cast name, same model MoGo, device xgimiapollo): the model's own notes.
"""

    def test_labelled_values_and_sibling_names(self):
        self.assertEqual(build.reports(self.MOGO_HEADER, self.MOGO), {
            "model": ["MoGo"], "device": ["xgimiapollo"], "product": ["pokemon"], "names": ["MoGo 2 Pro projector"]})

    def test_only_the_first_paragraph_counts(self):
        self.assertNotIn("Cast", str(build.reports(self.MOGO_HEADER, None)))

    def test_the_acme_header(self):
        r = build.reports(LIST, None)
        self.assertEqual((r["model"], r["device"]), (["AV55"], ["acmeone"]))

    def test_fingerprint_flavor(self):
        r = build.reports("# TCL L40S66E (device C06, TCL client type TCL-LA-MT9221-01, 1 GB RAM),\n"
                          "# fingerprint TCL/C06_2K_GB/C06:11/AR2101/AR14:user/release-keys, MediaTek mt9221\n"
                          "# firmware BRAVIA_VH2_PA-user 10 QTG3.200305.006", None)
        self.assertEqual(r["device"], ["C06"])
        self.assertEqual(r["product"], ["BRAVIA_VH2_PA", "C06_2K_GB"])
        self.assertNotIn("codes", r)

    def test_a_nested_bracket_leaves_no_bracket_on_a_code(self):
        r = build.reports("", {"tv": "TCL UnionTV (Realtek MT9676 (persist.tcl.client_type TCL-LA-RT41KB-S1), "
                                     "board V8-R51MT05-LF1V652 (G03_4K_GB)), Latin America"})
        self.assertEqual(r["codes"], ["V8-R51MT05-LF1V652", "G03_4K_GB"])

    def test_an_amazon_code_is_the_model(self):
        r = build.reports("", {"tv": "Amazon Fire TV Stick 4K, 2nd gen 2023 (AFTKM, karat), Brazil"})
        self.assertEqual(r["model"], ["AFTKM"])
        self.assertEqual(r["codes"], ["karat"])
        r = build.reports("", {"tv": "Insignia 42\" F20 Fire TV (NS-42F201NA22, AFTEAMR311, blanche)"})
        self.assertEqual(r["model"], ["AFTEAMR311"])
        self.assertEqual(r["codes"], ["NS-42F201NA22", "blanche"])

    def test_quoted_and_getprop_models(self):
        r = build.reports('# Philips 55OLED708/12, Poland\n# ro.product.model=Philips Google TV TA1  ro.product.device=PH1M_WW_9972\n'
                          '# Sony (model string "BRAVIA 4K GB ATV3"), ro.product.model is "SmartTV 4K FFM"', None)
        self.assertEqual(r["model"], ["SmartTV 4K FFM", "Philips Google TV TA1", "BRAVIA 4K GB ATV3"])
        self.assertEqual(r["device"], ["PH1M_WW_9972"])

    def test_prose_is_not_a_value(self):
        r = build.reports("# Acme 55 (the device's remote, model AI PONT, product no. 02605), device name shown", None)
        self.assertNotIn("device", r)
        self.assertNotIn("model", r)
        self.assertNotIn("product", r)

    def test_tv_json_bracket(self):
        r = build.reports("", {"tv": "Sony BRAVIA KD-55XF8096 (2018, \"BRAVIA 4K GB ATV3\", BRAVIA_ATV3_4K_EU, MediaTek MT5891), Spain; second unit KD-43XF8096, Ukraine"})
        self.assertEqual(r["model"], ["BRAVIA 4K GB ATV3"])
        self.assertEqual(r["codes"], ["BRAVIA_ATV3_4K_EU"])
        self.assertEqual(r["names"], ["KD-43XF8096"])

    def test_prose_words_after_a_label(self):
        for line in ("odm/vendor/system partitions report MiTV-MOOQ1, only ro.product.model says MOOQ3.",
                     "Third unit: the same model again (system language es-ES).",
                     "Check the PatchWall block and the device doc before disabling it.",
                     "Only the product layer is renamed BenQ_GP01.",
                     "The model is unconfirmed, the label is unknown, model not set, ro.product.model properties.",
                     "Device are, device differs, device strings, product identity, product codename here.",
                     "Brand model reports, model examples, model ro.product.model, US model Android TV 9."):
            r = build.reports("# " + line, None)
            for key in ("model", "device", "product"):
                self.assertNotIn(key, r, line)

    def test_unquoted_getprop_model_is_read_whole_or_not_at_all(self):
        r = build.reports("# Vu Premium FHD 43-inch (ro.product.model Smart 2K ATV4, device hamamatsucho), India", None)
        self.assertEqual(r["model"], ["Smart 2K ATV4"])
        r = build.reports("# TCL 65X10 QLED, reports ro.product.model BeyondTV2 / device BeyondTV", None)
        self.assertEqual(r["model"], ["BeyondTV2"])
        self.assertNotIn("model", build.reports("# ro.product.model Smart 2K ATV4 on this unit while the box says 43", None))

    def test_bare_model_is_read_whole_or_not_at_all(self):
        r = build.reports('# Haier Smart TV S4 50" (model Haier Android TV FF Pro, product HaierATVT31FFM, device daan, '
                          "CVTE board, MediaTek m7632), Android TV 14", None)
        self.assertNotIn("model", r)
        self.assertEqual(r["product"], ["HaierATVT31FFM"])
        r = build.reports("# Also XGIMI Halo+ (same model XK03H and device xgimigalileo), build RT.3.24.327", None)
        self.assertEqual(r["model"], ["XK03H"])
        self.assertEqual(build.reports("# XGIMI Horizon S Pro (model XK03H. Tested on one unit)", None)["model"], ["XK03H"])

    def test_another_lists_values_are_not_read(self):
        r = build.reports('# Aiwa AI PONT (device osaka). Same "AI PONT" family as examples/rca-ai-pont '
                          "(device redwood, stock tvlauncher) and examples/benq-e55-760.", None)
        self.assertEqual(r["device"], ["osaka"])
        r = build.reports("# Mecool KM2 (device LAS). Not the KM2 Plus (examples/mecool-km2-plus/, device YYC).", None)
        self.assertEqual(r["device"], ["LAS"])

    def test_chip_names_are_not_models(self):
        self.assertNotIn("model", build.reports("# Tesla Q55E655GUS, MediaTek mt5896 (SoC model MT9676).", None))
        r = build.reports("", {"tv": 'TCL / FFalcon China (tcl9655_cn, MediaTek MT9655 "merak", UTT2.250416.001 AU01)'})
        self.assertNotIn("model", r)

    def test_year_before_model_and_second_tested_model(self):
        r = build.reports("# Philips 55PUS7503/12 (TP Vision TPM171E, device PH7M_EU_5596), Europe, 2018 model "
                          "Second tested model: Philips 50PUS7303/12, Europe", None)
        self.assertNotIn("model", r)
        self.assertIn("Philips 50PUS7303/12", r["names"])
        self.assertEqual(build.reports('# TCL Smart TV Pro, Android 12 Model "Smart TV Pro", device G08', None)["model"],
                         ["Smart TV Pro"])

    def test_names_are_retail_names(self):
        for tv, names in (('Hotack Smart2K (pjt), also sold as "Whale TV 95C8"', None),
                          ("TCL 75P8K / 55 (G10)", None),
                          ("Byintek U4 / 1080P (U4)", None),
                          ("Fire TV Stick Lite / HD, 1st gen 2020 (sheldon)", None),
                          ("TCL ES560 / likely 32ES560 (G06)", ["32ES560"]),
                          ("TCL C845X2 / 75C845X2, UK/Europe (G10)", ["75C845X2"])):
            self.assertEqual(build.reports("", {"tv": tv}).get("names"), names, tv)
        self.assertEqual(build.reports('# Hotack Smart2K, device name "Whale TV 95C8"', None)["names"], ["Whale TV 95C8"])


class Index(unittest.TestCase):
    def test_every_device_is_listed_and_unmatched_ones_have_null_match(self):
        index = build.build_index()
        files = sorted(f.name for f in (build.ROOT / "devices").glob("*.json"))
        self.assertEqual([d["file"] for d in index["devices"]], [f"devices/{f}" for f in files])
        by_id = {d["id"]: d for d in index["devices"]}
        for d in index["devices"]:
            matched = (build.ROOT / "match" / f"{d['id']}.json").is_file()
            self.assertEqual(d["match"] is not None, matched, d["id"])
        self.assertIsNone(by_id["xgimi-horizon-s-pro"]["match"])
        self.assertEqual(by_id["philips-55oled708"]["match"]["manufacturer"], ["TPV"])
        self.assertEqual(by_id["xgimi-mogo-2"]["reports"]["model"], ["MoGo"])
        self.assertEqual(by_id["xgimi-mogo-2"]["reports"]["device"], ["xgimiapollo"])
        self.assertEqual([d["id"] for d in index["devices"] if "xgimiapollo" in d["reports"].get("device", [])],
                         ["xgimi-mogo-2"])


class KeepCommit(unittest.TestCase):
    def device(self, commit, packages=("com.acme.reporter",)):
        return {"schema": 1, "id": "acme-55", **build.parse_list("\n".join(packages)),
                "source": {"repo": build.UPSTREAM, "path": "examples/acme-55/debloat.txt", "commit": commit}}

    def test_an_unchanged_list_keeps_its_old_commit(self):
        self.assertEqual(build.keep_commit(self.device("new"), self.device("old"))["source"]["commit"], "old")

    def test_a_changed_or_new_list_takes_the_new_commit(self):
        changed = self.device("new", ("com.acme.reporter", "com.acme.updater"))
        self.assertEqual(build.keep_commit(changed, self.device("old"))["source"]["commit"], "new")
        self.assertEqual(build.keep_commit(self.device("new"), None)["source"]["commit"], "new")


class RealLists(unittest.TestCase):
    """The committed devices/ files must still parse to the shape the app reads."""

    def test_every_device_file(self):
        import json
        files = sorted((build.ROOT / "devices").glob("*.json"))
        for f in files:
            with self.subTest(file=f.name):
                d = json.loads(f.read_text(encoding="utf-8"))
                self.assertEqual(d["schema"], build.SCHEMA)
                self.assertEqual(d["id"] + ".json", f.name)
                self.assertTrue(d["groups"] or d["keep"])
                for g in d["groups"]:
                    for p in g["packages"]:
                        self.assertRegex(p["pkg"], "^" + build.PACKAGE.pattern + "$")
                self.assertLessEqual(set(d["reports"]), set(build.REPORT_KEYS))
                for key, values in d["reports"].items():
                    self.assertTrue(values)
                    self.assertTrue(all(isinstance(v, str) and v.strip() for v in values), key)


class Lists(unittest.TestCase):
    """lists/ and logos/: the app drops an entry it can't read, so check has to catch it first."""

    def setUp(self):
        import shutil
        import tempfile
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        for d in ("lists", "logos"):
            shutil.copytree(build.ROOT / d, self.root / d)
        self.real, build.ROOT = build.ROOT, self.root
        self.addCleanup(setattr, build, "ROOT", self.real)

    def edit(self, name, change):
        import json
        path = self.root / "lists" / f"{name}.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        change(data)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_the_committed_lists_and_logos_pass(self):
        self.assertEqual(build.check_lists(), [])

    def test_the_index_lists_every_list_and_logo(self):
        build.ROOT = self.real
        index = build.build_index()
        self.assertEqual(sorted(index["lists"]), sorted(build.LISTS))
        self.assertEqual(sorted(index["logos"]), sorted(f.stem for f in (self.real / "logos").glob("*.png")))

    def test_a_bad_service_is_caught(self):
        def bad(d):
            d["groups"][0]["services"][0].update({"color": "red", "packages": ["com.netflix.ninja; reboot"]})
        self.edit("streaming", bad)
        errors = "\n".join(build.check_lists())
        self.assertIn("'color' must be #RRGGBB", errors)
        self.assertIn("not a package name", errors)

    def test_a_dark_fill_that_sinks_into_the_sheet_is_caught(self):
        self.edit("streaming", lambda d: d["groups"][0]["services"][0].update({"dark": "#202020"}))
        self.assertIn("under 3:1", "\n".join(build.check_lists()))

    def test_contrast_matches_the_app(self):
        self.assertAlmostEqual(build.contrast("#FFFFFF", "#000000"), 21.0)
        self.assertGreaterEqual(build.contrast("#E50914", build.DARK_SHEET), 3)  # Netflix's, which the app's test passed

    def test_a_missing_logo_is_caught_and_an_unused_one_is_not(self):
        # Tellyscope's own data/ names logos this frozen list doesn't, so a logo no service here uses is fine.
        self.edit("streaming", lambda d: d["groups"][0]["services"][0].update({"logo": "nosuchlogo"}))
        errors = "\n".join(build.check_lists())
        self.assertIn("logos/nosuchlogo.png is missing", errors)
        self.assertNotIn("uses it", errors)

    def test_a_launcher_cannot_ask_for_an_accessibility_service(self):
        self.edit("launchers", lambda d: d["launchers"][0].update({"accessibility": True}))
        self.assertIn("unknown keys ['accessibility']", "\n".join(build.check_lists()))

    def test_bad_install_fields_are_caught(self):
        self.edit("launchers", lambda d: d["launchers"][1].update({
            "signers": ["F6697BF4"], "max_mb": 1000, "releases": "https://example.com/apk", "fire_os": False}))
        errors = "\n".join(build.check_lists())
        self.assertIn("'signers' must be a non-empty list", errors)
        self.assertIn("'max_mb' must be a whole number from 1 to 256", errors)
        self.assertIn("'releases' must be https://github.com/<owner>/<repo>/releases", errors)
        self.assertIn("'fire_os' can only be true", errors)

    def test_releases_cannot_name_dot_or_dot_dot(self):
        for repo in (".", ".."):
            self.edit("launchers", lambda d: d["launchers"][0].update({"releases": f"https://github.com/x/{repo}/releases"}))
            self.assertIn("'releases' must be https://github.com/<owner>/<repo>/releases", "\n".join(build.check_lists()))

    def test_fire_os_is_one_launcher_with_signers(self):
        self.edit("launchers", lambda d: d["launchers"][1].update({"fire_os": True}))
        errors = "\n".join(build.check_lists())
        self.assertIn("'fire_os' needs 'signers'", errors)
        self.assertIn("'fire_os' is on 2 launchers", errors)

    def test_a_bad_protected_entry_is_caught(self):
        def bad(d):
            d["groups"][0]["packages"].update({"org.droidtv.eum": "home_screen", "not a package": "system"})
            d["groups"].append({"name": "Twice", "packages": {"org.droidtv.settings": "settings"}})
        self.edit("protected", bad)
        errors = "\n".join(build.check_lists())
        self.assertIn("org.droidtv.eum: reason must be one of", errors)
        self.assertIn("not a package name", errors)
        self.assertIn("org.droidtv.settings is listed twice", errors)

    def test_a_bad_warning_is_caught(self):
        def bad(d):
            d["warn"] = [{"name": "Bad", "packages": {
                "org.droidtv.settings": "Settings stop opening.",
                "com.acme.long": "x" * (build.WARN_MAX + 1),
                "com.acme.two": "One.\nTwo.",
            }}, {"name": "Again", "packages": {"com.acme.two": "Two."}}]
        self.edit("protected", bad)
        errors = "\n".join(build.check_lists())
        self.assertIn("org.droidtv.settings is protected", errors)
        self.assertIn("com.acme.long: the warning must be one line", errors)
        self.assertIn("com.acme.two: the warning must be one line", errors)
        self.assertIn("com.acme.two is listed twice", errors)

    def test_a_logo_without_a_source_row_is_caught(self):
        sources = self.root / "logos" / "SOURCES.md"
        sources.write_text(sources.read_text(encoding="utf-8").replace("| netflix |", "| other |"), encoding="utf-8")
        self.assertIn("logos/netflix.png: needs a row in logos/SOURCES.md", "\n".join(build.check_lists()))

    def test_an_oversized_logo_is_caught(self):
        big = build.PNG + b"\x00\x00\x00\x0dIHDR" + (1000).to_bytes(4, "big") + (40).to_bytes(4, "big")
        (self.root / "logos" / "netflix.png").write_bytes(big)
        self.assertIn("1000x40 is over 288x120", "\n".join(build.check_lists()))



class CheckDevicesTest(unittest.TestCase):
    """devices/: the app drops a list without a name, so check has to catch it first."""

    def test_an_empty_name_fails_check(self):
        import contextlib
        import io
        import json
        import shutil
        import tempfile
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        for d in ("devices", "match", "lists", "logos"):
            shutil.copytree(build.ROOT / d, root / d)
        shutil.copy(build.ROOT / "index.json", root / "index.json")
        real, build.ROOT = build.ROOT, root
        self.addCleanup(setattr, build, "ROOT", real)
        path = root / "devices" / "acer-ar3-r3.json"
        device = json.loads(path.read_text(encoding="utf-8"))
        device["name"] = ""
        path.write_text(build.dump(device), encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(build.check(), 1)
        self.assertIn("devices/acer-ar3-r3.json: 'name' must be a non-empty string", err.getvalue())


class CheckReaderTest(unittest.TestCase):
    """index.json as the released apps read it: a row they drop is a TV they can't show."""

    def setUp(self):
        import json
        self.index = json.loads((build.ROOT / "index.json").read_text(encoding="utf-8"))

    def errors(self):
        import json
        return "\n".join(build.check_reader(json.dumps(self.index)))

    def test_the_committed_index_reads(self):
        self.assertEqual(self.errors(), "")

    def test_a_row_the_app_drops_fails(self):
        rows = self.index["devices"]
        rows[0]["sha256"] = "x"
        rows[1]["name"] = "\u200e "
        rows[2]["sdk"] = "34"
        rows[3]["file"] = "devices/a b.json"
        e = self.errors()
        for line in ("row 1: 'sha256'", "row 2: 'name'", "row 3: 'sdk'", "row 4: 'file'"):
            self.assertIn(line, e)

    def test_an_id_unlike_its_device_file_fails(self):
        self.index["devices"][0]["id"] = "acer-other"
        self.assertIn("devices/acer-ar3-r3.json: the app needs", self.errors())

    def test_too_deep_or_too_big_fails(self):
        self.assertEqual(build.depth('{"a": "[[[", "b": [[{}]]}'), 4)
        self.assertIn("nested over 32", "\n".join(build.check_reader('{"x": ' + "[" * 33 + "]" * 33 + "}")))
        self.assertIn("over 2097152 bytes", "\n".join(build.check_reader('{"x": "' + "a" * (2 << 20) + '"}')))


if __name__ == "__main__":
    unittest.main()
