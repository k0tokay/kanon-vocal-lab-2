"""All listening items, their measurements and the page.
    bash build-mac/py.sh sentences.py          # gestural scores of the sentences (once)
    VTL_LIB=<this worktree's library> bash build-mac/py.sh listen.py
-> out/listen/*.wav, out/listen/items.json, out/index.html. The recordings are read from out/rec/
(converted from the user's files, not in git). The page shows UTMOS if out/listen/mos.json exists (mos.py)."""
import json, html, re
from common import *
from band import REC, synth_a, measure

L = OUT / 'listen'; L.mkdir(parents=True, exist_ok=True)
GATE = 60.0          # cm^3/s: vowels of v1.4.1 have 45-90, /a/ of v1.3.0 about 100, pauses 0-6
TARGET_RMS = 10**(-26/20)


def rms(x):
    return np.sqrt(np.mean(x**2))


def pauses(seg):
    """(start, end) in s of the silent segments, without 50 ms at each edge."""
    t, out = 0.0, []
    for line in open(seg):
        m = re.match(r'name = ([^;]*); duration_s = ([\d.]+)', line)
        if not m:
            continue
        d = float(m.group(2))
        if m.group(1).strip() == '' and d > .15:
            out.append((t + .05, t + d - .05))
        t += d
    return out


def pause_level(x, spans, ref):
    """RMS of the pauses in dB relative to ref (the speech RMS); -inf if digital silence."""
    p = np.concatenate([x[int(a*FS):int(b*FS)] for a, b in spans])
    r = rms(p)
    return 20*np.log10(r/ref) if r > 0 else -np.inf


def high_band_energy(x):
    b, _, _ = band_levels(x)
    return b


items = []


def add(group, key, title, x, gain, note='', meas=None):
    path = L / f'{key}.wav'
    save(path, x, gain=gain)
    items.append(dict(group=group, key=key, title=title, file=f'listen/{key}.wav', note=note, meas=meas or {}))


if __name__ == '__main__':
    # ---------------------------------------------------------------- 1. the steady /a/
    for i, (k, (fn, a, b)) in enumerate(REC.items(), 1):
        x = read(REC_DIR/fn)
        seg = x[int(a*FS):int(a*FS) + int(2.6*FS)]
        m = measure(x[int(a*FS):int(b*FS)])
        add('a', f'a_rec{i}', k, seg, TARGET_RMS/rms(seg), '録音から 2.6 s(測定は %.0f–%.0f s)' % (a, b), m)
    x0 = synth_a({}, 'a_v130')
    t0, t1 = int(.9*FS), int(2.7*FS)
    g = TARGET_RMS/rms(x0[t0:t1]); n = len(x0)
    lead = slice(int(.05*FS), int(.3*FS))
    full_hi = background_noise(n, -65, band=('hp', 4500))
    A = {
        'a_none': ('ノイズなし', x0, ''),
        'a_full': ('全帯域(−65 dB，300 Hz 低域通過)', x0 + background_noise(n, -65), 'README の設定．無音にも鳴る'),
        'a_hi': ('4.5 kHz より上だけ', x0 + full_hi, '全帯域のノイズから 4.5 kHz より上だけを残す(密度は同じ)'),
        'a_lo': ('4.5 kHz より下だけ', x0 + background_noise(n, -65, band=('lp', 4500)), '同じく 4.5 kHz より下'),
        'a_lo1k': ('1 kHz より下だけ', x0 + background_noise(n, -65, band=('lp', 1000)), '同じく 1 kHz より下'),
        'a_hi10': ('4.5 kHz より上だけ，＋10 dB', x0 + full_hi*10**(10/20), '高い帯域を強めたら録音に近づくか'),
    }
    for k, (title, x, note) in A.items():
        m = measure(x[t0:t1]); m['lead'] = pause_level(x, [(.05, .3)], rms(x0[t0:t1]))
        add('a', k, title, x, g, note, m)
    # 2A: aspiration (flows through the glottis, so it stops in pauses)
    for k, title, v in [('a_asp24', '案A 息 −24 dB(遮断 1000 Hz)', dict(aspiration_strength=-24)),
                        ('a_asp30c300', '案A 息 −30 dB，遮断 300 Hz', dict(aspiration_cutoff=300)),
                        ('a_asp24c300', '案A 息 −24 dB，遮断 300 Hz', dict(aspiration_strength=-24, aspiration_cutoff=300))]:
        x = synth_a(v, k)
        m = measure(x[t0:t1]); m['lead'] = pause_level(x, [(.05, .3)], rms(x0[t0:t1]))
        add('a', k, title, x, g, '背景雑音なし．v1.3.0 は −30 dB，遮断 1000 Hz', m)
    # 2B: the background noise gated by the glottal flow (C++)
    for k, title, v, note in [
            ('a_gate', '案B ゲート付き −65 dB', dict(background_noise_level=-65, background_noise_gate_flow=GATE),
             '全帯域と同じノイズを流量 %.0f cm³/s で頭打ちのゲートに通す' % GATE),
            ('a_gate_hi', '案B ゲート付き，4.5 kHz 高域通過', dict(background_noise_level=-68, background_noise_cutoff=20000,
                                                             background_noise_highpass=4500, background_noise_gate_flow=GATE),
             '1 次の高域通過．4.5 kHz より上のエネルギーを「4.5 kHz より上だけ ＋10 dB」と同じにした')]:
        x = synth_a(v, k)
        m = measure(x[t0:t1]); m['lead'] = pause_level(x, [(.05, .3)], rms(x0[t0:t1]))
        add('a', k, title, x, g, note, m)
    # ---------------------------------------------------------------- 2. sentences, v1.4.1
    base = SPK/'fulkhisa-kanon-v1-4-1.speaker'
    SV = [('s_v141', 'v1.4.1 そのまま(背景雑音 −70 dB，常に)', {}),
          ('s_quiet', '背景雑音なし', dict(background_noise_level=-120)),
          ('s_aspc300', '案A 背景雑音なし，息の遮断 300 Hz', dict(background_noise_level=-120, aspiration_cutoff=300)),
          ('s_asp60', '参考 息 −60 dB(tbcm-control の n_quiet)', dict(aspiration_strength=-60)),
          ('s_gate70', '案B ゲート付き −70 dB', dict(background_noise_gate_flow=GATE)),
          ('s_gate65', '案B ゲート付き −65 dB', dict(background_noise_level=-65, background_noise_gate_flow=GATE)),
          ('s_gate_hi', '案B ゲート付き，4.5 kHz 高域通過', dict(background_noise_level=-73, background_noise_cutoff=20000,
                                                           background_noise_highpass=4500, background_noise_gate_flow=GATE))]
    for s in ('tenki', 'kaze'):
        ges = OUT/'sent'/f'{s}.ges'; sp = pauses(OUT/'sent'/f'{s}.seg')
        ref = None
        for k, title, v in SV:
            spk = speaker_variant(base, OUT/'spk'/f'{k}.speaker', **v)
            x = ges_to_audio(ges, spk)
            if ref is None:
                q = ges_to_audio(ges, speaker_variant(base, OUT/'spk'/'s_ref.speaker', background_noise_level=-120))
                on = np.abs(q) > .05*np.abs(q).max(); ref = rms(q[on]); gs = TARGET_RMS/ref
            add('s_' + s, f'{k}_{s}', title, x, gs, '', dict(pause=pause_level(x, sp, ref), band=high_band_energy(x).round(1).tolist()))
    json.dump(items, open(L/'items.json', 'w'), ensure_ascii=False, indent=1)
    for it in items:
        m = it['meas']
        print('%-14s %-34s' % (it['key'], it['title'][:34]), ' '.join('%6.1f' % v for v in m.get('band', [])), '|',
              ' '.join('%6.1f' % v for v in m.get('hnr', [])), '| lead %.1f' % m['lead'] if 'lead' in m else '',
              '| pause %.1f' % m['pause'] if 'pause' in m else '')
