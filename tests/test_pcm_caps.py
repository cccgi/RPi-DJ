#!/usr/bin/env python3
"""Offline unit tests for the conservative PCM capability parser."""
from __future__ import annotations
import sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/"tools"))
import pcm_caps

STREAM="""Playback:
  Interface 1
    Altset 1
      Format: S24_3LE
      Channels: 2
      Rates: 44100, 48000
    Altset 2
      Format: S32_LE
      Channels: 4
      Rates: 44100, 48000
"""
class CapsTests(unittest.TestCase):
 def test_preference_and_maximum_channels(self):
  self.assertEqual(pcm_caps.choose_configuration(STREAM),{"format":"S32_LE","rate":44100,"channels":4})
 def test_unsupported_or_overwide_blocks(self):
  self.assertIsNone(pcm_caps.choose_configuration("Altset 1\n Format: FLOAT_LE\n Channels: 2\n Rates: 44100\n"))
  self.assertIsNone(pcm_caps.choose_configuration("Altset 1\n Format: S16_LE\n Channels: 33\n Rates: 44100\n"))
 def test_equally_maximal_alternates_are_ambiguous(self):
  stream="""Altset 1\n Format: S16_LE\n Channels: 4\n Rates: 44100\nAltset 2\n Format: S24_3LE\n Channels: 4\n Rates: 44100\n"""
  self.assertIsNone(pcm_caps.choose_configuration(stream))
 def test_exact_hw_params_required(self):
  config={"format":"S32_LE","channels":4,"rate":44100}
  good="format: S32_LE\nchannels: 4\nrate: 44100\nperiod_size: 1024\nbuffer_size: 4096\n"
  self.assertTrue(pcm_caps._hw_params_matches(good,config))
  self.assertFalse(pcm_caps._hw_params_matches(good.replace("4096","2048"),config))
 def test_runner_is_argument_array_and_bounded(self):
  calls=[]
  def runner(argv,**kwargs): calls.append((argv,kwargs)); return (0,b"",b"")
  code,_,_=pcm_caps._result(runner,["aplay","-D","hw:2,0"])
  self.assertEqual(code,0); self.assertEqual(calls[0][0],["aplay","-D","hw:2,0"]); self.assertEqual(calls[0][1]["timeout"],5)
if __name__=='__main__': unittest.main()
