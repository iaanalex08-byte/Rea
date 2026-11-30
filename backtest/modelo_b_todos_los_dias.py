"""Modelo B a las 9:12 CDMX TODOS LOS DÍAS (SL 45 / TP1 30 / TP2 60 ticks, sin break-even) usando el perfil sin saltar días.
Días "malos" = perfil overnight en contra (desequilibrio OV en contra o entrada fuera del área OV del lado contrario),
BOS en contra en la última hora, o el precio ya rompió los dos extremos del overnight antes de la entrada.
Opciones para esos días:
  base       operar igual que siempre (dirección EMA 20 de 3 min)
  mitad      operar con medio tamaño
  invertir   operar en la dirección contraria a la EMA (a favor del perfil / del BOS)
  perfil     en días con perfil OV en contra, ir a favor del perfil; en los demás días malos, medio tamaño
Mide winrate, PF por periodo, rachas, caída y Lucid 50K con MES.
Uso: python3 backtest/modelo_b_todos_los_dias.py backtest/datos [be]   ('be' = stop a break-even al tocar TP1)
(necesita modelo_b_diario_svp_operaciones.csv de modelo_b_diario_svp.py)
"""
import sys
from dataclasses import replace

import numpy as np
import pandas as pd

import mas_dinero as M
from optimizar_svp import pf, IS_END, COST
from svp_final import rachas, lucid

CDMX = 'America/Mexico_City'


def main(folder, be=False):
    C = M.load_contracts(folder)
    ch = M.choose_contracts(C)
    P = M.prepare(C)
    p = replace(M.Params(), entry='09:12', entry_tz=CDMX, sl=45, tp1=30, tp2=60, breakeven=be,
                filt_a=False, filt_c=False, filt_bos=False, filt_vwap=False, filt_gap=False)
    t, _ = M.run(P, ch, p)
    t = t.sort_values('fecha').reset_index(drop=True)
    F = pd.read_csv('modelo_b_diario_svp_operaciones.csv')
    F['fecha'] = pd.to_datetime(F.fecha).dt.date
    t = t.merge(F.drop(columns=['x']), on='fecha', how='inner')
    ov_contra = ((t['Contexto OV'] == 'en contra') | (t['Entrada vs área OV'] == 'fuera en contra')).values
    bos_contra = (t['Modelo B · sin BOS en contra'] == 'no').values
    ambos = (t['Extremo OV roto antes de las 10:12'] == 'los dos').values
    malo = ov_contra | bos_contra | ambos
    x = (t.ticks / 2 - COST).values
    inv = np.array([sum(M.simulate(P, {**s, 'dir': -s['dir']}, p)[:2]) / 2 - COST for s in t.to_dict('records')])
    ins = np.array([d <= IS_END for d in t.fecha])
    opciones = {
        'Base: operar igual todos los días': (x, np.ones(len(x))),
        'Días malos con medio tamaño': (x, np.where(malo, 0.5, 1.0)),
        'Días malos invertidos (contra la EMA)': (np.where(malo, inv, x), np.ones(len(x))),
        'Perfil OV en contra → a favor del perfil; otros malos medio tamaño': (np.where(ov_contra, inv, x), np.where(~ov_contra & malo, 0.5, 1.0)),
        'Solo días buenos (referencia, no opera todos)': (x[~malo], np.ones((~malo).sum())),
    }
    print(f'{len(x)} días · días malos {malo.sum()} ({100 * malo.mean():.0f} %) · en ellos: EMA PF {pf(x[malo])}, invertido PF {pf(inv[malo])}')
    print(f'   perfil OV en contra {ov_contra.sum()}: EMA PF {pf(x[ov_contra])}, a favor del perfil PF {pf(inv[ov_contra])}')
    print(f'   BOS en contra {bos_contra.sum()}: EMA PF {pf(x[bos_contra])}, invertido PF {pf(inv[bos_contra])}')
    print(f'   rompió los dos extremos {ambos.sum()}: EMA PF {pf(x[ambos])}, invertido PF {pf(inv[ambos])}')
    filas = []
    for nombre, (r, w) in opciones.items():
        ii = ins if len(r) == len(x) else ins[~malo]
        u = r * w
        bw, bl = rachas(u)
        mes = 4 * w * ((r + COST - 1) * 1.25 - 2.49)
        eq = np.cumsum(u * 12.5)
        filas.append({'opción': nombre, 'ops': len(r), 'gana%': round(100 * (u > 0).mean(), 1), 'PF': pf(u),
                      'PF_18_22': pf(u[ii]), 'PF_23_26': pf(u[~ii]), 'ticks_op': round(u.mean(), 2),
                      'caída_1ES': round((eq - np.maximum.accumulate(np.r_[0, eq])[1:]).min()), 'rachas': f'{bw}/{bl}',
                      'Lucid_4MES%': lucid(mes)})
    R = pd.DataFrame(filas)
    pd.set_option('display.width', 220)
    print(R.to_string(index=False))
    suf = '_be' if be else ''
    R.to_csv(f'modelo_b_todos_los_dias{suf}.csv', index=False)
    out = t[['fecha', 'dir']].assign(malo=malo, ov_contra=ov_contra, x_ema=x, x_invertido=inv)
    out.to_csv(f'modelo_b_todos_los_dias{suf}_operaciones.csv', index=False)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos', be=len(sys.argv) > 2 and sys.argv[2] == 'be')
