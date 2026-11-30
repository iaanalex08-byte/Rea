"""Patrones del SVP: qué condiciones mejoran la reversión al POC (Spring y Upthrust) y la ruptura del balance.
Para cada configuración divide las operaciones por cada rasgo y mide winrate y profit factor con costos de ES.
Uso: python3 backtest/patrones_svp.py
"""
import pickle

import numpy as np
import pandas as pd

from optimizar_svp import evaluar, pf, IS_END

CONFIGS = [
    ('Spring al POC (video), OV, 30 min', dict(tf=30, ref='ov', tipo='spring'), 'ext', 'poc'),
    ('Upthrust al POC (video), OV, 30 min', dict(tf=30, ref='ov', tipo='upthrust'), 'ext', 'poc'),
    ('Spring al POC, OV, 5 min', dict(tf=5, ref='ov', tipo='spring'), 'ext', 'poc'),
    ('Upthrust al POC, OV, 5 min', dict(tf=5, ref='ov', tipo='upthrust'), 'ext', 'poc'),
    ('Upthrust, VAH de ayer, 30 min, 3R', dict(tf=30, ref='sa', tipo='upthrust'), 'ext', '3R'),
    ('Spring, VAL de ayer, 30 min, 3R', dict(tf=30, ref='sa', tipo='spring'), 'ext', '3R'),
    ('Ruptura del balance OV, 30 min, 1R', dict(tf=30, ref='ov', tipo='ruptura'), 'ext', '1R'),
    ('Ruptura del balance OV, 15 min, stop 40, 3R', dict(tf=15, ref='ov', tipo='ruptura'), 40, '3R'),
]


def rasgos(g):
    f = pd.DataFrame(index=g.index)
    a_favor = np.where(g.contexto == 'balance', 'balance',
                       np.where(((g.contexto == 'desequilibrio arriba') & (g.dir > 0)) |
                                ((g.contexto == 'desequilibrio abajo') & (g.dir < 0)), 'desequilibrio a favor', 'desequilibrio en contra'))
    f['contexto'] = a_favor
    f['abre vs área OV/ayer'] = g.abre
    h = g.hora.str[:2].astype(int) * 60 + g.hora.str[3:].astype(int)
    f['hora de la señal'] = pd.cut(h, [0, 600, 660, 720, 1440], labels=['antes 10:00', '10:00–11:00', '11:00–12:00', 'después 12:00'])
    f['barrido (ticks)'] = pd.qcut(g.barrido, 3, labels=['corto', 'medio', 'largo'], duplicates='drop')
    f['cierre en la vela'] = pd.cut(g.cierre_en_vela, [-.01, .5, .75, 1.01], labels=['débil', 'medio', 'fuerte'])
    f['volumen relativo'] = pd.qcut(g.vol_rel, 3, labels=['bajo', 'medio', 'alto'], duplicates='drop')
    f['VWAP a favor'] = g.vwap_favor.map({True: 'sí', False: 'no'})
    f['EMA 20 a favor'] = g.ema_favor.map({True: 'sí', False: 'no'})
    f['distancia al POC'] = pd.qcut(g.a_poc.abs(), 3, labels=['cerca', 'media', 'lejos'], duplicates='drop')
    mig = g.dir * g.poc_ov_vs_sa
    f['POC OV vs POC ayer'] = np.where(mig.abs() <= 8, 'igual (sin migración)', np.where(mig > 0, 'migra a favor', 'migra en contra'))
    return f


def main():
    rows = pickle.load(open('svp_senales.pkl', 'rb'))
    S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    CAM = [r['camino'] for r in rows]
    for nombre, filt, stop, obj in CONFIGS:
        g = S[(S.tf == filt['tf']) & (S.ref == filt['ref']) & (S.tipo == filt['tipo'])]
        x, ok = evaluar(g, [CAM[i] for i in g.index], stop, obj)
        g = g.assign(x=x)[ok]
        print(f"\n=== {nombre}: {len(g)} ops, gana {100 * (g.x > 0).mean():.1f} %, PF {pf(g.x.values)}, "
              f"ticks/op {g.x.mean():.2f}")
        F = rasgos(g)
        for col in F.columns:
            t = g.groupby(F[col], observed=True).x.agg(
                ops='size', gana=lambda v: round(100 * (v > 0).mean(), 1), PF=lambda v: pf(v.values),
                PF_IS=lambda v: pf(v[[d <= IS_END for d in g.loc[v.index, 'fecha']]].values),
                PF_OOS=lambda v: pf(v[[d > IS_END for d in g.loc[v.index, 'fecha']]].values))
            print(f"  {col}: " + ' | '.join(f"{k}: {r.ops} ops {r.gana}% PF {r.PF} ({r.PF_IS}/{r.PF_OOS})" for k, r in t.iterrows()))


if __name__ == '__main__':
    main()
