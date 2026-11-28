"""Spectrum figure and the listening page from out/listen/items.json (+ mos.json).
    bash build-mac/py.sh page.py   -> out/spectra.png, out/index.html"""
import json, html
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.signal import welch
from common import *
from band import REC, ROOM

plt.rcParams['font.family'] = 'Hiragino Sans'
C = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100']       # categorical slots 1-4


def spec(x, ref):
    f, P = welch(x, FS, nperseg=16384)
    return f, 10*np.log10(P/ref + 1e-30)


def smooth(f, d, frac=6):
    out = np.empty_like(d)
    for i, v in enumerate(f):
        m = (f >= v*2**(-.5/frac)) & (f <= v*2**(.5/frac)); out[i] = 10*np.log10(np.mean(10**(d[m]/10)))
    return out


def figure(path):
    r = read(REC_DIR/REC['録音2(撮り直し)'][0]); voice = r[2*FS:16*FS]; room = r[int(ROOM[1]*FS):int(ROOM[2]*FS)]
    from band import synth_a
    s = synth_a({}, 'a_v130')[int(.9*FS):int(2.7*FS)]
    n = background_noise(len(s), -65)
    rv, rs = np.sum(welch(voice, FS, nperseg=16384)[1]), np.sum(welch(s, FS, nperseg=16384)[1])
    lines = [('録音2 の声', voice, rv), ('録音2 の声の前(部屋)', room, rv), ('合成(ノイズなし)', s, rs), ('足す背景雑音 −65 dB', n, rs)]
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.4), gridspec_kw=dict(width_ratios=[1.5, 1]))
    for (name, x, ref), c in zip(lines, C):
        f, d = spec(x, ref); k = (f > 50) & (f < 16000)
        ax[0].semilogx(f[k], smooth(f[k], d[k]), color=c, lw=2, label=name)
        if name != '録音2 の声の前(部屋)':
            k = (f > 50) & (f < 1500); ax[1].plot(f[k], d[k], color=c, lw=1.2 if 'ノイズ' not in name else 2, label=name)
    ax[0].set_title('長時間スペクトル(1/6 オクターブで平滑，声の全エネルギーに対する dB)', fontsize=10)
    ax[1].set_title('0–1.5 kHz(平滑なし)：倍音の隙間と雑音', fontsize=10)
    for a in ax:
        a.grid(alpha=.25); a.set_xlabel('Hz'); a.spines[['top', 'right']].set_visible(False)
    ax[0].axvline(4500, color='#888', lw=1, ls=':'); ax[0].text(4600, ax[0].get_ylim()[1] - 5, '4.5 kHz', color='#555', fontsize=8)
    ax[0].set_ylabel('dB'); ax[0].legend(fontsize=8, frameon=False, loc='lower left'); ax[1].set_ylim(-110, -10)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


GROUPS = [('a', '1・2．「あー」(v1.3.0 の TBCM，嘉音の声道)'), ('s_tenki', '2．文「ねえ、今日はいい天気だね。」(v1.4.1)'),
          ('s_kaze', '2．文「静かな部屋で、風の音を聞いた。」(v1.4.1)')]


def page(items, mos):
    h = ['<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         '<title>背景ノイズの帯域</title><style>',
         ':root{--bg:#fcfcfb;--fg:#0b0b0b;--mut:#52514e;--line:#e2e1dc}',
         '@media (prefers-color-scheme:dark){:root{--bg:#1a1a19;--fg:#f0efec;--mut:#c3c2b7;--line:#3a3a37}}',
         'body{background:var(--bg);color:var(--fg);font:14px/1.6 "Hiragino Sans",sans-serif;max-width:1100px;margin:0 auto;padding:16px}',
         'table{border-collapse:collapse;width:100%;margin:8px 0 24px}td,th{border-bottom:1px solid var(--line);padding:4px 6px;text-align:right;white-space:nowrap}',
         'td:first-child,th:first-child{text-align:left;white-space:normal;min-width:200px}small{color:var(--mut)}audio{height:30px;width:220px}',
         '.wrap{overflow-x:auto}img{max-width:100%;background:#fff}</style></head><body>',
         '<h1>背景ノイズはどの帯域の何を補っているか</h1>',
         '<p>録音は git の外(out/ だけにある)．音量は声の RMS でそろえ，同じ組の中では同じ倍率．'
         'HNR は倍音の上(±0.2 F0)と倍音の間(0.35–0.65 F0)の比．帯域エネルギーは全体に対する dB．UTMOS は参考(判断は耳で)．</p>',
         '<img src="spectra.png" alt="長時間スペクトル">']
    for g, title in GROUPS:
        its = [i for i in items if i['group'] == g]
        h.append(f'<h2>{html.escape(title)}</h2><div class="wrap"><table><tr><th>版</th><th>音</th>')
        if g == 'a':
            h += ['<th colspan=6>帯域エネルギー dB<br><small>' + ' / '.join(BAND_NAMES) + '</small></th>',
                  '<th colspan=6>HNR dB<br><small>' + ' / '.join(BAND_NAMES) + '</small></th><th>無音<br><small>dB</small></th>']
        else:
            h += ['<th colspan=6>帯域エネルギー dB<br><small>' + ' / '.join(BAND_NAMES) + '</small></th><th>ポーズ<br><small>声に対する dB</small></th>']
        h.append('<th>UTMOS</th></tr>')
        for it in its:
            m = it['meas']
            row = f'<tr><td>{html.escape(it["title"])}<br><small>{html.escape(it["note"])}</small></td><td><audio controls preload="none" src="{it["file"]}"></audio></td>'
            row += ''.join(f'<td>{v:.1f}</td>' for v in m.get('band', []))
            if g == 'a':
                row += ''.join(f'<td>{v:.1f}</td>' for v in m.get('hnr', []))
                row += '<td>%s</td>' % ('—' if 'lead' not in m else ('無音' if m['lead'] == -np.inf else '%.0f' % m['lead']))
            else:
                row += '<td>%.0f</td>' % m['pause']
            row += '<td>%s</td></tr>' % ('%.2f' % mos[it['key']] if it['key'] in mos else '')
            h.append(row)
        h.append('</table></div>')
    h.append('<p><small>無音：/a/ の前 0.05–0.3 s の RMS(合成の声に対する dB)．ポーズ：文の無音区間(端 50 ms を除く)．</small></p></body></html>')
    (OUT/'index.html').write_text('\n'.join(h))


if __name__ == '__main__':
    figure(OUT/'spectra.png')
    items = json.load(open(OUT/'listen'/'items.json'))
    mos = json.load(open(OUT/'listen'/'mos.json')) if (OUT/'listen'/'mos.json').exists() else {}
    page(items, mos); print(OUT/'index.html')
