#!/usr/bin/env python3
"""Tables of the hold-off record from a committed results directory.

    report.py RESULTS          # reads probes.json.gz and full.json.gz, prints markdown
"""

import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "pvt-grid"))

import grid_report as g  # noqa: E402

BASE = HERE.parent / "pvt-grid" / "results" / "20261231-155149-bfacaf3"


def load(path):
    with gzip.open(path, "rt") as handle:
        return json.load(handle)


def tables(results):
    probes, full = load(results / "probes.json.gz"), load(results / "full.json.gz")
    base = g.load(BASE)
    lines=['# Before and after the keeper','','## Start-up hold-off, 135 tuples','','Smallest margin of source-referenced gate drive to turn-on threshold before the first PWM command (V). Negative means the switch turned on.','']
    rows=[]
    for k,label in (('base','without `Rkhq`, matched'),('fixed','with `Rkhq`, matched'),('seed001','with `Rkhq`, mismatch seed 1')):
        t=probes[k]['tuples']; ok={n:v['holdoff'] for n,v in t.items() if 'holdoff' in v}
        worst=lambda s:min(ok,key=lambda n:ok[n][s]['min_margin_v'])
        rows.append((label,len(t),len(t)-len(ok),sum(min(h['hs']['min_margin_v'],h['ls']['min_margin_v'])<0 for h in ok.values()),
            f"{ok[worst('hs')]['hs']['min_margin_v']:+.4f} (`{worst('hs')}`)",f"{ok[worst('ls')]['ls']['min_margin_v']:+.4f} (`{worst('ls')}`)"))
    lines+=g.table(['stage','tuples','failed probes','tuples turned on','worst HS margin','worst LS margin'],rows)
    lines+=['### Tuples that turned on without `Rkhq`','']
    rows=[]
    for n,v in probes['base']['tuples'].items():
        h=v['holdoff']['hs']
        if h['min_margin_v']<0:
            rows.append((f'`{n}`',f"{h['min_margin_v']:+.4f}",f"{h['time_s']*1e6:.3f}",f"{probes['fixed']['tuples'][n]['holdoff']['hs']['min_margin_v']:+.4f}"))
    lines+=g.table(['tuple','HS margin before (V)','time (us)','HS margin after (V)'],rows)
    lines+=['## Full-length transients','','Before is B\'s retained result for the tuple, after is the same settings on the stage with `Rkhq`. B did not record hold-off.','']
    for n,r in full.items():
        lines+=[f'### `{n}`','']
        if 'failed' in r or 'settled' not in r:
            lines+=[f"after: {g.state(r)}",'']; continue
        a,b=g.measures(base[n]),g.measures(r)
        rows=[(q,f'{a[q]:.6g}',f'{b[q]:.6g}') for q in a]
        for label,pick in (('mean VOUT (V)',lambda x:x['settled']['vout_mean_v']),('pin VIN min (V)',lambda x:x['settled']['vin_pins_settled_v']['min']),('efficiency (%)',lambda x:x['settled']['efficiency']*100),('doubling delta (mV)',lambda x:x['settled']['vout_doubling_delta_v']*1e3),('total overlap (ps)',lambda x:x['total_overlap_s']*1e12)):
            rows.append((label,f'{pick(base[n]):.6g}',f'{pick(r):.6g}'))
        h=r['holdoff']
        rows.append(('HS / LS hold-off margin (V)','not recorded',f"{h['hs']['min_margin_v']:+.4f} / {h['ls']['min_margin_v']:+.4f}"))
        rows.append(('VGS screen violations',sum(d['status']=='violation' for d in base[n]['stress'].values()),sum(d['status']=='violation' for d in r['stress'].values())))
        lines+=g.table(['quantity','before','after'],rows)
    return "\n".join(lines)


if __name__ == "__main__":
    print(tables(Path(sys.argv[1])))
