"""Gestural scores of two short sentences, made with Kanon v1.4.1 and the rules of japanese-accent
(learned F0). bash build-mac/py.sh sentences.py  -> out/sent/<name>.ges"""
import sys
from common import *
sys.path.insert(0, str(ROOT/'experiments/japanese-accent'))
import accent
TEXTS = {'tenki': 'ねえ、今日はいい天気だね。', 'kaze': '静かな部屋で、風の音を聞いた。'}
if __name__ == '__main__':
    for k, t in TEXTS.items():
        accent.render(t, OUT/'sent'/k, speaker=SPK/'fulkhisa-kanon-v1-4-1.speaker')
        print(k, (OUT/'sent'/f'{k}.ges').exists())
