"""Modelo B todos los días a favor de la tendencia (EMA 20 de 3 min) a las 9:12 CDMX, SL 45 / TP1 30 / TP2 60 ticks,
y si los perfiles de volumen del overnight (18:00–9:30 NY) y de la sesión americana de ayer (9:30–17:00) lo mejoran.

Base sin filtros. Rasgos probados como filtros, vistos desde la dirección de la operación:
  overnight: contexto, entrada vs área OV, tendencia OV, extremo OV roto antes de la entrada, hora del extremo a favor
  sesión americana de ayer: entrada vs área de valor de ayer, entrada vs POC de ayer
  filtros del Modelo B (A, C, BOS, VWAP, gap) para comparar
Cada filtro se elige con 2018–2022 y se revisa en 2023–2026. Resultados por contrato (ticks netos, costos de ES).
Uso: python3 backtest/modelo_b_diario_svp.py backtest/datos
"""
import sys
from dataclasses import replace

import numpy as np
import pandas as pd

import mas_dinero as M
from optimizar_svp import pf, IS_END, COST
from svp import niveles
from modelo_b_svp import rasgos as rasgos_ov
from svp_final import rachas, lucid

CDMX = 'America/Mexico_City'
SIN_FILTROS = dict(filt_a=False, filt_c=False, filt_bos=False, filt_vwap=False, filt_gap=False)


def resumen(x, ins):
    return {'ops': len(x), 'gana%': round(100 * (x > 0).mean(), 1), 'PF': pf(x), 'PF_18_22': pf(x[ins]), 'PF_23_26': pf(x[~ins]),
            'ticks_op': round(x.mean(), 2)}


def main(folder):
    C = M.load_contracts(folder)
    ch = M.choose_contracts(C)
    P = M.prepare(C)
    rth17 = {}
    for k, df in C.items():
        mins = df.index.hour * 60 + df.index.minute
        r = df[(mins >= 570) & (mins < 1020)]
        rth17[k] = {d: g for d, g in r.groupby(r.index.date)}
    pd.set_option('display.width', 220)
    print('== Base: todos los días, sin filtros ==')
    variantes = {}
    for nombre, tz in (('9:12 CDMX (10:12 u 11:12 NY)', CDMX), ('10:12 NY todo el año', M.NY)):
        for be in (False, True):
            p = replace(M.Params(), entry='09:12' if tz == CDMX else '10:12', entry_tz=tz, sl=45, tp1=30, tp2=60, breakeven=be, **SIN_FILTROS)
            t, _ = M.run(P, ch, p)
            t = t.sort_values('fecha').reset_index(drop=True)
            x = (t.ticks / 2 - COST).values
            ins = np.array([d <= IS_END for d in t.fecha])
            bw, bl = rachas(x)
            print(f'  {nombre} · break-even {"sí" if be else "no"}: {resumen(x, ins)} rachas {bw}/{bl}')
            variantes[(nombre, be)] = t
    t = variantes[('9:12 CDMX (10:12 u 11:12 NY)', False)]
    filas = []
    for s in t.to_dict('records'):
        prev = [d for d in rth17[s['contrato']] if d < s['fecha'] and len(rth17[s['contrato']][d]) >= 360]
        sa = rth17[s['contrato']][max(prev)] if prev and (s['fecha'] - max(prev)).days <= 5 else None
        f = rasgos_ov(C, s, sa)
        if f is None:
            continue
        Ly = niveles(sa)
        d, e = s['dir'], s['entrada']
        fav = e > Ly['vah'] if d > 0 else e < Ly['val']
        con = e < Ly['val'] if d > 0 else e > Ly['vah']
        filas.append({'fecha': s['fecha'], 'x': s['ticks'] / 2 - COST,
                      **{k: v for k, v in f.items() if not k.startswith('atr')},
                      'Entrada vs área de ayer': 'fuera a favor' if fav else ('fuera en contra' if con else 'dentro'),
                      'Entrada vs POC de ayer': 'a favor' if d * (e - Ly['poc']) > 0 else 'en contra',
                      'Modelo B · filtro A': 'sí' if s['A'] else 'no', 'Modelo B · filtro C': 'sí' if s['C'] else 'no',
                      'Modelo B · sin BOS en contra': 'sí' if s['BOS'] else 'no', 'Modelo B · VWAP a favor': 'sí' if s['VWAP'] else 'no',
                      'Modelo B · gap no en contra': 'sí' if s['GAP'] else 'no'})
    F = pd.DataFrame(filas)
    F.to_csv('modelo_b_diario_svp_operaciones.csv', index=False)
    ins = np.array([d <= IS_END for d in F.fecha])
    base = resumen(F.x.values, ins)
    print('\n== Rasgos como filtro (9:12 CDMX, sin break-even). Base:', base)
    out = []
    for col in [c for c in F.columns if c not in ('fecha', 'x')]:
        for val in sorted(F[col].unique()):
            m = (F[col] == val).values
            r = resumen(F.x.values[m], ins[m])
            r['real'] = bool(r['ops'] >= 0.3 * base['ops'] and r['PF_18_22'] > base['PF_18_22'] + 0.05 and r['PF_23_26'] > base['PF_23_26'])
            out.append({'rasgo': col, 'valor': val, **r})
    O = pd.DataFrame(out)
    print(O.to_string(index=False))
    O.to_csv('modelo_b_diario_svp_filtros.csv', index=False)
    reales = O[O.real].sort_values('PF_18_22', ascending=False).drop_duplicates('rasgo')
    print('\n== Combinaciones de los mejores rasgos (elegidos con 2018–2022) ==')
    m = np.ones(len(F), bool)
    for _, r in reales.head(3).iterrows():
        m &= (F[r.rasgo] == r.valor).values
        x = F.x.values[m]
        bw, bl = rachas(x)
        u = 4 * (x + COST - 1) * 1.25 - 4 * 2.49
        print(f'  + {r.rasgo} = {r.valor}: {resumen(x, ins[m])} rachas {bw}/{bl}, 4 MES Lucid {lucid(u)} %')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos')
