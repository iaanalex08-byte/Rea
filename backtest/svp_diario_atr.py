"""SVP todos los días, versión final (velas de 30 min, perfil overnight 18:00–9:30 NY, área de valor 70 %).
  Día de balance (área OV traslapa la de la sesión americana de ayer): la primera Upthrust o Spring del día que aún tenga
  el POC por delante; stop 1 ATR, objetivo 1.5 ATR (ATR = promedio del rango de las últimas 14 velas de 30 min).
  Día de desequilibrio: la primera vela de 30 min que cierra fuera del área OV; a favor, stop 12 pts, objetivo 15 pts.
Una operación por día, señales hasta las 13:00, cierre 15:59, costos de ES, stop primero si una vela toca ambos.
Escribe svp_diario_atr_operaciones.csv e imprime winrate, PF por periodo y por año, rachas, meses, caída y Lucid con MES.
Uso: python3 backtest/svp_diario_atr.py backtest/datos   (necesita svp_senales.pkl)
"""
import pickle
import sys

import numpy as np
import pandas as pd

import mas_dinero as M
from optimizar_svp import resultado, pf, IS_END, COST
from dinamico_balance_svp import sim, AGG
from svp_final import rachas, lucid

T = M.TICK
TF = 30


def main(folder):
    rows = pickle.load(open('svp_senales.pkl', 'rb'))
    S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    S = S[(S.tf == TF) & (S.ref == 'ov')]
    S = S.assign(m=S.hora.str[:2].astype(int) * 60 + S.hora.str[3:].astype(int)).sort_values('m')
    C = M.load_contracts(folder)
    ch = M.choose_contracts(C)
    ops = []
    bal = S[(S.contexto == 'balance') & S.tipo.isin(['spring', 'upthrust']) & (S.a_poc > 2)].groupby('fecha').head(1)
    for i, s in bal.iterrows():
        m1 = C[ch[s.fecha]]
        day = pd.Timestamp(s.fecha).tz_localize(M.NY)
        t_ent = day + pd.Timedelta(hours=int(s.hora[:2]), minutes=int(s.hora[3:]))
        b = m1[(m1.index >= t_ent) & (m1.index < day + pd.Timedelta(hours=15, minutes=59))]
        if b.empty:
            continue
        t930 = day + pd.Timedelta(hours=9, minutes=30)
        bars = m1[(m1.index >= t930 - pd.Timedelta(days=4)) & (m1.index < t_ent)].resample(
            f'{TF}min', label='left', closed='left', origin=t930).agg(AGG).dropna()
        atr = (bars.h - bars.l).tail(14).mean()
        x = sim(b.h.values, b.l.values, b.c.values, s.dir, s.entrada, sl=atr, tp=1.5 * atr) - COST
        ops.append({'fecha': s.fecha, 'hora': s.hora, 'tipo': s.tipo, 'dir': s.dir, 'contexto': s.contexto,
                    'stop_pts': round(atr, 2), 'objetivo_pts': round(1.5 * atr, 2), 'x': x})
    rup = S[(S.contexto != 'balance') & (S.tipo == 'ruptura')].groupby('fecha').head(1)
    for i, s in rup.iterrows():
        v = resultado(rows[i]['camino'], 60.0, 48.0)
        ops.append({'fecha': s.fecha, 'hora': s.hora, 'tipo': s.tipo, 'dir': s.dir, 'contexto': s.contexto,
                    'stop_pts': 12.0, 'objetivo_pts': 15.0, 'x': v - COST})
    t = pd.DataFrame(ops).sort_values(['fecha', 'hora']).reset_index(drop=True)
    t.to_csv('svp_diario_atr_operaciones.csv', index=False)

    x = t.x.values
    fechas = pd.to_datetime(t.fecha)
    ins = (fechas.dt.date <= IS_END).values
    dias = len(ch)
    bw, bl = rachas(x)
    g, p = x[x > 0], x[x <= 0]
    usd = x * 12.5
    eq = np.cumsum(usd)
    print(f'Operaciones {len(t)} de {dias} días con sesión ({100 * len(t) / dias:.0f} %), unas {len(t) / 8.95:.0f} al año')
    print(f'Winrate {100 * (x > 0).mean():.1f} %  ·  winrate necesario {100 * -p.mean() / (g.mean() - p.mean()):.1f} %')
    print(f'Profit factor {pf(x)}  ·  2018–2022 {pf(x[ins])}  ·  2023–2026 {pf(x[~ins])}')
    print(f'Ganancia media {g.mean() * 12.5:,.0f} USD · pérdida media {p.mean() * 12.5:,.0f} USD · esperanza {x.mean() * 12.5:,.1f} USD por operación (1 ES)')
    print(f'Neto 1 ES ${usd.sum():,.0f} · caída máxima ${(eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min():,.0f}')
    print(f'Mejor racha ganadora {bw} · peor racha perdedora {bl}')
    for tipo, gg in t.groupby('tipo'):
        print(f'  {tipo:9s} {len(gg):4d} ops, gana {100 * (gg.x > 0).mean():.1f} %, PF {pf(gg.x.values)}')
    y = t.groupby(fechas.dt.year).x.agg(ops='size', gana=lambda v: round(100 * (v > 0).mean(), 1), PF=lambda v: pf(v.values),
                                        neto=lambda v: round(v.sum() * 12.5))
    print(y.to_string())
    mes = t.groupby(fechas.dt.to_period('M')).x.sum() * 12.5
    print(f'Meses en ganancia {(mes > 0).sum()} de {len(mes)} · mejor mes {mes.idxmax()} ${mes.max():,.0f} · peor mes {mes.idxmin()} ${mes.min():,.0f}')
    dow = t.groupby(fechas.dt.dayofweek).x.apply(lambda v: pf(v.values))
    print('PF por día (0 = lunes):', dow.to_dict())
    for n in (1, 2, 3, 4):
        u = n * ((x + COST - 1) * 1.25 - 2.49)
        e2 = np.cumsum(u)
        print(f'{n} MES: neto ${u.sum():,.0f}, caída ${(e2 - np.maximum.accumulate(np.r_[0, e2])[1:]).min():,.0f}, Lucid {lucid(u)} %')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos')
