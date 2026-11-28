"""Same output with the old and the new library when the new params keep their defaults.
bash build-mac/py.sh bitcheck.py OLD_LIB NEW_LIB"""
import subprocess, sys, os, hashlib
from common import *
CASES = [('a', OUT/'a/a.ges', SPK/'fulkhisa-kanon-v1-3-0.speaker', {}),
         ('a bg-65', OUT/'a/a.ges', SPK/'fulkhisa-kanon-v1-3-0.speaker', dict(background_noise_level=-65)),
         ('tenki v1.4.1 (TBCM, bg-70)', OUT/'sent/tenki.ges', SPK/'fulkhisa-kanon-v1-4-1.speaker', {}),
         ('kaze v1.4.1', OUT/'sent/kaze.ges', SPK/'fulkhisa-kanon-v1-4-1.speaker', {}),
         ('tenki v1.1.0 (Geo2025)', OUT/'sent/tenki.ges', SPK/'fulkhisa-kanon-v1-1-0.speaker', {}),
         ('tenki v1.4.0 bg-60 cutoff 2k', OUT/'sent/tenki.ges', SPK/'fulkhisa-kanon-v1-4-0.speaker', dict(background_noise_level=-60, background_noise_cutoff=2000))]
if len(sys.argv) == 4:          # child: print the hash
    i = int(sys.argv[3]); n, ges, spk, v = CASES[i]
    s = speaker_variant(spk, OUT/'spk'/f'bit{i}.speaker', **v) if v else spk
    print(hashlib.sha1(ges_to_audio(ges, s).tobytes()).hexdigest()); sys.exit()
for i, (n, *_ ) in enumerate(CASES):
    h = [subprocess.run([sys.executable, __file__, 'x', 'y', str(i)], env=dict(os.environ, VTL_LIB=l), capture_output=True, text=True).stdout.split()[-1] for l in sys.argv[1:3]]
    print('%-28s %s %s' % (n, 'same' if h[0] == h[1] else 'DIFFERENT', h[0][:10]))
