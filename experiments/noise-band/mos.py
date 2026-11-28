"""UTMOS22 strong of the listening items (reference only; the ear decides).
    build-mac/mos-venv/bin/python mos.py   -> out/listen/mos.json
Same model, weights and procedure as experiments/tbcm-control/mos.py (branch claude/tbcm-control):
the reviewed copy of tarepan/SpeechMOS v1.2.0 in build-mac/third-party, RMS-equalised input,
mean over 5 leading silences."""
import json, sys
from pathlib import Path
import numpy as np, torch
from scipy.io import wavfile
HERE = Path(__file__).resolve().parent
ROOT = Path('/Users/kohigen/Documents/vocal-tract-lab-2')
sys.path.insert(0, str(ROOT/'build-mac/third-party/SpeechMOS'))
from speechmos.utmos22.strong.model import UTMOS22Strong  # noqa: E402
WEIGHTS = ROOT/'build-mac/third-party/weights/utmos22_strong_step7459_v1.pt'
SHIFTS = (0, .013, .031, .057, .1)
m = UTMOS22Strong(); m.load_state_dict(torch.load(WEIGHTS, map_location='cpu', weights_only=True)); m.eval()
items = json.load(open(HERE/'out/listen/items.json')); res = {}
for it in items:
    sr, x = wavfile.read(HERE/'out'/it['file']); x = x.astype(np.float32)/32768
    x = x/max(1e-9, np.sqrt(np.mean(x**2)))*.05
    with torch.no_grad():
        s = [float(m(torch.from_numpy(np.concatenate([np.zeros(int(sr*d), np.float32), x]))[None], sr)[0]) for d in SHIFTS]
    res[it['key']] = round(float(np.mean(s)), 3); print('%-18s %.2f' % (it['key'], res[it['key']]))
json.dump(res, open(HERE/'out/listen/mos.json', 'w'), indent=1)
