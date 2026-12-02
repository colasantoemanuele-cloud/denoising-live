# -*- coding: utf-8 -*-
"""Registrazione su disco: file grezzo + file filtrato (.wcp) + metadati JSON."""
import datetime
import io
import json
import os

from . import compat
from . import conversione
from . import csvoperatore
from . import lpf8
from . import offset
from . import sysinfo
from . import wcpfile

VERSIONE_PROGRAMMA = "1.0"
NOME_PROGRAMMA = "denoising_live"


def _ora():
    return datetime.datetime.now()


def _iso(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S.") + "%03d" % (dt.microsecond // 1000)


def scrivi_json_atomico(percorso, dati):
    tmp = percorso + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        testo = json.dumps(dati, indent=1, ensure_ascii=False, sort_keys=False)
        if not isinstance(testo, type(u"")):  # pragma: no cover
            testo = testo.decode("utf-8")
        f.write(testo)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    os.replace(tmp, percorso)


class Registrazione(object):
    """Una registrazione: due file .wcp con lo stesso nome base (AAMMGG_NNN o
    quello scelto con "Salva con nome", _raw e _filt), un file JSON con i
    metadati e, se richiesto, il CSV "come lo vede l'operatore".

    I record grezzi e filtrati coprono esattamente lo stesso intervallo di
    tempo (stesso numero di record, stessa durata): il record N del grezzo
    corrisponde al record N del filtrato.  In pausa non si scrive nulla; alla
    ripresa inizia un nuovo record (come in WinWCP) negli stessi file.
    """

    def __init__(self, cartella, calibrazione, fs_acq, decimazione, par_filtro,
                 durata_record_s, info_dispositivo, lpf8_taglio, lpf8_guadagno=1.0,
                 campione_inizio=0, nome_base=None, percorso_numpy="", ident_extra="",
                 separatore=",", offset_mv=0.0, offset_conteggi=0.0, guadagno=1.0,
                 csv=None, filtro_visibile=True, versione=""):
        """csv: None (niente CSV) o dict(separatore, decimale)."""
        if not os.path.isdir(cartella):
            os.makedirs(cartella)
        self.cartella = cartella
        self.ora_inizio = _ora()
        self.nome_scelto = bool(nome_base)
        self.nome_base = nome_base or wcpfile.nome_base_libero(cartella, self.ora_inizio.date())
        self.fs_acq = float(fs_acq)
        self.dec = int(decimazione)
        self.fs_filt = self.fs_acq / self.dec
        self.campione_inizio = int(campione_inizio)
        self.cal = dict(calibrazione)
        n_filt = wcpfile.campioni_per_record(durata_record_s, self.fs_filt, 1)
        n_raw = n_filt * self.dec
        while n_raw > wcpfile.MAX_CAMPIONI_RECORD and n_filt > 256:
            n_filt -= 256
            n_raw = n_filt * self.dec
        self.n_raw = n_raw
        self.n_filt = n_filt
        self.durata_record_effettiva = n_filt / self.fs_filt
        base = os.path.join(cartella, self.nome_base)
        self.percorso_raw = base + "_raw.wcp"
        self.percorso_filt = base + "_filt.wcp"
        self.percorso_json = base + ".json"
        self.percorso_csv = base + ".csv" if csv is not None else None
        nome = self.cal.get("nome", "AI")
        canale_raw = {"nome": nome[:8], "unita": self.cal.get("unita", "mV"),
                      "yg": conversione.yg_file(self.cal), "yz": self.cal.get("yz", 0), "yr": -1}
        canale_filt = dict(canale_raw)
        canale_filt["nome"] = (nome[:6] + "_f")
        ident = "%s %s %s LPF-8 %s %s" % (NOME_PROGRAMMA, VERSIONE_PROGRAMMA, "%s",
                                       lpf8.descrizione(lpf8_taglio), ident_extra)
        descr_filt = "filtrato " + par_filtro.descrizione()
        if offset_conteggi:         # senza offset l'intestazione e' identica a prima
            descr_filt += " offset iniz. %s mV" % offset.testo(offset_mv, True)
        if guadagno != 1.0:         # idem senza guadagno
            descr_filt += " guad. iniz. %s" % offset.testo_guadagno(guadagno)
        comuni = dict(ad=self.cal.get("ad", 10.0), adcmax=self.cal.get("adcmax", 32677),
                      ora_creazione=self.ora_inizio, ora_inizio=self.ora_inizio,
                      rtimesecs=sysinfo.secondi_dall_avvio(),
                      separatore=separatore)
        # Nessun file esistente si apre in scrittura (neanche se il nome fosse
        # sbagliato): prima si controllano tutti e tre, poi si creano in modo
        # esclusivo; se uno fallisce si tolgono solo i file appena creati qui.
        esistenti = [p for p in (self.percorso_raw, self.percorso_filt, self.percorso_json, self.percorso_csv)
                     if p and os.path.exists(p)]
        if esistenti:
            raise wcpfile.ErroreScrittura("il file %s esiste gia': non viene sovrascritto"
                                          % ", ".join(esistenti))
        creati = []
        try:
            fd = os.open(self.percorso_json, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            creati.append(self.percorso_json)
            self.raw = wcpfile.ScrittoreWCP(self.percorso_raw, 1.0 / self.fs_acq, n_raw, [canale_raw],
                                            ident=(ident % "grezzo").strip(), **comuni)
            creati.append(self.percorso_raw)
            self.filt = wcpfile.ScrittoreWCP(self.percorso_filt, 1.0 / self.fs_filt, n_filt,
                                             [canale_filt],
                                             ident=(ident % descr_filt).strip(),
                                             **comuni)
            creati.append(self.percorso_filt)
            self.csv = None
            if csv is not None:
                self.csv = csvoperatore.ScrittoreCSV(
                    self.percorso_csv, self._intestazione_csv(versione, par_filtro, offset_mv, guadagno),
                    self.cal.get("unita", "mV"), csv.get("separatore", ";"), csv.get("decimale", ","))
        except Exception as e:
            if self.percorso_raw in creati:
                self.raw.chiudi()
            if self.percorso_filt in creati:
                self.filt.chiudi()
            for p in creati:
                try:
                    os.remove(p)
                except OSError:
                    pass
            if isinstance(e, FileExistsError):
                raise wcpfile.ErroreScrittura("il file %s esiste gia': non viene sovrascritto"
                                              % e.filename)
            raise
        self.meta = {
            "programma": "%s %s" % (NOME_PROGRAMMA, VERSIONE_PROGRAMMA),
            "versione": versione,
            "nome_base": self.nome_base,
            "nome_scelto": self.nome_scelto,
            "nome_note": ("scelto con Salva con nome" if self.nome_scelto else
                          "automatico AAMMGG_NNN (data del PC)"),
            "file_grezzo": os.path.basename(self.percorso_raw),
            "file_filtrato": os.path.basename(self.percorso_filt),
            "file_csv": os.path.basename(self.percorso_csv) if self.percorso_csv else None,
            "inizio": _iso(self.ora_inizio),
            "fine": None,
            "chiusura_regolare": False,
            "durata_s": 0.0,
            "dispositivo": info_dispositivo,
            "calibrazione": self.cal,
            "scala_lettura": {
                "unita_per_conteggio": conversione.unita_per_conteggio(self.cal),
                "formula": "valore = (conteggi - yz) x ad / (yg x guadagno_canale x (adcmax + 1)), "
                           "Single, come WinWCP 5.1.6; mostrato = valore x guadagno + offset",
                "parametri": conversione.righe_scala(self.cal, self.cal.get("origini"), guadagno, offset_mv)},
            "percorso_calcolo": percorso_numpy,
            "acquisizione": {"fs_hz": self.fs_acq, "campione_inizio": self.campione_inizio},
            "salvataggio": {"fs_filtrato_hz": self.fs_filt, "decimazione": self.dec,
                            "campioni_per_record_grezzo": n_raw,
                            "campioni_per_record_filtrato": n_filt,
                            "durata_record_richiesta_s": durata_record_s,
                            "durata_record_effettiva_s": self.durata_record_effettiva},
            "filtro_iniziale": par_filtro.come_dict(),
            "filtro_note": "passa-basso causale (SOS, float64) + notch; campioni saturati "
                           "e picchi isolati sostituiti dall'ultimo valore valido prima del "
                           "filtro; il file grezzo contiene i campioni originali",
            "lpf8": {"taglio_hz": lpf8_taglio, "guadagno": lpf8_guadagno},
            "offset": {"iniziale_mv": offset_mv, "attuale_mv": offset_mv,
                       "attuale_conteggi_adc": offset_conteggi or 0.0,
                       "campioni_troncati": 0,
                       "note": "sommato al file filtrato (e allo schermo), non al grezzo; i cambi "
                               "durante la registrazione sono in cambi_parametri"},
            "guadagno": {"iniziale": guadagno, "attuale": guadagno,
                         "note": "mostrato = letto x guadagno + offset: schermo, file filtrato e CSV, "
                                 "non il grezzo; i cambi sono in cambi_parametri"},
            "filtro_a_schermo_iniziale": "ON" if filtro_visibile else "OFF",
            "pause": [],
            "cambi_parametri": [],
            "marker": [],
            "campioni_persi": 0,
            "eventi_campioni_persi": [],
            "saturazioni": {"campioni": 0, "eventi": 0, "elenco": []},
            "errori_scrittura": [],
            "record_grezzo": 0,
            "record_filtrato": 0,
        }
        self.campioni_raw = 0
        self.campioni_filt = 0
        self.campioni_trascorsi = 0       # anche in pausa: tempo dall'inizio della registrazione
        self.in_pausa = False
        self._marker_csv = []             # testi per la colonna marker della prossima riga
        self._json_sporco = True
        self.errori_json = 0
        self.chiusa = False
        self.scrivi_json()

    # ------------------------------------------------------------------
    def _intestazione_csv(self, versione, par_filtro, offset_mv, guadagno):
        from . import filters
        try:
            ritardo = "%s ms" % wcpfile.numero_it(filters.ritardo_gradino(par_filtro, self.fs_acq)[0] * 1000, 3)
        except Exception:
            ritardo = "?"
        u = self.cal.get("unita", "mV")
        return [
            ("denoising_live versione", versione),
            ("contenuto", "valori come li vede l'operatore: mostrato = filtrato con il filtro ON, grezzo con "
                          "il filtro OFF"),
            ("data di inizio", self.ora_inizio.strftime("%d/%m/%Y %H:%M:%S")),
            ("file grezzo", "%s (%s Hz)" % (os.path.basename(self.percorso_raw), wcpfile.numero_it(self.fs_acq))),
            ("file filtrato", "%s (%s Hz)" % (os.path.basename(self.percorso_filt), wcpfile.numero_it(self.fs_filt))),
            ("frequenza di campionamento", "%s Hz (acquisizione); una riga per campione del filtrato: %s Hz"
             % (wcpfile.numero_it(self.fs_acq), wcpfile.numero_it(self.fs_filt))),
            ("filtro iniziale", "%s; ritardo al 50 %% di un gradino %s" % (par_filtro.descrizione(), ritardo)),
            ("tempi", "tempo_s dall'inizio della registrazione (le pause sono comprese); grezzo e filtrato della "
                      "stessa riga sono dello stesso istante di acquisizione, come nei .wcp e a schermo: il "
                      "filtrato e' in ritardo di circa %s" % ritardo),
            ("valori", "in %s, come a schermo: letto x guadagno + offset (guadagno %s, offset %s mV all'inizio; "
                       "colonne guadagno e offset_mV); il file grezzo .wcp non e' corretto"
             % (u, offset.testo_guadagno(guadagno), offset.testo(offset_mv, True))),
        ]

    def t_rel(self):
        """Secondi dall'inizio della registrazione (pause comprese)."""
        return self.campioni_trascorsi / self.fs_acq

    def numero_record(self):
        return self.raw.numero_record_corrente()

    def avanza(self, n):
        """Il tempo della registrazione avanza di n campioni (anche in pausa)."""
        self.campioni_trascorsi += int(n)

    def marker_csv(self, testo):
        """Testo per la colonna marker della prossima riga del CSV."""
        if self.csv is not None and testo:
            self._marker_csv.append(testo)

    def riga_csv(self, t, mostrato, grezzo, filtrato, filtro_on, offset_mv, guadagno):
        if self.csv is None:
            return
        m = ""
        if self._marker_csv:
            m = " | ".join(self._marker_csv)
            self._marker_csv = []
        self.csv.riga(t, mostrato, grezzo, filtrato, filtro_on, offset_mv, guadagno, m)

    def pausa(self):
        """Pausa: si chiude il record in corso (completato con l'ultimo valore,
        come uno sweep fermato prima in WinWCP) e non si scrive piu' nulla fino
        alla ripresa."""
        if self.in_pausa:
            return None
        t = self.t_rel()
        resto = self.raw.riempiti / self.fs_acq
        rec = self.numero_record()
        ident = "pausa %ss" % wcpfile.numero_it(resto, 4)
        chiuso = self.raw.chiudi_record_parziale(ident)
        self.filt.chiudi_record_parziale(ident)
        self.in_pausa = True
        ora = _ora()
        voce = {"inizio_t_s": round(t, 4), "inizio_ora": _iso(ora),
                "record_chiuso": rec if chiuso else None,
                "durata_ultimo_record_s": round(resto, 3) if chiuso else 0.0,
                "fine_t_s": None, "fine_ora": None, "durata_s": None, "riprende_dal_record": None}
        self.meta["pause"].append(voce)
        if self.csv is not None:
            pend = self._marker_csv
            self._marker_csv = []
            self.csv.annotazione(t, " | ".join(pend + ["PAUSA %s (non si registra)" % ora.strftime("%H:%M:%S")]))
        self._json_sporco = True
        return voce

    def riprendi(self):
        """Ripresa negli stessi file: il prossimo campione inizia un nuovo record."""
        if not self.in_pausa:
            return None
        t = self.t_rel()
        self.raw.imposta_inizio_record(t)
        self.filt.imposta_inizio_record(self.raw.inizio_record(self.raw.numero_record_corrente()))
        self.in_pausa = False
        ora = _ora()
        voce = self.meta["pause"][-1]
        voce["fine_t_s"] = round(t, 4)
        voce["fine_ora"] = _iso(ora)
        voce["durata_s"] = round(t - voce["inizio_t_s"], 3)
        voce["riprende_dal_record"] = self.numero_record()
        self.marker_csv("RIPRESA %s (pausa di %s s)" % (ora.strftime("%H:%M:%S"),
                                                        wcpfile.numero_it(voce["durata_s"], 4)))
        self._json_sporco = True
        return voce

    def scrivi_grezzo(self, campioni):
        self.raw.aggiungi(campioni)
        self.campioni_raw += len(campioni)

    def scrivi_filtrato(self, campioni):
        self.filt.aggiungi(campioni)
        self.campioni_filt += len(campioni)

    def evento_parametri(self, descrizione, prima, dopo):
        voce = {"t_s": round(self.t_rel(), 4), "ora": _iso(_ora()), "record": self.numero_record(),
                "descrizione": descrizione, "prima": prima, "dopo": dopo}
        if self.in_pausa:
            voce["in_pausa"] = True
        self.meta["cambi_parametri"].append(voce)
        self._json_sporco = True

    def cambio_offset(self, prima_mv, dopo_mv, conteggi):
        self.evento_parametri("offset", {"offset_mv": prima_mv}, {"offset_mv": dopo_mv})
        self.meta["offset"]["attuale_mv"] = dopo_mv
        self.meta["offset"]["attuale_conteggi_adc"] = conteggi

    def cambio_guadagno(self, prima, dopo):
        self.evento_parametri("guadagno", {"guadagno": prima}, {"guadagno": dopo})
        self.meta["guadagno"]["attuale"] = dopo

    def troncamento(self, n):
        self.meta["offset"]["campioni_troncati"] += int(n)
        self._json_sporco = True

    def marker(self, testo):
        t = self.t_rel()
        rec = self.numero_record()
        voce = {"t_s": round(t, 4), "ora": _iso(_ora()), "record": rec,
                "t_nel_record_s": round(self.raw.riempiti / self.fs_acq, 4), "testo": testo}
        if self.in_pausa:
            voce["in_pausa"] = True
        self.meta["marker"].append(voce)
        self.marker_csv("marker: %s" % testo)
        # il testo compare anche come identificativo del record in WinWCP
        corto = "M:" + testo
        n_nel_rec = sum(1 for m in self.meta["marker"] if m["record"] == rec)
        if n_nel_rec > 1:
            corto = "M%d:%s" % (n_nel_rec, testo)
        self.raw.imposta_ident_record(corto)
        self.filt.imposta_ident_record(corto)
        self._json_sporco = True
        return t, rec

    def campioni_persi(self, n, indice):
        self.meta["campioni_persi"] += int(n)
        ev = self.meta["eventi_campioni_persi"]
        if len(ev) < 1000:
            ev.append({"t_s": round(self.t_rel(), 4), "ora": _iso(_ora()), "campioni": int(n)})
        self._json_sporco = True

    def saturazione(self, campioni_tot, eventi_tot, nuovi):
        s = self.meta["saturazioni"]
        s["campioni"] = int(campioni_tot)
        s["eventi"] = int(eventi_tot)
        for idx, durata, tipo in nuovi:
            if len(s["elenco"]) < 2000:
                s["elenco"].append({"t_s": round((idx - self.campione_inizio) / self.fs_acq, 4),
                                    "campioni": int(durata), "tipo": tipo})
        self._json_sporco = True

    def _scrittori(self):
        return (self.raw, self.filt) + ((self.csv,) if self.csv is not None else ())

    def errori(self):
        e = []
        for w in self._scrittori():
            if w.ultimo_errore:
                e.append(w.ultimo_errore)
        return e

    def n_errori(self):
        return self.raw.n_errori + self.filt.n_errori + self.errori_json + (self.csv.n_errori if self.csv else 0)

    def flush(self):
        ok1 = self.raw.flush()
        ok2 = self.filt.flush()
        ok3 = self.csv.flush() if self.csv is not None else True
        for w in self._scrittori():
            if w.ultimo_errore and (not self.meta["errori_scrittura"] or
                                    self.meta["errori_scrittura"][-1].get("errore") != w.ultimo_errore):
                self.meta["errori_scrittura"].append({"ora": _iso(_ora()), "errore": w.ultimo_errore})
        self.meta["record_grezzo"] = self.raw.nr_su_disco
        self.meta["record_filtrato"] = self.filt.nr_su_disco
        self.meta["durata_s"] = round(self.t_rel(), 3)
        self.meta["durata_registrata_s"] = round(self.campioni_raw / self.fs_acq, 3)
        if self.csv is not None:
            self.meta["righe_csv"] = self.csv.righe_scritte
        self.scrivi_json()
        return ok1 and ok2 and ok3

    def scrivi_json(self):
        try:
            scrivi_json_atomico(self.percorso_json, self.meta)
            self._json_sporco = False
            return True
        except (IOError, OSError, ValueError, TypeError) as e:
            self.errori_json += 1
            self.ultimo_errore_json = "%s: %s" % (os.path.basename(self.percorso_json), e)
            return False

    def chiudi(self):
        if self.chiusa:
            return
        self.chiusa = True
        durata = self.t_rel()
        ident = None
        resto = self.raw.riempiti / self.fs_acq
        if self.raw.riempiti:
            ident = "parz %ss" % wcpfile.numero_it(resto, 4)
        if self.in_pausa:
            voce = self.meta["pause"][-1]
            voce["fine_t_s"] = round(durata, 4)
            voce["fine_ora"] = _iso(_ora())
            voce["durata_s"] = round(durata - voce["inizio_t_s"], 3)
            voce["note"] = "registrazione fermata durante la pausa"
        self.raw.chiudi(ident)
        self.filt.chiudi(ident)
        if self.csv is not None:
            if self._marker_csv:
                self.csv.annotazione(durata, " | ".join(self._marker_csv))
                self._marker_csv = []
            self.csv.chiudi()
            self.meta["righe_csv"] = self.csv.righe_scritte
            if self.csv.righe_perse:
                self.meta["errori_scrittura"].append({"ora": _iso(_ora()), "errore": "%s: %d righe non scritte"
                                                      % (os.path.basename(self.percorso_csv), self.csv.righe_perse)})
        self.meta["fine"] = _iso(_ora())
        self.meta["durata_s"] = round(durata, 3)
        self.meta["durata_registrata_s"] = round(self.campioni_raw / self.fs_acq, 3)
        self.meta["record_grezzo"] = self.raw.nr_su_disco
        self.meta["record_filtrato"] = self.filt.nr_su_disco
        self.meta["chiusura_regolare"] = True
        if ident:
            self.meta["ultimo_record_parziale_s"] = round(resto, 3)
        for w in (self.raw, self.filt):
            if w.persi_memoria:
                self.meta["errori_scrittura"].append(
                    {"ora": _iso(_ora()), "errore": "%s: %d record non scritti (disco)" %
                     (os.path.basename(w.percorso), w.persi_memoria)})
        self.scrivi_json()

    def stato(self):
        return {"nome": self.nome_base, "durata_s": self.t_rel(),
                "record": self.numero_record(), "errori": self.errori(),
                "n_errori": self.n_errori()}
