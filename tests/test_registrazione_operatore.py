# -*- coding: utf-8 -*-
"""Versione 2026-12-02: guadagno e calibrazione a due punti, CSV "come lo vede
l'operatore", pausa e ripresa, salva con nome senza sovrascrivere."""
import csv
import io
import json
import os
import time
import warnings

import pytest

from dlive import config, csvoperatore, offset, wcpfile
from dlive.acquisizione import Sessione

from test_offset import MV, PAR, Sorgente, _offline, _segnale


def _registra(cartella, dati, azioni=None, csv=True, nome=None, sep=";", dec=",", **kw):
    """Registra 'dati' con la Sessione vera; azioni: {posizione: f(sessione)}
    eseguite una volta quando la sorgente arriva a quella posizione."""
    azioni = dict(azioni or {})
    dev = Sorgente(dati, pausa=0.002 if azioni else 0.0)
    cfg = {"cartella": cartella, "fs_salvataggio": 125.0, "durata_record_s": 60.0,
           "csv": {"separatore": sep, "decimale": dec} if csv else None, "versione": "prova"}
    s = Sessione(dev, PAR, cfg, soglia_picchi_unita=0.0, **kw)

    def su_blocco(pos):
        for p in sorted(azioni):
            if pos >= p:
                azioni.pop(p)(s)
    dev.su_blocco = su_blocco
    s.comandi.put(("avvia_reg", {"nome_base": nome, "cartella": None}))
    s.avvia_anteprima()
    t0 = time.time()
    while s.in_corso and time.time() - t0 < 60:
        time.sleep(0.01)
    assert not s.in_corso
    reg = s.ultima_registrazione
    raw = wcpfile.leggi_wcp(reg.percorso_raw)
    filt = wcpfile.leggi_wcp(reg.percorso_filt)
    assert not raw.avvisi and not filt.avvisi
    with io.open(reg.percorso_json, encoding="utf-8") as f:
        meta = json.load(f)
    return s, reg, raw, filt, meta


def _csv(percorso, sep=";", dec=","):
    with io.open(percorso, "rb") as f:
        b = f.read()
    assert b"\r\n" in b and b.count(b"\n") == b.count(b"\r\n")
    righe = b.decode("cp1252").split("\r\n")
    assert righe[-1] == ""
    intest = [r for r in righe if r.startswith("#")]
    corpo = list(csv.reader([r for r in righe[:-1] if not r.startswith("#")], delimiter=sep))
    colonne = corpo[0]
    dati = []
    for c in corpo[1:]:
        assert len(c) == len(colonne), c
        num = lambda x: float(x.replace(dec, ".")) if x else None
        dati.append({"t": num(c[0]), "mostrato": num(c[1]), "grezzo": num(c[2]), "filtrato": num(c[3]),
                     "filtro": c[4], "offset": num(c[5]), "guadagno": num(c[6]), "marker": c[7]})
    return intest, colonne, dati


# ------------------------------------------------------- guadagno e offset
def test_somma_int16_guadagno_uno_identico_a_prima():
    y = [0.4, -3.6, 100.5, 32760.2, -32766.9, 7.5]
    for conteggi in (0.0, 12.7, -40.2):
        assert offset.somma_int16(y, 1, 2, conteggi, 1.0, 37.0) == offset.somma_int16(y, 1, 2, conteggi)
    out, n = offset.somma_int16([100.0, -20.0], 0, 1, 0.0, 1.5, 10.0)
    assert out == [145, -35] and n == 0                    # (y - yz) x g + yz


def test_guadagno_uno_e_offset_zero_identici_a_prima(tmp_path):
    dati = _segnale()
    s, reg, raw, filt, meta = _registra(str(tmp_path), dati, csv=False, offset_mv=0.0, guadagno=1.0)
    y, dec = _offline(dati)
    assert [int(v) for rec in raw.records for v in rec.adc[0]][:reg.campioni_raw] == dati
    assert [int(v) for rec in filt.records for v in rec.adc[0]][:reg.campioni_filt] == dec
    assert s.grafico.ultimo_filtrato == y[-1] * MV
    assert "guad." not in filt.hdr["ID"] and "offset" not in filt.hdr["ID"]
    assert meta["guadagno"]["iniziale"] == 1.0


def test_guadagno_nel_filtrato_e_a_schermo_non_nel_grezzo(tmp_path):
    dati = _segnale()
    s, reg, raw, filt, meta = _registra(str(tmp_path), dati, csv=False, offset_mv=2.0, guadagno=1.5)
    y, _ = _offline(dati)
    assert [int(v) for rec in raw.records for v in rec.adc[0]][:reg.campioni_raw] == dati
    f = [int(v) for rec in filt.records for v in rec.adc[0]][:reg.campioni_filt]
    assert f == [int(round(v * 1.5 + 2.0 / MV)) for v in y[::8]]
    assert s.grafico.ultimo_filtrato == pytest.approx(y[-1] * MV * 1.5 + 2.0)
    assert "guad. iniz. 1,500" in filt.hdr["ID"]
    assert meta["guadagno"]["attuale"] == 1.5
    assert any("guadagno 1,500" in r for r in meta["scala_lettura"]["parametri"])


def test_cambio_guadagno_dal_vivo(tmp_path):
    dati = _segnale()
    s, reg, raw, filt, meta = _registra(str(tmp_path), dati,
                                        azioni={3000: lambda s: s.imposta_guadagno(1.01)})
    c = [x for x in meta["cambi_parametri"] if x["descrizione"] == "guadagno"]
    assert len(c) == 1 and c[0]["dopo"] == {"guadagno": 1.01}
    _, _, righe = _csv(reg.percorso_csv)
    i = [k for k, r in enumerate(righe) if "guadagno 1,010" in r["marker"]]
    assert len(i) == 1 and righe[i[0] - 1]["guadagno"] == 1.0 and righe[i[0]]["guadagno"] == 1.01


@pytest.mark.parametrize("n1,l1,n2,l2,g,off", [
    (0.0, 0.0, 100.0, 100.0, 1.0, 0.0),
    (12.0, 10.0, 122.0, 110.0, 1.1, 1.0),
    (-50.0, -48.0, 50.0, 52.0, 1.0, -2.0),
    (0.0, 1.0, 50.0, 51.25, 0.995, -0.995),
])
def test_due_punti_valori_noti(n1, l1, n2, l2, g, off):
    gg, oo = offset.due_punti(n1, l1, n2, l2)
    assert gg == pytest.approx(g, abs=5e-4) and oo == pytest.approx(off, abs=0.06)
    # con il risultato arrotondato i due punti tornano entro 0,1 mV
    assert l1 * gg + oo == pytest.approx(n1, abs=0.1) and l2 * gg + oo == pytest.approx(n2, abs=0.1)


@pytest.mark.parametrize("n1,l1,n2,l2,parola", [
    (0.0, 0.0, 10.0, 30.0, "valori veri"),          # veri troppo vicini
    (0.0, 0.0, 50.0, 5.0, "valori letti"),          # letti troppo vicini
    (0.0, 0.0, 100.0, 25.0, "guadagno"),            # guadagno 4
    (300.0, 0.0, 400.0, 100.0, "offset"),           # offset 300 mV
])
def test_due_punti_rifiutati(n1, l1, n2, l2, parola):
    with pytest.raises(ValueError) as e:
        offset.due_punti(n1, l1, n2, l2)
    assert parola in str(e.value)


def test_media_per_la_calibrazione(tmp_path):
    dati = [100] * 3000 + [200] * 3000
    s, reg, _, _, _ = _registra(str(tmp_path), dati, csv=False, offset_mv=5.0, guadagno=1.2,
                                azioni={3100: lambda s: s.misura_media(1.0)})
    # valore letto (senza guadagno e offset), media di 1 s di campioni a 200
    assert s.media_risultato == pytest.approx(200 * MV)


def test_config_guadagno(tmp_path):
    p = str(tmp_path / "config.ini")
    c = config.carica_o_crea(p)
    assert c["calibrazione.guadagno"] == 1.0
    c.imposta("calibrazione.guadagno", 1.002)
    c.salva()
    assert b"guadagno = 1,002\r\n" in io.open(p, "rb").read()
    assert config.carica_o_crea(p)["calibrazione.guadagno"] == 1.002
    c.imposta("calibrazione.guadagno", 2.5)
    assert any("guadagno" in e for e in c.controlla()[0])
    c.imposta("calibrazione.guadagno", 1.0)
    c.imposta("salvataggio.decimale_csv", "virgola")
    c.imposta("salvataggio.separatore_csv", "virgola")
    assert c.controlla()[0]


# ------------------------------------------------------------------- CSV
def test_csv_colonne_formato_e_tempi(tmp_path):
    dati = _segnale()
    s, reg, raw, filt, meta = _registra(str(tmp_path), dati, offset_mv=1.5)
    intest, col, righe = _csv(reg.percorso_csv)
    assert col == ["tempo_s", "mostrato_mV", "grezzo_mV", "filtrato_mV", "filtro", "offset_mV", "guadagno",
                   "marker"]
    testo = "\n".join(intest)
    for parola in ("versione;prova", os.path.basename(reg.percorso_raw), os.path.basename(reg.percorso_filt),
                   "1000 Hz", "125 Hz", "ritardo"):
        assert parola in testo
    assert len(righe) == reg.campioni_filt == meta["righe_csv"]
    y, dec = _offline(dati)
    for k, r in enumerate(righe):
        assert r["t"] == pytest.approx(k * 0.008, abs=1e-9)
        assert r["grezzo"] == pytest.approx(dati[8 * k] * MV + 1.5, abs=0.0006)       # stesso istante
        assert r["filtrato"] == pytest.approx(y[8 * k] * MV + 1.5, abs=0.0006)
        assert r["mostrato"] == r["filtrato"] and r["filtro"] == "ON"
        assert r["offset"] == 1.5 and r["guadagno"] == 1.0
    # il filtrato del CSV e' quello del file _filt (che e' arrotondato al conteggio)
    f = [int(v) for rec in filt.records for v in rec.adc[0]][:reg.campioni_filt]
    assert all(abs(r["filtrato"] - v * MV) <= 0.5 * MV + 1e-6 for r, v in zip(righe, f))


def test_csv_cambio_filtro_a_schermo_e_marker(tmp_path):
    dati = _segnale()
    s, reg, _, _, meta = _registra(str(tmp_path), dati, azioni={
        2000: lambda s: (s.marker("stimolo; A"), s.imposta_vista(False)),
        4000: lambda s: s.imposta_vista(True)})
    _, _, righe = _csv(reg.percorso_csv)
    off = [k for k, r in enumerate(righe) if "filtro OFF" in r["marker"]]
    on = [k for k, r in enumerate(righe) if "filtro ON" in r["marker"]]
    assert len(off) == 1 and len(on) == 1 and off[0] < on[0]
    assert "marker: stimolo; A" in righe[off[0]]["marker"]          # il ';' non rompe le colonne
    for k, r in enumerate(righe):
        spento = off[0] <= k < on[0]
        assert r["filtro"] == ("OFF" if spento else "ON")
        assert r["mostrato"] == (r["grezzo"] if spento else r["filtrato"])
    assert [c["dopo"] for c in meta["cambi_parametri"] if c["descrizione"] == "filtro_a_schermo"] == \
        [{"filtro": "OFF"}, {"filtro": "ON"}]


def test_csv_separatori_configurabili(tmp_path):
    s, reg, _, _, _ = _registra(str(tmp_path), _segnale(2000), sep=",", dec=".")
    _, col, righe = _csv(reg.percorso_csv, ",", ".")
    assert col[0] == "tempo_s" and len(righe) == reg.campioni_filt


def test_csv_scrittura_a_blocchi_e_valido_dopo_un_crash(tmp_path):
    p = str(tmp_path / "x.csv")
    w = csvoperatore.ScrittoreCSV(p, [("versione", "prova")])
    for k in range(10):
        w.riga(k * 0.008, 1.0, 2.0, 1.0, True, 0.0, 1.0)
    assert w.flush()
    w.riga(0.08, 1.0, 2.0, 1.0, True, 0.0, 1.0)      # non ancora scritta: "crash" qui
    _, _, righe = _csv(p)
    assert len(righe) == 10
    with pytest.raises((OSError, IOError)):
        csvoperatore.ScrittoreCSV(p, [])                 # mai sovrascrivere
    w.chiudi()
    assert len(_csv(p)[2]) == 11


def test_csv_disattivato(tmp_path):
    s, reg, _, _, meta = _registra(str(tmp_path), _segnale(2000), csv=False)
    assert reg.percorso_csv is None and meta["file_csv"] is None
    assert not [n for n in os.listdir(str(tmp_path)) if n.endswith(".csv")]


# ----------------------------------------------------------- pausa e ripresa
def test_pausa_e_ripresa_negli_stessi_file(tmp_path):
    dati = [(i * 7) % 1000 - 500 for i in range(9000)]
    s, reg, raw, filt, meta = _registra(str(tmp_path), dati, azioni={
        2500: lambda s: s.pausa(), 5000: lambda s: s.riprendi()})
    assert len(meta["pause"]) == 1
    p = meta["pause"][0]
    a = int(round(p["inizio_t_s"] * 1000))
    b = int(round(p["fine_t_s"] * 1000))
    assert 2500 <= a < b and b % 8 == 0 and p["riprende_dal_record"] == 2 and p["record_chiuso"] == 1
    # due record per file; nel primo i campioni fino alla pausa, poi l'ultimo valore ripetuto
    assert raw.nr == 2 and filt.nr == 2
    r1 = [int(v) for v in raw.records[0].adc[0]]
    assert r1[:a] == dati[:a] and set(r1[a:]) == {dati[a - 1]}
    r2 = [int(v) for v in raw.records[1].adc[0]]
    assert r2[:len(dati) - b] == dati[b:]                 # niente della pausa nei file
    assert raw.records[1].ident.startswith("parz")
    assert raw.records[0].ident.startswith("pausa")
    # tempo d'inizio del record (blocco di analisi) = istante vero della ripresa
    assert raw.records[1].tempo == pytest.approx(b / 1000.0, abs=1e-4)
    assert filt.records[1].tempo == raw.records[1].tempo
    assert reg.campioni_raw == a + len(dati) - b
    assert meta["durata_registrata_s"] == pytest.approx((a + len(dati) - b) / 1000.0, abs=1e-3)
    # filtrato: stessi istanti
    y, dec = _offline(dati)
    f2 = [int(v) for v in filt.records[1].adc[0]]
    assert f2[:(len(dati) - b) // 8] == dec[b // 8:b // 8 + (len(dati) - b) // 8]
    # CSV: riga di pausa, nessuna riga durante la pausa, ripresa annotata
    _, _, righe = _csv(reg.percorso_csv)
    k = [i for i, r in enumerate(righe) if "PAUSA" in r["marker"]][0]
    assert righe[k]["mostrato"] is None and righe[k]["t"] == pytest.approx(a / 1000.0)
    assert "RIPRESA" in righe[k + 1]["marker"] and righe[k + 1]["t"] == pytest.approx(b / 1000.0)
    assert all(not (a / 1000.0 <= r["t"] < b / 1000.0) for r in righe if r["mostrato"] is not None)
    # leggibili anche con neo
    neo = pytest.importorskip("neo")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for p_ in (reg.percorso_raw, reg.percorso_filt):
            assert len(neo.io.WinWcpIO(p_).read_block().segments) == 2


def test_ferma_durante_la_pausa(tmp_path):
    dati = _segnale(5000)
    s, reg, raw, filt, meta = _registra(str(tmp_path), dati, azioni={2000: lambda s: s.pausa()})
    assert raw.nr == 1 and meta["chiusura_regolare"]
    assert meta["pause"][0]["fine_t_s"] is not None and "fermata" in meta["pause"][0]["note"]


def test_pausa_su_record_vuoto_e_doppia(tmp_path):
    w = wcpfile.ScrittoreWCP(str(tmp_path / "a.wcp"), 0.001, 256, [{"nome": "A", "unita": "mV"}])
    assert not w.chiudi_record_parziale("x")              # vuoto: niente
    w.aggiungi([1, 2, 3])
    assert w.chiudi_record_parziale("pausa")
    w.imposta_inizio_record(10.0)
    w.aggiungi([4] * 300)
    w.chiudi()
    f = wcpfile.leggi_wcp(str(tmp_path / "a.wcp"))
    assert f.nr == 3 and [r.tempo for r in f.records] == pytest.approx([0.0, 10.0, 10.256])
    assert list(f.records[0].adc[0])[:4] == [1, 2, 3, 3] and f.records[0].ident == "pausa"


def test_senza_pause_tempi_dei_record_come_prima(tmp_path):
    w = wcpfile.ScrittoreWCP(str(tmp_path / "b.wcp"), 0.001, 256, [{"nome": "A", "unita": "mV"}])
    w.aggiungi([5] * 1000)
    w.chiudi()
    f = wcpfile.leggi_wcp(str(tmp_path / "b.wcp"))
    assert [r.tempo for r in f.records] == pytest.approx([0.0, 0.256, 0.512, 0.768])


# --------------------------------------------------------------- nomi scelti
@pytest.mark.parametrize("scritto,atteso", [
    ("esp1", "esp1"), ("esp1_raw.wcp", "esp1"), ("esp1_filt.wcp", "esp1"), ("/a/b/esp1.csv", "esp1"),
    ("esp1.json", "esp1"), (" prova 2 ", "prova 2"), ("x?y", ""), ("a:b", ""), ("con", ""), (".csv", ""),
    ("", "")])
def test_pulisci_nome_scelto(scritto, atteso):
    assert wcpfile.pulisci_nome_scelto(scritto) == atteso


def test_nome_scelto_mai_sovrascritto(tmp_path):
    d = str(tmp_path)
    assert wcpfile.nome_libero(d, "esp") == "esp"
    s, reg, _, _, meta = _registra(d, _segnale(2000), nome="esp")
    assert reg.nome_base == "esp" and meta["nome_scelto"] is True
    assert sorted(os.listdir(d)) == ["esp.csv", "esp.json", "esp_filt.wcp", "esp_raw.wcp"]
    assert wcpfile.nome_libero(d, "esp") == "esp_2"
    # anche un solo file con quel nome basta (qui solo il CSV)
    io.open(os.path.join(d, "altro.csv"), "w").close()
    assert wcpfile.nome_libero(d, "altro") == "altro_2"
    # se comunque si prova a riusare il nome: non parte e i file restano intatti
    prima = dict((n, io.open(os.path.join(d, n), "rb").read()) for n in os.listdir(d))
    dev = Sorgente(_segnale(2000))
    s2 = Sessione(dev, PAR, {"cartella": d, "fs_salvataggio": 125.0, "durata_record_s": 60.0,
                             "csv": {"separatore": ";", "decimale": ","}})
    s2.comandi.put(("avvia_reg", {"nome_base": "esp"}))
    s2.avvia_anteprima()
    t0 = time.time()
    while s2.in_corso and time.time() - t0 < 30:
        time.sleep(0.01)
    assert s2.ultima_registrazione is None
    assert dict((n, io.open(os.path.join(d, n), "rb").read()) for n in prima) == prima


def test_nome_automatico_salta_anche_i_csv(tmp_path):
    import datetime
    oggi = datetime.date(2026, 12, 2)
    io.open(str(tmp_path / "261202_001.csv"), "w").close()
    assert wcpfile.nome_base_libero(str(tmp_path), oggi) == "261202_002"
