# -*- coding: utf-8 -*-
"""Sessione di acquisizione: thread di acquisizione + thread di elaborazione.

  dispositivo --(thread acquisizione)--> coda --(thread elaborazione)-->
      1. grezzo su disco (sempre per primo: non si perde mai)
      2. filtro (gli errori non fermano nulla)
      3. filtrato su disco
      4. buffer del grafico (letto dalla GUI)

La GUI non chiama mai il dispositivo: comunica solo con comandi in coda e
legge lo stato; quindi non puo' bloccare l'acquisizione.
"""
import array
import collections
import os
import threading
import time
import traceback

import queue

from . import compat
from . import conversione
from . import filters
from . import offset
from . import registro
from . import sysinfo
from .devices.base import ErroreDispositivo
from .recorder import Registrazione

FINE = object()
STORIA_S = 600.0          # storia del grafico in memoria: 10 minuti


class BufferGrafico(object):
    """Storico per il grafico: per ogni "secchio" di ~10 ms il minimo e il
    massimo del grezzo e del filtrato (unita' fisiche).  Thread-safe.

    La memoria e' limitata: si tengono gli ultimi durata_max_s secondi (10
    minuti + un margine, ~62 000 secchi), i piu' vecchi si scartano."""

    def __init__(self, fs, durata_max_s=STORIA_S + 20.0, secchio_s=0.01):
        self.fs = float(fs)
        self.k = max(1, int(round(secchio_s * self.fs)))
        self.dt_secchio = self.k / self.fs
        self.maxlen = int(durata_max_s / self.dt_secchio) + 10
        self.secchi = collections.deque(maxlen=self.maxlen)
        self.contatore = 0                 # secchi prodotti dall'inizio
        self.lock = threading.Lock()
        self._acc = None
        self._n = 0
        self.ultimo_filtrato = None
        self.ultimo_grezzo = None

    def aggiungi(self, grezzo, filtrato):
        k = self.k
        nuovi = []
        acc = self._acc
        n = self._n
        for r, f in zip(grezzo, filtrato):
            if acc is None:
                acc = [r, r, f, f]
                n = 0
            else:
                if r < acc[0]:
                    acc[0] = r
                elif r > acc[1]:
                    acc[1] = r
                if f < acc[2]:
                    acc[2] = f
                elif f > acc[3]:
                    acc[3] = f
            n += 1
            if n >= k:
                nuovi.append(tuple(acc))
                acc = None
                n = 0
        self._acc = acc
        self._n = n
        with self.lock:
            self.secchi.extend(nuovi)
            self.contatore += len(nuovi)
            if len(filtrato):
                self.ultimo_filtrato = filtrato[-1]
                self.ultimo_grezzo = grezzo[-1]

    def primo_disponibile(self):
        """Numero (dall'inizio) del secchio piu' vecchio ancora in memoria."""
        with self.lock:
            return self.contatore - len(self.secchi)

    def intervallo(self, inizio, fine):
        """Secchi con numero in [inizio, fine) ancora in memoria (per rivedere il passato)."""
        import itertools
        with self.lock:
            primo = self.contatore - len(self.secchi)
            a = max(inizio, primo) - primo
            b = min(fine, self.contatore) - primo
            if b <= a:
                return []
            return list(itertools.islice(self.secchi, a, b))

    def preleva(self, dal_contatore, max_secchi=None):
        """Secchi prodotti dopo 'dal_contatore'.  Restituisce (contatore, lista)."""
        with self.lock:
            c = self.contatore
            disponibili = len(self.secchi)
            mancanti = c - dal_contatore
            if mancanti <= 0:
                return c, []
            if max_secchi is not None:
                mancanti = min(mancanti, max_secchi)
            mancanti = min(mancanti, disponibili)
            if mancanti == disponibili:
                return c, list(self.secchi)
            # deque non supporta lo slicing: si parte dalla fine
            out = []
            it = reversed(self.secchi)
            for _ in range(mancanti):
                out.append(next(it))
            out.reverse()
            return c, out


def fase_csv(campioni, decimazione):
    """Indice, nel blocco che inizia al campione 'campioni', del primo campione
    che va nel filtrato (multiplo della decimazione dall'inizio)."""
    return (-campioni) % decimazione


class Sessione(object):
    """Gestisce dispositivo, elaborazione, registrazione e stato per la GUI."""

    def __init__(self, dispositivo, par_filtro, cfg_salvataggio, lpf8_taglio=15.0,
                 lpf8_guadagno=1.0, soglia_saturazione=32700, soglia_picchi_unita=500.0,
                 durata_max_picco_s=0.05, intervallo_scrittura=1.0, spazio_minimo_mb=200,
                 offset_mv=0.0, guadagno=1.0, filtro_visibile=True):
        self.dev = dispositivo
        self.par = par_filtro
        self.cfg = dict(cfg_salvataggio)  # cartella, fs_salvataggio, durata_record_s
        self.lpf8 = float(lpf8_taglio)
        self.lpf8_guadagno = float(lpf8_guadagno)
        self.soglia_sat = soglia_saturazione
        self.soglia_picchi_unita = float(soglia_picchi_unita)
        self.durata_max_picco_s = float(durata_max_picco_s)
        self.intervallo_scrittura = float(intervallo_scrittura)
        self.spazio_minimo_mb = spazio_minimo_mb
        self.offset_mv = float(offset_mv)
        self.guadagno = float(guadagno)   # mostrato = letto x guadagno + offset
        self.filtro_visibile = bool(filtro_visibile)
        self._offset_cont = 0.0           # in conteggi ADC (thread di elaborazione)
        self._offset_unita = 0.0          # in unita' del canale
        self._a, self._b = 1.0, 0.0       # mostrato = conteggi x a + b
        self._ripresa_pendente = False
        self._media = None                # misura della media per la calibrazione a due punti
        self.media_risultato = None
        self._troncati = 0                # valori troncati non ancora scritti nel log
        self._t_troncati = 0.0
        self.log = registro.get()
        self.coda = queue.Queue()
        self.comandi = queue.Queue()
        self.messaggi = queue.Queue()     # (livello, testo) per la GUI
        self.grafico = None
        self.elab = None
        self.reg = None
        self.fs = 0.0
        self.dec = 1
        self.cal = None
        self._stop = threading.Event()
        self._t_acq = None
        self._t_elab = None
        self.in_corso = False
        self.lock = threading.Lock()
        self._stato = {}
        self.campioni = 0
        self.persi_tot = 0
        self.overrun = 0
        self.t_avvio = None
        self.spazio_libero = None
        self.ultimi_errori = []
        self.coda_max_campioni = 0
        self._ultimo_grezzo = 0
        self.errore_fatale = None
        self._reg_pendente = False
        self._reg_opzioni = {}
        self._marker_pendenti = []
        self.ultima_registrazione = None

    # ------------------------------------------------------------------ API GUI
    def avvia_anteprima(self):
        if self.in_corso:
            return
        self.errore_fatale = None
        self.dev.apri()
        try:
            self.fs = float(self.dev.fs)
            self.cal = self.dev.calibrazione()
            fsv = float(self.cfg.get("fs_salvataggio", 125.0))
            self.dec = max(1, int(round(self.fs / fsv)))
            if abs(self.fs / self.dec - fsv) > 1e-6 * fsv:
                self.log.info("Frequenza del filtrato: %.6g Hz (acquisizione %.6g Hz / %d; "
                              "richiesta %.6g Hz)", self.fs / self.dec, self.fs, self.dec, fsv)
            self._calcola_offset()
            conv = self.unita_per_conteggio()
            soglia_picco = self.soglia_picchi_unita / conv if self.soglia_picchi_unita > 0 else 0
            self.elab = filters.Elaboratore(self.par, self.fs, self.dec, self.soglia_sat,
                                            soglia_picco=soglia_picco,
                                            max_campioni_picco=int(round(self.durata_max_picco_s * self.fs)))
            self.grafico = BufferGrafico(self.fs)
            self._stop.clear()
            self.coda = queue.Queue()
            self.campioni = 0
            self.persi_tot = 0
            self.t_avvio = time.time()
            self.in_corso = True
            self.log.info("Avvio: %s", self.dev.descrizione())
            self.log.info("Percorso di calcolo: %s", compat.descrizione_percorso())
            self.log.info("Filtro: %s; filtrato a %.6g Hz (decimazione %d)", self.par.descrizione(),
                          self.fs / self.dec, self.dec)
            self.log.info("Offset in uso: %s mV; guadagno in uso: %s", offset.testo(self.offset_mv, True),
                          offset.testo_guadagno(self.guadagno))
            for r in conversione.righe_scala(self.cal, (self.cal or {}).get("origini"), self.guadagno,
                                             self.offset_mv):
                self.log.info(r)
            self._t_elab = threading.Thread(target=self._ciclo_elaborazione, name="elaborazione")
            self._t_elab.daemon = True
            self._t_acq = threading.Thread(target=self._ciclo_acquisizione, name="acquisizione")
            self._t_acq.daemon = True
            self._t_elab.start()
            self._t_acq.start()
        except Exception:
            # qualunque errore dopo l'apertura: si richiude il dispositivo,
            # altrimenti la scheda resta aperta e ogni nuovo tentativo fallisce
            self.in_corso = False
            self._stop.set()
            try:
                self.dev.chiudi()
            except Exception as e:
                self.log.warning("Errore chiudendo il dispositivo dopo un avvio fallito: %s", e)
            raise

    def avvia_registrazione(self, nome_base=None, cartella=None):
        """nome_base/cartella: quelli scelti con "Salva con nome" (None = automatico)."""
        if not self.in_corso:
            self.avvia_anteprima()
        self.comandi.put(("avvia_reg", {"nome_base": nome_base, "cartella": cartella}))

    def pausa(self):
        self.comandi.put(("pausa", None))

    def riprendi(self):
        self.comandi.put(("riprendi", None))

    def imposta_vista(self, filtro_visibile):
        """Filtro ON/OFF a schermo: serve al CSV (colonne mostrato e filtro) e al JSON."""
        self.comandi.put(("vista", bool(filtro_visibile)))

    def imposta_guadagno(self, g):
        self.comandi.put(("guadagno", float(g)))

    def misura_media(self, secondi):
        """Avvia la media del valore letto (grezzo, senza guadagno e offset) per
        'secondi'; il risultato compare in media_risultato (in unita')."""
        self.media_risultato = None
        self.comandi.put(("media", float(secondi)))

    def ferma(self, attesa=10.0):
        if not self.in_corso:
            return
        self._stop.set()
        if self._t_acq is not None:
            self._t_acq.join(attesa)
        if self._t_elab is not None:
            self._t_elab.join(attesa)
        self.in_corso = False

    def imposta_filtro(self, par):
        self.comandi.put(("filtro", par))

    def imposta_lpf8(self, taglio, guadagno=None):
        self.comandi.put(("lpf8", (taglio, guadagno)))

    def imposta_offset(self, mv):
        self.comandi.put(("offset", float(mv)))

    def _calcola_offset(self):
        c = offset.in_conteggi(self.offset_mv, self.cal or {})
        if c is None:
            c = 0.0
            if self.offset_mv:
                t = ("Offset non applicato: il canale e' in %s, non in mV" % self.cal.get("unita"))
                self.log.warning(t)
                self.messaggi.put(("avviso", t))
        self._offset_cont = c
        conv = self.unita_per_conteggio()
        self._offset_unita = c * conv
        # mostrato = ((conteggi - yz) x conv) x guadagno + offset = conteggi x a + b
        self._a = conv * self.guadagno
        self._b = self._offset_unita - (self.cal or {}).get("yz", 0.0) * self._a

    def _segnala_troncati(self):
        n, self._troncati = self._troncati, 0
        self._t_troncati = time.time()
        t = ("Offset %s mV: %d campioni del filtrato fuori scala int16, troncati"
             % (offset.testo(self.offset_mv, True), n))
        self.log.warning(t)
        self.messaggi.put(("avviso", t))

    def marker(self, testo):
        self.comandi.put(("marker", testo))

    def unita_per_conteggio(self):
        """Unita' per conteggio come WinWCP 5.1.6 (vedi conversione.py)."""
        return conversione.unita_per_conteggio(self.cal)

    def stato(self):
        with self.lock:
            s = dict(self._stato)
        s["in_corso"] = self.in_corso
        s["ripresa_pendente"] = self._ripresa_pendente
        return s

    # ------------------------------------------------------------- thread acq
    def _ciclo_acquisizione(self):
        try:
            self.dev.avvia()
            while not self._stop.is_set():
                b = self.dev.leggi(0.2)
                if b is None:
                    if getattr(self.dev, "_finito", False):
                        self.log.info("Fine della sorgente")
                        break
                    continue
                self.coda.put(b)
                if b.fine_sorgente and getattr(self.dev, "_finito", False):
                    self.log.info("Fine del file di simulazione")
                    break
        except ErroreDispositivo as e:
            self.errore_fatale = e.messaggio
            self.log.error("Errore del dispositivo: %s", e.messaggio)
            self.messaggi.put(("errore", e.messaggio))
        except Exception as e:
            self.errore_fatale = "%s: %s" % (type(e).__name__, e)
            self.log.error("Errore nel thread di acquisizione:\n%s", traceback.format_exc())
            self.messaggi.put(("errore", "Errore nell'acquisizione: %s" % self.errore_fatale))
        finally:
            try:
                self.dev.ferma()
            except Exception as e:
                self.log.warning("Errore fermando il dispositivo: %s", e)
            try:
                self.dev.chiudi()
            except Exception as e:
                self.log.warning("Errore chiudendo il dispositivo: %s", e)
            self.coda.put(FINE)

    # ------------------------------------------------------------ thread elab
    def _ciclo_elaborazione(self):
        ultimo_flush = time.time()
        ultimo_disco = 0.0
        try:
            while True:
                self._esegui_comandi()
                try:
                    item = self.coda.get(timeout=0.1)
                except queue.Empty:
                    item = None
                if item is FINE:
                    break
                if item is not None:
                    self._elabora_blocco(item)
                ora = time.time()
                if self.reg is not None and ora - ultimo_flush >= self.intervallo_scrittura:
                    ultimo_flush = ora
                    self._flush()
                if ora - ultimo_disco >= 5.0:
                    ultimo_disco = ora
                    self._controlla_disco()
                self._aggiorna_stato()
        except Exception:
            self.log.error("Errore nel thread di elaborazione:\n%s", traceback.format_exc())
            self.messaggi.put(("errore", "Errore interno nell'elaborazione (vedi log)"))
        finally:
            # svuota la coda: il grezzo non si perde
            try:
                while True:
                    item = self.coda.get_nowait()
                    if item is not FINE:
                        self._elabora_blocco(item)
            except queue.Empty:
                pass
            except Exception:
                self.log.error("Errore svuotando la coda:\n%s", traceback.format_exc())
            self._esegui_comandi()
            self._reg_pendente = False
            self._chiudi_registrazione()
            self._aggiorna_stato()
            self.in_corso = False
            self._stop.set()

    def _esegui_comandi(self):
        while True:
            try:
                cmd, arg = self.comandi.get_nowait()
            except queue.Empty:
                return
            try:
                if cmd == "filtro":
                    prima = self.par
                    self.elab.riconfigura(arg)
                    self.par = arg
                    t = self.campioni / self.fs if self.fs else 0
                    self.log.info("Cambio filtro a t=%.3f s: %s -> %s", t, prima.descrizione(),
                                  arg.descrizione())
                    if self.reg is not None:
                        self.reg.evento_parametri("filtro", prima.come_dict(), arg.come_dict())
                        try:
                            rit = " (ritardo %.0f ms)" % (filters.ritardo_gradino(arg, self.fs)[0] * 1000)
                        except Exception:
                            rit = ""
                        self.reg.marker_csv("filtro %s%s" % (arg.descrizione(), rit))
                elif cmd == "lpf8":
                    taglio, guadagno = arg
                    prima = {"taglio_hz": self.lpf8, "guadagno": self.lpf8_guadagno}
                    self.lpf8 = float(taglio)
                    if guadagno is not None:
                        self.lpf8_guadagno = float(guadagno)
                    dopo = {"taglio_hz": self.lpf8, "guadagno": self.lpf8_guadagno}
                    self.log.info("LPF-8 dichiarato: %s -> %s", prima, dopo)
                    if self.reg is not None:
                        self.reg.evento_parametri("lpf8", prima, dopo)
                        self.reg.meta["lpf8"] = dopo
                elif cmd == "offset":
                    prima = self.offset_mv
                    self.offset_mv = arg
                    self._calcola_offset()
                    t = self.campioni / self.fs if self.fs else 0
                    self.log.info("Cambio offset a t=%.3f s: %s mV -> %s mV", t, offset.testo(prima, True),
                                  offset.testo(arg, True))
                    if self.reg is not None:
                        self.reg.cambio_offset(prima, arg, self._offset_cont)
                        self.reg.marker_csv("offset %s mV" % offset.testo(arg, True))
                elif cmd == "guadagno":
                    prima = self.guadagno
                    self.guadagno = arg
                    self._calcola_offset()
                    t = self.campioni / self.fs if self.fs else 0
                    self.log.info("Cambio guadagno a t=%.3f s: %s -> %s", t, offset.testo_guadagno(prima),
                                  offset.testo_guadagno(arg))
                    if self.reg is not None:
                        self.reg.cambio_guadagno(prima, arg)
                        self.reg.marker_csv("guadagno %s" % offset.testo_guadagno(arg))
                elif cmd == "vista":
                    if arg != self.filtro_visibile:
                        self.filtro_visibile = arg
                        stato = "ON" if arg else "OFF"
                        t = self.campioni / self.fs if self.fs else 0
                        self.log.info("Cambio vista a t=%.3f s: filtro a schermo %s (%s); si salvano sempre "
                                      "grezzo e filtrato", t, stato, time.strftime("%d/%m/%Y %H:%M:%S"))
                        if self.reg is not None:
                            self.reg.evento_parametri("filtro_a_schermo", {"filtro": "OFF" if arg else "ON"},
                                                      {"filtro": stato})
                            self.reg.marker_csv("filtro %s" % stato)
                elif cmd == "pausa":
                    self._ripresa_pendente = False
                    if self.reg is not None and not self.reg.in_pausa:
                        self._flush()
                        voce = self.reg.pausa()
                        self._flush()
                        self.log.info("PAUSA della registrazione %s a %.3f s (%s): record %s chiuso; "
                                      "l'acquisizione continua, non si scrive su nessun file",
                                      self.reg.nome_base, voce["inizio_t_s"], voce["inizio_ora"],
                                      voce["record_chiuso"])
                        self.messaggi.put(("info", "Registrazione in pausa"))
                elif cmd == "riprendi":
                    if self.reg is not None and self.reg.in_pausa:
                        # riparte dal prossimo campione multiplo della decimazione
                        self._ripresa_pendente = True
                elif cmd == "media":
                    self._media = {"n": max(1, int(round(arg * self.fs))), "somma": 0.0, "k": 0}
                elif cmd == "marker":
                    t = self.campioni / self.fs if self.fs else 0
                    if self.reg is not None:
                        tr, rec = self.reg.marker(arg)
                        self.log.info("Marker a %.3f s (record %d): %s", tr, rec, arg)
                    elif self._reg_pendente:
                        self._marker_pendenti.append(arg)
                    else:
                        self.log.info("Marker (non in registrazione) a %.3f s: %s", t, arg)
                    self.messaggi.put(("info", "Marker: %s" % arg))
                elif cmd == "avvia_reg":
                    # la registrazione parte dal prossimo campione multiplo della
                    # decimazione, cosi' grezzo e filtrato sono allineati
                    if self.reg is None:
                        self._reg_pendente = True
                        self._reg_opzioni = arg or {}
            except Exception as e:
                self.log.error("Comando %s fallito:\n%s", cmd, traceback.format_exc())
                self.messaggi.put(("errore", "Comando %s fallito: %s" % (cmd, e)))

    def _avvia_registrazione(self):
        if self.reg is not None:
            return
        opz = getattr(self, "_reg_opzioni", None) or {}
        cartella = opz.get("cartella") or self.cfg["cartella"]
        try:
            self.reg = Registrazione(
                cartella, self.cal, self.fs, self.dec, self.par, self.cfg.get("durata_record_s", 60.0),
                self.dev.info(), self.lpf8, self.lpf8_guadagno, campione_inizio=self.campioni,
                nome_base=opz.get("nome_base"),
                percorso_numpy=compat.descrizione_percorso(),
                separatore=self.cfg.get("separatore", ","),
                offset_mv=self.offset_mv, offset_conteggi=self._offset_cont, guadagno=self.guadagno,
                csv=self.cfg.get("csv"), filtro_visibile=self.filtro_visibile,
                versione=self.cfg.get("versione", ""))
        except Exception as e:
            self.log.error("Impossibile iniziare la registrazione in %s: %s", cartella, e)
            self.messaggi.put(("errore", "Impossibile iniziare la registrazione in %s:\n%s\n"
                               "La registrazione non e' iniziata; l'acquisizione continua "
                               "(anteprima).  Premere di nuovo Avvia registrazione oppure "
                               "scegliere un'altra cartella." % (cartella, e)))
            self.reg = None
            return
        self.log.info("Registrazione iniziata: %s (record da %.2f s: %d campioni grezzi, "
                      "%d filtrati)", self.reg.nome_base, self.reg.durata_record_effettiva,
                      self.reg.n_raw, self.reg.n_filt)
        self.log.info("Nome della registrazione: %s (%s) in %s; file: %s, %s, %s%s", self.reg.nome_base,
                      "scelto con Salva con nome" if self.reg.nome_scelto else "automatico",
                      self.reg.cartella, os.path.basename(self.reg.percorso_raw),
                      os.path.basename(self.reg.percorso_filt), os.path.basename(self.reg.percorso_json),
                      (", " + os.path.basename(self.reg.percorso_csv)) if self.reg.percorso_csv else "")
        for testo in self._marker_pendenti:
            tr, rec = self.reg.marker(testo)
            self.log.info("Marker a %.3f s (record %d): %s", tr, rec, testo)
        self._marker_pendenti = []
        self.messaggi.put(("info", "Registrazione iniziata: %s" % self.reg.nome_base))

    def _riprendi_registrazione(self):
        if self.reg is None or not self.reg.in_pausa:
            return
        voce = self.reg.riprendi()
        self.log.info("RIPRESA della registrazione %s a %.3f s (%s) dopo %.1f s di pausa: nuovo record %d "
                      "negli stessi file", self.reg.nome_base, voce["fine_t_s"], voce["fine_ora"],
                      voce["durata_s"], voce["riprende_dal_record"])
        self.messaggi.put(("info", "Registrazione ripresa"))

    def _chiudi_registrazione(self):
        if self.reg is None:
            return
        try:
            if self._troncati:
                self._segnala_troncati()
            self._flush()
            self.reg.chiudi()
            self.log.info("Registrazione chiusa: %s, %.1f s, %d record, campioni persi %d, "
                          "errori di scrittura %d", self.reg.nome_base, self.reg.t_rel(),
                          self.reg.raw.nr_su_disco, self.reg.meta["campioni_persi"],
                          self.reg.n_errori())
            self.messaggi.put(("info", "Registrazione salvata: %s" % self.reg.nome_base))
        except Exception:
            self.log.error("Errore chiudendo la registrazione:\n%s", traceback.format_exc())
        self.ultima_registrazione = self.reg
        self.reg = None

    def _flush(self):
        reg = self.reg
        if reg is None:
            return
        reg.saturazione(self.elab.saturati_tot, self.elab.eventi_saturazione, [])
        ok = reg.flush()
        if not ok:
            for e in reg.errori():
                if e not in self.ultimi_errori:
                    self.ultimi_errori.append(e)
                    self.log.error("ERRORE DI SCRITTURA: %s", e)
                    self.messaggi.put(("errore_scrittura", e))

    def _controlla_disco(self):
        cartella = self.cfg["cartella"]
        self.spazio_libero = sysinfo.spazio_libero_mb(cartella)
        if self.reg is not None and self.spazio_libero is not None and \
                self.spazio_libero < self.spazio_minimo_mb:
            self.messaggi.put(("avviso_disco", "Spazio su disco quasi esaurito: %.0f MB liberi"
                               % self.spazio_libero))

    def _elabora_blocco(self, b):
        dati = b.dati
        n = len(dati)
        if (self._reg_pendente or self._ripresa_pendente) and not b.persi:
            k = (-self.campioni) % self.dec
            if k < n:
                if k:
                    self._elabora_campioni(dati[:k])
                if self._reg_pendente:
                    self._reg_pendente = False
                    self._avvia_registrazione()
                else:
                    self._ripresa_pendente = False
                    self._riprendi_registrazione()
                self._elabora_campioni(dati[k:])
                return
        if b.persi:
            self.persi_tot += b.persi
            self.log.error("Campioni persi: %d (totale %d)", b.persi, self.persi_tot)
            self.messaggi.put(("persi", b.persi))
            riempi = array.array("h", [self._ultimo_grezzo]) * int(b.persi)
            if self.reg is not None:
                self.reg.campioni_persi(b.persi, self.campioni)
            self._elabora_campioni(riempi)
        if n:
            self._elabora_campioni(dati)

    def _elabora_campioni(self, dati):
        n = len(dati)
        reg = self.reg
        scrivi = reg is not None and not reg.in_pausa
        # 1. grezzo su disco, prima di tutto il resto (in pausa non si scrive nulla)
        if scrivi:
            try:
                reg.scrivi_grezzo(dati)
            except Exception:
                self.log.error("Errore salvando il grezzo:\n%s", traceback.format_exc())
        # 2. filtro
        try:
            y, dec = self.elab.elabora(dati)
        except Exception:
            self.log.error("Errore nel filtro (riavviato):\n%s", traceback.format_exc())
            self.messaggi.put(("errore", "Errore nel filtro: riavviato (vedi log)"))
            ultimo = self.elab.ultima_uscita or 0.0
            self.elab = filters.Elaboratore(self.par, self.fs, self.dec, self.soglia_sat,
                                            soglia_picco=self.elab.soglia_picco,
                                            max_campioni_picco=self.elab.max_picco)
            self.elab.fase_dec = (self.campioni + n) % self.dec
            self.elab.campioni = self.campioni + n
            self.elab.primo_valore(ultimo)
            y = [ultimo] * n
            fase = (-self.campioni) % self.dec
            dec = [int(round(ultimo))] * len(range(fase, n, self.dec))
        eventi = self.elab.preleva_eventi()
        if eventi:
            for idx, durata, tipo in eventi[:20]:
                self.log.info("%s a t=%.3f s: %d campioni sostituiti con l'ultimo valore valido%s",
                              "Picco isolato" if tipo == "picco" else
                              ("Scostamento lungo accettato come segnale" if tipo == "picco_accettato"
                               else "Saturazione ADC"),
                              idx / self.fs, durata, "" if tipo != "picco_accettato" else "")
            if len(eventi) > 20:
                self.log.info("... altri %d eventi di saturazione/picco", len(eventi) - 20)
            if reg is not None:
                reg.saturazione(self.elab.saturati_tot, self.elab.eventi_saturazione,
                                [(i, d, t) for i, d, t in eventi])
        # 3. filtrato su disco (con offset e guadagno; con 1 e 0 identico a prima)
        if scrivi:
            try:
                if self._offset_cont or self.guadagno != 1.0:
                    dec, troncati = offset.somma_int16(y, (-self.campioni) % self.dec, self.dec,
                                                       self._offset_cont, self.guadagno,
                                                       (self.cal or {}).get("yz", 0.0))
                    if troncati:
                        reg.troncamento(troncati)
                        self._troncati += troncati
                        if time.time() - self._t_troncati >= 5.0:    # al massimo una riga ogni 5 s
                            self._segnala_troncati()
                reg.scrivi_filtrato(dec)
            except Exception:
                self.log.error("Errore salvando il filtrato:\n%s", traceback.format_exc())
        if hasattr(dati, "tolist"):
            grezzo_l = dati.tolist()
        else:
            grezzo_l = dati
        a, b = self._a, self._b
        # 4. CSV "come lo vede l'operatore": una riga per campione del filtrato,
        #    con il grezzo dello stesso istante
        if scrivi and reg.csv is not None:
            try:
                fs = self.fs
                t0 = (self.campioni - reg.campione_inizio) / fs
                on = self.filtro_visibile
                for j in range(fase_csv(self.campioni, self.dec), n, self.dec):
                    gr = grezzo_l[j] * a + b
                    fi = y[j] * a + b
                    reg.riga_csv(t0 + j / fs, fi if on else gr, gr, fi, on, self.offset_mv, self.guadagno)
            except Exception:
                self.log.error("Errore preparando il CSV:\n%s", traceback.format_exc())
        if reg is not None:
            reg.avanza(n)
        # 5. media per la calibrazione a due punti (valore letto, senza correzioni)
        m = self._media
        if m is not None:
            k = min(n, m["n"] - m["k"])
            m["somma"] += float(sum(grezzo_l[:k]))
            m["k"] += k
            if m["k"] >= m["n"]:
                media = m["somma"] / m["k"]
                self.media_risultato = (media - (self.cal or {}).get("yz", 0.0)) * self.unita_per_conteggio()
                self._media = None
        # 6. grafico
        try:
            g = [v * a + b for v in grezzo_l]
            f = [v * a + b for v in y]
            self.grafico.aggiungi(g, f)
        except Exception:
            self.log.error("Errore aggiornando il grafico:\n%s", traceback.format_exc())
        self._ultimo_grezzo = int(dati[-1])
        self.campioni += n
        backlog = self.coda.qsize()
        if backlog > self.coda_max_campioni:
            self.coda_max_campioni = backlog

    def _aggiorna_stato(self):
        s = {
            "modalita": self.dev.modalita,
            "descrizione": self.dev.descrizione(),
            "registrazione": self.reg is not None,
            "campioni": self.campioni,
            "tempo_s": self.campioni / self.fs if self.fs else 0.0,
            "persi": self.persi_tot,
            "overrun": getattr(self.dev, "overrun", 0),
            "spazio_libero_mb": self.spazio_libero,
            "saturazioni": self.elab.eventi_saturazione if self.elab else 0,
            "fs": self.fs,
            "fs_filtrato": self.fs / self.dec if self.fs else 0.0,
            "filtro": self.par.descrizione(),
            "lpf8": self.lpf8,
            "coda": self.coda.qsize(),
        }
        if self.reg is not None:
            s.update({"file": self.reg.nome_base, "tempo_reg_s": self.reg.t_rel(),
                      "pausa": self.reg.in_pausa,
                      "record": self.reg.numero_record(), "errori_scrittura": self.reg.n_errori(),
                      "cartella": self.reg.cartella})
        with self.lock:
            self._stato = s
