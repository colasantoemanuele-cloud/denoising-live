# -*- coding: utf-8 -*-
"""Correzione dello zero: offset in mV sommato al segnale mostrato (grezzo e
filtrato) e al file FILTRATO.  Il file grezzo non cambia mai.

Nei .wcp i campioni sono int16 (con +/-10 V e 0,001 V/mV un conteggio vale
0,306 mV): l'offset si somma al filtrato in virgola mobile, prima
dell'arrotondamento, e i valori fuori scala si troncano e si contano."""
LIMITE_MV = 200.0
PASSO_MV = 0.1
INT16_MIN, INT16_MAX = -32768, 32767


def leggi(testo):
    """'1,5' o '1.5' -> 1.5 mV; ValueError se non e' un numero o e' fuori dai limiti."""
    v = float(("%s" % (testo,)).strip().replace(",", "."))
    if not (-LIMITE_MV <= v <= LIMITE_MV):      # falso anche per nan
        raise ValueError("ammessi valori da -%g a %g mV" % (LIMITE_MV, LIMITE_MV))
    return round(v, 2) + 0.0                    # + 0.0: mai "-0"


def testo(v, segno=False):
    """1.5 -> '1,5'; due decimali solo se servono."""
    s = ("%+.2f" if segno and v else "%.2f") % v
    if s.endswith("0"):
        s = s[:-1]
    return s.replace(".", ",")


def passo(v, verso):
    """Valore dopo una freccia (verso = +1 o -1), nei limiti."""
    return round(max(-LIMITE_MV, min(LIMITE_MV, v + verso * PASSO_MV)), 2) + 0.0


def fattore_unita(unita):
    """Unita' del canale per 1 mV, None se il canale non e' una tensione."""
    u = ("%s" % (unita,)).strip().lower()
    return {"mv": 1.0, "v": 0.001, "uv": 1000.0, u"\xb5v": 1000.0, u"μv": 1000.0}.get(u)


def in_conteggi(mv, cal):
    """Offset in conteggi ADC (reale), None se il canale non e' una tensione."""
    f = fattore_unita(cal.get("unita", "mV"))
    if f is None:
        return None
    return mv * f * cal.get("adcmax", 32677) * cal.get("yg", 0.001) / cal.get("ad", 10.0)


def somma_int16(y, inizio, decimazione, conteggi):
    """Campioni da salvare: y decimato + offset, arrotondato.  Restituisce
    (lista di int nei limiti int16, numero di valori troncati)."""
    out = []
    troncati = 0
    for v in y[inizio::decimazione]:
        r = int(round(v + conteggi))
        if r > INT16_MAX:
            r = INT16_MAX
            troncati += 1
        elif r < INT16_MIN:
            r = INT16_MIN
            troncati += 1
        out.append(r)
    return out, troncati
