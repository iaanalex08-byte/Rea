"""¿Lo aprendido con SVP mejora el Modelo B · Gap?

1) Contexto del perfil overnight (18:00–9:30 NY, 70 %) como filtro de las 507 señales del Gap:
   balance / desequilibrio a favor / en contra, entrada arriba / dentro / abajo del área OV (vista desde la dirección),
   tendencia del OV a favor, qué extremo del OV ya se rompió antes de las 10:12, hora del extremo a favor.
2) Salidas dinámicas por ATR (14 velas de 3 y de 30 min) contra el bracket actual (35/35/120 ticks con break-even).
Resultados por contrato en ticks netos (costos de ES). Se elige con 2018–2022 y se revisa en 2023–2026.
Uso: python3 backtest/modelo_b_svp.py backtest/datos
"""
import sys

import numpy as np
import pandas as pd

import mas_dinero as M
from optimizar_svp import pf, IS_END, COST
from svp import niveles, contexto
from dinamico_balance_svp import sim
from overnight_patrones import franja

T = M.TICK
AGG = {'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}


def rasgos(C, s, sa_prev):
    m1 = C[s['contrato']]
    day = pd.Timestamp(s['fecha']).tz_localize(M.NY)
    t930 = day + pd.Timedelta(hours=9, minutes=30)
    ov = m1[(m1.index >= day - pd.Timedelta(hours=6)) & (m1.index < t930)]
    if len(ov) < 300 or sa_prev is None:
        return None
    L, Ly = niveles(ov), niveles(sa_prev)
    d, e = s['dir'], s['entrada']
    hi, lo = ov.h.max(), ov.l.min()
    ctx = contexto(L, Ly)
    ctx_dir = 'balance' if ctx == 'balance' else ('a favor' if (ctx == 'desequilibrio arriba') == (d > 0) else 'en contra')
    lado = e > L['vah'] if d > 0 else e < L['val']
    contra = e < L['val'] if d > 0 else e > L['vah']
    pos = 'fuera a favor' if lado else ('fuera en contra' if contra else 'dentro')
    pos_cierre = (ov.c.iloc[-1] - lo) / (hi - lo) if hi > lo else 0.5
    tend = 'lateral' if 0.25 <= pos_cierre <= 0.75 else ('a favor' if (pos_cierre > 0.75) == (d > 0) else 'en contra')
    manana = m1[(m1.index >= t930) & (m1.index < s['t'])]
    rompio_favor = bool((manana.h > hi).any()) if d > 0 else bool((manana.l < lo).any())
    rompio_contra = bool((manana.l < lo).any()) if d > 0 else bool((manana.h > hi).any())
    rompio = 'los dos' if rompio_favor and rompio_contra else ('a favor' if rompio_favor else ('en contra' if rompio_contra else 'ninguno'))
    ext_t = ov.h.idxmax() if d > 0 else ov.l.idxmin()
    b30 = m1[(m1.index >= t930 - pd.Timedelta(days=4)) & (m1.index < s['t'])].resample('30min', origin=t930).agg(AGG).dropna()
    b3 = m1[(m1.index >= t930 - pd.Timedelta(days=1)) & (m1.index < s['t'])].resample('3min', origin=t930).agg(AGG).dropna()
    return {'Contexto OV': ctx_dir, 'Entrada vs área OV': pos, 'Tendencia del OV': tend,
            'Extremo OV roto antes de las 10:12': rompio, 'Hora del extremo OV a favor': franja(ext_t).split(' ')[0],
            'atr30': (b30.h - b30.l).tail(14).mean(), 'atr3': (b3.h - b3.l).tail(14).mean()}


def resumen(x, ins):
    return {'ops': len(x), 'gana%': round(100 * (x > 0).mean(), 1), 'PF': pf(x), 'PF_18_22': pf(x[ins]), 'PF_23_26': pf(x[~ins]),
            'ticks_op': round(x.mean(), 2)}


def main(folder):
    C = M.load_contracts(folder)
    ch = M.choose_contracts(C)
    P = M.prepare(C)
    t, _ = M.run(P, ch, M.MODELO_GAP)
    rth17 = {}
    for k, df in C.items():
        mins = df.index.hour * 60 + df.index.minute
        r = df[(mins >= 570) & (mins < 1020)]
        rth17[k] = {d: g for d, g in r.groupby(r.index.date)}
    filas, X = [], {}
    for s in t.to_dict('records'):
        prev = [d for d in rth17[s['contrato']] if d < s['fecha'] and len(rth17[s['contrato']][d]) >= 360]
        sa = rth17[s['contrato']][max(prev)] if prev and (s['fecha'] - max(prev)).days <= 5 else None
        f = rasgos(C, s, sa)
        if f is None:
            continue
        m1 = C[s['contrato']]
        day = pd.Timestamp(s['fecha']).tz_localize(M.NY)
        b = m1[(m1.index >= s['t']) & (m1.index < day + pd.Timedelta(hours=15, minutes=59))]
        base = s['ticks'] / 2 - COST
        filas.append({'fecha': s['fecha'], 'x': base, **{k: v for k, v in f.items() if not k.startswith('atr')}})
        X.setdefault('Actual · 35/35/120 ticks con break-even', []).append(base)
        for nom, atr in (('3 min', f['atr3']), ('30 min', f['atr30'])):
            for k1 in (0.5, 0.75, 1, 1.5, 2, 3):
                for k2 in (1, 1.5, 2, 3, 4):
                    v = sim(b.h.values, b.l.values, b.c.values, s['dir'], s['entrada'], sl=k1 * atr, tp=k2 * atr)
                    X.setdefault(f'ATR {nom} · stop {k1}, objetivo {k2}', []).append(v - COST)
    F = pd.DataFrame(filas)
    ins = np.array([d <= IS_END for d in F.fecha])
    pd.set_option('display.width', 220)
    base = resumen(F.x.values, ins)
    print('== Modelo B · Gap actual (por contrato):', base)
    print('\n== Filtros de contexto overnight ==')
    out = []
    for col in [c for c in F.columns if c not in ('fecha', 'x')]:
        for val in F[col].unique():
            m = (F[col] == val).values
            r = resumen(F.x.values[m], ins[m])
            r['real'] = bool(r['ops'] >= 0.4 * base['ops'] and r['PF_18_22'] > base['PF_18_22'] + 0.1 and r['PF_23_26'] > base['PF_23_26'])
            out.append({'rasgo': col, 'valor': val, **r})
    print(pd.DataFrame(out).to_string(index=False))
    print('\n== Salidas (mejores 12 por 2018–2022) ==')
    S = pd.DataFrame([{'salida': k, **resumen(np.array(v), ins)} for k, v in X.items()]).sort_values('PF_18_22', ascending=False)
    print(S.head(12).to_string(index=False))
    print(S[S.salida.str.startswith('Actual')].to_string(index=False))
    pd.DataFrame(out).to_csv('modelo_b_svp_filtros.csv', index=False)
    S.to_csv('modelo_b_svp_salidas.csv', index=False)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos')
