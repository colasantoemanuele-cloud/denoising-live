# -*- coding: utf-8 -*-
"""Correzione facoltativa della lettura: mostrato = letto x guadagno + offset.

L'offset (mV) e il guadagno (adimensionale, 1 = nessuna correzione) si
applicano al segnale mostrato (grezzo e filtrato), al file FILTRATO e al CSV.
Il file grezzo non cambia mai.

Nei .wcp i campioni sono int16 (con +/-10 V e 0,001 V/mV un conteggio vale
0,306 mV): la correzione si applica al filtrato in virgola mobile, prima
dell'arrotondamento, e i valori fuori scala si troncano e si contano."""
LIMITE_MV = 200.0
PASSO_MV = 0.1
INT16_MIN, INT16_MAX = -32768, 32767
GUADAGNO_MIN = 0.5
GUADAGNO_MAX = 2.0
PASSO_GUADAGNO = 0.001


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
    from . import conversione
    f = fattore_unita(cal.get("unita", "mV"))
    if f is None:
        return None
    return mv * f / conversione.unita_per_conteggio(cal)


def leggi_guadagno(testo):
    """'1,002' o '1.002' -> 1.002; ValueError se non e' un numero o e' fuori dai limiti."""
    v = float(("%s" % (testo,)).strip().replace(",", "."))
    if not (GUADAGNO_MIN <= v <= GUADAGNO_MAX):     # falso anche per nan
        raise ValueError("ammessi valori da %s a %s" % (testo_guadagno(GUADAGNO_MIN), testo_guadagno(GUADAGNO_MAX)))
    return round(v, 3)


def testo_guadagno(v):
    """1.0 -> '1,000' (sempre tre decimali)."""
    return ("%.3f" % v).replace(".", ",")


def passo_guadagno(v, verso):
    """Guadagno dopo una freccia (verso = +1 o -1), nei limiti."""
    return round(max(GUADAGNO_MIN, min(GUADAGNO_MAX, v + verso * PASSO_GUADAGNO)), 3)


def somma_int16(y, inizio, decimazione, conteggi, guadagno=1.0, yz=0.0):
    """Campioni da salvare: y decimato, corretto ((y - yz) x guadagno + yz +
    offset in conteggi) e arrotondato.  Con guadagno 1 e' y + offset, come
    prima.  Restituisce (lista di int nei limiti int16, valori troncati)."""
    out = []
    troncati = 0
    if guadagno == 1.0:
        a, b = 1.0, conteggi
    else:
        a, b = guadagno, yz * (1.0 - guadagno) + conteggi
    for v in y[inizio::decimazione]:
        r = int(round(v * a + b)) if a != 1.0 else int(round(v + b))
        if r > INT16_MAX:
            r = INT16_MAX
            troncati += 1
        elif r < INT16_MIN:
            r = INT16_MIN
            troncati += 1
        out.append(r)
    return out, troncati


DISTANZA_MIN_MV = 20.0        # calibrazione a due punti: i punti devono distare almeno tanto
SECONDI_MEDIA = 2.0           # durata della media di ogni punto


def due_punti(noto1, letto1, noto2, letto2):
    """Calibrazione a due punti: dai valori veri (noto) e da quelli letti (media
    del valore letto, senza guadagno e offset) calcola (guadagno, offset_mV)
    tali che letto x guadagno + offset = noto in entrambi i punti, arrotondati
    come i campi (0,001 e 0,01 mV).  ValueError con la spiegazione se i punti
    sono troppo vicini o il risultato e' fuori dai limiti."""
    if abs(noto2 - noto1) < DISTANZA_MIN_MV:
        raise ValueError("i due valori veri sono troppo vicini (%s mV): devono distare almeno %g mV"
                         % (testo(abs(noto2 - noto1)), DISTANZA_MIN_MV))
    if abs(letto2 - letto1) < DISTANZA_MIN_MV:
        raise ValueError("i due valori letti sono troppo vicini (%s mV): il segnale e' cambiato davvero "
                         "tra le due misure?" % testo(abs(letto2 - letto1)))
    g = (noto2 - noto1) / float(letto2 - letto1)
    if not (GUADAGNO_MIN <= g <= GUADAGNO_MAX):
        raise ValueError("guadagno calcolato %s fuori dai limiti (%s - %s): controllare i valori"
                         % (("%.4f" % g).replace(".", ","), testo_guadagno(GUADAGNO_MIN),
                            testo_guadagno(GUADAGNO_MAX)))
    g = round(g, 3)
    off = ((noto1 - g * letto1) + (noto2 - g * letto2)) / 2.0
    if not (-LIMITE_MV <= off <= LIMITE_MV):
        raise ValueError("offset calcolato %s mV fuori dai limiti (+/-%g mV): controllare i valori"
                         % (testo(off, True), LIMITE_MV))
    return g, round(off, 2) + 0.0
