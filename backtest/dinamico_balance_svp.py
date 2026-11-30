"""Salidas DINÁMICAS para el Spring y el Upthrust en días de balance (perfil overnight, primera del día, 15 y 30 min).

Métodos (todos con costos de ES y stop primero si una vela toca ambos; los cambios de stop valen desde la vela siguiente):
  atr        stop y objetivo en múltiplos del ATR 14 de la temporalidad de la señal
  be         stop en la mecha, objetivo en el POC; el stop pasa a la entrada al recorrer una parte del camino al POC
  parcial    mitad en la mitad del camino al POC, stop a la entrada, la otra mitad al POC o al lado opuesto del área
  trailing   stop que sigue al precio a una distancia fija (la del stop inicial o un múltiplo del ATR), sin objetivo
             o con objetivo en el lado opuesto
  tiempo     stop en la mecha, objetivo en el POC, y se cierra si no llega en N minutos
Se elige con 2018–2022 y se revisa en 2023–2026.
Uso: python3 backtest/dinamico_balance_svp.py backtest/datos   (necesita svp_senales.pkl)
"""
import pickle
import sys

import numpy as np
import pandas as pd

import mas_dinero as M
from optimizar_svp import pf, IS_END, COST

T = M.TICK
AGG = {'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}


def sim(H, L, C, d, e, sl, tp=None, be=None, trail=None, tmax=None, parcial=None, tp2=None):
    """Distancias en puntos. Devuelve el resultado en ticks antes de costos (por contrato promedio)."""
    stop, qty, pnl, best, movido = e - d * sl, 1.0, 0.0, 0.0, False
    n = len(H) if tmax is None else min(len(H), tmax)
    for i in range(n):
        hi, lo = H[i], L[i]
        if (lo <= stop) if d > 0 else (hi >= stop):
            return (pnl + qty * d * (stop - e)) / T
        if parcial is not None and qty == 1.0 and ((hi >= e + d * parcial) if d > 0 else (lo <= e + d * parcial)):
            pnl += 0.5 * parcial
            qty = 0.5
            stop = e
            tp = tp2
        if tp is not None and ((hi >= e + d * tp) if d > 0 else (lo <= e + d * tp)):
            return (pnl + qty * tp) / T
        best = max(best, (hi - e) if d > 0 else (e - lo))
        if be is not None and not movido and best >= be:
            stop, movido = e, True
        if trail is not None:
            nuevo = e + d * (best - trail)
            if d * (nuevo - stop) > 0:
                stop = nuevo
    return (pnl + qty * d * (C[n - 1] - e)) / T


def metodos(s, atr):
    sl_ext, poc, opu = s['stop_ext'] * T, s['a_poc'] * T, max(s['a_opuesto'] * T, s['a_poc'] * T)
    out = {}
    for k1 in (0.5, 0.75, 1, 1.5, 2):
        for k2 in (0.5, 0.75, 1, 1.5, 2, 3):
            out[f'atr · stop {k1} ATR, objetivo {k2} ATR'] = dict(sl=k1 * atr, tp=k2 * atr)
    for f in (0.25, 0.5, 0.75):
        out[f'be · mecha → POC, break-even al {int(f * 100)} % del camino'] = dict(sl=sl_ext, tp=poc, be=f * poc)
    for k in (0.5, 1):
        out[f'be · stop {k} ATR → POC, break-even al 50 %'] = dict(sl=k * atr, tp=poc, be=0.5 * poc)
    out['parcial · mecha, ½ en mitad al POC, ½ al POC'] = dict(sl=sl_ext, parcial=0.5 * poc, tp2=poc)
    out['parcial · mecha, ½ al POC, ½ al lado opuesto'] = dict(sl=sl_ext, parcial=poc, tp2=opu)
    out['parcial · 1 ATR, ½ al POC, ½ al lado opuesto'] = dict(sl=atr, parcial=poc, tp2=opu)
    for k in (0.5, 1, 1.5, 2):
        out[f'trailing · {k} ATR, sin objetivo'] = dict(sl=k * atr, trail=k * atr)
        out[f'trailing · {k} ATR, objetivo lado opuesto'] = dict(sl=k * atr, trail=k * atr, tp=opu)
    out['trailing · distancia de la mecha, sin objetivo'] = dict(sl=sl_ext, trail=sl_ext)
    for m in (30, 60, 120):
        out[f'tiempo · mecha → POC, cierra a los {m} min'] = dict(sl=sl_ext, tp=poc, tmax=m)
    out['fijo · mecha → POC (lo que se usaba)'] = dict(sl=sl_ext, tp=poc)
    return out


def main(folder):
    rows = pickle.load(open('svp_senales.pkl', 'rb'))
    S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    C = M.load_contracts(folder)
    ch = M.choose_contracts(C)
    res = []
    for tf in (15, 30):
        g = S[(S.tf == tf) & (S.ref == 'ov') & (S.contexto == 'balance') & S.tipo.isin(['spring', 'upthrust'])]
        g = g.assign(m=g.hora.str[:2].astype(int) * 60 + g.hora.str[3:].astype(int)).sort_values('m')
        g = g[g.a_poc > 2].groupby('fecha').head(1)
        X = {}
        fechas = []
        for _, s in g.iterrows():
            m1 = C[ch[s.fecha]]
            day = pd.Timestamp(s.fecha).tz_localize(M.NY)
            t_ent = day + pd.Timedelta(hours=int(s.hora[:2]), minutes=int(s.hora[3:]))
            b = m1[(m1.index >= t_ent) & (m1.index < day + pd.Timedelta(hours=15, minutes=59))]
            if b.empty:
                continue
            t930 = day + pd.Timedelta(hours=9, minutes=30)
            bars = m1[(m1.index >= t930 - pd.Timedelta(days=4)) & (m1.index < t_ent)].resample(
                f'{tf}min', label='left', closed='left', origin=t930).agg(AGG).dropna()
            atr = (bars.h - bars.l).tail(14).mean()
            fechas.append(s.fecha)
            for nombre, p in metodos(s, atr).items():
                v = sim(b.h.values, b.l.values, b.c.values, s.dir, s.entrada, **p)
                X.setdefault(nombre, []).append(v - COST)
        ins = np.array([d <= IS_END for d in fechas])
        for nombre, x in X.items():
            x = np.array(x)
            res.append({'tf': tf, 'método': nombre, 'ops': len(x), 'gana%': round(100 * (x > 0).mean(), 1), 'PF': pf(x),
                        'PF_18_22': pf(x[ins]), 'PF_23_26': pf(x[~ins]), 'neto_1ES': round(x.sum() * 12.5)})
    R = pd.DataFrame(res)
    R.to_csv('dinamico_balance_svp.csv', index=False)
    pd.set_option('display.width', 220)
    pd.set_option('display.max_colwidth', 60)
    for tf in (15, 30):
        r = R[R.tf == tf].sort_values('PF_18_22', ascending=False)
        print(f'\n=== {tf} min · mejores 12 por 2018–2022 ===')
        print(r.head(12).to_string(index=False))
        print(f'ganan en los dos periodos: {((r.PF_18_22 > 1) & (r.PF_23_26 > 1)).sum()} de {len(r)}')
        print(r[(r.PF_18_22 > 1) & (r.PF_23_26 > 1)].to_string(index=False))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos')
