"""Modelo B todos los días (9:12 CDMX, regla del perfil): búsqueda de SL / TP1 / TP2 y simulación de Montecarlo.

Regla de cada día: dirección por la EMA 20 de 3 min; si hubo BOS en contra en la última hora se opera al revés (a favor
del BOS); si el perfil overnight está en contra (y no hay BOS en contra) se opera con medio tamaño.
1) Rejilla: SL × TP1 (mitad) × TP2 (mitad) en ticks, con y sin break-even tras TP1. Costos de ES por contrato.
   Se elige con 2018–2022 y se revisa en 2023–2026.
2) Montecarlo: 10,000 años de 255 operaciones remuestreadas (con reemplazo) de las operaciones reales de cada candidata:
   profit factor, winrate, neto con 1 ES, caída máxima y probabilidad de año en pérdida.
Uso: python3 backtest/mc_modelo_b_diario.py backtest/datos
"""
import itertools
import sys
from dataclasses import replace

import numpy as np
import pandas as pd

import mas_dinero as M
import optimizar as O
from optimizar_svp import pf, IS_END, COST

CDMX = 'America/Mexico_City'
SLS = [20, 25, 30, 35, 40, 45, 50, 60, 70, 80]
TP1S = [10, 15, 20, 25, 30, 40, 50]
TP2S = [30, 40, 50, 60, 80, 100, 120, 160]
N_SIM, N_AÑO = 10_000, 255


def senales(folder):
    C = M.load_contracts(folder)
    ch = M.choose_contracts(C)
    P = M.prepare(C)
    p = replace(M.Params(), entry='09:12', entry_tz=CDMX, filt_a=False, filt_c=False, filt_bos=False, filt_vwap=False, filt_gap=False)
    t, _ = M.run(P, ch, p)
    F = pd.read_csv('modelo_b_diario_svp_operaciones.csv')
    F['fecha'] = pd.to_datetime(F.fecha).dt.date
    t = t.merge(F[['fecha', 'Contexto OV', 'Entrada vs área OV', 'Modelo B · sin BOS en contra']], on='fecha')
    bos = (t['Modelo B · sin BOS en contra'] == 'no').values
    ov = ((t['Contexto OV'] == 'en contra') | (t['Entrada vs área OV'] == 'fuera en contra')).values
    t['dir'] = np.where(bos, -t.dir, t.dir)
    t['peso'] = np.where(ov & ~bos, 0.5, 1.0)
    t = t.sort_values('fecha').reset_index(drop=True)
    return P, t, p


def mc(x, rng):
    idx = rng.integers(0, len(x), size=(N_SIM, N_AÑO))
    s = x[idx]
    g = np.where(s > 0, s, 0).sum(1)
    l = -np.where(s < 0, s, 0).sum(1)
    pfs = g / np.maximum(l, 1e-9)
    eq = np.cumsum(s, 1) * 12.5
    dd = (eq - np.maximum.accumulate(np.concatenate([np.zeros((N_SIM, 1)), eq], 1), 1)[:, 1:]).min(1)
    neto = s.sum(1) * 12.5
    q = lambda v, k: round(float(np.percentile(v, k)), 2)
    return {'PF p5': q(pfs, 5), 'PF mediana': q(pfs, 50), 'PF p95': q(pfs, 95),
            'winrate mediana %': round(100 * float(np.median((s > 0).mean(1))), 1),
            'neto 1 ES p5': q(neto, 5), 'neto 1 ES mediana': q(neto, 50), 'neto 1 ES p95': q(neto, 95),
            'caída 1 ES mediana': q(dd, 50), 'caída 1 ES p5 (peor 1 de 20)': q(dd, 5),
            'años en pérdida %': round(100 * float((neto < 0).mean()), 1)}


def main(folder):
    P, t, p = senales(folder)
    pths = O.paths(P, t, p)
    w = t.peso.values
    ins = np.array([d <= IS_END for d in t.fecha])
    filas, X = [], {}
    for sl, tp1, tp2, be in itertools.product(SLS, TP1S, TP2S, (False, True)):
        if tp2 < tp1:
            continue
        x = np.array([O.bracket(pt, sl, tp1, tp2, be)[0] / 2 - COST for pt in pths]) * w
        X[(sl, tp1, tp2, be)] = x
        filas.append({'SL': sl, 'TP1': tp1, 'TP2': tp2, 'BE': 'sí' if be else 'no', 'gana%': round(100 * (x > 0).mean(), 1),
                      'PF': pf(x), 'PF_18_22': pf(x[ins]), 'PF_23_26': pf(x[~ins]),
                      'esperanza_ticks': round(x.mean(), 2), 'esperanza_R': round(x.mean() / sl, 3), 'neto_1ES': round(x.sum() * 12.5)})
    G = pd.DataFrame(filas)
    G.to_csv('mc_modelo_b_diario_rejilla.csv', index=False)
    pd.set_option('display.width', 250)
    print(f'{len(G)} combinaciones · {len(t)} días')
    act = G[(G.SL == 45) & (G.TP1 == 30) & (G.TP2 == 60)]
    print('\n== Actual (45 / 30 / 60) ==\n' + act.to_string(index=False))
    estables = G[(G.PF_18_22 > 1) & (G.PF_23_26 > 1)]
    print(f'\nGanan en los dos periodos: {len(estables)} de {len(G)}')
    print('\n== Mejor profit factor (elegido con 2018–2022) ==')
    print(G.sort_values('PF_18_22', ascending=False).head(10).to_string(index=False))
    print('\n== Mejor winrate con profit factor >= 1.15 en los dos periodos ==')
    print(G[(G.PF_18_22 >= 1.15) & (G.PF_23_26 >= 1.15)].sort_values('gana%', ascending=False).head(10).to_string(index=False))
    cand = {'Actual 45 / 30 / 60 sin BE': (45, 30, 60, False)}
    b = G.sort_values('PF_18_22', ascending=False).iloc[0]
    cand[f"Mejor PF: {b.SL} / {b.TP1} / {b.TP2} BE {b.BE}"] = (b.SL, b.TP1, b.TP2, b.BE == 'sí')
    e = G[(G.PF_18_22 >= 1.15) & (G.PF_23_26 >= 1.15)].sort_values('gana%', ascending=False)
    if len(e):
        b = e.iloc[0]
        cand[f"Mejor winrate con PF ≥ 1.15: {b.SL} / {b.TP1} / {b.TP2} BE {b.BE}"] = (b.SL, b.TP1, b.TP2, b.BE == 'sí')
    h = G[G['gana%'] >= 60].sort_values('PF_18_22', ascending=False)
    if len(h):
        b = h.iloc[0]
        cand[f"Mejor PF con winrate ≥ 60 %: {b.SL} / {b.TP1} / {b.TP2} BE {b.BE}"] = (b.SL, b.TP1, b.TP2, b.BE == 'sí')
    rng = np.random.default_rng(7)
    print(f'\n== Montecarlo: {N_SIM:,} años de {N_AÑO} operaciones ==')
    out = []
    for nombre, k in cand.items():
        k = (int(k[0]), int(k[1]), int(k[2]), bool(k[3]))
        r = mc(X[k], rng)
        out.append({'candidata': nombre, **r})
        print(nombre, r)
    pd.DataFrame(out).to_csv('mc_modelo_b_diario_montecarlo.csv', index=False)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos')
