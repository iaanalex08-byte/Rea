"""Comprueba la estadística del video: "más del 90–95 % de las veces la sesión americana ataca un extremo del
balance overnight (VAH o VAL), y cuando ataca uno, baja mucho la probabilidad de que toque el otro".
También mide cuántas veces, después de tocar un extremo, el precio llega al POC overnight.
Sesión americana: 9:30–16:00 NY. Overnight: 18:00–9:30. Área de valor 70 %.
Uso: python3 backtest/estadistica_svp.py backtest/datos
"""
import sys

import numpy as np
import pandas as pd

import mas_dinero as M
from svp import niveles


def dia(m1, day):
    t930 = pd.Timestamp(day).tz_localize(M.NY) + pd.Timedelta(hours=9, minutes=30)
    t_ov = (pd.Timestamp(day) - pd.Timedelta(days=1)).tz_localize(M.NY) + pd.Timedelta(hours=18)
    ov = m1[(m1.index >= t_ov) & (m1.index < t930)]
    sa = m1[(m1.index >= t930) & (m1.index < t930 + pd.Timedelta(hours=6, minutes=30))]
    if len(ov) < 300 or len(sa) < 300:
        return None
    L = niveles(ov)
    o = sa.o.iloc[0]
    abre = 'arriba' if o > L['vah'] else ('abajo' if o < L['val'] else 'dentro')
    H, Lo = sa.h.values, sa.l.values
    i_vah = np.argmax(H >= L['vah']) if (H >= L['vah']).any() else None
    i_val = np.argmax(Lo <= L['val']) if (Lo <= L['val']).any() else None
    primero = None
    if i_vah is not None or i_val is not None:
        primero = 'vah' if i_val is None or (i_vah is not None and i_vah < i_val) else 'val'
    poc_despues = None
    if primero:
        k = i_vah if primero == 'vah' else i_val
        poc_despues = bool((Lo[k + 1:] <= L['poc']).any() if primero == 'vah' else (H[k + 1:] >= L['poc']).any())
    return {'fecha': day, 'abre': abre, 'toca_vah': i_vah is not None, 'toca_val': i_val is not None,
            'primero': primero, 'poc_despues': poc_despues, 'va_pts': L['vah'] - L['val']}


def main(folder):
    C = M.load_contracts(folder)
    ch = M.choose_contracts(C)
    D = pd.DataFrame([r for r in (dia(C[c], d) for d, c in ch.items()) if r])
    D.to_csv('svp_estadistica.csv', index=False)
    D['alguno'] = D.toca_vah | D.toca_val
    D['ambos'] = D.toca_vah & D.toca_val
    print('días', len(D))
    for nombre, g in [('todos', D)] + [(f'abre {k}', g) for k, g in D.groupby('abre')]:
        print(f"{nombre:12s} días {len(g):5d} | toca algún extremo {100 * g.alguno.mean():5.1f} % | "
              f"toca ambos {100 * g.ambos.mean():5.1f} % | toca el otro si tocó uno {100 * g.ambos.sum() / max(g.alguno.sum(), 1):5.1f} % | "
              f"llega al POC después del primero {100 * g.poc_despues.dropna().mean():5.1f} %")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos')
