# -*- coding: utf-8 -*-
"""CSV "come lo vede l'operatore": durante la registrazione, una riga per ogni
campione del filtrato (125 Hz) con il valore mostrato a schermo.

Colonne: tempo_s; mostrato; grezzo; filtrato; filtro (ON/OFF); offset_mV;
guadagno; marker.  Tutti i valori sono quelli a schermo (letto x guadagno +
offset).  Grezzo e filtrato sono dello STESSO istante di acquisizione, come
nei due .wcp e sullo schermo: il filtrato e' quindi in ritardo (circa 65 ms
con il filtro predefinito) rispetto al grezzo della stessa riga.

Per Excel in italiano: separatore ';' e virgola decimale (configurabili),
testo in cp1252 (ANSI di Windows), a capo CR LF.  Il file si crea solo se non
esiste e si scrive a blocchi (a ogni flush, con fsync), sempre in coda: dopo
una chiusura improvvisa resta valido e manca al massimo l'ultimo blocco.
"""
import io
import os

COLONNE = ("tempo_s", "mostrato_%s", "grezzo_%s", "filtrato_%s", "filtro", "offset_mV", "guadagno", "marker")
MAX_RIGHE_IN_MEMORIA = 125 * 600        # 10 minuti di righe se il disco non risponde


class ScrittoreCSV(object):
    def __init__(self, percorso, intestazione, unita="mV", separatore=";", decimale=","):
        """intestazione: [(chiave, valore)] scritte come righe '# chiave;valore'."""
        self.percorso = percorso
        self.sep = separatore
        self.dec = decimale
        self.in_attesa = []
        self.ultimo_errore = ""
        self.n_errori = 0
        self.righe_scritte = 0
        self.righe_perse = 0
        self.chiuso = False
        # "x": il file NON deve esistere (mai sovrascrivere)
        self._f = io.open(percorso, "x", encoding="cp1252", errors="replace", newline="")
        try:
            righe = ["# %s%s%s" % (self._testo(k), self.sep, self._testo(v)) for k, v in intestazione]
            righe.append(self.sep.join(c % unita if "%s" in c else c for c in COLONNE))
            self._f.write("\r\n".join(righe) + "\r\n")
            self._sincronizza()
        except Exception:
            # creato qui e non scrivibile: lo si toglie
            try:
                self._f.close()
                os.remove(percorso)
            except (IOError, OSError):
                pass
            raise

    # ------------------------------------------------------------------
    def _testo(self, s):
        """Testo sicuro per una cella: tra virgolette se contiene il separatore,
        virgolette o a capo."""
        s = ("%s" % (s,)).replace("\r", " ").replace("\n", " ")
        if self.sep in s or '"' in s:
            s = '"%s"' % s.replace('"', '""')
        return s

    def _num(self, v, cifre=3):
        s = ("%." + str(cifre) + "f") % v
        return s.replace(".", self.dec) if self.dec != "." else s

    def riga(self, t, mostrato, grezzo, filtrato, filtro_on, offset_mv, guadagno, marker=""):
        n = self._num
        self.in_attesa.append(self.sep.join((
            n(t), n(mostrato), n(grezzo), n(filtrato), "ON" if filtro_on else "OFF",
            n(offset_mv, 2), n(guadagno), self._testo(marker) if marker else "")) + "\r\n")
        self._limita()

    def annotazione(self, t, testo):
        """Riga con il solo tempo e il marker (per esempio l'inizio di una pausa:
        dopo non ci sono campioni fino alla ripresa)."""
        self.in_attesa.append(self.sep.join((self._num(t), "", "", "", "", "", "", self._testo(testo))) + "\r\n")
        self._limita()

    def _limita(self):
        if len(self.in_attesa) > MAX_RIGHE_IN_MEMORIA:
            togli = len(self.in_attesa) - MAX_RIGHE_IN_MEMORIA
            del self.in_attesa[:togli]
            self.righe_perse += togli

    def flush(self):
        """Scrive le righe accumulate (un blocco) e chiama fsync.  True se va bene;
        in caso di errore le righe restano in memoria e si riprova."""
        if self.chiuso or self._f is None:
            return False
        if not self.in_attesa:
            return True
        try:
            self._f.write("".join(self.in_attesa))
            self._sincronizza()
        except (IOError, OSError, ValueError) as e:
            self.n_errori += 1
            self.ultimo_errore = "%s: %s" % (os.path.basename(self.percorso), e)
            return False
        self.righe_scritte += len(self.in_attesa)
        self.in_attesa = []
        return True

    def _sincronizza(self):
        self._f.flush()
        try:
            os.fsync(self._f.fileno())
        except (OSError, AttributeError):
            pass

    def chiudi(self):
        if self.chiuso:
            return
        self.flush()
        try:
            self._f.close()
        except (IOError, OSError):
            pass
        self.chiuso = True
