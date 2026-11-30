"""SVP · barrido en la apertura (el setup del video del usuario, MES 30 min).
Overnight en desequilibrio (su área de valor no se traslapa con la de la sesión americana de ayer). La primera vela de
30 min (9:30–10:00 NY) perfora el VAH overnight y cierra adentro (Upthrust → venta) o perfora el VAL y cierra adentro
(Spring → compra). Entrada al cierre de esa vela, stop 1 tick fuera de la mecha, objetivo 3R, cierre 15:59.
Costos de ES. Uso: python3 backtest/svp_apertura.py   (necesita svp_senales.pkl de svp.py)
"""
import pickle
import numpy as np
import pandas as pd
from optimizar_svp import evaluar, pf, IS_END
from svp_final import rachas, lucid

rows = pickle.load(open('svp_senales.pkl', 'rb'))
S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows]); CAM = [r['camino'] for r in rows]
g = S[(S.tf == 30) & (S.ref == 'ov') & S.tipo.isin(['upthrust', 'spring']) & (S.hora == '10:00') & (S.contexto != 'balance')]
x, ok = evaluar(g, [CAM[i] for i in g.index], 'ext', '3R')
t = g.assign(x=x)[ok].sort_values('fecha')
t.to_csv('svp_apertura_operaciones.csv', index=False)
ins = np.array([d <= IS_END for d in t.fecha])
bw, bl = rachas(t.x.values)
print(f'{len(t)} ops ({len(t) / 8.9:.0f} al año), gana {100 * (t.x > 0).mean():.1f} %, PF {pf(t.x.values)} '
      f'(2018–22 {pf(t.x.values[ins])}, 2023–26 {pf(t.x.values[~ins])}), stop medio {t.stop_ext.mean() / 4:.1f} pts, '
      f'mejor racha {bw}, peor racha {bl}, neto 1 ES ${t.x.sum() * 12.5:,.0f}')
print(t.groupby('tipo').x.agg(ops='size', gana=lambda v: round(100 * (v > 0).mean(), 1), PF=lambda v: pf(v.values)).to_string())
print(t.groupby(pd.to_datetime(t.fecha).dt.year).x.agg(ops='size', PF=lambda v: pf(v.values)).T.to_string())
for n in (2, 4):
    u = (n * ((t.x + 1.36 - 1) * 1.25 - 2.49)).values
    eq = np.cumsum(u)
    print(f'{n} MES: neto ${u.sum():,.0f}, caída ${(eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min():,.0f}, Lucid {lucid(u)} %')
