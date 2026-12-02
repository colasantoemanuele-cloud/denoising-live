# -*- coding: utf-8 -*-
"""Versione 2026-12-02, finestra: scala Y e durata con i pulsanti e i tasti,
passato in memoria e "Torna al live", salva con nome, pausa, guida.
Solo sotto un display virtuale (xvfb-run con DLIVE_DISPLAY_VIRTUALE=1)."""
import io
import re
import os
import queue

import pytest

from conftest import RADICE, richiede_display_virtuale
from dlive import acquisizione, gui, wcpfile

from test_offset import _gira, finestra  # noqa: F401  (fixture)

pytestmark = richiede_display_virtuale


class SessioneFinta(object):
    """Solo quello che la finestra legge: il buffer del grafico."""

    def __init__(self, secondi=700.0):
        self.grafico = acquisizione.BufferGrafico(1000.0)
        blocco = [float(i % 100) for i in range(1000)]
        for _ in range(int(secondi)):
            self.grafico.aggiungi(blocco, blocco)
        self.in_corso = True
        self.reg = None
        self._reg_pendente = False
        self._ripresa_pendente = False
        self.messaggi = queue.Queue()
        self.cal = {"unita": "mV"}
        self.comandi = []

    def stato(self):
        return {"in_corso": True}

    def ferma(self):
        self.in_corso = False

    def pausa(self):
        self.comandi.append("pausa")

    def riprendi(self):
        self.comandi.append("riprendi")


def test_buffer_limitato_a_10_minuti():
    s = SessioneFinta(700.0)
    b = s.grafico
    assert b.contatore == 70000 and len(b.secchi) == b.secchi.maxlen
    assert b.secchi.maxlen * b.dt_secchio == pytest.approx(acquisizione.STORIA_S + 20.0, abs=0.2)
    primo = b.primo_disponibile()
    assert primo == b.contatore - len(b.secchi)
    assert b.intervallo(0, 100) == []                           # gia' uscito dalla memoria
    assert len(b.intervallo(primo - 50, primo + 50)) == 50      # tagliato al primo disponibile
    assert len(b.intervallo(b.contatore - 10, b.contatore + 10)) == 10


def test_zoom_e_spostamento_y_ai_limiti(finestra):  # noqa: F811
    app = finestra
    g = app.grafico
    app.scala_auto()
    assert app.var_auto.get() == "auto" and g.auto
    g.ymin, g.ymax = -100.0, 100.0
    app.zoom_y(2.0)
    assert (g.ymin, g.ymax) == (-50.0, 50.0) and not g.auto
    assert app.var_auto.get() == "fissa" and app.var_ymin.get() == "-50" and app.var_ymax.get() == "50"
    app.sposta_y(1)
    assert (g.ymin, g.ymax) == (-25.0, 75.0)
    for _ in range(60):
        app.zoom_y(2.0)
    assert g.ymax - g.ymin == pytest.approx(gui.SPAN_Y_MIN) and (g.ymin + g.ymax) / 2 == pytest.approx(25.0)
    for _ in range(80):
        app.zoom_y(0.5)
    assert g.ymax - g.ymin == pytest.approx(gui.SPAN_Y_MAX)
    for _ in range(100):
        app.sposta_y(1)
    assert (g.ymin + g.ymax) / 2 == pytest.approx(gui.CENTRO_Y_MAX)
    app.scala_auto()
    assert g.auto and app.var_auto.get() == "auto"


def test_durata_ai_limiti(finestra):  # noqa: F811
    app = finestra
    for _ in range(12):
        app.cambia_durata(-1)
    assert app._finestra_s() == 2.0 and app.var_durata.get() == "2 s"
    for _ in range(12):
        app.cambia_durata(1)
    assert app._finestra_s() == 600.0 and app.var_finestra.get() == "10 min"


def test_passato_e_torna_al_live(finestra):  # noqa: F811
    app = finestra
    app.sessione = SessioneFinta(700.0)
    app.var_finestra.set("30 s")
    app._cambia_finestra()
    buf = app.sessione.grafico
    n = app._n_secchi_finestra(buf)
    app.scorri(1)                                   # in diretta, avanti: nulla
    assert app.storico_fine is None
    app.scorri(-1)
    assert app.storico_fine == buf.contatore - n // 2
    assert app.btn_live.cget("text") == "Torna al live (Fine)" and app.grafico.t_destra is not None
    assert "PASSATO" in " ".join(app.canvas.itemcget(i, "text") for i in app.canvas.find_all()
                                 if app.canvas.type(i) == "text")
    for _ in range(200):                            # fino al dato piu' vecchio, non oltre
        app.scorri(-1)
    assert app.storico_fine == buf.primo_disponibile() + n
    assert len(app.grafico.colonne) >= app.grafico.n_colonne - 1
    # il passato resta fermo anche se arrivano dati nuovi (niente ridisegni)
    fine = app.storico_fine
    buf.aggiungi([1.0] * 1000, [1.0] * 1000)
    app._aggiorna()
    assert app.storico_fine >= fine
    app.torna_al_live()
    assert app.storico_fine is None and app.grafico.t_destra is None
    assert app.btn_live.cget("text") == "In diretta"
    # avanti fino in fondo = di nuovo in diretta
    app.scorri(-1)
    app.scorri(1)
    assert app.storico_fine is None
    app.sessione = None


def test_passato_con_poca_memoria(finestra):  # noqa: F811
    app = finestra
    app.sessione = SessioneFinta(5.0)                # 5 s in memoria, finestra di 30 s
    app.var_finestra.set("30 s")
    app._cambia_finestra()
    app.scorri(-1)
    assert app.storico_fine is None                  # niente passato da vedere
    app.sessione = None


def test_tasti(finestra):  # noqa: F811
    app = finestra
    app.sessione = SessioneFinta(700.0)
    app.var_finestra.set("30 s")
    app._cambia_finestra()
    r = app.root
    r.focus_force()
    app.canvas.focus_set()
    _gira(app, 0.1)

    def tasto(seq, w=None):
        (w or app.canvas).event_generate(seq)
        _gira(app, 0.05)
    tasto("<Left>")
    assert app.storico_fine is not None
    tasto("<End>")
    assert app.storico_fine is None
    g = app.grafico
    g.ymin, g.ymax = -100.0, 100.0
    tasto("<plus>")
    assert g.ymax - g.ymin == pytest.approx(100.0)
    tasto("<minus>")
    assert g.ymax - g.ymin == pytest.approx(200.0)
    tasto("<Up>")
    assert g.ymin == pytest.approx(-50.0)
    tasto("<a>")
    assert g.auto
    tasto("<Control-minus>")
    assert app._finestra_s() == 10.0
    tasto("<Control-plus>")
    assert app._finestra_s() == 30.0
    # in una casella di testo i tasti restano alla casella
    e = [w for w in app.barra.winfo_children() if w.winfo_class() == "TEntry"][0]
    e.focus_set()
    _gira(app, 0.05)
    tasto("<Left>", e)
    tasto("<plus>", e)
    assert app.storico_fine is None and g.auto
    app.sessione = None


def test_salva_con_nome_senza_sovrascrivere(finestra, tmp_path, monkeypatch):  # noqa: F811
    app = finestra
    d = tmp_path / "scelti"
    d.mkdir()
    (d / "esp_raw.wcp").write_bytes(b"x")
    risposte = {"file": [str(d / "esp_filt.wcp")], "sn": [True]}
    domande = []
    monkeypatch.setattr(gui.filedialog, "asksaveasfilename", lambda **k: risposte["file"].pop(0))
    monkeypatch.setattr(gui.messagebox, "askyesnocancel",
                        lambda *a, **k: (domande.append(a), risposte["sn"].pop(0))[1])
    assert app.salva_con_nome()
    assert app.nome_scelto == (str(d), "esp_2") and "esp_raw.wcp" in domande[0][1]
    assert "esp_2" in app.campi["file"].cget("text") and app.cfg["generale.cartella_dati"] == str(d)
    # No = scegliere un altro nome
    risposte.update(file=[str(d / "esp"), str(d / "nuovo")], sn=[False])
    assert app.salva_con_nome() and app.nome_scelto == (str(d), "nuovo")
    # Annulla = tutto com'era
    risposte.update(file=[str(d / "esp")], sn=[None])
    assert not app.salva_con_nome() and app.nome_scelto == (str(d), "nuovo")
    # nome non valido
    err = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: err.append(a))
    risposte.update(file=[str(d / "a?b"), ""])
    assert not app.salva_con_nome() and err
    # la registrazione successiva con lo stesso nome prende _2
    (d / "nuovo.csv").write_bytes(b"x")
    assert app._nome_prossimo() == (str(d), "nuovo_2", True)
    app.nome_automatico()
    assert app._nome_prossimo()[2] is False and "(auto)" in app.campi["file"].cget("text")
    assert os.path.getsize(str(d / "esp_raw.wcp")) == 1


def test_pulsante_pausa(finestra, monkeypatch):  # noqa: F811
    app = finestra
    info = []
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a, **k: info.append(a))
    app.pausa_riprendi()                                  # niente registrazione: avvisa
    assert info and str(app.btn_pausa.cget("state")) == "disabled"

    class Reg(object):
        in_pausa = False
    s = app.sessione = SessioneFinta(1.0)
    s.reg = Reg()
    app._aggiorna_pulsanti()
    assert app.btn_pausa.cget("text") == "Pausa (F3)" and str(app.btn_pausa.cget("state")) == "normal"
    app.pausa_riprendi()
    assert s.comandi == ["pausa"]
    s.reg.in_pausa = True
    app._aggiorna_pulsanti()
    assert app.btn_pausa.cget("text") == "Riprendi (F3)"
    app.root.event_generate("<F3>")
    _gira(app, 0.05)
    assert s.comandi == ["pausa", "riprendi"]
    app.sessione = None


def test_guida(finestra, monkeypatch):  # noqa: F811
    app = finestra
    app.cartella_programma = RADICE
    aperte = []
    monkeypatch.setattr(gui, "FinestraGuida", lambda *a: aperte.append(a))
    app.root.event_generate("<F1>")
    _gira(app, 0.05)
    assert aperte and aperte[0][1] == os.path.join(RADICE, "GUIDA_UTENTE.txt")
    f = gui.FinestraGuida.__init__                                  # quella vera
    monkeypatch.undo()
    g = gui.FinestraGuida(app.root, os.path.join(RADICE, "GUIDA_UTENTE.txt"), app.scala)
    assert g.testo.get("1.0", "1.end").startswith("GUIDA PER L'UTENTE")
    g.top.destroy()
    assert f


def test_guida_mancante(finestra, tmp_path, monkeypatch):  # noqa: F811
    app = finestra
    app.cartella_programma = str(tmp_path)
    err = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: err.append(a))
    app.apri_guida()
    assert err and "GUIDA_UTENTE.txt" in err[0][1]


def test_guadagno_dalla_finestra(finestra, monkeypatch):  # noqa: F811
    app = finestra
    err = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a, **k: err.append(a))
    assert app.var_guadagno.get() == "1,000"
    app.spin_guadagno.invoke("buttonup")
    assert app.cfg["calibrazione.guadagno"] == 1.001 and app.var_guadagno.get() == "1,001"
    app.var_guadagno.set("0,998")
    app.applica_guadagno()
    assert app.cfg["calibrazione.guadagno"] == 0.998
    for t in ("3", "boh", ""):
        app.var_guadagno.set(t)
        app.applica_guadagno()
    assert len(err) == 3 and app.cfg["calibrazione.guadagno"] == 0.998
    assert "guad. 0,998" in app.lbl_offset.cget("text")
    app.applica_calibrazione(1.002, -0.5)
    assert app.cfg["calibrazione.guadagno"] == 1.002 and app.cfg["calibrazione.offset_mv"] == -0.5


def test_finestra_sta_in_1024x768(finestra):  # noqa: F811
    """A 1024 x 768: barra in alto su al massimo 3 righe (2 con i font di
    questo PC, 3 con quelli piu' larghi di Debian 9), barra degli assi su una
    (anche con "Torna al live"), grafico alto."""
    app = finestra
    app.root.geometry("1024x700")
    _gira(app, 0.3)
    app.barra.disponi()
    app.barra_assi.disponi()
    _gira(app, 0.1)
    h_bottone = app.btn_anteprima.winfo_reqheight()
    assert app.barra.winfo_height() < 3.6 * h_bottone
    app.btn_live.config(text="Torna al live (Fine)")
    _gira(app, 0.1)
    app.barra_assi.disponi()
    _gira(app, 0.1)
    assert app.barra_assi.winfo_height() < 1.6 * app.btn_live.winfo_reqheight()
    assert app.canvas.winfo_height() > 350


# Ogni pulsante, casella e scritta della finestra (e dei dialoghi) che l'utente usa
COMANDI_FINESTRA = (
    # barra in alto
    "Avvia anteprima", "Avvia registrazione", "Pausa (F3)", "Riprendi (F3)", "Ferma",
    "Salva con nome... (Ctrl+S)", "Offset (mV)", "Applica", "Azzera offset", "Guadagno", "Calibra...",
    "Sorgente...", "Marker", "Aggiungi marker", "Guida (F1)",
    # barra sopra il grafico
    "Scala Y", "Auto (A)", "Durata", "- (Ctrl -)", "+ (Ctrl +)", "Passato", "Torna al live (Fine)",
    "PASSATO (non in diretta)",
    # pannello a destra
    "Filtrato attuale", "Grezzo attuale", "Filtro digitale", "Tipo", "Ordine", "Taglio (Hz)", "Notch (Hz)",
    "Filtro analogico LPF-8", "Taglio LPF-8 (Hz)", "Grafico", "Aggiornamento (Hz)", "automatica", "fissa",
    "min", "max", "Cartella dati...", "Nome automatico", "Dimensione",
    # barra di stato
    "fermo", "anteprima", "REGISTRAZIONE", "PAUSA", "Prossimo", "Persi", "Saturazioni", "LPF-8", "numpy",
    # dialoghi
    "Misura", "Annulla", "Punto", "Sfoglia...", "Digidata 1322A", "Simulazione",
)
# scritte composte nel codice (non letterali) e opzioni dei dialoghi, come le dice la guida
COMANDI_GUIDA = ("Filtro: ON (tasto F2)", "Impostazioni di WinWCP", "Bypass", "record", "canale",
                 "velocit", "coda costante", "sovracampiona", "rumore sintetico", "1, 2, 5, 10 Hz",
                 "▲ (↑)", "▼ (↓)", "◄ (←)", "► (→)")


def _guida_utente():
    md = io.open(os.path.join(RADICE, "GUIDA_UTENTE.md"), encoding="utf-8").read()
    return md, " ".join(md.replace("**", "").replace("`", "").split())


def test_guida_utente_parla_di_tutti_i_comandi():
    md, piano = _guida_utente()
    sorgenti = "".join(io.open(os.path.join(RADICE, n), encoding="utf-8").read()
                       for n in ("dlive/gui.py", "main.py"))
    for testo in COMANDI_FINESTRA:
        assert testo in sorgenti, "non e' (piu') nella finestra: " + testo
        assert testo in piano, testo
    for testo in COMANDI_GUIDA:
        assert testo in piano, testo
    for testo in ("_raw.wcp", "_filt.wcp", ".json", ".csv", "Excel", "Blocco note", "WinWCP 5.1.6",
                  "notch", "picco", "ritardo", "Raccogli risultati", "Diagnostica Digidata"):
        assert testo in piano, testo
    # tutte le scorciatoie, nell'elenco in fondo
    fondo = md.split("## 10. Scorciatoie")[1]
    for tasto in ("F1", "F2", "F3", "Ctrl+S", "**+**", "**-**", "↑", "↓", "**A**", "Ctrl +", "Ctrl -",
                  "←", "→", "Fine", "Invio"):
        assert tasto in fondo, tasto


def conta_guida_utente():
    txt = io.open(os.path.join(RADICE, "GUIDA_UTENTE.txt"), "rb").read().decode("ascii")
    return {"righe_txt": txt.count("\r\n"), "parole_txt": len(txt.split())}


def test_guida_utente_breve():
    """Breve ma completa: al massimo 150 righe e 1000 parole nel .txt (come le conta wc)."""
    c = conta_guida_utente()
    assert c["righe_txt"] <= 150 and c["parole_txt"] <= 1000, c
    txt = io.open(os.path.join(RADICE, "GUIDA_UTENTE.txt"), "rb").read()
    assert txt.count(b"\n") == txt.count(b"\r\n")
    md = _guida_utente()[0]
    titoli = re.findall(r"^## \d+\. (.+)$", md, re.M)
    assert titoli == ["Avvio", "Barra in alto", "Barra sopra il grafico", "Pannello a destra", "Barra di stato",
                      "Filtro, notch e picchi", "Offset, guadagno e calibrazione", "File prodotti",
                      "Problemi comuni", "Scorciatoie"], titoli
