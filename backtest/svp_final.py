"""SVP final: las dos reglas que sobrevivieron, con su stop y objetivo elegidos en una rejilla chica.
  A  Upthrust del VAH de ayer (perfil SA 9:30–17:00), velas de 30 min, solo si la sesión abrió ARRIBA del área de valor de ayer
     (mirada arriba que falla): venta al cierre de la vela que vuelve adentro.
  B  Ruptura del balance overnight (perfil 18:00–9:30), velas de 15 min, solo en días de desequilibrio
     (el área de valor OV no se traslapa con la de ayer): a favor de la vela que cierra fuera del área OV.
Costos de ES 1.36 ticks. Se informan winrate, PF dentro y fuera de muestra, rachas y Lucid 50K con MES.
Uso: python3 backtest/svp_final.py
"""
import pickle

import numpy as np
import pandas as pd

from optimizar_svp import evaluar, pf, IS_END

REGLAS = {
    'A · Upthrust VAH de ayer (30 min)': lambda S: (S.tf == 30) & (S.ref == 'sa') & (S.tipo == 'upthrust') & (S.abre == 'arriba'),
    'B · Ruptura del balance OV (15 min)': lambda S: (S.tf == 15) & (S.ref == 'ov') & (S.tipo == 'ruptura') & (S.contexto != 'balance'),
}
STOPS = ['ext', 16, 24, 32, 40, 48]
OBJS = ['poc', 'opuesto', '1R', '1.5R', '2R', '3R', 16, 24, 40, 60]


def rachas(x):
    w = l = bw = bl = 0
    for v in x:
        w, l = (w + 1, 0) if v > 0 else (0, l + 1)
        bw, bl = max(bw, w), max(bl, l)
    return bw, bl


def lucid(u, target=3000, dd=2000):
    res = []
    for s in range(len(u)):
        bal = pk = 0.0
        for k in range(s, len(u)):
            bal += u[k]; pk = max(pk, bal)
            if bal >= target: res.append(1); break
            if bal <= min(pk - dd, 0): res.append(0); break
    return round(100 * np.mean(res)) if res else None


def main():
    rows = pickle.load(open('svp_senales.pkl', 'rb'))
    S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    CAM = [r['camino'] for r in rows]
    elegidas = []
    for nombre, f in REGLAS.items():
        g = S[f(S)]
        cams = [CAM[i] for i in g.index]
        grid = []
        for st in STOPS:
            for ob in OBJS:
                if g.tipo.iloc[0] == 'ruptura' and ob in ('poc', 'opuesto'):
                    continue
                x, ok = evaluar(g, cams, st, ob)
                ins = np.array([d <= IS_END for d in g.fecha])
                grid.append({'stop': st, 'objetivo': ob, 'ops': ok.sum(), 'gana%': round(100 * (x[ok] > 0).mean(), 1),
                             'PF': pf(x[ok]), 'PF_IS': pf(x[ok & ins]), 'PF_OOS': pf(x[ok & ~ins])})
        G = pd.DataFrame(grid)
        print(f'\n=== {nombre}: {len(g)} señales ===')
        print(G.sort_values('PF_IS', ascending=False).head(8).to_string(index=False))
        b = G.sort_values('PF_IS', ascending=False).iloc[0]          # se elige con 2018–2022
        x, ok = evaluar(g, cams, b.stop, b.objetivo)
        t = g.assign(x=x)[ok]
        t = t.assign(regla=nombre[0], stop=b.stop, objetivo=b.objetivo)
        elegidas.append(t)
    T = pd.concat(elegidas).sort_values(['fecha', 'hora']).reset_index(drop=True)
    T.drop(columns=['camino'], errors='ignore').to_csv('svp_operaciones.csv', index=False)
    print('\n=== SVP (A + B) con la combinación elegida en 2018–2022 ===')
    y = pd.to_datetime(T.fecha).dt.year
    for nombre, g in [('Total', T)] + [(f'Regla {k}', g) for k, g in T.groupby('regla')]:
        bw, bl = rachas(g.x.values)
        print(f'{nombre}: {len(g)} ops, gana {100 * (g.x > 0).mean():.1f} %, PF {pf(g.x.values)} '
              f'(2018–22 {pf(g.x[[d <= IS_END for d in g.fecha]].values)}, 2023–26 {pf(g.x[[d > IS_END for d in g.fecha]].values)}), '
              f'ticks/op {g.x.mean():.2f}, mejor racha {bw}, peor racha {bl}, neto 1 ES ${g.x.sum() * 12.5:,.0f}')
    print('por año:', T.groupby(y).x.agg(ops='size', gana=lambda v: round(100 * (v > 0).mean()), PF=lambda v: pf(v.values)).to_dict('index'))
    for n in (2, 4, 6):
        u = (n * ((T.x + 1.36 - 1) * 1.25 - 2.49)).values      # MES: 1 tick de deslizamiento + $2.49
        eq = np.cumsum(u)
        print(f'{n} MES: neto ${u.sum():,.0f}, caída ${(eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min():,.0f}, Lucid {lucid(u)} %')


if __name__ == '__main__':
    main()
