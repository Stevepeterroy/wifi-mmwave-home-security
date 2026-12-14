import math
import unittest
from unittest.mock import patch
from csi_vitals import analyze, periodicity
from csi_stream import CsiStreams

QUIET={'enabled':True,'status':'quiet'}

def samples(seconds=25, frequency=1.17):
    result=[]
    for n in range(seconds*20+1):
        iq=[]
        for k in range(64):
            angle=.15*math.sin(2*math.pi*frequency*n/20) if k==10 else 0
            amplitude=100 if k==10 else 80 if k==40 else 20
            iq += [round(amplitude*math.sin(angle)),round(amplitude*math.cos(angle))]
        result.append(dict(boot='a',channel=1,sequence=n+1,device_ms=n*50,
                           age_ms=0,rssi=-40,first_word_invalid=True,iq=iq))
    return result

class ResearchTests(unittest.TestCase):
    def test_known_period(self):
        r=analyze(samples(),True,QUIET)
        self.assertAlmostEqual(r['heart_rate_bpm'],70.2,delta=1)
        self.assertFalse(r['validated']);self.assertFalse(r['fall_confirmed'])
    def test_no_signal(self):
        r=analyze(samples(frequency=0),True,QUIET)
        self.assertIsNone(r['heart_rate_bpm'])
    def test_stale_motion_and_calibration(self):
        for fresh,motion,status in [(False,QUIET,'unavailable'),(True,{},'quiet_calibration_required'),(True,{'enabled':True,'status':'motion'},'motion_interference')]:
            r=analyze(samples(),fresh,motion)
            self.assertEqual(r['status'],status);self.assertIsNone(r['heart_rate_bpm'])
    def test_continuity(self):
        for field,value in [('boot','b'),('channel',6),('sequence',9999),('device_ms',0)]:
            data=samples();data[-5][field]=value
            self.assertEqual(analyze(data,True,QUIET)['status'],'warming_up')
    def test_noise_and_harmonic(self):
        self.assertIsNone(periodicity([0.0]*400,20,48,120))
        # A heart-band peak coincident with the third breathing harmonic is excluded.
        values=[math.sin(2*math.pi*1.2*n/20) for n in range(400)]
        self.assertIsNone(periodicity(values,20,60,90,.4))
    def test_phase_burst(self):
        data=samples()
        for j,s in enumerate(data[-10:]):
            angle=1 if j%2 else -1
            s['iq'][20:22]=[round(100*math.sin(angle)),round(100*math.cos(angle))]
        r=analyze(data,True,QUIET)
        self.assertTrue(r['fall_like']);self.assertIsNone(r['heart_rate_bpm'])
        self.assertFalse(analyze(data,False,QUIET)['fall_like'])
    def test_stream_exposes_and_clears_estimate(self):
        c=CsiStreams()
        data=samples()
        for i in range(0,len(data),16):c.ingest('m','a',data[i:i+16])
        c.motion.state=lambda *args:QUIET
        self.assertIsNotNone(c.summary('m')['research']['heart_rate_bpm'])
        with patch('csi_stream.time.time',return_value=10**12):
            self.assertIsNone(c.summary('m')['research']['heart_rate_bpm'])
