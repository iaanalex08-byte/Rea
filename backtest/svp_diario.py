"""SVP todos los días: una operación por día con el perfil del overnight (18:00–9:30 NY).

Modos:
  'contexto'  día de balance (área OV traslapa la de ayer) → la primera Upthrust o Spring, objetivo el POC OV,
              stop 1 tick fuera de la mecha. Día de desequilibrio → esperar la ruptura del área OV y entrar a favor.
  'primera'   la primera señal del día, sea barrido (al POC) o ruptura (continuación).
Ruptura: stop 12 pts, objetivo 15 pts (la regla B). Costos de ES. Señales hasta las 13:00, cierre 15:59.
Prueba velas de 5, 15 y 30 min y cuenta cuántos días de los que hubo sesión se operaron.
Uso: python3 backtest/svp_diario.py   (necesita svp_senales.pkl de svp.py)
"""
import pickle

import numpy as np
import pandas as pd

from optimizar_svp import resultado, pf, IS_END, COST
from svp_final import rachas

REV = dict(stop='ext', obj='poc')
RUP = dict(stop=48, obj=60)


def ticks(r, p):
    sl = max(float(r['stop_ext']) if p['stop'] == 'ext' else float(p['stop']), 2.0)
    tp = float(r['a_poc']) if p['obj'] == 'poc' else float(p['obj'])
    v = resultado(r['camino'], tp, sl)
    return v - COST if not np.isnan(v) else np.nan


def operaciones(rows, S, tf, modo):
    g = S[(S.tf == tf) & (S.ref == 'ov')].copy()
    g['min'] = g.hora.str[:2].astype(int) * 60 + g.hora.str[3:].astype(int)
    if modo == 'contexto':
        ok = ((g.contexto == 'balance') & g.tipo.isin(['upthrust', 'spring'])) | ((g.contexto != 'balance') & (g.tipo == 'ruptura'))
        g = g[ok]
    out = []
    for fecha, d in g.sort_values('min').groupby('fecha', sort=False):
        for i, r in d.iterrows():
            p = RUP if r.tipo == 'ruptura' else REV
            x = ticks(rows[i], p)
            if np.isnan(x):          # el POC ya quedó atrás: se espera la siguiente señal del día
                continue
            out.append({'fecha': fecha, 'hora': r.hora, 'tipo': r.tipo, 'dir': r.dir, 'contexto': r.contexto,
                        'stop_ticks': rows[i]['stop_ext'] if p['stop'] == 'ext' else p['stop'], 'x': x})
            break
    return pd.DataFrame(out).sort_values('fecha').reset_index(drop=True)


def main():
    rows = pickle.load(open('svp_senales.pkl', 'rb'))
    S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    dias = S.fecha.nunique()
    todas = []
    for tf in (5, 15, 30):
        for modo in ('contexto', 'primera'):
            t = operaciones(rows, S, tf, modo)
            ins = np.array([d <= IS_END for d in t.fecha])
            bw, bl = rachas(t.x.values)
            print(f'{tf:2d} min · {modo:9s}: {len(t)} ops ({100 * len(t) / dias:.0f} % de los días), gana {100 * (t.x > 0).mean():.1f} %, '
                  f'PF {pf(t.x.values)} (2018–22 {pf(t.x.values[ins])}, 2023–26 {pf(t.x.values[~ins])}), rachas {bw}/{bl}, '
                  f'neto 1 ES ${t.x.sum() * 12.5:,.0f}')
            for tipo, gg in t.groupby('tipo'):
                print(f'        {tipo:9s} {len(gg):4d} ops, gana {100 * (gg.x > 0).mean():.1f} %, PF {pf(gg.x.values)}')
            todas.append(t.assign(tf=tf, modo=modo))
    pd.concat(todas).to_csv('svp_diario_operaciones.csv', index=False)


if __name__ == '__main__':
    main()
