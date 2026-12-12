"""claude.ai Projects stay with the account that has them, on synthetic trees."""

import json
import os
import shutil
import tempfile
import unittest

import bridge_testlib as tl
import bridge

A, B = tl.uid(1), tl.uid(2)
ORG_A, ORG_B = tl.uid(11), tl.uid(22)
SCOPE_A, SCOPE_B = "%s/%s" % (A, ORG_A), "%s/%s" % (B, ORG_B)
SID = tl.uid(7)
MIRRORED = "cg-3a709248-97a4-592b-a732-060656a0797a"  # version 5: an old bridge's
OWN = "cg-ddc767b1-2521-4c82-87f3-2f23e7cdaf8f"  # version 4: made in the app


class ProjectSessionTest(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="bridge-test-")
        self.addCleanup(shutil.rmtree, self.base, True)
        self.state_dir = os.path.join(self.base, "state")
        self.root = tl.make_root(self.base)
        self.a = tl.make_leaf(self.base, A, ORG_A)
        self.b = tl.make_leaf(self.base, B, ORG_B)

    def sync(self):
        return bridge.sync_once(self.root, execute=True, state_dir=self.state_dir,
                                app_running=False)

    def path(self, leaf):
        return os.path.join(leaf, "local_%s.json" % SID)

    def write(self, leaf, marked, title="t", mtime_ns=10 ** 18):
        spawn = {"rcChild": True}
        if marked:
            spawn["projectThreadChild"] = True
        with open(self.path(leaf), "w") as handle:
            json.dump({"id": SID, "title": title, "remoteControlSpawn": spawn}, handle)
        os.utime(self.path(leaf), ns=(mtime_ns, mtime_ns))

    def title(self, leaf):
        with open(self.path(leaf)) as handle:
            return json.load(handle)["title"]

    def test_a_project_session_is_not_copied_to_the_other_account(self):
        self.write(self.a, marked=True)

        self.assertTrue(self.sync().plan.is_empty())

        self.assertFalse(os.path.exists(self.path(self.b)))

    def test_a_remote_session_outside_a_project_still_is(self):
        self.write(self.a, marked=False)

        self.sync()

        self.assertEqual(self.title(self.b), "t")

    def test_a_copy_made_before_is_no_longer_updated_either_way(self):
        self.write(self.a, marked=True, title="home")
        self.write(self.b, marked=False, title="copy", mtime_ns=2 * 10 ** 18)

        self.assertTrue(self.sync().plan.is_empty())

        self.assertEqual((self.title(self.a), self.title(self.b)), ("home", "copy"))

    def test_deleting_the_copy_leaves_the_projects_own_session(self):
        self.write(self.a, marked=True)
        self.write(self.b, marked=False)
        self.sync()
        os.unlink(self.path(self.b))
        tl.write_other(self.b, "deleted_%s" % SID, b"")

        self.assertTrue(self.sync().plan.is_empty())

        self.assertTrue(os.path.exists(self.path(self.a)))

    def test_deleting_the_projects_own_session_leaves_the_unmarked_copy(self):
        # Only the remembered id says the copy was a project's.
        self.write(self.a, marked=True)
        self.write(self.b, marked=False)
        self.sync()
        os.unlink(self.path(self.a))
        tl.write_other(self.a, "deleted_%s" % SID, b"")

        self.assertTrue(self.sync().plan.is_empty())

        self.assertTrue(os.path.exists(self.path(self.b)))


def sections():
    return {"sections": [{"id": "pinned", "kind": "pinned", "order": 0},
                         {"id": MIRRORED, "kind": "manual", "name": "Sprout", "order": 1},
                         {"id": OWN, "kind": "manual", "name": "Mine", "order": 2}],
            "prefsSeeded": True}


def groups():
    return {"groups": [{"id": MIRRORED, "name": "Sprout"}, {"id": OWN, "name": "Mine"}],
            "assignments": {"code:local_1": MIRRORED, "code:local_2": OWN}, "order": {}}


class MirroredSectionTest(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="bridge-test-")
        self.addCleanup(shutil.rmtree, self.base, True)
        self.state_dir = os.path.join(self.base, "state")
        self.leaves = [tl.make_leaf(self.base, A, ORG_A), tl.make_leaf(self.base, B, ORG_B)]

    def check(self, section_value, group_value):
        self.assertEqual([s["id"] for s in section_value["sections"]], ["pinned", OWN])
        self.assertTrue(section_value["prefsSeeded"])
        self.assertEqual([g["id"] for g in group_value["groups"]], [OWN])
        self.assertEqual(group_value["assignments"], {"code:local_2": OWN})

    def test_the_app_config_loses_them_and_keeps_the_users_own(self):
        tl.write_other(self.base, "claude_desktop_config.json", json.dumps(
            {"preferences": {"epitaxyPrefs": {
                "dframe-code-sections": {SCOPE_A: sections(), SCOPE_B: sections()},
                "dframe-group-scopes": {SCOPE_A: groups(), SCOPE_B: groups()}}}},
            indent=2).encode("utf-8"))

        for _ in range(2):
            plan, _, _ = bridge.sync_app_files(self.base, self.leaves, self.state_dir,
                                               execute=True, app_running=False)

        with open(os.path.join(self.base, "claude_desktop_config.json")) as handle:
            prefs = json.load(handle)["preferences"]["epitaxyPrefs"]
        for scope in (SCOPE_A, SCOPE_B):
            self.check(prefs["dframe-code-sections"][scope],
                       prefs["dframe-group-scopes"][scope])
        self.assertEqual(plan.writes, ())

    @unittest.skipUnless(bridge.leveldb_library(), "no LevelDB library")
    def test_the_windows_sidebar_loses_them_and_uploads_the_change(self):
        with open(os.path.join(self.base, "config.json"), "w") as handle:
            json.dump({"lastKnownAccountUuid": A}, handle)
        directory = os.path.join(self.base, bridge.LOCAL_STORAGE_DIR)
        create_leveldb(directory)
        origin = bridge.LOCAL_STORAGE_ORIGIN
        store_key = origin + bridge.LOCAL_STORAGE_SIDEBAR_STORE.encode("ascii")
        sections_key, scopes_key = [origin + name.encode("ascii")
                                    for name in bridge.LOCAL_STORAGE_SIDEBAR]
        pending_key = origin + bridge.LOCAL_STORAGE_SIDEBAR_PENDING.encode("ascii")
        db = bridge.LevelDB(directory, bridge.leveldb_library())
        for key, value in (
                (store_key, json.dumps({"state": {
                    "sidebarWidth": 262, "codeSidebarByScope": {SCOPE_A: sections()},
                    "customGroupsByScope": {SCOPE_A: groups()}}, "version": 3})),
                (sections_key, json.dumps({"value": {SCOPE_A: sections()}, "timestamp": 1})),
                (scopes_key, json.dumps({"value": {SCOPE_A: groups()}, "timestamp": 1})),
                (origin + bridge.LOCAL_STORAGE_SYNC_OWNER.encode("ascii"), A),
                (origin + bridge.LOCAL_STORAGE_SYNC_ORG.encode("ascii"), ORG_A)):
            db.put(key, bridge.encode_local_storage(value))
        db.close()

        writes = [bridge.sync_local_storage_presets(
            self.base, self.state_dir, execute=True, app_running=False,
            leaves=self.leaves)[0].writes for _ in range(2)]

        db = bridge.LevelDB(directory, bridge.leveldb_library())
        try:
            stored = {key: bridge.decode_local_storage(value) for key, value in db.items(origin)}
        finally:
            db.close()
        store = json.loads(stored[store_key])
        self.assertEqual(writes, [4, 0])
        self.assertEqual((store["state"]["sidebarWidth"], store["version"]), (262, 3))
        self.check(store["state"]["codeSidebarByScope"][SCOPE_A],
                   store["state"]["customGroupsByScope"][SCOPE_A])
        self.check(json.loads(stored[sections_key])["value"][SCOPE_A],
                   json.loads(stored[scopes_key])["value"][SCOPE_A])
        self.assertEqual(stored[pending_key], SCOPE_A)


def create_leveldb(directory):
    import ctypes
    os.makedirs(directory)
    lib = ctypes.CDLL(bridge.leveldb_library())
    lib.leveldb_options_create.restype = ctypes.c_void_p
    lib.leveldb_options_set_create_if_missing.argtypes = [ctypes.c_void_p, ctypes.c_ubyte]
    lib.leveldb_open.restype = ctypes.c_void_p
    lib.leveldb_open.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                 ctypes.POINTER(ctypes.c_char_p)]
    lib.leveldb_close.argtypes = [ctypes.c_void_p]
    options = lib.leveldb_options_create()
    lib.leveldb_options_set_create_if_missing(options, 1)
    lib.leveldb_close(lib.leveldb_open(options, directory.encode(),
                                       ctypes.byref(ctypes.c_char_p())))


if __name__ == "__main__":
    unittest.main()
