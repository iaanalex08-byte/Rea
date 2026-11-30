"""Patrones del overnight (18:00–9:30 NY) y qué hace después la sesión americana (9:30–16:00) en ES.

Por día: rango contra el de ayer, forma del perfil (P / b / D por la posición del POC), tendencia (dónde cierra dentro
de su rango), contexto contra el área de valor de ayer, hora del máximo y del mínimo, y dónde abre la sesión americana.
Resultados de la sesión americana: rompe el máximo o el mínimo del overnight, toca el POC, dirección del día,
si sigue o va contra la tendencia del overnight, y si cierra fuera del rango overnight.
Cada patrón se muestra en 2018–2022 y 2023–2026 para ver si se sostiene.
Uso: python3 backtest/overnight_patrones.py backtest/datos
"""
import sys

import numpy as np
import pandas as pd

import mas_dinero as M
from svp import niveles, contexto


def franja(t):
    h = t.hour + t.minute / 60
    if h >= 18 or h < 2:
        return 'Asia (18:00–2:00)'
    if h < 8:
        return 'Londres (2:00–8:00)'
    return 'Pre-apertura (8:00–9:30)'


def dia(m1, day, prev_sa):
    t930 = pd.Timestamp(day).tz_localize(M.NY) + pd.Timedelta(hours=9, minutes=30)
    t_ov = (pd.Timestamp(day) - pd.Timedelta(days=1)).tz_localize(M.NY) + pd.Timedelta(hours=18)
    ov = m1[(m1.index >= t_ov) & (m1.index < t930)]
    sa = m1[(m1.index >= t930) & (m1.index < t930 + pd.Timedelta(hours=6, minutes=30))]
    if len(ov) < 300 or len(sa) < 300 or prev_sa is None:
        return None
    L, Ly = niveles(ov), niveles(prev_sa)
    hi, lo = ov.h.max(), ov.l.min()
    rng = hi - lo
    if rng <= 0:
        return None
    pos_poc = (L['poc'] - lo) / rng
    pos_cierre = (ov.c.iloc[-1] - lo) / rng
    o, c = sa.o.iloc[0], sa.c.iloc[-1]
    H, Lo = sa.h.values, sa.l.values
    i_hi = np.argmax(H > hi) if (H > hi).any() else None
    i_lo = np.argmax(Lo < lo) if (Lo < lo).any() else None
    return {
        'fecha': day, 'periodo': '2018–2022' if day.year <= 2022 else '2023–2026',
        'ov_rango': rng, 'ov_va': L['vah'] - L['val'],
        'forma': 'P (POC arriba)' if pos_poc > 0.62 else ('b (POC abajo)' if pos_poc < 0.38 else 'D (POC al centro)'),
        'tendencia_ov': 'sube' if pos_cierre > 0.75 else ('baja' if pos_cierre < 0.25 else 'lateral'),
        'contexto': contexto(L, Ly),
        'abre': 'arriba del VAH' if o > L['vah'] else ('abajo del VAL' if o < L['val'] else 'dentro del área'),
        'hora_max': franja(ov.h.idxmax()), 'hora_min': franja(ov.l.idxmin()),
        'rompe_max': i_hi is not None, 'rompe_min': i_lo is not None,
        'primero': None if i_hi is None and i_lo is None else ('máximo' if i_lo is None or (i_hi is not None and i_hi < i_lo) else 'mínimo'),
        'toca_poc': bool(((H >= L['poc']) & (Lo <= L['poc'])).any()),
        'sa_sube': c > o, 'sa_mov': c - o, 'sa_rango': H.max() - Lo.min(),
        'sigue_ov': (c > o) == (pos_cierre > 0.5),
        'cierra_fuera': bool(c > hi or c < lo),
        'rango_vs_ayer': rng / (prev_sa.h.max() - prev_sa.l.min()),
    }


def tabla(D, por, cols):
    out = []
    for k, g in D.groupby(por, observed=True):
        fila = {por: k, 'días': len(g)}
        for c, nombre in cols:
            for per, gg in g.groupby('periodo'):
                fila[f'{nombre} {per}'] = f"{100 * gg[c].mean():.0f}%"
        out.append(fila)
    return pd.DataFrame(out).to_string(index=False)


def main(folder):
    C = M.load_contracts(folder)
    ch = M.choose_contracts(C)
    rth17 = {}
    for k, df in C.items():
        mins = df.index.hour * 60 + df.index.minute
        r = df[(mins >= 570) & (mins < 1020)]
        rth17[k] = {d: g for d, g in r.groupby(r.index.date)}
    rows = []
    for day, c in ch.items():
        prev = [d for d in rth17[c] if d < day and len(rth17[c][d]) >= 360]
        sa = rth17[c][max(prev)] if prev and (day - max(prev)).days <= 5 else None
        r = dia(C[c], day, sa)
        if r:
            rows.append(r)
    D = pd.DataFrame(rows)
    D['rompe_ambos'] = D.rompe_max & D.rompe_min
    D['rompe_alguno'] = D.rompe_max | D.rompe_min
    D['rango_rel_t'] = pd.qcut(D.rango_vs_ayer, 3, labels=['chico vs ayer', 'medio vs ayer', 'grande vs ayer'])
    D['dirige'] = np.where(D.primero == 'máximo', 'rompe primero el máximo', np.where(D.primero == 'mínimo', 'rompe primero el mínimo', 'no rompe'))
    D['otro'] = np.where(D.primero == 'máximo', D.rompe_min, np.where(D.primero == 'mínimo', D.rompe_max, False))
    D['a_favor'] = np.where(D.primero == 'máximo', D.sa_sube, np.where(D.primero == 'mínimo', ~D.sa_sube, False))
    D.to_csv('overnight_patrones.csv', index=False)
    pd.set_option('display.width', 250)
    print('días', len(D), '| rango OV mediano', D.ov_rango.median(), 'pts | cortes rango vs ayer', D.rango_vs_ayer.quantile([1 / 3, 2 / 3]).round(2).tolist())
    base = [('rompe_alguno', 'rompe máx o mín'), ('rompe_ambos', 'rompe los dos'), ('toca_poc', 'toca POC OV'), ('sigue_ov', 'sigue al OV')]
    print('\n== Todos los días =='); print(tabla(D.assign(todos='todos'), 'todos', base))
    print('\n== Por tamaño del overnight contra el rango de ayer =='); print(tabla(D, 'rango_rel_t', base + [('cierra_fuera', 'cierra fuera rango OV')]))
    print('\n== Por forma del perfil overnight =='); print(tabla(D, 'forma', [('rompe_max', 'rompe máx'), ('rompe_min', 'rompe mín'), ('sa_sube', 'SA sube')]))
    print('\n== Por tendencia del overnight =='); print(tabla(D, 'tendencia_ov', [('rompe_max', 'rompe máx'), ('rompe_min', 'rompe mín'), ('sa_sube', 'SA sube'), ('sigue_ov', 'sigue al OV')]))
    print('\n== Por contexto (área OV contra la de ayer) =='); print(tabla(D, 'contexto', [('rompe_max', 'rompe máx'), ('rompe_min', 'rompe mín'), ('sa_sube', 'SA sube'), ('toca_poc', 'toca POC OV'), ('cierra_fuera', 'cierra fuera')]))
    print('\n== Por dónde abre la sesión americana =='); print(tabla(D, 'abre', [('rompe_max', 'rompe máx'), ('rompe_min', 'rompe mín'), ('sa_sube', 'SA sube'), ('toca_poc', 'toca POC OV')]))
    print('\n== Por hora en que se hizo el MÁXIMO del overnight =='); print(tabla(D, 'hora_max', [('rompe_max', 'rompe máx'), ('sa_sube', 'SA sube')]))
    print('\n== Por hora en que se hizo el MÍNIMO del overnight =='); print(tabla(D, 'hora_min', [('rompe_min', 'rompe mín'), ('sa_sube', 'SA sube')]))
    print('\n== Después de romper un extremo del overnight =='); print(tabla(D, 'dirige', [('otro', 'rompe también el otro'), ('a_favor', 'cierra a favor de la ruptura')]))


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos')
