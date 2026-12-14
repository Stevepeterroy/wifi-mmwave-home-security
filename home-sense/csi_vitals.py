"""Experimental RuView-derived CSI DSP; outputs periodicity, never medical evidence.

Bandpass/autocorrelation adapted from vendor/ruview/edge_processing.c (MIT).
Haven uses differential phase, device timestamps and strict continuity gates.
"""
import math
import statistics as stats


def bandpass(values, fs, low, high):
    w = 2 * math.pi * (low + high) / 2 / fs
    alpha = math.sin(w) * math.sinh(math.log(2) / 2 * (2 * math.pi * (high-low) / fs) / math.sin(w))
    b = alpha / (1+alpha)
    a1, a2 = -2*math.cos(w)/(1+alpha), (1-alpha)/(1+alpha)
    x1 = x2 = y1 = y2 = 0.0
    result = []
    for x in values:
        y = b*x - b*x2 - a1*y1 - a2*y2
        x2, x1, y2, y1 = x1, x, y1, y
        result.append(y)
    return result


def periodicity(values, fs, low, high, breathing=0):
    mean = stats.mean(values)
    values = [x-mean for x in values]
    energy = sum(x*x for x in values)
    if energy < 1e-6:
        return None
    first, last = max(2, math.ceil(fs*60/high)), min(len(values)//2, math.floor(fs*60/low))
    correlations = {lag: sum(a*b for a,b in zip(values, values[lag:]))/energy
                    for lag in range(max(1, first-1), last+2)}
    peaks = []
    for lag in range(first, last+1):
        hz = fs/lag
        if breathing and any(abs(hz-k*breathing) < .08*k*breathing for k in range(1,7)):
            continue
        r = correlations[lag]
        if r >= .5 and r > correlations[lag-1] and r >= correlations[lag+1]:
            peaks.append((r, lag))
    if not peaks:
        return None
    confidence, lag = max(peaks)
    a, c = correlations[lag-1], correlations[lag+1]
    denominator = a-2*confidence+c
    delta = .5*(a-c)/denominator if abs(denominator)>1e-9 else 0
    bpm = fs*60/(lag+max(-.5,min(.5,delta)))
    return {'bpm':round(bpm,1), 'periodicity':round(confidence,3)} if low<=bpm<=high else None


def analyze(samples, fresh, motion):
    result = {'experimental':True, 'validated':False, 'status':'warming_up',
              'heart_rate_bpm':None, 'breathing_bpm':None, 'fall_like':False,
              'fall_confirmed':False, 'source':'RuView-derived differential-phase DSP'}
    def stop(status):
        return {**result, 'status':status}
    if not fresh or not samples:
        return stop('unavailable')
    # Work only on the latest continuous 30 seconds. A break requires a full new window.
    tail = [samples[-1]]
    for sample in reversed(samples[:-1]):
        newer = tail[-1]
        if (sample['boot'] != newer['boot'] or sample['channel'] != newer['channel']
                or newer['sequence'] != sample['sequence']+1
                or not 0 < newer['device_ms']-sample['device_ms'] <= 200):
            break
        if samples[-1]['device_ms']-sample['device_ms'] > 30000:
            break
        tail.append(sample)
    tail.reverse()
    duration = (tail[-1]['device_ms']-tail[0]['device_ms'])/1000
    if duration < 20:
        return stop('warming_up')
    fs = (len(tail)-1)/duration
    if fs < 10:
        return stop('sample_rate_too_low')
    gaps = [(b['device_ms']-a['device_ms'])/1000 for a,b in zip(tail,tail[1:])]
    if max(gaps) > 1.8/fs or stats.pstdev(gaps)*fs > .2:
        return stop('irregular_sampling')
    # ESP-IDF CSI stores imaginary then real. Skip invalid word, DC and guard bins.
    bins = list(range(6,32))+list(range(33,59))
    strength = {k:stats.median(math.hypot(s['iq'][2*k],s['iq'][2*k+1]) for s in tail) for k in bins}
    primary = max(bins, key=strength.get)
    references = [k for k in bins if abs(k-primary)>=8]
    reference = max(references, key=strength.get)
    if min(strength[primary],strength[reference]) < 3:
        return stop('weak_signal')
    phase = []
    for s in tail:
        iq = s['iq']
        if min(math.hypot(iq[2*k],iq[2*k+1]) for k in (primary,reference))<2:
            return stop('weak_signal')
        angle = math.atan2(iq[2*primary],iq[2*primary+1])-math.atan2(iq[2*reference],iq[2*reference+1])
        phase.append(angle if not phase else phase[-1]+math.remainder(angle-phase[-1],2*math.pi))
    acceleration = [abs(c-2*b+a) for a,b,c in zip(phase,phase[1:],phase[2:])]
    # Three successive large accelerations, as in upstream's debounced heuristic.
    # Only the latest second is displayed; polling cannot accumulate evidence.
    recent = acceleration[-max(3,round(fs)):]
    result['fall_like'] = any(all(x>.8 for x in recent[i:i+3]) for i in range(len(recent)-2))
    if result['fall_like']:
        return stop('fall_like_phase_change')
    if not motion.get('enabled') or motion.get('status')!='quiet':
        return stop('quiet_calibration_required' if not motion.get('enabled') else 'motion_interference')
    if max(acceleration)>.8:
        return stop('motion_interference')
    # Timestamp-based interpolation onto a uniform grid before filtering.
    times = [(s['device_ms']-tail[0]['device_ms'])/1000 for s in tail]
    uniform = []
    cursor = 0
    for n in range(len(tail)):
        t = n/fs
        while cursor+1<len(times)-1 and times[cursor+1]<t:
            cursor += 1
        fraction = min(1,max(0,(t-times[cursor])/(times[cursor+1]-times[cursor])))
        uniform.append(phase[cursor]+fraction*(phase[cursor+1]-phase[cursor])-phase[0])
    discard = round(5*fs)
    breathing_signal = bandpass(uniform,fs,.1,.5)[discard:]
    center = stats.mean(uniform[discard:])
    total_energy = sum((x-center)**2 for x in uniform[discard:])
    # Band leakage can produce a subharmonic in autocorrelation. Require energy.
    br = periodicity(breathing_signal,fs,6,30) if sum(x*x for x in breathing_signal) > .15*total_energy else None
    hr = periodicity(bandpass(uniform,fs,.8,2)[discard:],fs,48,120,br['bpm']/60 if br else 0)
    result.update(status='experimental_estimate' if hr else 'no_reliable_periodicity',
                  heart_rate_bpm=hr['bpm'] if hr else None, breathing_bpm=br['bpm'] if br else None,
                  heart_periodicity=hr['periodicity'] if hr else None, sample_rate_hz=round(fs,2))
    return result
