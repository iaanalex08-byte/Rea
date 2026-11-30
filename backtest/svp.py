"""SVP · Session Volume Profile: Spring, Upthrust y ruptura de balance en ES.

Perfiles (hora de Nueva York, como en TradingView del usuario):
  OV  overnight 18:00 del día anterior a 9:30   (sesión personalizada 18:00–09:30)
  SA  sesión americana 9:30–17:00                (sesión personalizada 09:30–17:00)
  Área de valor 70 %. El volumen de cada vela de 1 min se reparte entre sus ticks (más fino que 100 filas).

Referencia del día (a las 9:30): el perfil OV que acaba de cerrar ('ov') o el SA de ayer ('sa').
Contexto: balance si el área de valor OV se traslapa con la del SA de ayer; desequilibrio arriba o abajo si no.

Señales, en velas de `tf` minutos desde las 9:30 (la primera de cada tipo en el día, hasta `LIMITE`):
  spring    la vela perfora el VAL y cierra de regreso adentro  → compra al cierre de la vela
  upthrust  la vela perfora el VAH y cierra de regreso adentro  → venta al cierre de la vela
  ruptura   la vela cierra fuera del área de valor viniendo de adentro → a favor de la ruptura
Salidas (se evalúan en optimizar_svp.py con los caminos de 1 min guardados aquí): stop en el extremo de la vela
o fijo; objetivo en POC, el lado opuesto del área de valor, R o fijo. Cierre 15:59. Stop primero si una vela toca ambos.

Uso: python3 backtest/svp.py backtest/datos   → backtest/svp_senales.pkl
"""
import pickle
import sys

import numpy as np
import pandas as pd

import mas_dinero as M

T = M.TICK
AGG = {'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}
TFS = (5, 15, 30)
LIMITE = '13:00'          # última vela de señal que empieza antes de esta hora (NY)


def niveles(bars):
    vah, val, poc = M.value_area(bars, 0.70)
    return {'vah': vah, 'val': val, 'poc': poc}


def contexto(ov, sa):
    if ov['val'] > sa['vah']:
        return 'desequilibrio arriba'
    if ov['vah'] < sa['val']:
        return 'desequilibrio abajo'
    return 'balance'


def camino(m1, t0, d, e, t_fin, primera_solo_stop=False):
    b = m1[(m1.index >= t0) & (m1.index < t_fin)]
    if b.empty:
        return None
    fav = ((b.h.values - e) if d > 0 else (e - b.l.values)) / T
    adv = ((e - b.l.values) if d > 0 else (b.h.values - e)) / T
    if primera_solo_stop:                 # orden límite: en el minuto del llenado solo cuenta el stop
        fav[0] = -1e9
    return (np.maximum.accumulate(fav).astype(np.float32), np.maximum.accumulate(adv).astype(np.float32),
            float(d * (b.c.values[-1] - e) / T))


_CUM = {}


def vol_horario(m1, t, tf, n=20):
    """Volumen de la vela [t, t+tf) contra el promedio de la misma franja horaria en las n sesiones anteriores."""
    key = id(m1)
    if key not in _CUM:
        _CUM[key] = (m1.index, np.r_[0.0, np.cumsum(m1.v.values)])
    idx, cs = _CUM[key]
    def vol(a):
        i, j = idx.searchsorted(a), idx.searchsorted(a + pd.Timedelta(minutes=tf))
        return cs[j] - cs[i]
    hoy = vol(t)
    prev = [vol(t - pd.Timedelta(days=k)) for k in range(1, n * 7 // 5 + 3)]
    prev = [v for v in prev if v > 0][:n]
    return round(hoy / np.mean(prev), 2) if len(prev) >= 5 else np.nan


def rsi(c, n=14):
    dlt = c.diff()
    up = dlt.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-dlt.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def entradas_alternas(m1, bars, t, b, d, ext, nivel, poc, vah, val, tf, t_fin, t_lim):
    """'conf': la vela siguiente cierra a favor sin tocar el stop → entrada a su cierre.
    'ret': orden límite en el nivel (VAL, VAH o el nivel roto) dentro de las 2 velas siguientes."""
    out = {'conf': None, 'ret': None}
    pos = bars.index.get_loc(t)
    if pos + 1 < len(bars):
        nb = bars.iloc[pos + 1]
        t2 = bars.index[pos + 1]
        toca_stop = (nb.l <= ext) if d > 0 else (nb.h >= ext)
        if t2 < t_lim and d * (nb.c - nb.o) > 0 and not toca_stop:
            e2 = nb.c
            p = camino(m1, t2 + pd.Timedelta(minutes=tf), d, e2, t_fin)
            if p is not None:
                out['conf'] = {'stop_ext': round(d * (e2 - ext) / T), 'a_poc': round(d * (poc - e2) / T),
                               'a_opuesto': round(d * ((vah if d > 0 else val) - e2) / T), 'camino': p}
    t_ent = t + pd.Timedelta(minutes=tf)
    w = m1[(m1.index >= t_ent) & (m1.index < min(t_ent + pd.Timedelta(minutes=2 * tf), t_fin))]
    hit = (w.l.values <= nivel) if d > 0 else (w.h.values >= nivel)
    if hit.any():
        tf_ = w.index[np.argmax(hit)]
        p = camino(m1, tf_, d, nivel, t_fin, primera_solo_stop=True)
        if p is not None:
            out['ret'] = {'stop_ext': round(d * (nivel - ext) / T), 'a_poc': round(d * (poc - nivel) / T),
                          'a_opuesto': round(d * ((vah if d > 0 else val) - nivel) / T), 'camino': p}
    return out


def senales_dia(m1, day, prev_sa_bars, tf):
    t930 = pd.Timestamp(day).tz_localize(M.NY) + pd.Timedelta(hours=9, minutes=30)
    t_ov = (pd.Timestamp(day) - pd.Timedelta(days=1)).tz_localize(M.NY) + pd.Timedelta(hours=18)
    ov_bars = m1[(m1.index >= t_ov) & (m1.index < t930)]
    if len(ov_bars) < 300 or prev_sa_bars is None:
        return []
    lv = {'ov': niveles(ov_bars), 'sa': niveles(prev_sa_bars)}
    ctx = contexto(lv['ov'], lv['sa'])
    t_fin = pd.Timestamp(day).tz_localize(M.NY) + pd.Timedelta(hours=15, minutes=59)
    t_lim = pd.Timestamp(day).tz_localize(M.NY) + pd.Timedelta(hours=int(LIMITE[:2]), minutes=int(LIMITE[3:]))
    hoy = m1[(m1.index >= t930) & (m1.index < t_fin)]
    if len(hoy) < 200:
        return []
    bars = hoy.resample(f'{tf}min', label='left', closed='left', origin=t930).agg(AGG).dropna()
    ctxbars = m1[(m1.index >= t930 - pd.Timedelta(days=4)) & (m1.index < t_fin)].resample(
        f'{tf}min', label='left', closed='left', origin=t930).agg(AGG).dropna()
    ema = ctxbars.c.ewm(span=20, adjust=False).mean()
    ema50 = ctxbars.c.ewm(span=50, adjust=False).mean()
    rsi14 = rsi(ctxbars.c)
    atr14 = (ctxbars.h - ctxbars.l).rolling(14).mean().shift(1)
    volm = ctxbars.v.rolling(20).mean().shift(1)
    ov_rango = (ov_bars.h.max() - ov_bars.l.min()) / T
    tp = (hoy.h + hoy.l + hoy.c) / 3
    vwap = (tp * hoy.v).cumsum() / hoy.v.cumsum()
    apertura = hoy.o.iloc[0]
    out = []
    for ref, L in lv.items():
        vah, val, poc = L['vah'], L['val'], L['poc']
        abre = 'arriba' if apertura > vah else ('abajo' if apertura < val else 'dentro')
        hecho = set()
        prev_close = apertura
        for t, b in bars.iterrows():
            if t >= t_lim:
                break
            tipo = None
            if 'spring' not in hecho and b.l < val and b.c > val:
                tipo, d, ext = 'spring', 1, b.l - T
            elif 'upthrust' not in hecho and b.h > vah and b.c < vah:
                tipo, d, ext = 'upthrust', -1, b.h + T
            elif 'ruptura' not in hecho and val <= prev_close <= vah and (b.c > vah or b.c < val):
                d = 1 if b.c > vah else -1
                tipo, ext = 'ruptura', (b.l - T if d > 0 else b.h + T)
            prev_close = b.c
            if tipo is None:
                continue
            hecho.add(tipo)
            t_ent = t + pd.Timedelta(minutes=tf)
            e = b.c
            pth = camino(m1, t_ent, d, e, t_fin)
            if pth is None:
                continue
            vw = vwap[vwap.index < t_ent].iloc[-1]
            rng = b.h - b.l
            vm = volm.get(t, np.nan)
            nivel = {'spring': val, 'upthrust': vah}.get(tipo, vah if d > 0 else val)
            mecha = ((min(b.o, b.c) - b.l) if d > 0 else (b.h - max(b.o, b.c))) / rng if rng else 0.0
            at = atr14.get(t, np.nan)
            out.append({
                'vol_horario': vol_horario(m1, t, tf),
                'rsi': round(float(rsi14.get(t, np.nan)), 1),
                'rango_atr': round(rng / at, 2) if at and not np.isnan(at) else np.nan,
                'mecha_favor': round(mecha, 2),
                'cuerpo_favor': bool(d * (b.c - b.o) > 0),
                'ema50_favor': bool(d * (e - ema50.get(t, e)) > 0),
                'ema20_sobre_50': bool(d * (ema.get(t, e) - ema50.get(t, e)) > 0),
                'dist_vwap': round(d * (e - vw) / T),
                'ov_rango': round(ov_rango),
                'alt': entradas_alternas(m1, bars, t, b, d, ext, nivel, poc, vah, val, tf, t_fin, t_lim),
                'fecha': day, 'tf': tf, 'ref': ref, 'tipo': tipo, 'dir': d, 'hora': t_ent.strftime('%H:%M'),
                'entrada': e, 'contexto': ctx, 'abre': abre,
                'stop_ext': round(d * (e - ext) / T),
                'a_poc': round(d * (poc - e) / T), 'a_opuesto': round(d * ((vah if d > 0 else val) - e) / T),
                'va_ticks': round((vah - val) / T),
                'barrido': round(((val - b.l) if tipo == 'spring' else (b.h - vah) if tipo == 'upthrust'
                                  else (b.c - vah if d > 0 else val - b.c)) / T),
                'cierre_en_vela': round(((b.c - b.l) / rng) if d > 0 else ((b.h - b.c) / rng), 2) if rng else 0.5,
                'vol_rel': round(b.v / vm, 2) if vm and not np.isnan(vm) else np.nan,
                'vwap_favor': bool(d * (e - vw) > 0), 'ema_favor': bool(d * (e - ema.get(t, e)) > 0),
                'poc_ov_vs_sa': round((lv['ov']['poc'] - lv['sa']['poc']) / T),
                'camino': pth,
            })
    return out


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
        for tf in TFS:
            rows += senales_dia(C[c], day, sa, tf)
    with open('svp_senales.pkl', 'wb') as f:
        pickle.dump(rows, f)
    s = pd.DataFrame([{k: v for k, v in r.items() if k not in ('camino', 'alt')} for r in rows])
    print(len(s), 'señales')
    print(s.groupby(['tf', 'ref', 'tipo']).size().unstack())
    print(s.drop_duplicates('fecha').contexto.value_counts())


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'datos')
