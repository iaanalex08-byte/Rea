"""¿Qué mejora el SVP? Prueba temporalidad, forma de entrada, indicadores, configuración de vela y volumen.

Método honesto: cada filtro se elige mirando SOLO 2018–2022 (los cortes de terciles también salen de ahí) y luego
se revisa en 2023–2026. Una mejora cuenta como real si sube el profit factor en los dos periodos.
Entradas: 'base' (cierre de la vela de señal), 'conf' (la vela siguiente cierra a favor), 'ret' (límite en el nivel,
dentro de las 2 velas siguientes). Costos de ES. Uso: python3 backtest/mejoras_svp.py
"""
import pickle

import numpy as np
import pandas as pd

from optimizar_svp import resultado, pf, IS_END, COST

REGLAS = {
    'A': dict(nombre='A · Upthrust del VAH de ayer', ref='sa', tipos=('upthrust',), stop=24, obj='opuesto',
              filtro=lambda S: S.abre == 'arriba', primera=False),
    'B': dict(nombre='B · Ruptura del balance overnight', ref='ov', tipos=('ruptura',), stop=48, obj=60,
              filtro=lambda S: S.contexto != 'balance', primera=False),
    'C': dict(nombre='C · Barrido de la apertura', ref='ov', tipos=('upthrust', 'spring'), stop='ext', obj='3R',
              filtro=lambda S: S.contexto != 'balance', primera=True),
}
BASE_TF = {'A': 30, 'B': 15, 'C': 30}


def evaluar(rows, idx, modo, stop, obj):
    """Devuelve ticks netos por señal (NaN si en ese modo no hubo entrada)."""
    x = np.full(len(idx), np.nan)
    for k, i in enumerate(idx):
        r = rows[i]
        s = r if modo == 'base' else r['alt'].get(modo)
        if s is None:
            continue
        sl = float(s['stop_ext']) if stop == 'ext' else float(stop)
        sl = max(sl, 2.0)
        if obj == 'opuesto':
            tp = float(s['a_opuesto'])
        elif obj == 'poc':
            tp = float(s['a_poc'])
        elif isinstance(obj, str) and obj.endswith('R'):
            tp = sl * float(obj[:-1])
        else:
            tp = float(obj)
        v = resultado(s['camino'], tp, sl)
        x[k] = v - COST if not np.isnan(v) else np.nan
    return x


def linea(x, fechas):
    ok = ~np.isnan(x)
    ins = np.array([d <= IS_END for d in fechas])
    return {'ops': int(ok.sum()), 'gana%': round(100 * (x[ok] > 0).mean(), 1) if ok.any() else np.nan,
            'PF': pf(x[ok]), 'PF_18_22': pf(x[ok & ins]), 'PF_23_26': pf(x[ok & ~ins]),
            'neto_1ES': round(np.nansum(x) * 12.5)}


def candidatos(g, ins):
    """Filtros de una condición. Los cortes de terciles salen solo de 2018–2022."""
    rsi_dir = np.where(g.dir > 0, g.rsi, 100 - g.rsi)
    f = {
        'EMA 20 a favor': g.ema_favor, 'EMA 20 en contra': ~g.ema_favor,
        'EMA 50 a favor': g.ema50_favor, 'EMA 50 en contra': ~g.ema50_favor,
        'EMA 20 sobre EMA 50 a favor': g.ema20_sobre_50, 'EMA 20 sobre EMA 50 en contra': ~g.ema20_sobre_50,
        'VWAP a favor': g.vwap_favor, 'VWAP en contra': ~g.vwap_favor,
        'Vela de señal con cuerpo a favor': g.cuerpo_favor, 'Vela de señal con cuerpo en contra': ~g.cuerpo_favor,
        'RSI a favor < 40': rsi_dir < 40, 'RSI a favor 40–60': (rsi_dir >= 40) & (rsi_dir <= 60), 'RSI a favor > 60': rsi_dir > 60,
    }
    for col, nombre in (('vol_horario', 'Volumen vs mismo horario'), ('rango_atr', 'Tamaño de la vela vs ATR'),
                        ('mecha_favor', 'Mecha de rechazo'), ('cierre_en_vela', 'Cierre dentro de la vela'),
                        ('ov_rango', 'Rango del overnight'), ('dist_vwap', 'Distancia al VWAP')):
        v = g[col].astype(float)
        q1, q2 = np.nanquantile(v[ins], [1 / 3, 2 / 3])
        f[f'{nombre}: bajo'] = v < q1
        f[f'{nombre}: medio'] = (v >= q1) & (v <= q2)
        f[f'{nombre}: alto'] = v > q2
        f[f'{nombre}: no bajo'] = v >= q1
    h = g.hora.str[:2].astype(int) * 60 + g.hora.str[3:].astype(int)
    f['Señal antes de las 11:00'] = h <= 660
    f['Señal de 10:00 a 12:00'] = (h >= 600) & (h <= 720)
    return {k: np.asarray(v, bool) for k, v in f.items()}


def main():
    rows = pickle.load(open('svp_senales.pkl', 'rb'))
    S = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    pd.set_option('display.width', 220)
    salida = []
    for clave, R in REGLAS.items():
        print(f"\n==================== {R['nombre']} ====================")
        print('-- Temporalidad --')
        for tf in (5, 15, 30):
            m = (S.tf == tf) & (S.ref == R['ref']) & S.tipo.isin(R['tipos']) & R['filtro'](S)
            if R['primera']:
                m &= S.hora == (pd.Timestamp('2000-01-01 09:30') + pd.Timedelta(minutes=tf)).strftime('%H:%M')
            g = S[m]
            x = evaluar(rows, g.index, 'base', R['stop'], R['obj'])
            l = linea(x, g.fecha.values)
            print(f'  {tf:2d} min: {l}')
            salida.append({'regla': clave, 'prueba': 'temporalidad', 'cambio': f'{tf} min', **l})
        tf = BASE_TF[clave]
        m = (S.tf == tf) & (S.ref == R['ref']) & S.tipo.isin(R['tipos']) & R['filtro'](S)
        if R['primera']:
            m &= S.hora == (pd.Timestamp('2000-01-01 09:30') + pd.Timedelta(minutes=tf)).strftime('%H:%M')
        g = S[m]
        ins = np.array([d <= IS_END for d in g.fecha])
        print('-- Forma de entrada --')
        X = {}
        for modo, txt in (('base', 'al cierre de la vela de señal'), ('conf', 'esperar que la vela siguiente cierre a favor'),
                          ('ret', 'orden límite en el nivel (retesteo)')):
            X[modo] = evaluar(rows, g.index, modo, R['stop'], R['obj'])
            l = linea(X[modo], g.fecha.values)
            print(f'  {txt}: {l}')
            salida.append({'regla': clave, 'prueba': 'entrada', 'cambio': txt, **l})
        x = X['base']
        base = linea(x, g.fecha.values)
        print('-- Filtros (elegidos con 2018–2022; mejora real = sube en los dos periodos) --')
        res = []
        for nombre, mk in candidatos(g, ins).items():
            xx = np.where(mk, x, np.nan)
            l = linea(xx, g.fecha.values)
            if l['ops'] < 0.3 * base['ops']:
                continue
            l['real'] = bool(l['PF_18_22'] > base['PF_18_22'] + 0.1 and l['PF_23_26'] > base['PF_23_26'])
            res.append({'filtro': nombre, **l})
            salida.append({'regla': clave, 'prueba': 'filtro', 'cambio': nombre, **l})
        T = pd.DataFrame(res).sort_values('PF_18_22', ascending=False)
        print(f"  base: {base}")
        print(T.head(10).to_string(index=False))
    pd.DataFrame(salida).to_csv('mejoras_svp.csv', index=False)


if __name__ == '__main__':
    main()
