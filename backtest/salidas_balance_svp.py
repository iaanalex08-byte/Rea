"""Busca stop y objetivo para el Spring y el Upthrust en días de balance (modo "todos los días", perfil overnight).
Toma la primera Spring o Upthrust del día en días de balance, en velas de 15 y 30 min, y prueba:
  stop: mecha (+1 tick), mecha con tope, o fijo en ticks
  objetivo: POC, una fracción del camino al POC, el lado opuesto del área, múltiplos de R o fijo en ticks
Se elige con 2018–2022 y se revisa en 2023–2026. Costos de ES.
Uso: python3 backtest/salidas_balance_svp.py   (necesita svp_senales.pkl)
"""
import pickle

import numpy as np
import pandas as pd

from optimizar_svp import resultado, pf, IS_END, COST

STOPS = ['ext', 'ext<=24', 'ext<=32', 12, 16, 20, 24, 32, 40, 48]
OBJS = ['poc', '0.5poc', '0.75poc', 'opuesto', '0.5R', '1R', '1.5R', '2R', 8, 12, 16, 20, 24, 32, 40]


def niveles(r, stop, obj):
    e = float(r['stop_ext'])
    if stop == 'ext':
        sl = e
    elif isinstance(stop, str):
        sl = min(e, float(stop.split('<=')[1]))
    else:
        sl = float(stop)
    sl = max(sl, 2.0)
    if obj == 'poc':
        tp = float(r['a_poc'])
    elif isinstance(obj, str) and obj.endswith('poc'):
        tp = float(obj[:-3]) * float(r['a_poc'])
    elif obj == 'opuesto':
        tp = float(r['a_opuesto'])
    elif isinstance(obj, str) and obj.endswith('R'):
        tp = sl * float(obj[:-1])
    else:
        tp = float(obj)
    return sl, tp


def main():
    rows = pickle.load(open('svp_senales.pkl', 'rb'))
    S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    pd.set_option('display.width', 220)
    res = []
    for tf in (15, 30):
        g = S[(S.tf == tf) & (S.ref == 'ov') & (S.contexto == 'balance') & S.tipo.isin(['spring', 'upthrust'])]
        g = g.assign(m=g.hora.str[:2].astype(int) * 60 + g.hora.str[3:].astype(int)).sort_values('m')
        g = g[g.a_poc > 2].groupby('fecha').head(1)            # la primera del día que aún tiene el POC por delante
        ins = np.array([d <= IS_END for d in g.fecha])
        for stop in STOPS:
            for obj in OBJS:
                x = []
                for i in g.index:
                    sl, tp = niveles(rows[i], stop, obj)
                    v = resultado(rows[i]['camino'], tp, sl) if tp > 0 else np.nan
                    x.append(v - COST if not np.isnan(v) else np.nan)
                x = np.array(x)
                ok = ~np.isnan(x)
                res.append({'tf': tf, 'stop': stop, 'objetivo': obj, 'ops': int(ok.sum()), 'gana%': round(100 * (x[ok] > 0).mean(), 1),
                            'PF': pf(x[ok]), 'PF_18_22': pf(x[ok & ins]), 'PF_23_26': pf(x[ok & ~ins]),
                            'ticks_op': round(np.nanmean(x), 2), 'neto_1ES': round(np.nansum(x) * 12.5)})
    R = pd.DataFrame(res)
    R.to_csv('salidas_balance_svp.csv', index=False)
    for tf in (15, 30):
        r = R[R.tf == tf]
        print(f'\n=== {tf} min: lo que se usaba (mecha → POC) ===')
        print(r[(r.stop == 'ext') & (r.objetivo == 'poc')].to_string(index=False))
        print(f'--- {tf} min: mejores 10 elegidas con 2018–2022 ---')
        print(r.sort_values('PF_18_22', ascending=False).head(10).to_string(index=False))
        print(f'--- {tf} min: cuántas combinaciones ganan en los dos periodos: {((r.PF_18_22 > 1) & (r.PF_23_26 > 1)).sum()} de {len(r)}')


if __name__ == '__main__':
    main()
