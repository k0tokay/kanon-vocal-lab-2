"""Part 1: which band of the background noise matters. Steady /a/ of v1.3.0 (the estimate D in Kanon's tract,
aspiration -30 dB) with the background noise added in Python (identical to the C++ noise, which is added
to the output after the radiation), restricted to bands. Measures the recordings the same way.
bash build-mac/py.sh band.py   (writes out/band/*.wav and out/band/table.json)"""
import json
from common import *

D = OUT / 'band'; D.mkdir(parents=True, exist_ok=True)
REC = {'録音1(最初)': ('kotokay-a.wav', 1.0, 7.0), '録音2(撮り直し)': ('kotokay-a-long-full-2.wav', 2.0, 16.0)}
ROOM = ('kotokay-a-long-full-2.wav', 0.2, 0.7)      # before the voice


def synth_a(speaker_values, name, src='fulkhisa-kanon-v1-3-0.speaker'):
    spk = speaker_variant(SPK/src, OUT/'spk'/f'{name}.speaker', **speaker_values)
    ges = OUT/'a'/'a.ges'
    if not ges.exists():
        seg_to_ges(steady_a_seg(OUT/'a'/'a.seg'), ges, spk)
    return ges_to_audio(ges, spk)


def variants(x0, level=-65):
    n = len(x0)
    return {
        'ノイズなし': x0,
        '全帯域(300 Hz 低域通過)': x0 + background_noise(n, level),
        '4.5 kHz より上だけ': x0 + background_noise(n, level, band=('hp', 4500)),
        '4.5 kHz より下だけ': x0 + background_noise(n, level, band=('lp', 4500)),
    }


def measure(x):
    b, f, P = band_levels(x)
    hnr, _ = harmonic_noise(x)
    return dict(band=b.round(1).tolist(), hnr=hnr.round(1).tolist())


if __name__ == '__main__':
    rows = {}
    for k, (fn, a, b) in REC.items():
        x = read(REC_DIR/fn); rows[k] = measure(x[int(a*FS):int(b*FS)])
    x = read(REC_DIR/ROOM[0]); room = x[int(ROOM[1]*FS):int(ROOM[2]*FS)]; voice = x[int(2*FS):int(16*FS)]
    rb, _, _ = band_levels(room); vb, _, _ = band_levels(voice)
    er = 10*np.log10(np.mean(room**2)/np.mean(voice**2))
    rows['録音2の声の前(部屋)'] = dict(band=(rb + er).round(1).tolist(), note='声の全エネルギーに対する dB')
    x0 = synth_a({}, 'a_v130')
    t0, t1 = int(.9*FS), int(2.7*FS)
    for k, x in variants(x0).items():
        rows['合成 ' + k] = measure(x[t0:t1])
        save(D/f'{k}.wav', x, gain=.9/np.abs(x0).max())
    # the noise alone, relative to the voice, per band
    n = background_noise(len(x0), -65); nb, _, _ = band_levels(n)
    en = 10*np.log10(np.mean(n**2)/np.mean(x0[t0:t1]**2))
    rows['足す雑音だけ(-65 dB)'] = dict(band=(nb + en).round(1).tolist(), note='声の全エネルギーに対する dB')
    json.dump(rows, open(D/'table.json', 'w'), ensure_ascii=False, indent=1)
    print('%-28s' % '', ' '.join('%7s' % s for s in BAND_NAMES), '|', ' '.join('%7s' % s for s in BAND_NAMES))
    for k, r in rows.items():
        print('%-28s' % k, ' '.join('%7.1f' % v for v in r['band']), '|', ' '.join('%7.1f' % v for v in r.get('hnr', [])))
