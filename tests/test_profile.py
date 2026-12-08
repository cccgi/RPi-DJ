"""Offline preservation tests for the fail-closed profile preparer."""
from __future__ import annotations
import json, sys, tempfile, unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'tools'))
import contracts, profile

RUN='123e4567-e89b-12d3-a456-426614174000'

class ProfileFixture(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup); self.r=Path(self.t.name)
  self.config=self.r/'etc/rpi-dj'; self.settings=self.r/'var/lib/rpi-dj/profiles/2gb/mixxx'; self.seed=self.r/'inputs/profile-seed'
  for p in (self.config,self.settings,self.seed): p.mkdir(parents=True)
  self.schema=self.r/'schema.json'; self.schema.write_bytes((ROOT/'spec/contracts.json').read_bytes()); self.cfg='[Library]\nKeep=opaque\n[Control]\nProtectedLoad=1\n'; self.sound=b'<?xml version="1.0"?><Mixxx><Audio device="hw:{card_index},{pcm_device}" api="alsa"/></Mixxx>'
  (self.seed/'mixxx.cfg').write_text(self.cfg); (self.seed/'soundconfig.xml').write_bytes(self.sound)
  self._locks()
 def _write(self,n,o): (self.config/n).write_text(json.dumps(o),encoding='utf8')
 def _locks(self):
  d={'schema_version':1,'run_id':RUN,'status':'pass','reason_codes':[],'data':{'vid':'2b73','pid':'0041','serial':'s','physical_usb_path':'/sys/x','firmware':'f','usb_port_selection':'p','descriptor_artifact':'/x','descriptor_sha256':'a'*64,'operator':'op'}}; self._write('device-lock.json',d)
  dh=contracts.canonical_sha256(d); route={'schema_version':1,'run_id':RUN,'status':'pass','reason_codes':[],'data':{'device_sha256':dh,'caps_sha256':'b'*64,'main':[0,1],'cue':[2,3],'mixing':'internal','physical_controls':'x','probes':[],'observation_artifact':'/x','observation_sha256':'c'*64,'operator':'op','main_cue_isolation_confirmed':True}}; self._write('route-lock.json',route)
  lock={'schema_version':1,'run_id':RUN,'status':'pass','reason_codes':[],'data':{'device_sha256':dh,'route_sha256':contracts.canonical_sha256(route),'mixxx_binary_sha256':'d'*64,'cfg_sha256':contracts.sha256_file(self.seed/'mixxx.cfg'),'sound_sha256':contracts.sha256_file(self.seed/'soundconfig.xml'),'seed_dir':'/inputs/profile-seed','sound_fields':[{'xpath':'/Mixxx/Audio','attribute':'api','value':'alsa'}],'cfg_fields':[{'section':'Control','key':'ProtectedLoad','value':'1'}],'alsa_device_xpath':'/Mixxx/Audio','alsa_device_attribute':'device','alsa_device_template':'hw:{card_index},{pcm_device}','source_artifacts':[],'operator':'op','autoplay_disabled_confirmed':True,'load_protection_confirmed':True,'engine_buffer_frames':1024}}; self._write('profile-lock.json',lock); self.dh=dh
  self._write('device.json',{'schema_version':1,'kind':'device','run_id':RUN,'status':'pass','reason_codes':[],'identity_sha256':dh,'artifacts':[],'data':{'usb_sysfs':'/sys/x','usb_instance':'1:1','card_index':2,'card_id':'FLX','pcm_device':0,'midi_ports':[],'descriptor_sha256':'a'*64}})
 def call(self,mode='prepare',**kw):
  free_bytes=kw.pop('free_bytes',lambda _:2**31)
  processes=kw.pop('processes',lambda:[])
  return profile.prepare(config_dir=Path('/etc/rpi-dj'),settings_dir=Path('/var/lib/rpi-dj/profiles/2gb/mixxx'),schema=Path('/schema.json'),run_id=RUN,root=self.r,mode=mode,free_bytes=free_bytes,processes=processes,**kw)
 def test_first_seed_and_db_preserved(self):
  db=self.settings/'mixxxdb.sqlite'; db.write_bytes(b'opaque-db')
  x=self.call(); self.assertEqual(x['status'],'pass'); self.assertEqual(db.read_bytes(),b'opaque-db'); self.assertIn('hw:2,0',(self.settings/'soundconfig.xml').read_text())
 def test_check_is_read_only(self):
  before=list(self.settings.iterdir()); x=self.call('check'); self.assertEqual(x['status'],'blocked'); self.assertEqual(before,list(self.settings.iterdir()))
 def test_second_run_preserves_unrelated_key(self):
  self.call(); p=self.settings/'mixxx.cfg'; p.write_text(p.read_text()+'[User]\nCustom=preserve\n'); self.assertEqual(self.call()['status'],'pass'); self.assertIn('Custom=preserve',p.read_text())
 def test_rebinds_changed_index(self):
  self.call(); d=json.loads((self.config/'device.json').read_text()); d['data']['card_index']=3; self._write('device.json',d); self.assertEqual(self.call()['status'],'pass'); self.assertIn('hw:3,0',(self.settings/'soundconfig.xml').read_text())
 def test_unknown_dtd_is_blocked(self):
    (self.settings/'mixxx.cfg').write_text(self.cfg); (self.settings/'soundconfig.xml').write_text('<!DOCTYPE x><Mixxx/>'); self.assertEqual(self.call()['reason_codes'],['XML_DTD_FORBIDDEN'])
 def test_mixxx_sound_manager_doctype_is_allowed(self):
  tree=profile._read_xml_from_bytes(b'<!DOCTYPE SoundManagerConfig>\n<SoundManagerConfig/>'); self.assertEqual(tree.getroot().tag,'SoundManagerConfig')
 def test_mixxx_space_delimited_settings_are_allowed(self):
  parsed=profile._read_ini_from_bytes(b'[Config]\nhide_menubar 1\nshow_menubar_hint 0\n'); self.assertEqual(parsed.get('Config','show_menubar_hint'),'0')
 def test_sound_manager_internal_subset_is_blocked(self):
  (self.settings/'mixxx.cfg').write_text(self.cfg); (self.settings/'soundconfig.xml').write_text('<!DOCTYPE SoundManagerConfig [<!ENTITY x "x">]><SoundManagerConfig/>'); self.assertEqual(self.call()['reason_codes'],['XML_DTD_FORBIDDEN'])
 def test_duplicate_ini_is_blocked(self):
  (self.settings/'mixxx.cfg').write_text('[Control]\nProtectedLoad=1\nProtectedLoad=1\n'); (self.settings/'soundconfig.xml').write_bytes(self.sound); self.assertEqual(self.call()['reason_codes'],['INI_INVALID'])
 def test_profile_drift_is_blocked_without_reset(self):
  self.call(); p=self.settings/'mixxx.cfg'; p.write_text(p.read_text().replace('ProtectedLoad=1','ProtectedLoad=0')); before=p.read_bytes(); self.assertEqual(self.call()['reason_codes'],['PROFILE_DRIFT']); self.assertEqual(p.read_bytes(),before)
 def test_active_mixxx_is_blocked(self): self.assertEqual(self.call(processes=lambda:['mixxx'])['reason_codes'],['MIXXX_ACTIVE'])
 def test_low_disk_is_blocked(self): self.assertEqual(self.call(free_bytes=lambda _:1)['reason_codes'],['DISK_SPACE_LOW'])
 def test_symlink_is_blocked(self):
  try: (self.settings/'mixxx.cfg').symlink_to(self.seed/'mixxx.cfg')
  except OSError: self.skipTest('symlink unavailable')
  (self.settings/'soundconfig.xml').write_bytes(self.sound); self.assertEqual(self.call()['reason_codes'],['SYMLINK_FORBIDDEN'])
 def test_missing_seed_blocks(self):
  (self.seed/'mixxx.cfg').unlink(); self.assertEqual(self.call()['status'],'blocked')
 def test_invalid_path_isolated(self): self.assertEqual(profile.prepare(config_dir=Path('/etc/rpi-dj'),settings_dir=Path('/tmp/no'),schema=Path('/schema.json'),run_id=RUN,root=self.r)['reason_codes'],['PROFILE_PATH_UNAPPROVED'])

if __name__=='__main__': unittest.main()
