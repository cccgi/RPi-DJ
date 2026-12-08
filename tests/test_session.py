import sys
import stat
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from session import LocalAdapter, REARM_NS, SessionError, SessionPaths, Supervisor


class FakeChild:
    def __init__(self, pid=41, ignore_term=False):
        self.pid, self.ignore_term, self.exit_code = pid, ignore_term, None
        self.calls = []
    def poll(self): return self.exit_code
    def terminate(self): self.calls.append('term'); self.exit_code = None if self.ignore_term else 0
    def kill(self): self.calls.append('kill'); self.exit_code = -9
    def wait(self, timeout=None):
        self.calls.append(f'wait:{timeout}')
        if self.exit_code is None: raise TimeoutError()
        return self.exit_code


class FakeAdapter:
    def __init__(self):
        self.now = 100; self.files = {}; self.logs = []; self.locked = False
        self.gate_ok = True; self.gate_reasons = []; self.device = {'usb_instance':'/sys/3-1:1:5'}
        self.device_reasons = ['DEVICE_NOT_FOUND']; self.children = []; self.spawned = []; self.ids = iter([
            '00000000-0000-0000-0000-000000000001', '00000000-0000-0000-0000-000000000002'])
        self._uid, self._user = 1001, 'dj'
    def uid(self): return self._uid
    def username(self): return self._user
    def monotonic_ns(self): return self.now
    def new_uuid(self): return next(self.ids)
    def boot_id(self): return '00000000-0000-0000-0000-0000000000b0'
    def acquire_lock(self):
        if self.locked: return False
        self.locked=True; return True
    def release_lock(self): self.locked=False
    def read_json(self, n): return self.files.get(n)
    def write_json(self,n,v): self.files[n]=dict(v)
    def unlink(self,n): self.files.pop(n, None)
    def append_log(self,line): self.logs.append(line)
    def gates(self): return self.gate_ok, self.gate_reasons, '/var/lib/rpi-dj/profiles/2gb/mixxx', ['--safe-mode']
    def resolve(self): return self.device, ([] if self.device else self.device_reasons)
    def spawn(self, argv):
        self.spawned.append(argv); c=FakeChild(40+len(self.children)); self.children.append(c); return c
    def sleep(self, seconds): self.now += int(seconds*1_000_000_000)


class SessionTests(unittest.TestCase):
    def make(self):
        a=FakeAdapter(); s=Supervisor(a); return a,s
    def test_normal_start_has_exact_argv_and_running_latch(self):
        a,s=self.make(); s.start()
        self.assertEqual(s.state,'RUNNING'); self.assertEqual(a.spawned, [['/usr/bin/mixxx','--full-screen','--settings-path','/var/lib/rpi-dj/profiles/2gb/mixxx','--safe-mode']])
        self.assertEqual(a.files['state']['pid'], 40); self.assertEqual(a.files['fault']['state'],'running')
    def test_absent_device_waits_without_launch(self):
        a,s=self.make(); a.device=None; s.start(); self.assertEqual(s.state,'WAIT_DEVICE'); self.assertFalse(a.spawned)
    def test_second_instance_is_rejected(self):
        a,s=self.make(); a.locked=True
        with self.assertRaisesRegex(SessionError,'ALREADY'): s.start()
    def test_loss_keeps_gui_visible_and_degrades(self):
        a,s=self.make(); s.start(); a.device=None; s.step()
        self.assertEqual(s.state,'DEGRADED'); self.assertEqual(a.children[0].calls,[]); self.assertIs(s.child,a.children[0])
    def test_same_path_new_incarnation_faults(self):
        a,s=self.make(); s.start(); a.device={'usb_instance':'/sys/3-1:1:6'}; s.step(); self.assertEqual(s.state,'FAULT')
    def test_crash_faults_no_restart(self):
        a,s=self.make(); s.start(); a.children[0].exit_code=7; s.step(); self.assertEqual(s.state,'FAULT'); self.assertEqual(len(a.spawned),1)
    def test_term_ignored_is_killed_and_reaped_on_shutdown(self):
        a,s=self.make(); s.start(); a.children[0].ignore_term=True; s.shutdown()
        self.assertEqual(a.children[0].calls,['term','wait:5','kill','wait:5'])
    def test_replug_without_arm_never_restarts(self):
        a,s=self.make(); s.start(); child=a.children[0]; a.device=None; s.step(); self.assertEqual(s.state,'DEGRADED'); self.assertIs(s.child,child); a.device={'usb_instance':'/sys/3-1:1:5'}; s.step(); self.assertEqual(s.state,'RUNNING'); self.assertEqual(len(a.spawned),1)
    def test_valid_arm_rechecks_and_launches_once(self):
        a,s=self.make(); s.start(); a.children[0].exit_code=7; s.step(); s.step(); s.arm(s.nonce); s.step()
        self.assertEqual(s.state,'RUNNING'); self.assertEqual(len(a.spawned),2); self.assertNotIn('arm',a.files)
    def test_expired_arm_is_consumed(self):
        a,s=self.make(); s.start(); a.children[0].exit_code=7; s.step(); s.step(); s.arm(s.nonce); a.now += REARM_NS+1; s.step()
        self.assertEqual(s.state,'READY_REARM'); self.assertEqual(len(a.spawned),1); self.assertNotIn('arm',a.files)
    def test_wrong_nonce_and_uid_rejected(self):
        a,s=self.make(); s.start(); a.children[0].exit_code=7; s.step(); s.step()
        with self.assertRaises(SessionError): s.arm('00000000-0000-0000-0000-000000000099')
        a._uid=0
        with self.assertRaises(SessionError): s.arm(s.nonce)
    def test_prior_fault_reaches_ready_rearm_on_device(self):
        a,s=self.make(); a.files['fault']={'state':'fault','consecutive_faults':1}; s.start(); self.assertEqual(s.state,'FAULT'); s.step(); self.assertEqual(s.state,'READY_REARM'); self.assertFalse(a.spawned)
    def test_missing_profile_gate_faults(self):
        a,s=self.make(); a.gate_ok=False; a.gate_reasons=['PROFILE_LOCK_MISSING']; s.start(); self.assertEqual(s.state,'FAULT'); self.assertFalse(a.spawned)
    def test_root_and_wrong_user_rejected(self):
        a,s=self.make(); a._uid=0
        with self.assertRaises(SessionError): s.start()
        a,s=self.make(); a._user='rpi'
        with self.assertRaises(SessionError): s.start()
    def test_clean_shutdown_reaps_and_releases_lock(self):
        a,s=self.make(); s.start(); s.shutdown(); self.assertEqual(s.state,'STOPPED'); self.assertFalse(a.locked); self.assertEqual(a.files['fault']['state'],'clean')


class LocalAdapterDirectoryTests(unittest.TestCase):
    runtime = Path('/run/user/1001')
    state = Path('/var/lib/rpi-dj')

    def paths(self):
        return SessionPaths(self.runtime, self.state, 1024)

    @staticmethod
    def directory(mode=0o700, uid=1001):
        return SimpleNamespace(st_mode=stat.S_IFDIR | mode, st_uid=uid)

    def adapter_with_metadata(self, *metadata):
        return mock.patch('session.os.geteuid', return_value=1001, create=True), mock.patch(
            'session.os.lstat', side_effect=metadata)

    def test_accepts_existing_private_runtime_and_state_directories(self):
        uid, lstat = self.adapter_with_metadata(self.directory(), self.directory())
        with uid, lstat:
            LocalAdapter(self.paths(), 'dj', 'profile', Path('/etc/rpi-dj'))

    def test_rejects_missing_runtime_directory_without_creating_it(self):
        uid, lstat = self.adapter_with_metadata(FileNotFoundError())
        with uid, lstat, mock.patch('session.os.mkdir') as mkdir:
            with self.assertRaisesRegex(SessionError, 'XDG_RUNTIME_DIR_INVALID'):
                LocalAdapter(self.paths(), 'dj', 'profile', Path('/etc/rpi-dj'))
        mkdir.assert_not_called()

    def test_rejects_symlink_runtime_directory(self):
        symlink = SimpleNamespace(st_mode=stat.S_IFLNK | 0o777, st_uid=1001)
        uid, lstat = self.adapter_with_metadata(symlink)
        with uid, lstat:
            with self.assertRaisesRegex(SessionError, 'XDG_RUNTIME_DIR_INVALID'):
                LocalAdapter(self.paths(), 'dj', 'profile', Path('/etc/rpi-dj'))

    def test_rejects_non_private_runtime_or_state_directory(self):
        uid, lstat = self.adapter_with_metadata(self.directory(0o755), self.directory())
        with uid, lstat:
            with self.assertRaisesRegex(SessionError, 'XDG_RUNTIME_DIR_INVALID'):
                LocalAdapter(self.paths(), 'dj', 'profile', Path('/etc/rpi-dj'))
        uid, lstat = self.adapter_with_metadata(self.directory(), self.directory(0o755))
        with uid, lstat:
            with self.assertRaisesRegex(SessionError, 'RPI_DJ_STATE_INVALID'):
                LocalAdapter(self.paths(), 'dj', 'profile', Path('/etc/rpi-dj'))

    def test_rejects_directory_not_owned_by_effective_uid(self):
        uid, lstat = self.adapter_with_metadata(self.directory(uid=1002), self.directory())
        with uid, lstat:
            with self.assertRaisesRegex(SessionError, 'XDG_RUNTIME_DIR_INVALID'):
                LocalAdapter(self.paths(), 'dj', 'profile', Path('/etc/rpi-dj'))


class LocalAdapterGatesAndResolveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(__file__).resolve().parent / "tmp_session_test"
        if self.tmp.exists():
            import shutil
            shutil.rmtree(self.tmp)
        self.tmp.mkdir(parents=True)
        self.runtime_dir = self.tmp / "run"
        self.runtime_dir.mkdir(mode=0o700)
        self.state_dir = self.tmp / "var_lib"
        self.state_dir.mkdir(mode=0o700)
        self.config_dir = self.tmp / "etc"
        self.config_dir.mkdir()
        self.paths = SessionPaths(self.runtime_dir, self.state_dir, 1024 * 1024)

    def tearDown(self):
        import shutil
        if self.tmp.exists():
            shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def directory(mode=0o700, uid=1001):
        return SimpleNamespace(st_mode=stat.S_IFDIR | mode, st_uid=uid)

    def make_adapter(self, profile="2gb"):
        uid = mock.patch("session.os.geteuid", return_value=1001, create=True)
        lstat = mock.patch("session.os.lstat", side_effect=[self.directory(), self.directory()])
        with uid, lstat:
            return LocalAdapter(self.paths, "dj", profile, self.config_dir,
                                schema_path=self.tmp / "contracts.json", root=self.tmp)

    def test_gates_unapproved_profile(self):
        adapter = self.make_adapter(profile="4gb")
        passed, reasons, settings, extra = adapter.gates()
        self.assertFalse(passed)
        self.assertEqual(reasons, ["PROFILE_PATH_UNAPPROVED"])

    def test_gates_missing_lock_file(self):
        adapter = self.make_adapter(profile="2gb")
        passed, reasons, settings, extra = adapter.gates()
        self.assertFalse(passed)
        self.assertEqual(reasons, ["LOCK_FILE_MISSING"])

    def test_gates_mixxx_binary_missing(self):
        adapter = self.make_adapter(profile="2gb")
        for lock in ("platform-lock.json", "device-lock.json", "route-lock.json", "profile-lock.json"):
            (self.config_dir / lock).write_text('{"status":"pass"}')
        with mock.patch("contracts.read_json", return_value={"status":"pass"}), \
             mock.patch("contracts.validate", return_value=None):
            passed, reasons, settings, extra = adapter.gates()
            self.assertFalse(passed)
            self.assertEqual(reasons, ["MIXXX_BINARY_UNAVAILABLE"])

    def test_gates_settings_dir_missing(self):
        adapter = self.make_adapter(profile="2gb")
        for lock in ("platform-lock.json", "device-lock.json", "route-lock.json", "profile-lock.json"):
            (self.config_dir / lock).write_text('{"status":"pass"}')
        with mock.patch("contracts.read_json", return_value={"status":"pass"}), \
             mock.patch("contracts.validate", return_value=None), \
             mock.patch("session.os.access", return_value=True):
            passed, reasons, settings, extra = adapter.gates()
            self.assertFalse(passed)
            self.assertEqual(reasons, ["SETTINGS_DIR_UNAVAILABLE"])

    def test_gates_all_pass(self):
        adapter = self.make_adapter(profile="2gb")
        for lock in ("platform-lock.json", "device-lock.json", "route-lock.json", "profile-lock.json"):
            (self.config_dir / lock).write_text('{"status":"pass"}')
        settings = self.state_dir / "profiles" / "2gb" / "mixxx"
        settings.mkdir(parents=True)
        with mock.patch("contracts.read_json", return_value={"status":"pass"}), \
             mock.patch("contracts.validate", return_value=None), \
             mock.patch("session.os.access", return_value=True):
            passed, reasons, settings_path, extra = adapter.gates()
            self.assertTrue(passed)
            self.assertEqual(reasons, [])
            self.assertEqual(settings_path, str(settings))
            self.assertEqual(extra, [])

    def test_resolve_missing_device_lock(self):
        adapter = self.make_adapter(profile="2gb")
        dev, reasons = adapter.resolve()
        self.assertIsNone(dev)
        self.assertEqual(reasons, ["DEVICE_LOCK_MISSING"])

    def test_resolve_device_not_found(self):
        adapter = self.make_adapter(profile="2gb")
        (self.config_dir / "device-lock.json").write_text('{"status":"pass"}')
        with mock.patch("contracts.read_json", return_value={"status":"pass"}), \
             mock.patch("resolve_device.resolve", return_value={"status":"blocked","reason_codes":["DEVICE_NOT_FOUND"]}):
            dev, reasons = adapter.resolve()
            self.assertIsNone(dev)
            self.assertEqual(reasons, ["DEVICE_NOT_FOUND"])

    def test_resolve_device_success(self):
        adapter = self.make_adapter(profile="2gb")
        (self.config_dir / "device-lock.json").write_text('{"status":"pass"}')
        mock_data = {"usb_instance":"/sys/3-1:1:5","card_index":2,"pcm_device":0}
        with mock.patch("contracts.read_json", return_value={"status":"pass"}), \
             mock.patch("resolve_device.resolve", return_value={"status":"pass","data":mock_data}), \
             mock.patch("contracts.write_json_atomic") as mock_atomic, \
             mock.patch("profile._is_mixxx_active", return_value=False), \
             mock.patch("profile.prepare", return_value={"status":"pass"}):
            dev, reasons = adapter.resolve()
            self.assertEqual(dev, mock_data)
            self.assertEqual(reasons, [])
            mock_atomic.assert_called()


if __name__ == '__main__': unittest.main()
