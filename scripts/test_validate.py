#!/usr/bin/env python3
"""Tests for validate.py: each case breaks a copy of a good profile one way and expects the check to say so.

    python -m unittest scripts/test_validate.py -v
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
VALIDATE = HERE / "validate.py"
GOOD = "Behringer X-TOUCH MINI"


def run(root):
    env = dict(os.environ, PROFILES_ROOT=str(root), GITHUB_ACTIONS="")
    p = subprocess.run([sys.executable, str(VALIDATE)], capture_output=True, text=True, env=env)
    return p.returncode, p.stdout


class ValidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "profiles").mkdir()
        (self.tmp / "img").mkdir()
        shutil.copy(REPO / "profiles" / f"{GOOD}.json", self.tmp / "profiles")
        shutil.copy(REPO / "img" / f"{GOOD}.png", self.tmp / "img")
        self.profile = json.loads((self.tmp / "profiles" / f"{GOOD}.json").read_text())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def save(self, data=None, name=GOOD):
        (self.tmp / "profiles" / f"{GOOD}.json").unlink(missing_ok=True)
        (self.tmp / "profiles" / f"{name}.json").write_text(json.dumps(data or self.profile))

    def expect_error(self, fragment):
        code, out = run(self.tmp)
        self.assertEqual(code, 1, out)
        self.assertIn(fragment, out)

    def test_a_good_profile_passes(self):
        code, out = run(self.tmp)
        self.assertEqual(code, 0, out)
        self.assertIn("0 error(s)", out)

    def test_invalid_json(self):
        (self.tmp / "profiles" / f"{GOOD}.json").write_text("{ not json")
        self.expect_error("not valid JSON")

    def test_name_must_match_the_file(self):
        self.profile["name"] = "Something Else"
        self.save()
        self.expect_error("must match exactly")

    def test_missing_image(self):
        (self.tmp / "img" / f"{GOOD}.png").unlink()
        self.expect_error("no image")

    def test_image_without_a_profile(self):
        shutil.copy(self.tmp / "img" / f"{GOOD}.png", self.tmp / "img" / "Typo Name.png")
        self.expect_error("no profile named “Typo Name”")

    def test_group_refers_to_a_missing_control(self):
        gid = next(iter(self.profile["groups"]))
        self.profile["groups"][gid]["mute"] = ["01NOSUCHCONTROL"]
        self.save()
        self.expect_error("does not exist")

    def test_a_fader_list_must_hold_faders(self):
        gid = next(iter(self.profile["groups"]))
        button = next(i for i, c in self.profile["controls"].items() if c["type"] == "input-button")
        self.profile["groups"][gid]["faders"] = [button]
        self.save()
        self.expect_error("which is a button, not a fader")

    def test_unknown_command(self):
        cid = next(iter(self.profile["controls"]))
        self.profile["controls"][cid]["command"] = "sysex"
        self.save()
        self.expect_error("unknown `command`")

    def test_out_of_range_values(self):
        cid = next(iter(self.profile["controls"]))
        self.profile["controls"][cid]["control"] = 200
        self.profile["controls"][cid]["channel"] = 16
        self.save()
        code, out = run(self.tmp)
        self.assertEqual(code, 1)
        self.assertIn("`control` must be", out)
        self.assertIn("`channel` must be", out)

    def test_no_groups(self):
        self.profile["groups"] = {}
        self.save()
        self.expect_error("no groups")

    def test_names_differing_only_by_capitals(self):
        other = copy.deepcopy(self.profile)
        other["name"] = GOOD.lower()
        (self.tmp / "profiles" / f"{GOOD.lower()}.json").write_text(json.dumps(other))
        shutil.copy(self.tmp / "img" / f"{GOOD}.png", self.tmp / "img" / f"{GOOD.lower()}.png")
        self.expect_error("differs from this one only by capitals")

    def test_an_empty_delta_is_allowed(self):
        # Real files contain `"delta": {}` on buttons.
        cid = next(i for i, c in self.profile["controls"].items() if c["type"] == "input-button")
        self.profile["controls"][cid]["delta"] = {}
        self.save()
        code, out = run(self.tmp)
        self.assertEqual(code, 0, out)

    def test_every_real_profile_in_the_repo_passes(self):
        code, out = run(REPO)
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
