"""Optimiza stop y objetivo del SVP (Spring, Upthrust, ruptura) y busca patrones. Lee svp_senales.pkl de svp.py.

Stop: 'ext' = extremo de la vela de señal + 1 tick (el barrido), o fijo en ticks.
Objetivo: 'poc', 'opuesto' (el otro lado del área de valor), múltiplos de R o fijo en ticks.
Costos ES 1.36 ticks por operación. 2018–2022 dentro de muestra, 2023–2026 fuera de muestra.
Uso: python3 backtest/optimizar_svp.py
"""
import pickle

import numpy as np
import pandas as pd

COST = 1.36
IS_END = pd.Timestamp('2022-12-31').date()


def resultado(cam, tp, sl):
    cf, ca, last = cam
    n = len(cf)
    if tp <= 0:                      # el objetivo ya quedó atrás: no se opera
        return np.nan
    it, isl = np.searchsorted(cf, tp), np.searchsorted(ca, sl)
    if isl <= it:
        return -sl if isl < n else last
    return tp if it < n else last


def niveles(s, stop, obj):
    sl = s.stop_ext.values.astype(float) if stop == 'ext' else np.full(len(s), float(stop))
    if obj == 'poc':
        tp = s.a_poc.values.astype(float)
    elif obj == 'opuesto':
        tp = s.a_opuesto.values.astype(float)
    elif isinstance(obj, str) and obj.endswith('R'):
        tp = sl * float(obj[:-1])
    else:
        tp = np.full(len(s), float(obj))
    return np.maximum(sl, 2), tp


def evaluar(s, cams, stop, obj):
    sl, tp = niveles(s, stop, obj)
    x = np.array([resultado(c, t, l) for c, t, l in zip(cams, tp, sl)]) - COST
    ok = ~np.isnan(x)
    return x, ok


def pf(x):
    x = x[~np.isnan(x)]
    p = -x[x < 0].sum()
    return round(x[x > 0].sum() / p, 2) if p else np.inf


def resumen(x, ok, fechas):
    x, f = x[ok], fechas[ok]
    ins = np.array([d <= IS_END for d in f])
    return {'ops': len(x), 'gana%': round(100 * (x > 0).mean(), 1), 'PF': pf(x), 'PF_IS': pf(x[ins]), 'PF_OOS': pf(x[~ins]),
            'ticks_op': round(x.mean(), 2), 'neto_1ES': round(x.sum() * 12.5)}


def main():
    rows = pickle.load(open('svp_senales.pkl', 'rb'))
    S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    CAM = [r['camino'] for r in rows]
    stops = ['ext', 8, 16, 24, 32, 40]
    objs = ['poc', 'opuesto', '1R', '1.5R', '2R', '3R', 8, 16, 24, 40]
    out = []
    for (tf, ref, tipo), g in S.groupby(['tf', 'ref', 'tipo']):
        idx = g.index.values
        cams = [CAM[i] for i in idx]
        for stop in stops:
            for obj in objs:
                if tipo == 'ruptura' and obj in ('poc', 'opuesto'):
                    continue
                x, ok = evaluar(g, cams, stop, obj)
                out.append({'tf': tf, 'ref': ref, 'tipo': tipo, 'stop': stop, 'objetivo': obj,
                            **resumen(x, ok, g.fecha.values)})
    R = pd.DataFrame(out)
    R.to_csv('svp_grid.csv', index=False)
    pd.set_option('display.width', 250)
    pd.set_option('display.max_rows', 200)
    print('== Mejor combinación por temporalidad, referencia y tipo (mínimo 300 operaciones) ==')
    best = R[R.ops >= 300].sort_values('PF', ascending=False).groupby(['tf', 'ref', 'tipo']).head(1)
    print(best.sort_values(['tipo', 'ref', 'tf']).to_string(index=False))
    print('\n== Top 15 general (IS y OOS > 1) ==')
    print(R[(R.ops >= 300) & (R.PF_IS > 1) & (R.PF_OOS > 1)].sort_values('PF', ascending=False).head(15).to_string(index=False))


if __name__ == '__main__':
    main()
