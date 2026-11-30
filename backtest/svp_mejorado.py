"""SVP mejorado: a cada regla se le agrega UN filtro elegido con 2018–2022 que también mejoró 2023–2026 y conserva
la mayoría de las operaciones (para no sobreajustar con muchos filtros).
  A + distancia al VWAP no baja (el precio está estirado arriba del VWAP)   · entrada base o con confirmación
  B + la vela de ruptura no cierra débil (cierre en el 2/3 de arriba del tercil de 2018–2022)
  C + RSI 14 entre 40 y 60 (sin sobrecompra ni sobreventa en la dirección de la operación)
Uso: python3 backtest/svp_mejorado.py
"""
import pickle
import numpy as np
import pandas as pd
from mejoras_svp import REGLAS, BASE_TF, evaluar, linea
from optimizar_svp import pf, IS_END
from svp_final import rachas, lucid

rows = pickle.load(open('svp_senales.pkl', 'rb'))
S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])

def grupo(clave):
    R, tf = REGLAS[clave], BASE_TF[clave]
    m = (S.tf == tf) & (S.ref == R['ref']) & S.tipo.isin(R['tipos']) & R['filtro'](S)
    if R['primera']:
        m &= S.hora == (pd.Timestamp('2000-01-01 09:30') + pd.Timedelta(minutes=tf)).strftime('%H:%M')
    return S[m]

def corte(g, col):
    ins = np.array([d <= IS_END for d in g.fecha])
    return np.nanquantile(g[col].astype(float)[ins], 1 / 3)

out = []
for clave, extra, modo in (('A', lambda g: g.dist_vwap >= corte(g, 'dist_vwap'), 'base'),
                           ('A', lambda g: g.dist_vwap >= corte(g, 'dist_vwap'), 'conf'),
                           ('B', lambda g: g.cierre_en_vela >= corte(g, 'cierre_en_vela'), 'base'),
                           ('C', lambda g: (np.where(g.dir > 0, g.rsi, 100 - g.rsi) >= 40) & (np.where(g.dir > 0, g.rsi, 100 - g.rsi) <= 60), 'base')):
    g = grupo(clave)
    g = g[np.asarray(extra(g), bool)]
    R = REGLAS[clave]
    x = evaluar(rows, g.index, modo, R['stop'], R['obj'])
    t = g.assign(x=x, regla=clave, entrada_modo=modo).dropna(subset=['x'])
    print(f'{clave} ({modo}):', linea(t.x.values, t.fecha.values), 'rachas', rachas(t.x.values))
    if modo == 'base':
        out.append(t)
T = pd.concat(out).sort_values(['fecha', 'hora'])
T.to_csv('svp_mejorado_operaciones.csv', index=False)
print('TOTAL mejorado:', linea(T.x.values, T.fecha.values), 'rachas', rachas(T.x.values))
print('por año PF:', T.groupby(pd.to_datetime(T.fecha).dt.year).x.apply(lambda v: pf(v.values)).to_dict())
for n in (2, 3, 4):
    u = (n * ((T.x + 1.36 - 1) * 1.25 - 2.49)).values
    eq = np.cumsum(u)
    print(f'{n} MES: neto ${u.sum():,.0f}, caída ${(eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min():,.0f}, Lucid {lucid(u)} %')
