"""claude.ai Projects mirrored as sidebar sections, on synthetic trees."""

import json
import os
import shutil
import tempfile
import unittest
import unittest.mock

import bridge_testlib as tl
import bridge

A, B = tl.uid(1), tl.uid(2)
ORG_A, ORG_B = tl.uid(11), tl.uid(22)
CHAN = "chan_01DtormPo4NGtAxY85ECw4se"
CWD = "/Users/someone/Code"


def builtin_sections():
    return [{"id": "pinned", "kind": "pinned", "order": 0},
            {"id": "routines", "kind": "routines", "order": 1},
            {"id": "sessions", "kind": "sessions", "order": 2}]


class ProjectMirrorTest(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="bridge-test-")
        self.addCleanup(shutil.rmtree, self.base, True)
        self.state_dir = os.path.join(self.base, "state")
        self.transcripts = os.path.join(self.base, "transcripts")
        self.a = tl.make_leaf(self.base, A, ORG_A)
        self.b = tl.make_leaf(self.base, B, ORG_B)

    def project_session(self, session_id, cli, name="Sprout", created=5, channel=CHAN):
        record = {"cwd": CWD, "cliSessionId": cli, "createdAt": created,
                  "remoteControlSpawn": {"projectThreadChild": True, "rcChild": True}}
        for leaf in (self.a, self.b):
            tl.write_other(leaf, "%s.json" % session_id,
                           json.dumps(record).encode("utf-8"))
        first = {"type": "user", "message": {"content": (
            '<wake reason="mention">\n  <project id="%s" type="project">' % channel)}}
        system = {"append": '## Where you are\n\nProject: "%s" (id: `%s`)\n' % (name, channel)}
        path = bridge.transcript_path(self.transcripts, CWD, cli)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(json.dumps(system) + "\n" + json.dumps(first) + "\n")

    def plain_session(self, session_id):
        tl.write_other(self.a, "%s.json" % session_id,
                       json.dumps({"cwd": CWD, "cliSessionId": "x"}).encode("utf-8"))

    def threads(self, save=True):
        return bridge.project_threads([self.a, self.b], self.state_dir,
                                      self.transcripts, save=save)

    def config(self, group_scopes=None):
        prefs = {"dframe-code-sections": {
            "%s/%s" % (A, ORG_A): {"sections": builtin_sections()},
            "%s/%s" % (B, ORG_B): {"sections": builtin_sections()}}}
        if group_scopes is not None:
            prefs["dframe-group-scopes"] = group_scopes
        return {"preferences": {"epitaxyPrefs": prefs}}

    def test_project_sessions_are_grouped_by_the_project_their_transcript_names(self):
        self.project_session("local_s1", "c1", created=1)
        self.project_session("local_s2", "c2", name="Sprout (renamed)", created=9)
        self.plain_session("local_s3")

        projects = self.threads()

        self.assertEqual(projects, {CHAN: {"name": "Sprout (renamed)",
                                           "sessions": ["local_s1", "local_s2"],
                                           "threads": {"local_s1": "", "local_s2": ""},
                                           "jobs": {"local_s1": "", "local_s2": ""}}})

    def test_each_record_is_read_once(self):
        self.project_session("local_s1", "c1")
        self.threads()
        shutil.rmtree(self.transcripts)

        self.assertEqual(self.threads()[CHAN]["sessions"], ["local_s1"])

    def test_a_session_without_its_transcript_yet_is_asked_again(self):
        self.project_session("local_s1", "c1")
        shutil.rmtree(self.transcripts)
        self.assertEqual(self.threads(), {})

        self.project_session("local_s1", "c1")

        self.assertEqual(list(self.threads()), [CHAN])

    def test_every_leaf_gets_a_section_holding_the_projects_sessions(self):
        self.project_session("local_s1", "c1")
        config = self.config()

        bridge.mirror_projects(config, [(A, ORG_A), (B, ORG_B)], self.threads())

        prefs = config["preferences"]["epitaxyPrefs"]
        section_id = bridge.project_section_id(CHAN)
        for key in ("%s/%s" % (A, ORG_A), "%s/%s" % (B, ORG_B)):
            sections = prefs["dframe-code-sections"][key]["sections"]
            self.assertEqual([(s["id"], s["order"]) for s in sections],
                             [("pinned", 0), ("routines", 1), (section_id, 2),
                              ("sessions", 3)])
            self.assertEqual(sections[2]["kind"], "manual")
            self.assertEqual(sections[2]["name"], "Sprout")
            scope = prefs["dframe-group-scopes"][key]
            self.assertEqual(scope["groups"], [{"id": section_id, "name": "Sprout",
                                                "mode": "code"}])
            self.assertEqual(scope["assignments"], {"code:local_s1": section_id})

    def test_a_second_run_changes_nothing(self):
        self.project_session("local_s1", "c1")
        config = self.config()
        projects = self.threads()
        bridge.mirror_projects(config, [(A, ORG_A), (B, ORG_B)], projects)
        before = json.dumps(config, sort_keys=True)

        changed = bridge.mirror_projects(config, [(A, ORG_A), (B, ORG_B)], projects)

        self.assertEqual(changed, [])
        self.assertEqual(json.dumps(config, sort_keys=True), before)

    def test_a_session_the_user_filed_elsewhere_stays_there(self):
        self.project_session("local_s1", "c1")
        key = "%s/%s" % (A, ORG_A)
        config = self.config({key: {"groups": [{"id": "cg-mine", "name": "Mine",
                                                "mode": "code"}],
                                    "assignments": {"code:local_s1": "cg-mine"},
                                    "order": {}}})

        bridge.mirror_projects(config, [(A, ORG_A)], self.threads())

        scope = config["preferences"]["epitaxyPrefs"]["dframe-group-scopes"][key]
        self.assertEqual(scope["assignments"], {"code:local_s1": "cg-mine"})
        self.assertEqual(len(scope["groups"]), 2)

    def test_a_section_made_in_the_app_for_the_project_is_reused(self):
        # The signed-in org's sidebar is synced to the server, so the mirror
        # there is made with the app's own section (2026-12-11); a twin
        # section with the bridge's id must not appear next to it.
        self.project_session("local_s1", "c1", name="Sprout")
        self.project_session("local_s2", "c2", name="Sprout")
        key = "%s/%s" % (A, ORG_A)
        config = self.config({key: {"groups": [{"id": "cg-app", "name": "Sprout",
                                                "mode": "code"}],
                                    "assignments": {"code:local_s1": "cg-app"},
                                    "order": {}}})
        prefs = config["preferences"]["epitaxyPrefs"]
        prefs["dframe-code-sections"][key]["sections"].insert(2, {
            "id": "cg-app", "kind": "manual", "name": "Sprout", "order": 2})

        bridge.mirror_projects(config, [(A, ORG_A)], self.threads())

        self.assertEqual([s["id"] for s in prefs["dframe-code-sections"][key]["sections"]],
                         ["pinned", "routines", "cg-app", "sessions"])
        scope = prefs["dframe-group-scopes"][key]
        self.assertEqual([g["id"] for g in scope["groups"]], ["cg-app"])
        self.assertEqual(scope["assignments"],
                         {"code:local_s1": "cg-app", "code:local_s2": "cg-app"})

    def test_a_section_named_before_the_emoji_is_renamed_not_twinned(self):
        self.project_session("local_s1", "c1", name="Sprout")
        key = "%s/%s" % (A, ORG_A)
        config = self.config()
        prefs = config["preferences"]["epitaxyPrefs"]
        prefs["dframe-code-sections"][key]["sections"].insert(2, {
            "id": "cg-app", "kind": "manual", "name": "Sprout", "order": 2})
        projects = bridge.with_project_emojis(self.threads(), self.state_dir)

        bridge.mirror_projects(config, [(A, ORG_A)], projects)

        sections = prefs["dframe-code-sections"][key]["sections"]
        self.assertEqual([(s["id"], s.get("name")) for s in sections if s["id"] == "cg-app"],
                         [("cg-app", projects[CHAN]["name"])])
        self.assertEqual(len(sections), 4)

    def test_a_leaf_without_a_sidebar_yet_is_left_to_the_app(self):
        self.project_session("local_s1", "c1")
        config = {"preferences": {"epitaxyPrefs": {"dframe-code-sections": {}}}}

        self.assertEqual(bridge.mirror_projects(config, [(A, ORG_A)], self.threads()), [])

    def test_the_sync_writes_the_mirror_into_the_app_config(self):
        self.project_session("local_s1", "c1")
        tl.write_other(self.base, "claude_desktop_config.json",
                       json.dumps(self.config(), indent=2).encode("utf-8"))
        projects = self.threads()

        bridge.sync_app_files(self.base, [self.a, self.b], self.state_dir,
                              execute=True, app_running=False, projects=projects)
        plan, _, _ = bridge.sync_app_files(self.base, [self.a, self.b], self.state_dir,
                                           execute=True, app_running=False,
                                           projects=projects)

        with open(os.path.join(self.base, "claude_desktop_config.json")) as handle:
            prefs = json.load(handle)["preferences"]["epitaxyPrefs"]
        scope = prefs["dframe-group-scopes"]["%s/%s" % (B, ORG_B)]
        self.assertEqual(scope["assignments"],
                         {"code:local_s1": bridge.project_section_id(CHAN)})
        self.assertEqual(plan.writes, ())

    @unittest.skipUnless(bridge.leveldb_library(), "no LevelDB library")
    def test_the_windows_sidebar_copy_gets_the_mirror_too(self):
        self.project_session("local_s1", "c1")
        directory = os.path.join(self.base, bridge.LOCAL_STORAGE_DIR)
        create_leveldb(directory)
        db = bridge.LevelDB(directory, bridge.leveldb_library())
        sections_key, scopes_key = [bridge.LOCAL_STORAGE_ORIGIN + name.encode("ascii")
                                    for name in bridge.LOCAL_STORAGE_SIDEBAR]
        db.put(sections_key, bridge.encode_local_storage(json.dumps(
            {"value": {"%s/%s" % (A, ORG_A): {"sections": builtin_sections()}},
             "tabId": "", "timestamp": 1})))
        # The window's own store wins over the LSS copies on load (2026-12-11:
        # a mirror missing from it vanished from the loaded account).
        store_key = bridge.LOCAL_STORAGE_ORIGIN + b"dframe-store"
        db.put(store_key, bridge.encode_local_storage(json.dumps({"state": {
            "sidebarWidth": 262,
            "codeSidebarByScope": {"%s/%s" % (A, ORG_A): {"sections": builtin_sections(),
                                                          "prefsSeeded": True}},
            "customGroupsByScope": {"%s/%s" % (A, ORG_A): {
                "groups": [], "assignments": {}, "order": {}}}}, "version": 3})))
        db.close()
        projects = self.threads()

        plan, _ = bridge.sync_local_storage_presets(
            self.base, self.state_dir, execute=True, app_running=False,
            leaves=[self.a, self.b], projects=projects)
        again, _ = bridge.sync_local_storage_presets(
            self.base, self.state_dir, execute=True, app_running=False,
            leaves=[self.a, self.b], projects=projects)

        db = bridge.LevelDB(directory, bridge.leveldb_library())
        try:
            stored = {key: json.loads(bridge.decode_local_storage(value))
                      for key, value in db.items(bridge.LOCAL_STORAGE_ORIGIN)}
        finally:
            db.close()
        key = "%s/%s" % (A, ORG_A)
        self.assertEqual((plan.writes, again.writes), (3, 0))
        state = stored[store_key]["state"]
        self.assertEqual((state["sidebarWidth"], stored[store_key]["version"]), (262, 3))
        self.assertEqual(state["customGroupsByScope"][key]["assignments"],
                         {"code:local_s1": bridge.project_section_id(CHAN)})
        self.assertEqual([s["id"] for s in state["codeSidebarByScope"][key]["sections"]],
                         ["pinned", "routines", bridge.project_section_id(CHAN), "sessions"])
        self.assertTrue(state["codeSidebarByScope"][key]["prefsSeeded"])
        self.assertGreater(stored[scopes_key]["timestamp"], 1)
        self.assertEqual(stored[scopes_key]["value"][key]["assignments"],
                         {"code:local_s1": bridge.project_section_id(CHAN)})
        self.assertEqual(len(stored[sections_key]["value"][key]["sections"]), 4)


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


class TwoOrgsCase(unittest.TestCase):
    """One leaf in each of two orgs; ORG_A is the project's home."""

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

    def write(self, leaf, record, mtime_ns):
        path = os.path.join(leaf, "local_%s.json" % tl.uid(7))
        with open(path, "wb") as handle:
            handle.write(json.dumps(record, separators=(",", ":")).encode("utf-8"))
        os.utime(path, ns=(mtime_ns, mtime_ns))

    def read(self, leaf):
        with open(os.path.join(leaf, "local_%s.json" % tl.uid(7)), "rb") as handle:
            return json.loads(handle.read().decode("utf-8"))

    def record(self, marked=True, title="t"):
        spawn = {"ccrSessionId": "cse_1", "folder": CWD, "rcChild": True}
        if marked:
            spawn = {"ccrSessionId": "cse_1", "folder": CWD,
                     "projectThreadChild": True, "rcChild": True}
        return {"sessionId": "local_%s" % tl.uid(7), "title": title,
                "lastActivityAt": 1, "remoteControlSpawn": spawn}


class ProjectThreadMarkTest(TwoOrgsCase):
    """Only the org that has the project keeps the session's project mark:
    the sidebar hides marked sessions, so elsewhere it must go (2026-12-11:
    the mirrored sections on claude2 showed empty)."""

    def test_other_orgs_get_the_session_unmarked_and_it_settles(self):
        self.write(self.a, self.record(), 10 ** 18)

        self.assertEqual(self.sync().applied["copies_written"], 1)

        self.assertTrue(bridge.is_project_thread(self.read(self.a)))
        self.assertFalse(bridge.is_project_thread(self.read(self.b)))
        self.assertEqual(self.read(self.b)["remoteControlSpawn"],
                         {"ccrSessionId": "cse_1", "folder": CWD, "rcChild": True})
        self.assertEqual(self.read(self.b)["title"], "t")
        self.assertTrue(self.sync().plan.is_empty())

    def test_an_edit_made_in_the_other_org_comes_home_marked(self):
        self.write(self.a, self.record(), 10 ** 18)
        self.sync()
        self.write(self.b, self.record(marked=False, title="renamed"), 2 * 10 ** 18)

        self.sync()

        self.assertEqual((self.read(self.a)["title"], self.read(self.b)["title"]),
                         ("renamed", "renamed"))
        self.assertTrue(bridge.is_project_thread(self.read(self.a)))
        self.assertFalse(bridge.is_project_thread(self.read(self.b)))
        self.assertTrue(self.sync().plan.is_empty())

    def test_a_session_already_everywhere_belongs_to_the_loaded_org(self):
        for leaf in (self.a, self.b):
            self.write(leaf, self.record(), 10 ** 18)
        with open(os.path.join(self.base, "config.json"), "w") as handle:
            json.dump({"lastActiveOrgUuid": ORG_B}, handle)

        self.sync()

        self.assertFalse(bridge.is_project_thread(self.read(self.a)))
        self.assertTrue(bridge.is_project_thread(self.read(self.b)))
        self.assertTrue(self.sync().plan.is_empty())

    def test_the_mirror_still_finds_a_session_only_its_home_marks(self):
        self.write(self.a, dict(self.record(), cwd=CWD, cliSessionId="c1",
                                createdAt=5), 10 ** 18)
        self.sync()
        path = bridge.transcript_path(os.path.join(self.base, "t"), CWD, "c1")
        os.makedirs(os.path.dirname(path))
        with open(path, "w") as handle:
            handle.write(json.dumps({"x": '<project id="%s" type="project">' % CHAN}))

        projects = bridge.project_threads([self.b, self.a], self.state_dir,
                                          os.path.join(self.base, "t"))

        self.assertEqual(projects[CHAN]["sessions"], ["local_%s" % tl.uid(7)])


class ProjectTitleTest(TwoOrgsCase):
    """Outside the project's org a project session is titled like its
    claude.ai thread, with the project's emoji in front (2026-12-11)."""

    def project(self, coordinator=None, title_source="auto", n=7, note=""):
        record = dict(self.record(), cwd=CWD, cliSessionId="c%d" % n, createdAt=5,
                      sessionId="local_%s" % tl.uid(n),
                      title="Local session (from a project)", titleSource=title_source)
        path = os.path.join(self.a, "local_%s.json" % tl.uid(n))
        with open(path, "wb") as handle:
            handle.write(json.dumps(record, separators=(",", ":")).encode("utf-8"))
        os.utime(path, ns=(10 ** 18, 10 ** 18))
        path = bridge.transcript_path(os.path.join(self.base, "t"), CWD, "c%d" % n)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        relay = ('<relay from="coordinator" session="session_%s" reason="spawn">\n'
                 '  The note below was written by the coordinator session.\n'
                 '  <note>\n%s\n</note></relay>' % (coordinator, note)
                 if coordinator else "")
        with open(path, "w") as handle:
            handle.write(json.dumps({"type": "user", "message": {"content": (
                relay + '<project id="%s" type="project">' % CHAN)}}) + "\n")
            handle.write(json.dumps({"append": 'Project: "Sprout" (id: `%s`)' % CHAN}))
        self.patch = unittest.mock.patch.object(
            bridge, "default_transcripts_root", lambda: os.path.join(self.base, "t"))
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def state(self, name, data):
        os.makedirs(self.state_dir, exist_ok=True)
        with open(os.path.join(self.state_dir, name), "w") as handle:
            json.dump(data, handle)

    def test_a_spawned_session_takes_its_coordinators_thread_title(self):
        self.project(coordinator="01AW6onCoordinator")
        self.state(bridge.PROJECT_TITLES_FILENAME, {"cse_01AW6onCoordinator": "Fix the audit"})
        self.state(bridge.PROJECT_EMOJIS_FILENAME, {CHAN: "\U0001F331"})

        self.sync()

        self.assertEqual(self.read(self.b)["title"], "\U0001F331 Fix the audit")
        self.assertEqual(self.read(self.a)["title"], "Local session (from a project)")
        self.assertTrue(self.sync().plan.is_empty())

    def test_a_threads_own_session_takes_its_own_title(self):
        self.project(coordinator="01AW6onCoordinator")
        self.state(bridge.PROJECT_TITLES_FILENAME, {"cse_1": "Own", "cse_01AW6onCoordinator": "Other"})

        self.sync()

        self.assertTrue(self.read(self.b)["title"].endswith(" Own"))

    def test_without_a_known_title_the_emoji_leads_the_current_one(self):
        self.project()

        self.sync()

        title = self.read(self.b)["title"]
        self.assertIn(title[:1], "".join(bridge.PROJECT_EMOJI_PALETTE))
        self.assertTrue(title.endswith(" Local session (from a project)"))
        self.assertTrue(self.sync().plan.is_empty())

    def test_a_title_the_user_typed_stays(self):
        self.project(title_source="user")
        self.state(bridge.PROJECT_TITLES_FILENAME, {"cse_1": "Own"})

        self.sync()

        self.assertEqual(self.read(self.b)["title"], "Local session (from a project)")

    def test_sections_carry_the_emoji(self):
        self.state(bridge.PROJECT_EMOJIS_FILENAME, {CHAN: "\U0001F331"})
        projects = bridge.with_project_emojis(
            {CHAN: {"name": "Sprout", "sessions": [], "threads": {}}}, self.state_dir)
        self.assertEqual(projects[CHAN]["name"], "\U0001F331 Sprout")
        self.assertEqual(bridge.with_project_emojis(projects, self.state_dir)[CHAN]["name"],
                         "\U0001F331 Sprout")

    def title_of(self, n):
        with open(os.path.join(self.b, "local_%s.json" % tl.uid(n)), "rb") as handle:
            return json.loads(handle.read().decode("utf-8"))["title"]

    def test_sessions_of_one_thread_lead_with_their_job(self):
        self.project(coordinator="01AW6onCoordinator", n=7,
                     note="Read-only check, change nothing. Compile the iOS Release "
                          "build of PR 6 (branch x) on this Mac.")
        self.project(coordinator="01AW6onCoordinator", n=8, note="Goal: enable FinanceKit.")
        self.state(bridge.PROJECT_TITLES_FILENAME, {"cse_01AW6onCoordinator": "Fix the audit"})
        self.state(bridge.PROJECT_EMOJIS_FILENAME, {CHAN: "\U0001F331"})

        self.sync()

        self.assertEqual(self.title_of(7),
                         "\U0001F331 Compile the iOS Release build\u2026 \u00b7 Fix the audit")
        self.assertEqual(self.title_of(8), "\U0001F331 Enable FinanceKit \u00b7 Fix the audit")
        self.assertTrue(self.sync().plan.is_empty())

    def test_a_job_label_chosen_by_hand_wins(self):
        self.project(coordinator="01AW6onCoordinator", n=7, note="Do a thing.")
        self.project(coordinator="01AW6onCoordinator", n=8, note="Do another.")
        self.state(bridge.PROJECT_TITLES_FILENAME, {"cse_01AW6onCoordinator": "Fix the audit"})
        self.state(bridge.PROJECT_EMOJIS_FILENAME, {CHAN: "\U0001F331"})
        self.state(bridge.PROJECT_JOBS_FILENAME, {"local_%s" % tl.uid(7): "Build PR 6"})

        self.sync()

        self.assertEqual(self.title_of(7), "\U0001F331 Build PR 6 \u00b7 Fix the audit")
        self.assertEqual(self.title_of(8), "\U0001F331 Do another \u00b7 Fix the audit")

    def test_a_thread_with_one_session_keeps_the_plain_title(self):
        self.project(coordinator="01AW6onCoordinator", note="Do a thing.")
        self.state(bridge.PROJECT_TITLES_FILENAME, {"cse_01AW6onCoordinator": "Fix the audit"})
        self.state(bridge.PROJECT_EMOJIS_FILENAME, {CHAN: "\U0001F331"})

        self.sync()

        self.assertEqual(self.title_of(7), "\U0001F331 Fix the audit")
