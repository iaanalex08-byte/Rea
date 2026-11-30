"""¿Los patrones del overnight mejoran el SVP mejorado? Une cada operación de svp_mejorado_operaciones.csv con su
overnight (overnight_patrones.csv) y prueba cada patrón como filtro, por regla.

Rasgos, siempre vistos desde la dirección de la operación:
  extremo relevante: el máximo OV para Upthrust y rupturas hacia arriba, el mínimo OV para Spring y rupturas hacia
                     abajo; a qué hora se hizo (Asia, Londres, pre-apertura)
  tendencia del OV a favor / en contra / lateral; forma del perfil a favor / en contra / D; tamaño del OV vs ayer;
  dónde abrió la sesión respecto al área de valor OV.
Mejora real = sube el profit factor en 2018–2022 y en 2023–2026 y conserva al menos 40 % de las operaciones.
Uso: python3 backtest/filtros_overnight_svp.py
"""
import numpy as np
import pandas as pd

from optimizar_svp import pf, IS_END


def rasgos(T):
    sube = T.dir > 0
    usa_max = (T.tipo.str.lower() == 'upthrust') | ((T.tipo.str.lower() == 'ruptura') & sube)
    hora_ext = np.where(usa_max, T.hora_max, T.hora_min)
    tend = np.where(T.tendencia_ov == 'lateral', 'lateral',
                    np.where((T.tendencia_ov == 'sube') == sube, 'a favor', 'en contra'))
    forma = np.where(T.forma.str.startswith('D'), 'D',
                     np.where(T.forma.str.startswith('P') == sube, 'a favor', 'en contra'))
    return pd.DataFrame({
        'Hora del extremo OV': pd.Series(hora_ext, index=T.index).str.split(' ').str[0],
        'Tendencia del OV': tend, 'Forma del perfil OV': forma,
        'Tamaño del OV vs ayer': T.rango_rel_t.astype(str).str.replace(' vs ayer', ''),
        'Apertura vs área OV': T.abre_ov,
    }, index=T.index)


def resumen(x, ins):
    return {'ops': len(x), 'gana%': round(100 * (x > 0).mean(), 1), 'PF': pf(x), 'PF_18_22': pf(x[ins]), 'PF_23_26': pf(x[~ins])}


def main():
    T = pd.read_csv('svp_mejorado_operaciones.csv')
    O = pd.read_csv('overnight_patrones.csv')[['fecha', 'hora_max', 'hora_min', 'tendencia_ov', 'forma', 'rango_rel_t', 'abre']]
    T = T.merge(O.rename(columns={'abre': 'abre_ov'}), on='fecha', how='left').dropna(subset=['hora_max']).reset_index(drop=True)
    F = rasgos(T)
    ins_all = np.array([pd.Timestamp(d).date() <= IS_END for d in T.fecha])
    pd.set_option('display.width', 200)
    salida = []
    for regla, g in T.groupby('regla'):
        ins, x = ins_all[g.index], g.x.values
        base = resumen(x, ins)
        print(f'\n===== Regla {regla}: base {base}')
        filas = []
        for col in F.columns:
            for val in F.loc[g.index, col].unique():
                m = (F.loc[g.index, col] == val).values
                r = resumen(x[m], ins[m])
                r['real'] = bool(r['ops'] >= 0.4 * base['ops'] and r['PF_18_22'] > base['PF_18_22'] + 0.1 and r['PF_23_26'] > base['PF_23_26'])
                filas.append({'rasgo': col, 'valor': val, **r})
                salida.append({'regla': regla, 'rasgo': col, 'valor': val, **r})
        print(pd.DataFrame(filas).to_string(index=False))
    pd.DataFrame(salida).to_csv('filtros_overnight_svp.csv', index=False)


if __name__ == '__main__':
    main()
