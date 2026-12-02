# -*- coding: utf-8 -*-
"""Offset (correzione dello zero) e filtro ON/OFF a schermo."""
import array
import io
import json
import os
import time

import pytest

from conftest import richiede_display_virtuale
from dlive import config, conversione, filters, offset, registro, wcpfile
from dlive.acquisizione import Sessione
from dlive.devices.base import Blocco, Dispositivo

PAR = filters.ParametriFiltro("bessel", 4, 5.0, [50.0])
MV = conversione.unita_per_bit(10.0, 0.001)     # mV per conteggio come WinWCP 5.1.6 (0,306)


class Sorgente(Dispositivo):
    """Riproduce una lista di conteggi a 1000 Hz, piu' veloce possibile."""
    modalita = "simulazione"
    fs = 1000.0

    def __init__(self, dati, unita="mV", pausa=0.0, su_blocco=None):
        self.dati = array.array("h", dati)
        self.unita = unita
        self.pausa = pausa
        self.su_blocco = su_blocco
        self.pos = 0
        self._finito = False

    def apri(self):
        return self

    def chiudi(self):
        pass

    def avvia(self):
        pass

    def ferma(self):
        pass

    def descrizione(self):
        return "sorgente di prova"

    def info(self):
        return {"modalita": "simulazione"}

    def calibrazione(self):
        return {"yg": 0.001, "yz": 0.0, "unita": self.unita, "nome": "AI2", "ad": 10.0, "adcmax": 32677}

    def leggi(self, timeout=0.2):
        if self.pos >= len(self.dati):
            self._finito = True
            return None
        if self.pausa:
            time.sleep(self.pausa)
        if self.su_blocco is not None:
            self.su_blocco(self.pos)
        d = self.dati[self.pos:self.pos + 47]         # blocchi non multipli della decimazione
        b = Blocco(d, self.pos, 0, self.pos + len(d) >= len(self.dati))
        self.pos += len(d)
        self._finito = self.pos >= len(self.dati)
        return b


def _segnale(n=6000):
    return [int(300 * ((i // 1500) % 2)) + (i * 37) % 23 - 11 for i in range(n)]


def _registra(cartella, dati, mv=0.0, unita="mV", fine=None, par=PAR):
    dev = Sorgente(dati, unita, pausa=0.001 if fine else 0.0)
    s = Sessione(dev, par, {"cartella": cartella, "fs_salvataggio": 125.0, "durata_record_s": 60.0},
                 soglia_picchi_unita=0.0, offset_mv=mv)
    if fine:
        dev.su_blocco = lambda pos: fine(s, pos)
    s.comandi.put(("avvia_reg", None))
    s.avvia_anteprima()
    t0 = time.time()
    while s.in_corso and time.time() - t0 < 60:
        time.sleep(0.01)
    assert not s.in_corso
    reg = s.ultima_registrazione
    raw = wcpfile.leggi_wcp(reg.percorso_raw)
    filt = wcpfile.leggi_wcp(reg.percorso_filt)
    assert not raw.avvisi and not filt.avvisi
    r = [int(v) for rec in raw.records for v in rec.adc[0]][:reg.campioni_raw]
    f = [int(v) for rec in filt.records for v in rec.adc[0]][:reg.campioni_filt]
    with io.open(reg.percorso_json, encoding="utf-8") as fj:
        return s, r, f, json.load(fj), filt


def _offline(dati):
    """Filtrato atteso (float, alla frequenza di acquisizione) e campioni salvati."""
    return filters.Elaboratore(PAR, 1000.0, 8).elabora(list(dati))


# ------------------------------------------------------------------- calcolo
@pytest.mark.parametrize("testo,atteso", [("1,5", 1.5), ("1.5", 1.5), (" -3,2 ", -3.2), ("0", 0.0),
                                          ("+0,1", 0.1), ("200", 200.0), ("-200", -200.0), ("1,25", 1.25)])
def test_virgola_e_punto(testo, atteso):
    assert offset.leggi(testo) == atteso


@pytest.mark.parametrize("testo", ["", "abc", "1,2,3", "200,1", "-201", "nan", "inf"])
def test_testo_non_valido(testo):
    with pytest.raises(ValueError):
        offset.leggi(testo)


def test_testo_e_passo():
    assert [offset.testo(v) for v in (0.0, 1.5, -3.25, 200.0)] == ["0,0", "1,5", "-3,25", "200,0"]
    assert [offset.testo(v, True) for v in (0.0, 1.5, -1.5)] == ["0,0", "+1,5", "-1,5"]
    v = 0.0
    for _ in range(37):
        v = offset.passo(v, 1)
    assert v == 3.7                                 # nessun accumulo di errori
    for _ in range(37):
        v = offset.passo(v, -1)
    assert offset.testo(v) == "0,0"                 # mai "-0,0"
    assert offset.passo(200.0, 1) == 200.0 and offset.passo(-200.0, -1) == -200.0


def test_unita_e_conteggi():
    cal = {"yg": 0.001, "ad": 10.0, "adcmax": 32677, "unita": "mV"}
    assert offset.in_conteggi(10.0, cal) * MV == pytest.approx(10.0)
    cal["yg"] = 0.01                                # LPF-8 con guadagno 10
    assert offset.in_conteggi(10.0, cal) * MV / 10.0 == pytest.approx(10.0)
    assert offset.in_conteggi(10.0, dict(cal, unita="V", yg=1.0)) == pytest.approx(0.01 * 3267.8)
    assert offset.in_conteggi(10.0, dict(cal, unita="pA")) is None


def test_somma_int16_tronca_senza_overflow():
    out, n = offset.somma_int16([32767.0, 32700.0, -32768.0, 0.4], 0, 1, 100.0)
    assert out == [32767, 32767, -32668, 100] and n == 2
    out, n = offset.somma_int16([-32768.0, 32767.0], 0, 1, -0.6)
    assert out == [-32768, 32766] and n == 1
    assert array.array("h", out)                    # ci stanno davvero


# ------------------------------------------------------------------- catena
def test_offset_solo_nel_filtrato(cartella, percorso):
    dati = _segnale()
    s, r, f, meta, filt = _registra(cartella, dati, 12.3)
    assert r == dati                                # grezzo intatto
    y, _ = _offline(dati)
    atteso = [int(round(v + 12.3 / MV)) for v in y[::8]]
    assert f == atteso
    # schermo: grezzo e filtrato, in mV
    assert s.grafico.ultimo_grezzo == pytest.approx(dati[-1] * MV + 12.3)
    assert s.grafico.ultimo_filtrato == pytest.approx(y[-1] * MV + 12.3)
    o = meta["offset"]
    assert o["iniziale_mv"] == o["attuale_mv"] == 12.3 and o["campioni_troncati"] == 0
    assert "offset iniz. +12,3 mV" in filt.hdr["ID"]
    assert filt.hdr["YZ0"] == "0"


def test_offset_zero_identico_a_prima(cartella, percorso):
    dati = _segnale()
    s, r, f, meta, filt = _registra(cartella, dati, 0.0)
    y, dec = _offline(dati)
    assert r == dati and f == dec
    assert s.grafico.ultimo_filtrato == y[-1] * MV
    assert "offset" not in filt.hdr["ID"]


def test_mezzo_conteggio_non_si_perde(cartella):
    """0,1 mV vale un terzo di conteggio: sommato prima dell'arrotondamento
    sposta la media del filtrato della quantita' giusta (su una rampa, dove i
    valori non cadono sempre nello stesso punto tra due conteggi)."""
    dati = [i // 37 for i in range(24000)]
    _, _, f0, _, _ = _registra(cartella, dati, 0.0)
    _, _, f1, _, _ = _registra(cartella, dati, 0.1)
    diff = sum(b - a for a, b in zip(f0, f1)) / float(len(f0)) * MV
    assert diff == pytest.approx(0.1, abs=0.02)


def test_cambio_dal_vivo_nel_json_e_nel_log(cartella):
    dati = _segnale()
    stato = {"fatto": False}

    def a_meta(s, pos):
        if pos > 3000 and not stato["fatto"]:
            stato["fatto"] = True
            s.imposta_offset(-5.0)
    s, r, f, meta, _ = _registra(cartella, dati, 0.0, fine=a_meta)
    assert r == dati
    cambi = [c for c in meta["cambi_parametri"] if c["descrizione"] == "offset"]
    assert len(cambi) == 1 and cambi[0]["prima"] == {"offset_mv": 0.0}
    assert cambi[0]["dopo"] == {"offset_mv": -5.0} and cambi[0]["ora"] and meta["offset"]["attuale_mv"] == -5.0
    i = int(round(cambi[0]["t_s"] * 1000))
    k = (i + 7) // 8                                # primo campione salvato dopo il cambio
    y, dec = _offline(dati)
    assert f[:k] == dec[:k]
    assert f[k:] == [int(round(v - 5.0 / MV)) for v in y[::8]][k:]
    log = io.open(os.path.join(os.path.dirname(registro.__file__), "..", "log", "test.log"),
                  encoding="utf-8").read()
    assert "Cambio offset a t=" in log and "0,0 mV -> -5,0 mV" in log


def test_troncamento_segnalato(cartella):
    dati = [32650] * 3000
    s, r, f, meta, _ = _registra(cartella, dati, 200.0)
    assert r == dati
    assert f and set(f) == {32767}                  # nessun valore negativo da overflow
    assert meta["offset"]["campioni_troncati"] == len(f)
    avvisi = []
    while not s.messaggi.empty():
        avvisi.append(s.messaggi.get())
    assert any(t == "avviso" and "troncati" in x for t, x in avvisi)


def test_canale_non_in_mv_avvisa_e_non_applica(cartella):
    dati = _segnale(2000)
    s, r, f, meta, _ = _registra(cartella, dati, 10.0, unita="pA")
    assert r == dati and f == _offline(dati)[1]
    assert any("non applicato" in "%s" % (m[1],) for m in list(s.messaggi.queue))


# -------------------------------------------------------------------- config
def test_config_ini(tmp_path):
    p = str(tmp_path / "config.ini")
    c = config.carica_o_crea(p)
    assert c["calibrazione.offset_mv"] == 0.0
    c.imposta("calibrazione.offset_mv", -3.25)
    c.salva()
    assert b"offset_mv = -3,25\r\n" in io.open(p, "rb").read()
    assert config.carica_o_crea(p)["calibrazione.offset_mv"] == -3.25
    for t, v in ((u"1,5", 1.5), (u"1.5", 1.5)):
        with io.open(p, "w", encoding="utf-8") as f:
            f.write(u"[calibrazione]\noffset_mv = %s\n" % t)
        assert config.carica_o_crea(p)["calibrazione.offset_mv"] == v
    # config.ini di una versione precedente, senza la chiave
    with io.open(p, "w", encoding="utf-8") as f:
        f.write(u"[calibrazione]\nyg = 0,001\n")
    assert config.carica_o_crea(p)["calibrazione.offset_mv"] == 0.0
    c.imposta("calibrazione.offset_mv", 201.0)
    assert any("offset_mv" in e for e in c.controlla()[0])


def test_config_di_esempio():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.ini")
    assert b"offset_mv = 0\r\n" in io.open(p, "rb").read()


# ------------------------------------------------------------------------ GUI
@pytest.fixture
def finestra(tmp_path):
    import tkinter as tk
    from dlive import gui
    from dlive.scala import Scala
    cfg = config.carica_o_crea(str(tmp_path / "config.ini"), base=str(tmp_path))
    cfg.imposta("generale.cartella_dati", str(tmp_path / "dati"))
    cfg.imposta("grafico.aggiornamento_hz", 10.0)
    root = tk.Tk()
    errori = []
    root.report_callback_exception = lambda *a: errori.append(a)
    app = gui.FinestraPrincipale(root, cfg, "simulazione", str(tmp_path), None, Scala(root, "auto"))
    root.update()
    yield app
    if not app.chiusura:
        app.chiudi_senza_conferma()
    assert errori == []
    app = root = None
    import gc
    gc.collect()


def _gira(app, secondi):
    t0 = time.time()
    while time.time() - t0 < secondi:
        app.root.update()
        time.sleep(0.01)


@richiede_display_virtuale
def test_gui_offset_frecce_virgola_azzera(finestra, tmp_path, monkeypatch):
    from dlive import gui
    app = finestra
    err = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a: err.append(a))
    sp = app.spin_offset
    sp.invoke("buttonup")
    assert app.var_offset.get() == "0,1" and app.cfg["calibrazione.offset_mv"] == 0.1
    sp.invoke("buttondown")
    sp.invoke("buttondown")
    assert app.var_offset.get() == "-0,1"
    # testo digitato con la virgola, poi freccia su: parte dal valore scritto
    sp.delete(0, "end")
    sp.insert(0, "-3,2")
    app._ricorda_offset()                        # quello che fanno clic e tasti freccia
    sp.invoke("buttonup")
    assert app.cfg["calibrazione.offset_mv"] == -3.1
    for testo, v in (("1,5", 1.5), ("2.5", 2.5)):
        app.var_offset.set(testo)
        app.applica_offset()
        assert app.cfg["calibrazione.offset_mv"] == v
    for t in ("boh", "500", ""):
        app.var_offset.set(t)
        app.applica_offset()
        assert app.var_offset.get() == "2,5"
    assert len(err) == 3 and app.cfg["calibrazione.offset_mv"] == 2.5
    assert app.lbl_offset.cget("text") == "in uso: +2,5 mV, guad. 1,000"
    app.chiudi_senza_conferma()                  # il salvataggio rimandato non si perde
    assert config.carica_o_crea(str(tmp_path / "config.ini"))["calibrazione.offset_mv"] == 2.5


@richiede_display_virtuale
def test_gui_azzera_e_ricostruzione(finestra):
    app = finestra
    app.imposta_offset(7.0)
    app.commuta_filtro()
    app._ricostruisci_finestra()                 # cambio della dimensione: lo stato resta
    assert app.var_offset.get() == "7,0" and "OFF" in app.btn_filtro.cget("text")
    assert app.canvas.itemcget(app.grafico.id_filtrato, "state") == "hidden"
    app.azzera_offset()
    assert app.var_offset.get() == "0,0" and app.cfg["calibrazione.offset_mv"] == 0.0


@richiede_display_virtuale
def test_gui_toggle_non_altera_i_file(finestra, monkeypatch):
    """Filtro OFF/ON durante la registrazione: file identici, filtro mai
    riavviato, nessun ridisegno in piu', traccia pronta appena torna ON."""
    app = finestra
    dati = _segnale(5000)
    dev = Sorgente(dati, pausa=0.01)
    app.sorgente_sim = dev
    app.avvia_registrazione()
    _gira(app, 0.4)
    elab = app.sessione.elab
    disegni = []
    vero = app.grafico.disegna
    monkeypatch.setattr(app.grafico, "disegna", lambda: (disegni.append(1), vero()))
    app.root.focus_force()
    app.root.update()
    disegni[:] = []
    app.commuta_filtro()
    assert disegni == [] and not app.filtro_visibile
    c, g = app.canvas, app.grafico
    assert c.itemcget(g.id_filtrato, "state") == "hidden" and "OFF" in app.btn_filtro.cget("text")
    assert "F2" in app.btn_filtro.cget("text") and app.lbl_titolo_valore.cget("text") == "Grezzo attuale"
    _gira(app, 0.4)
    assert len(c.coords(g.id_filtrato)) > 4      # nascosta ma aggiornata
    prima = c.coords(g.id_filtrato)
    n = len(disegni)
    app.commuta_filtro()
    assert len(disegni) == n and c.itemcget(g.id_filtrato, "state") == "normal"
    assert c.coords(g.id_filtrato) == prima      # compare subito, senza transitori
    for _ in range(5):
        app.commuta_filtro()
        _gira(app, 0.05)
    s = app.sessione
    t0 = time.time()
    while s.in_corso and time.time() - t0 < 30:
        _gira(app, 0.05)
    assert s.elab is elab                        # mai ricreato
    reg = s.ultima_registrazione
    raw = wcpfile.leggi_wcp(reg.percorso_raw)
    filt = wcpfile.leggi_wcp(reg.percorso_filt)
    inizio = reg.campione_inizio
    assert [int(v) for rec in raw.records for v in rec.adc[0]][:reg.campioni_raw] == dati[inizio:]
    atteso = _offline(dati)[1][inizio // 8:]
    ottenuto = [int(v) for rec in filt.records for v in rec.adc[0]][:reg.campioni_filt]
    assert max(abs(a - b) for a, b in zip(ottenuto, atteso)) == 0 and len(ottenuto) == len(atteso)
    log = io.open(os.path.join(os.path.dirname(registro.__file__), "..", "log", "test.log"),
                  encoding="utf-8").read()
    assert "filtro a schermo OFF (" in log and "filtro a schermo ON (" in log


@richiede_display_virtuale
def test_gui_scala_del_solo_grezzo(finestra):
    g = finestra.grafico
    g.configura(10.0, 0.01)
    g.colonne = [[-50.0, 50.0, -1.0, 1.0] for _ in range(200)]
    g.colonne[10] = [-5000.0, 9000.0, -1.0, 1.0]        # picco isolato
    g.imposta_vista(False)
    g.ymin, g.ymax = -1000.0, 1000.0
    g._ultima_riduzione = 0.0
    g._scala_auto()
    assert -100 < g.ymin <= -50 and 50 <= g.ymax < 100
    g.imposta_vista(True)
    g._ultima_riduzione = 0.0
    g._scala_auto()
    assert g.ymax < 10
