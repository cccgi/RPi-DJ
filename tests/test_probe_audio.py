#!/usr/bin/env python3
"""Offline PCM serialization tests; no command is played on real hardware."""
from __future__ import annotations
import math, sys, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/"tools"))
import probe_audio

def unpack(blob,fmt):
 size=probe_audio.BYTES[fmt]; out=[]
 for i in range(0,len(blob),size):
  part=blob[i:i+size]
  if fmt=='S24_3LE': part += b'\xff' if part[-1]&128 else b'\0'
  out.append(int.from_bytes(part,'little',signed=True))
 return out
class ProbeTests(unittest.TestCase):
 def test_each_format_has_only_selected_channel_and_bounded_peak(self):
  for fmt in probe_audio.BYTES:
   caps={"rate":1000,"channels":3,"format":fmt}; audio=probe_audio.generate_pcm(caps,1); width=probe_audio.BYTES[fmt]
   self.assertEqual(len(audio),4*1000*3*width)
   samples=unpack(audio,fmt); frames=[samples[i:i+3] for i in range(0,len(samples),3)]
   self.assertTrue(all(row[0]==0 and row[2]==0 for row in frames))
   maxint=(1 << {"S16_LE":15,"S24_3LE":23,"S32_LE":31}[fmt])-1
   self.assertLessEqual(max(abs(row[1]) for row in frames),math.ceil(maxint*10**(-36/20))+1)
   self.assertEqual(frames[0][1],0); self.assertEqual(frames[-1][1],0)
 def test_440_hz_signal(self):
  rate=44100; samples=unpack(probe_audio.generate_pcm({"rate":rate,"channels":1,"format":"S16_LE"},0),'S16_LE')
  crossings=sum(1 for a,b in zip(samples,samples[1:]) if a <= 0 < b)
  self.assertAlmostEqual(crossings/4,440,delta=1)
 def test_invalid_channel_and_format_rejected(self):
  with self.assertRaises(probe_audio.ProbeError): probe_audio.generate_pcm({"rate":1,"channels":1,"format":"FLOAT"},0)
  with self.assertRaises(probe_audio.ProbeError): probe_audio.generate_pcm({"rate":1,"channels":1,"format":"S16_LE"},1)
 def test_runner_uses_explicit_argument_array(self):
  seen=[]
  def runner(argv,**kwargs): seen.append((argv,kwargs)); return(0,b'',b'')
  self.assertEqual(probe_audio._run(runner,["aplay","-D","hw:2,0"])[0],0)
  self.assertEqual(seen[0][0],["aplay","-D","hw:2,0"]); self.assertEqual(seen[0][1]['timeout'],6)
if __name__=='__main__': unittest.main()
