# -*- coding: utf-8 -*-
"""Cartella d'installazione senza chiavetta: script .bat, verifica_pacchetto,
guida per il laboratorio, a capo di Windows.

Gli script .bat si provano anche davvero, con il cmd di Wine, se c'e'
l'immagine Docker dlive-wine:pronto (README, "Test"); altrimenti quella
parte si salta.
"""
import glob
import io
import os
import re
import shutil
import subprocess
import sys

import pytest

from conftest import RADICE

sys.path.insert(0, os.path.join(RADICE, "strumenti"))
import genera_guida_txt  # noqa: E402
import genera_verifica_pacchetto as GV  # noqa: E402
from dlive import pacchetto  # noqa: E402

BAT = ["prepara.bat", "installa.bat", "disinstalla.bat", "diagnostica.bat", "verifica_pacchetto.bat",
       "avvia.bat", "avvia_simulazione.bat", "raccogli_risultati.bat"]
GUIDE = ["GUIDA_RAPIDA", "GUIDA_COMPLETA", "GUIDA_UTENTE"]


def _leggi(nome):
    with io.open(os.path.join(RADICE, nome), "rb") as f:
        return f.read()


# ---------------------------------------------------------------- a capo e codifica
def test_file_windows_crlf_e_ascii():
    voci = GV.file_windows(RADICE)
    nomi = [os.path.basename(p) for p in voci]
    for n in BAT + ["crea_collegamenti.vbs", "GUIDA_RAPIDA.txt", "GUIDA_COMPLETA.txt", "comandi_da_incollare.txt"]:
        assert n in nomi, n
    for p in voci:
        b = open(p, "rb").read()
        b.decode("ascii")
        assert b.count(b"\n") == b.count(b"\r\n") > 0, p
        assert b.endswith(b"\r\n"), p


def test_gitattributes_vieta_le_conversioni():
    righe = [r.strip() for r in _leggi(".gitattributes").decode("ascii").splitlines()]
    for r in ("* -text", "*.bat -text", "*.txt -text", "*.vbs -text"):
        assert r in righe, r


# ---------------------------------------------------------------- elenco e file scaricati
def test_elenco_di_verifica_pacchetto_aggiornato():
    attuale = _leggi("verifica_pacchetto.bat").decode("ascii")
    assert attuale == GV.testo_aggiornato(RADICE), \
        "lanciare python strumenti/genera_verifica_pacchetto.py"
    voci = dict(pacchetto.elenco_programma(RADICE))
    assert "dlive/gui.py" in voci and "dlive/devices/digidata.py" in voci and "dlive/pacchetto.py" in voci
    assert voci["config.ini"] is None and voci["main.py"] == os.path.getsize(os.path.join(RADICE, "main.py"))


def test_installa_copia_solo_file_controllati():
    t = _leggi("installa.bat").decode("ascii")
    m = re.search(r"for %%f in \(([^)]*)\) do call :copia ", t)
    copiati = m.group(1).split()
    voci = dict(pacchetto.elenco_programma(RADICE))
    for f in copiati + ["config.ini", "crea_collegamenti.vbs", "verifica_pacchetto.bat"]:
        assert os.path.isfile(os.path.join(RADICE, f)), f
        assert f in voci or f == "verifica_pacchetto.bat", f
    for f in ("raccogli_risultati.bat", "GUIDA_RAPIDA.txt", "GUIDA_COMPLETA.txt"):
        assert f in copiati, f
    assert "cartella_installazione.txt" in t
    # disinstalla toglie gli stessi file (e l'icona Raccogli risultati con gli altri collegamenti)
    d = _leggi("disinstalla.bat").decode("ascii")
    for f in copiati + ["cartella_installazione.txt", "python_percorso.txt"]:
        assert f in d, f
    v = _leggi("crea_collegamenti.vbs").decode("ascii")
    assert '"Raccogli risultati", "raccogli_risultati.bat"' in v


def test_file_scaricati_coerenti_ovunque():
    bat = _leggi("verifica_pacchetto.bat").decode("ascii")
    installa = _leggi("installa.bat").decode("ascii")
    guida = _leggi("GUIDA_COMPLETA.md").decode("utf-8")
    prepara = _leggi("prepara.bat").decode("ascii")
    for nome, dim, h, url, pagina in pacchetto.SCARICAMENTI:
        assert nome in prepara and url in prepara and str(dim) in prepara
        assert 'call :scaricato "%s" %d %s "%s"' % (nome, dim, h, url) in bat
        assert nome in installa
        assert nome in guida and url in guida and pagina in guida
        assert "{:,}".format(dim).replace(",", ".") in guida
    assert pacchetto.MSI == "python-3.4.4.msi" and pacchetto.WHEEL.startswith("numpy-1.15.")
    assert "cp34" in pacchetto.WHEEL and "win32" in pacchetto.WHEEL


def test_niente_piu_chiavetta_dll_ne_winaspi_distribuiti():
    for nome in BAT:
        t = _leggi(nome).decode("ascii").lower()
        for vecchio in ("pacchetti\\", "programma\\", "aspiinst", "pip-19", "verifica_hash", "hash_sha256",
                        "dll\\winaspi", "dll\\pclamp"):
            assert vecchio not in t, (nome, vecchio)
    t = _leggi("installa.bat").decode("ascii")
    assert "AxoScope" in t and "p. 21" in t and "WinASPI" in t
    assert "AxDD132x.dll" in t and "Axoutils32.dll" in t


@pytest.mark.parametrize("nome", BAT)
def test_etichette_dei_bat_esistono(nome):
    t = _leggi(nome).decode("ascii")
    etichette = set(m.lower() for m in re.findall(r"^:(\w+)", t, re.M))
    usate = set(m.lower() for m in re.findall(r"\b(?:goto|call)\s+:?(\w+)", t, re.I))
    usate -= {"eof"}
    usate = set(u for u in usate if re.search(r"(?:goto\s+:?|call\s+:)" + u + r"\b", t, re.I))
    mancanti = usate - etichette
    assert not mancanti, mancanti


@pytest.mark.parametrize("nome", BAT)
def test_parentesi_nei_blocchi(nome):
    """Dentro un blocco ( ... ) una ')' non protetta da ^ chiude il blocco:
    le righe echo dentro i blocchi non devono contenere parentesi nude."""
    livello = 0
    for n, riga in enumerate(_leggi(nome).decode("ascii").splitlines(), 1):
        r = riga.strip()
        if r.lower().startswith("rem") or r.startswith("::"):
            continue
        senza_escape = r.replace("^(", "").replace("^)", "")
        senza_virgolette = re.sub(r'"[^"]*"', '""', senza_escape)
        if livello > 0 and re.match(r"echo\b", senza_virgolette, re.I):
            assert "(" not in senza_virgolette and ")" not in senza_virgolette, (nome, n, riga)
            continue
        livello += senza_virgolette.count("(") - senza_virgolette.count(")")
        assert livello >= 0, (nome, n, riga)
    assert livello == 0, nome


# ---------------------------------------------------------------- dlive.pacchetto
def _cartella_finta(tmp_path, giusti=True):
    c = tmp_path / "pacchetto"
    c.mkdir()
    shutil.copy(os.path.join(RADICE, "verifica_pacchetto.bat"), str(c))
    for rel, dim in pacchetto.elenco_programma(RADICE):
        p = c.joinpath(*rel.split("/"))
        if not p.parent.exists():
            p.parent.mkdir(parents=True)
        p.write_bytes(b"x" * (3 if dim is None else dim))
    for nome, dim, *_ in pacchetto.SCARICAMENTI:
        (c / nome).write_bytes(b"\0" * (dim if giusti else 10))
    return c


def test_pacchetto_completo_senza_hash(tmp_path):
    c = _cartella_finta(tmp_path)
    ok, problemi = pacchetto.verifica(str(c), con_hash=False)
    assert not problemi and any("file del programma" in r for r in ok)


def test_pacchetto_hash_sbagliato(tmp_path):
    c = _cartella_finta(tmp_path)
    ok, problemi = pacchetto.verifica(str(c), con_hash=True)
    assert len(problemi) == 2 and all(p.startswith("SHA-256 ERRATO") for p in problemi)
    assert all("scaricarlo di nuovo da https://" in p for p in problemi)


def test_pacchetto_mancanti_e_dimensioni(tmp_path, capsys):
    c = _cartella_finta(tmp_path, giusti=False)
    os.remove(str(c / "dlive" / "gui.py"))
    os.remove(str(c / pacchetto.WHEEL))
    with open(str(c / "main.py"), "ab") as f:
        f.write(b"\r\n")
    ok, problemi = pacchetto.verifica(str(c))
    testo = "\n".join(problemi)
    assert "DIMENSIONE ERRATA python-3.4.4.msi: 10 byte" in testo
    assert "MANCA %s: scaricarlo da https://files.pythonhosted.org" % pacchetto.WHEEL in testo
    assert "MANCA dlive/gui.py" in testo and "DIMENSIONE ERRATA main.py" in testo
    assert pacchetto.main(["--cartella", str(c)]) == 1
    assert "problemi" in capsys.readouterr().out


def _cartella_file_veri():
    """Cartella con python-3.4.4.msi e la wheel veri (strumenti/prepara_pacchetto.py), o None."""
    for cartella in (RADICE, os.path.join(RADICE, "chiavetta", "pacchetti")):
        if all(os.path.isfile(os.path.join(cartella, n)) for n, *_ in pacchetto.SCARICAMENTI):
            return cartella
    return None


def test_pacchetto_veri_se_presenti():
    """Con i file veri (scaricati con strumenti/prepara_pacchetto.py) lo SHA-256 torna."""
    cartella = _cartella_file_veri()
    if cartella is None:
        pytest.skip("python-3.4.4.msi e la wheel di numpy non sono stati scaricati qui")
    for nome, dim, h, *_ in pacchetto.SCARICAMENTI:
        p = os.path.join(cartella, nome)
        assert os.path.getsize(p) == dim and pacchetto.sha256(p) == h


# ---------------------------------------------------------------- guide
SORGENTI = BAT + ["crea_collegamenti.vbs", "main.py", "diagnostica_digidata.py", "dlive/gui.py",
                  "dlive/acquisizione.py", "dlive/devices/digidata.py", "dlive/sysinfo.py", "dlive/recorder.py"]


def _sorgenti():
    return "\n".join(_leggi(n).decode("utf-8", "replace") for n in SORGENTI)


@pytest.mark.parametrize("nome", GUIDE)
def test_guide_txt_aggiornate_e_leggibili(nome):
    with io.open(os.path.join(RADICE, nome + ".md"), encoding="utf-8") as f:
        atteso = genera_guida_txt.converti(f.read())
    assert _leggi(nome + ".txt").decode("ascii") == atteso, "lanciare python strumenti/genera_guida_txt.py"
    for riga in atteso.split("\r\n"):
        assert len(riga) <= 78 or "://" in riga, riga


def conta_guida_rapida():
    md = _leggi("GUIDA_RAPIDA.md").decode("utf-8")
    txt = _leggi("GUIDA_RAPIDA.txt").decode("ascii")
    return {"righe_md": len(md.splitlines()), "righe_txt": txt.count("\r\n"), "parole": len(md.split())}


def test_guida_rapida_una_pagina_senza_parole_tecniche():
    c = conta_guida_rapida()
    assert c["righe_md"] <= 45 and c["righe_txt"] <= 53 and c["parole"] <= 380, c
    g = _leggi("GUIDA_RAPIDA.md").decode("utf-8")
    for vietata in ("DLL", "SHA", "config.ini", "canale", "codifica", "WinASPI", "Python", "numpy"):
        assert vietata.lower() not in g.lower(), vietata
    passi = re.findall(r"^(\d+)\. ", g, re.M)
    assert passi == [str(i) for i in range(1, 13)], passi
    assert "github.com/colasantoemanuele-cloud/denoising-live" in g
    fondo = g.split("## Se qualcosa va storto")[1]
    assert "Raccogli risultati" in fondo and "raccogli_risultati.bat" in fondo and "GUIDA_COMPLETA" in fondo


def test_guida_rapida_scritte_vere():
    """Ogni scritta tra `...` della guida rapida esiste davvero (script o finestra),
    ogni nome in grassetto e' un pulsante, un'icona o uno script veri."""
    g = _leggi("GUIDA_RAPIDA.md").decode("utf-8")
    src = _sorgenti()
    for t in re.findall(r"`([^`]+)`", g):
        if t.endswith((".bat", ".wcp")) or t.startswith("C:\\") or t in ("S", "prova"):
            continue
        t = t.replace("...", "").replace("risultati_prova_", "%NOME%")     # nome con data e ora
        assert t in src, t
    for b in re.findall(r"\*\*([^*]+)\*\*", g):
        if b in ("Code", "Download ZIP", "Estrai tutto", "Ulteriori informazioni", "Esegui comunque"):
            continue                                   # pulsanti di GitHub e di Windows
        if b.endswith(".bat"):
            assert os.path.isfile(os.path.join(RADICE, b)), b
            continue
        b = {"Marker": "Marker:"}.get(b, b)
        assert b in src, b
    for s_ in re.findall(r"\b(\w+\.bat)\b", g):
        assert os.path.isfile(os.path.join(RADICE, s_)), s_


def test_guida_completa_coincide_con_script_e_finestra():
    guida = _leggi("GUIDA_COMPLETA.md").decode("utf-8")
    sorgenti = _sorgenti()
    for s_ in set(re.findall(r"\b(\w+\.bat)\b", guida)):
        assert os.path.isfile(os.path.join(RADICE, s_)), s_
    citati = [
        "Avvia anteprima", "Avvia registrazione", "Ferma", "Aggiungi marker", "Marker:",
        "Aggiornamento (Hz)", "Taglio LPF-8 (Hz)", "Applica", "Filtrato attuale", "Grafico",
        "Offset (mV)", "Scala Y", "fissa:", "Filtro: %s  (tasto F2)",
        "denoising_live (Digidata)", "Diagnostica Digidata", "Raccogli risultati",
        "denoising_live - %s", "DIGIDATA 1322A", "Persi: %d", "REGISTRAZIONE", "anteprima",
        "Impostazioni di WinWCP", "Scheda occupata", "Driver Digidata", "Campioni persi",
        "Nessun Digidata trovato", "e' gia' in uso da", "Fermare la registrazione in corso?",
        "TUTTO A POSTO: copia questa cartella sulla chiavetta", "Download non riuscito",
        "C'e' un problema nella cartella", "NON TROVO I FILE DEL PROGRAMMA", "MANCA ", "DIMENSIONE ERRATA",
        "SHA-256 ERRATO", "INSTALLAZIONE COMPLETATA.", "INSTALLAZIONE COMPLETATA, MA CI SONO",
        "INSTALLAZIONE INTERROTTA", "AxDD132x.dll: presente", "Axoutils32.dll: presente", "WinASPI: presente",
        'WinWCP: "%WCPDIR%"', "WinWCP non trovato", "manca AxDD132x.dll", "manca Axoutils32.dll",
        "WinASPI non installato", "numpy non funziona su questo PC", "Python 3.4 non trovato", "WinWCP e' aperto",
        "ESITO: nessun errore. Si puo' passare all'anteprima ^(avvia.bat^).", "ESITO: ci sono errori",
        "Nessun errore: si puo' passare all'anteprima (avvia.bat).", "RIEPILOGO", "WinASPI funziona",
        "Digidata trovato con", "ricevuti %d campioni su %d attesi", "WinASPI non funziona",
        "nessuna AxDD132x.dll trovata", "nessuna copia caricabile", "Digidata non trovato",
        "installa_log.txt", "python_msi_log.txt", "rilevamento_pc.txt", "report_diagnostica.txt", "elenco.txt",
        "dati_registrati", "Python puro", "M:", "_raw", "_filt", ".json", "config.ini.bak",
        "segnale trovato sull'ingresso AI", "config.ini usa AI", "nessun ingresso con segnale",
        "segnale su piu' ingressi", "canale_ingresso", "PASSO %s", "Vuoi usarlo? (S/N)",
        "Il segnale arriva sull'ingresso AI%d. Vuoi usarlo? (S/N)",
        "config.ini aggiornato: ora il programma usa l'ingresso AI%d", "risultati_prova_",
        "Copia sulla chiavetta la cartella %NOME% %DOVE%.", "set DOVE=dal Desktop",
    ]
    for c in citati:
        assert c in sorgenti or c in _leggi("config.ini").decode("utf-8"), c
    for c in ("Avvia anteprima", "Avvia registrazione", "Aggiungi marker", "Aggiornamento (Hz)",
              "TUTTO A POSTO: copia questa cartella sulla chiavetta", "INSTALLAZIONE COMPLETATA.",
              "ESITO: nessun errore. Si puo' passare all'anteprima (avvia.bat).",
              "Nessun errore: si puo' passare all'anteprima (avvia.bat).", "report_diagnostica.txt",
              "denoising_live (Digidata)", "Diagnostica Digidata", "Raccogli risultati", "prepara.bat",
              "installa.bat", "raccogli_risultati.bat", "Il segnale arriva sull'ingresso AI4. Vuoi usarlo? (S/N)",
              "config.ini aggiornato: ora il programma usa l'ingresso AI4", "Copia sulla chiavetta la cartella",
              "GUIDA_RAPIDA.md"):
        assert c in guida, c
    assert "avviato una volta in laboratorio con il Digidata vero" in guida
    assert "è ancora da" in guida and "mai stato provato" not in guida
    # ripiego a mano con il Blocco note, B0 prima di B1, B7b prima di B8
    for c in ("canale_ingresso = 4", "**File → Salva**", "**B0.", "**B7b.", "**A3b."):
        assert c in guida, c
    assert guida.index("**B0.") < guida.index("**B1.") and guida.index("**B7b.") < guida.index("**B8.")


def test_readme_rimanda_alle_guide():
    r = _leggi("README.md").decode("utf-8")
    prima = [x for x in r.splitlines() if x.strip()][1]
    assert prima.startswith("> **Sei in laboratorio? Leggi solo questa: [GUIDA_RAPIDA.md](GUIDA_RAPIDA.md)**"), prima
    assert "GUIDA_COMPLETA.md" in r.split("\n## ")[0] and "GUIDA_LABORATORIO" not in r
    assert "avviato una volta in laboratorio con il Digidata vero" in r


# ---------------------------------------------------------------- prova vera con Wine
IMMAGINE_WINE = os.environ.get("DLIVE_WINE_IMMAGINE", "dlive-wine:pronto")


def _wine_disponibile():
    if not shutil.which("docker"):
        return False
    try:
        return subprocess.call(["docker", "image", "inspect", IMMAGINE_WINE], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=30) == 0
    except Exception:
        return False


richiede_wine = pytest.mark.skipif(not _wine_disponibile(),
                                   reason="serve Docker con l'immagine %s (cmd di Wine)" % IMMAGINE_WINE)


def _esegui_bat(cartella, bat, *argomenti):
    """Esegue un .bat con il cmd di Wine (premendo Invio alle pause); (codice, testo)."""
    # DLIVE_FINESTRA=1: niente rilancio dentro cmd /k, cosi' il codice d'uscita e' quello dello script
    cmd = ["docker", "run", "--rm", "-i", "-e", "DLIVE_FINESTRA=1", "-v", "%s:/w" % cartella, "-w", "/w", IMMAGINE_WINE,
           "bash", "-c", '/usr/lib/wine/wine64 cmd /c "$@" 2>/dev/null; echo "@@codice=$?"', "-", bat] + \
        list(argomenti)
    out = subprocess.run(cmd, input=b"\r\n" * 5, stdout=subprocess.PIPE, timeout=120).stdout
    t = out.decode("ascii", "replace").replace("\r", "")
    m = re.search(r"@@codice=(\d+)", t)
    return int(m.group(1)), t


@pytest.fixture
def cartella_reale(tmp_path):
    """Copia della cartella del progetto con i file del programma veri e i
    due file scaricati finti (dimensione giusta)."""
    c = tmp_path / "cartella con spazi"
    c.mkdir()
    for rel, _ in pacchetto.elenco_programma(RADICE):
        dst = c.joinpath(*rel.split("/"))
        if not dst.parent.exists():
            dst.parent.mkdir(parents=True)
        shutil.copy(os.path.join(RADICE, *rel.split("/")), str(dst))
    shutil.copy(os.path.join(RADICE, "verifica_pacchetto.bat"), str(c))
    for nome, dim, *_ in pacchetto.SCARICAMENTI:
        (c / nome).write_bytes(b"\0" * dim)
    # il certutil di Wine calcola lo SHA-256 vero: per i file finti se ne mette uno
    # simulato (nella cartella corrente ha la precedenza) che risponde con l'hash atteso
    righe = ["@echo off", "echo Hash SHA256 di %2:"]
    righe += ['if "%%~2"=="%s" echo %s' % (n, h) for n, _, h, *_ in pacchetto.SCARICAMENTI]
    righe.append("echo CertUtil: Esecuzione comando -hashfile riuscita.")
    (c / "certutil.bat").write_bytes(("\r\n".join(righe) + "\r\n").encode("ascii"))
    return c


@richiede_wine
def test_wine_verifica_pacchetto_tutto_a_posto(cartella_reale):
    codice, t = _esegui_bat(str(cartella_reale), "verifica_pacchetto.bat")
    assert codice == 0, t
    assert "TUTTO A POSTO: la cartella e' completa." in t and "tutti con la dimensione giusta" in t
    assert "ok python-3.4.4.msi  24932352 byte, SHA-256 verificato" in t


@richiede_wine
def test_wine_verifica_pacchetto_con_certutil_e_file_veri(cartella_reale):
    veri = _cartella_file_veri()
    if veri is None:
        pytest.skip("python-3.4.4.msi e la wheel di numpy non sono stati scaricati qui")
    os.remove(str(cartella_reale / "certutil.bat"))
    for nome, *_ in pacchetto.SCARICAMENTI:
        shutil.copy(os.path.join(veri, nome), str(cartella_reale))
    codice, t = _esegui_bat(str(cartella_reale), "verifica_pacchetto.bat")
    # il certutil di Wine non stampa l'hash: allora non si giudica (mai "SHA-256 ERRATO")
    assert codice == 0 and "SHA-256 ERRATO" not in t, t
    assert "ok python-3.4.4.msi  24932352 byte" in t


@richiede_wine
def test_wine_verifica_pacchetto_certutil_muto(cartella_reale):
    (cartella_reale / "certutil.bat").write_bytes(b"@echo off\r\necho CertUtil: errore strano\r\n")
    codice, t = _esegui_bat(str(cartella_reale), "verifica_pacchetto.bat")
    assert codice == 0 and "SHA-256 ERRATO" not in t and "SHA-256 verificato" not in t, t


@richiede_wine
def test_wine_verifica_pacchetto_problemi(cartella_reale):
    c = cartella_reale
    os.rename(str(c / pacchetto.WHEEL), str(c / pacchetto.WHEEL.replace(".whl", " (1).whl")))
    with open(str(c / pacchetto.MSI), "r+b") as f:
        f.truncate(1000)
    os.remove(str(c / "dlive" / "gui.py"))
    codice, t = _esegui_bat(str(c), "verifica_pacchetto.bat")
    assert codice == 3, t
    assert "DIMENSIONE ERRATA python-3.4.4.msi: 1000 byte invece di 24932352" in t
    assert "MANCA %s" % pacchetto.WHEEL in t and "rinominarlo esattamente" in t
    assert "MANCA dlive\\gui.py" in t and "Download ZIP" in t
    assert "ATTENZIONE: 3 problemi" in t


@richiede_wine
@pytest.mark.parametrize("hash_giusto,formato_win7", [(True, False), (True, True), (False, False)])
def test_wine_verifica_pacchetto_sha256_con_certutil(cartella_reale, hash_giusto, formato_win7):
    """certutil simulato (Wine non lo ha): uscita di Windows 10 e di Windows 7 (byte separati)."""
    righe = ["@echo off", "echo Hash SHA256 di %2:"]
    for nome, _, h, *_ in pacchetto.SCARICAMENTI:
        if not hash_giusto:
            h = "0" * 64
        if formato_win7:
            h = " ".join(h[i:i + 2] for i in range(0, 64, 2))
        righe.append('if "%%~2"=="%s" echo %s' % (nome, h))
    righe.append("echo CertUtil: Esecuzione comando -hashfile riuscita.")
    (cartella_reale / "certutil.bat").write_bytes(("\r\n".join(righe) + "\r\n").encode("ascii"))
    codice, t = _esegui_bat(str(cartella_reale), "verifica_pacchetto.bat")
    if hash_giusto:
        assert codice == 0 and t.count("SHA-256 verificato") == 2, t
    else:
        assert codice == 2 and t.count("SHA-256 ERRATO") == 2, t


@richiede_wine
def test_wine_verifica_pacchetto_zip_non_estratto(tmp_path):
    shutil.copy(os.path.join(RADICE, "verifica_pacchetto.bat"), str(tmp_path))
    codice, t = _esegui_bat(str(tmp_path), "verifica_pacchetto.bat")
    assert codice == 1 and "NON TROVO I FILE DEL PROGRAMMA" in t and "Estrai tutto" in t


@richiede_wine
def test_wine_installa_si_ferma_se_manca_un_file(cartella_reale):
    os.remove(str(cartella_reale / pacchetto.MSI))
    codice, t = _esegui_bat(str(cartella_reale), "installa.bat")
    assert codice == 1, t
    assert "MANCA python-3.4.4.msi" in t and "INSTALLAZIONE INTERROTTA" in t
    assert "prepara.bat" in t and "GUIDA_RAPIDA.txt" in t
    assert "Installo Python" not in t


@richiede_wine
def test_wine_diagnostica_senza_python(cartella_reale):
    codice, t = _esegui_bat(str(cartella_reale), "diagnostica.bat")
    assert codice == 1 and "Python 3.4 non trovato" in t and "installa.bat" in t


@richiede_wine
def test_wine_disinstalla_senza_installazione(cartella_reale):
    codice, t = _esegui_bat(str(cartella_reale), "disinstalla.bat")
    assert codice == 0 and "non risulta installato" in t and "Fine." in t


# ---------------------------------------------------------------- prepara.bat e raccogli_risultati.bat
CURL_FINTO = (b'@echo off\r\nrem curl finto per i test: %1-%5 opzioni, %6=-o, %7=file, %8=indirizzo\r\n'
              b'if "%~1"=="--version" exit /b 0\r\n'
              b'if not exist "Z:\\w\\scaricati\\%~nx8" exit /b 22\r\n'
              b'copy /y "Z:\\w\\scaricati\\%~nx8" "%~7" >nul\r\n')


def _cartella_progetto(tmp_path, con_scaricati=False, nome="progetto"):
    """tmp_path/w/<nome>: i file del programma (senza i due file da scaricare);
    tmp_path/w/scaricati: i due file 'su internet' (finti, dimensione giusta)."""
    w = tmp_path / "w"
    c = w / nome
    for rel, _ in pacchetto.elenco_programma(RADICE):
        dst = c.joinpath(*rel.split("/"))
        if not dst.parent.exists():
            dst.parent.mkdir(parents=True)
        shutil.copy(os.path.join(RADICE, *rel.split("/")), str(dst))
    shutil.copy(os.path.join(RADICE, "verifica_pacchetto.bat"), str(c))
    (w / "scaricati").mkdir()
    if con_scaricati:
        for nome, dim, *_ in pacchetto.SCARICAMENTI:
            (w / "scaricati" / nome).write_bytes(b"\0" * dim)
    return w, c


def _wine(w, comandi, immagine=None, timeout=300, rilancio=False):
    """rilancio=False: DLIVE_FINESTRA=1, gli script non si rilanciano dentro cmd /k
    (codici d'uscita affidabili); True: come con il doppio clic."""
    amb = [] if rilancio else ["-e", "DLIVE_FINESTRA=1"]
    out = subprocess.run(["docker", "run", "--rm", "-i"] + amb + ["-v", "%s:/w" % w, immagine or IMMAGINE_WINE,
                          "bash", "-c", comandi + "; chmod -R a+rwX /w"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout).stdout
    return out.decode("ascii", "replace").replace("\r", "")


@richiede_wine
def test_wine_prepara_scarica_e_controlla(tmp_path):
    w, c = _cartella_progetto(tmp_path, con_scaricati=True)
    (c / "curl.bat").write_bytes(CURL_FINTO)
    # i file finti hanno la dimensione giusta ma non lo SHA-256: certutil simulato che risponde giusto
    righe = ["@echo off", "echo Hash SHA256 di %2:"]
    righe += ['if "%%~2"=="%s" echo %s' % (n, h) for n, _, h, *_ in pacchetto.SCARICAMENTI]
    (c / "certutil.bat").write_bytes(("\r\n".join(righe) + "\r\n").encode("ascii"))
    t = _wine(str(w), 'cd /w/progetto && printf "\\r\\n" | /usr/lib/wine/wine64 cmd /c prepara.bat 2>/dev/null; '
                      'echo "@@codice=$?"')
    assert "scaricato: python-3.4.4.msi" in t and "scaricato: numpy-1.15.4-cp34-none-win32.whl" in t, t
    assert "TUTTO A POSTO: copia questa cartella sulla chiavetta" in t and "@@codice=0" in t
    assert t.count("SHA-256 verificato") == 2
    for nome, dim, *_ in pacchetto.SCARICAMENTI:
        assert os.path.getsize(str(c / nome)) == dim and not os.path.exists(str(c / (nome + ".part")))
    # seconda volta: i file ci sono gia' e non si riscaricano
    t = _wine(str(w), 'cd /w/progetto && printf "\\r\\n" | /usr/lib/wine/wine64 cmd /c prepara.bat 2>/dev/null')
    assert t.count("gia' presente:") == 2 and "TUTTO A POSTO: copia questa cartella sulla chiavetta" in t


@richiede_wine
def test_wine_prepara_download_non_riuscito(tmp_path):
    w, c = _cartella_progetto(tmp_path, con_scaricati=False)      # "internet" vuoto: curl fallisce
    (c / "curl.bat").write_bytes(CURL_FINTO)
    t = _wine(str(w), 'cd /w/progetto && printf "\\r\\n" | /usr/lib/wine/wine64 cmd /c prepara.bat 2>/dev/null; '
                      'echo "@@codice=$?"')
    assert "NON riuscito: python-3.4.4.msi" in t and "Download non riuscito" in t, t
    for nome, _, _, url, _ in pacchetto.SCARICAMENTI:
        assert url in t
    assert "@@codice=1" in t and "TUTTO A POSTO" not in t


@richiede_wine
def test_wine_prepara_senza_curl_ne_powershell(tmp_path):
    w, c = _cartella_progetto(tmp_path)                          # Wine non ha ne' curl ne' PowerShell
    t = _wine(str(w), 'cd /w/progetto && printf "\\r\\n" | /usr/lib/wine/wine64 cmd /c prepara.bat 2>/dev/null')
    assert "Download non riuscito" in t and "rilancia prepara.bat" in t, t


@richiede_wine
def test_wine_prepara_zip_non_estratto(tmp_path):
    shutil.copy(os.path.join(RADICE, "prepara.bat"), str(tmp_path))
    codice, t = _esegui_bat(str(tmp_path), "prepara.bat")
    assert codice == 1 and "NON TROVO I FILE DEL PROGRAMMA" in t and "Estrai tutto" in t


def test_prepara_usa_curl_o_powershell():
    t = _leggi("prepara.bat").decode("ascii")
    assert "call curl -L -f" in t and "powershell -NoProfile" in t and "Net.WebClient" in t
    assert "SecurityProtocol = 3072" in t                  # TLS 1.2 anche con PowerShell vecchio
    assert 'verifica_pacchetto.bat" /prepara' in t


@richiede_wine
def test_wine_raccogli_prima_dell_installazione(tmp_path):
    """Lanciato dalla cartella del progetto, senza programma installato: copia i log
    dell'installazione che c'e' e lo dice."""
    w, c = _cartella_progetto(tmp_path)
    (c / "installa_log.txt").write_bytes(b"INSTALLAZIONE INTERROTTA\r\n")
    t = _wine(str(w), 'cd /w/progetto && printf "\\r\\n" | /usr/lib/wine/wine64 cmd /c raccogli_risultati.bat '
                      '2>/dev/null; echo "@@codice=$?"; ls -R "$HOME/Desktop/" 2>/dev/null || '
                      'ls -R "$WINEPREFIX/drive_c/users/root/Desktop/"; ls -R /root/Desktop 2>/dev/null')
    assert "Il programma non e' installato in C:\\denoising_live" in t, t
    assert "copiato: installa_log.txt" in t and "FATTO: 1 elementi copiati." in t
    assert re.search(r"Copia sulla chiavetta la cartella risultati_prova_\d{6}_\d{4} dal Desktop\.", t), t
    assert "@@codice=0" in t


def test_raccogli_copia_tutto_quello_che_serve():
    t = _leggi("raccogli_risultati.bat").decode("ascii")
    for f in ("report_diagnostica.txt", "rilevamento_pc.txt", "config.ini", "installa_log.txt", "python_msi_log.txt",
              "dati_registrati", "\\log", "diagnostica_*.wcp", "diagnostica_*.csv", "cartella_installazione.txt"):
        assert f in t, f
    for r in t.lower().splitlines():               # nessun comando che cancella o sposta
        r = r.strip()
        if r.startswith("rem") or r.startswith("echo") or ">> " in r and " echo " in r:
            continue
        assert not re.search(r"(^|[&(]\s*|\bdo\s+|\)\s*)(del|erase|rd|rmdir|move)\s", r), r


def _versione():
    from dlive.versione import VERSIONE
    return VERSIONE


def test_versione_uguale_ovunque():
    sys.path.insert(0, os.path.join(RADICE, "strumenti"))
    import versione as V
    v = V.versioni(RADICE)
    date = set(d for ds in v.values() for d in ds)
    assert date == {_versione()}, v
    for nome, ds in v.items():
        assert ds, nome
    for p in glob.glob(os.path.join(RADICE, "*.bat")):
        prime = [r for r in io.open(p, "rb").read().decode("ascii").splitlines()
                 if r.strip().lower().startswith("echo")]
        assert prime[0] == "echo denoising_live versione " + _versione(), (p, prime[0])
    assert "denoising_live versione 2026-11-25".replace("2026-11-25", _versione())
    inst = _leggi("installa.bat").decode("ascii")
    assert '> "%LOG%" echo denoising_live versione ' + _versione() in inst          # anche nel log
    assert ">> \"%R%\\elenco.txt\" echo denoising_live versione " + _versione() in \
        _leggi("raccogli_risultati.bat").decode("ascii")


@richiede_wine
def test_wine_rilancio_dentro_cmd_k_in_cartella_difficile(tmp_path):
    """Doppio clic (senza DLIVE_FINESTRA): lo script si rilancia dentro cmd /k,
    anche in una cartella con spazi, parentesi, & e apostrofo, e mostra il messaggio."""
    w, c = _cartella_progetto(tmp_path, nome="prova (1) & D'Angelo")
    t = _wine(str(w), 'cd "/w/prova (1) & D\'Angelo" && printf "\\r\\n" | /usr/lib/wine/wine64 cmd /c installa.bat '
                      '2>/dev/null', rilancio=True)
    righe = [r for r in t.splitlines() if r.strip()]
    assert righe[0] == "denoising_live versione " + _versione(), righe[:3]
    assert "MANCA python-3.4.4.msi" in t and "INSTALLAZIONE INTERROTTA" in t, t
    assert "Cartella d'installazione" not in t                      # va solo nel log
    log = (c / "installa_log.txt").read_bytes().decode("ascii")
    assert "denoising_live versione " + _versione() in log and "prova (1) & D'Angelo" in log


@richiede_wine
def test_wine_python_in_un_altra_cartella(tmp_path):
    """avvia.bat e diagnostica.bat usano il Python scritto in python_percorso.txt
    (qui una cartella con spazi, parentesi, & e apostrofo; 'python.exe' e' hostname.exe)."""
    w = tmp_path / "w"
    prog = w / "denoising_live"
    prog.mkdir(parents=True)
    for f in ("avvia.bat", "diagnostica.bat"):
        shutil.copy(os.path.join(RADICE, f), str(prog))
    (prog / "diagnostica_digidata.py").write_bytes(b"")
    altro = "C:\\Altro Python (1) & D'Angelo"
    (prog / "python_percorso.txt").write_bytes(altro.encode("ascii") + b"\r\n")     # come lo scrive installa.bat
    t = _wine(str(w), 'P="$HOME/.wine/drive_c/Altro Python (1) & D\'Angelo"; mkdir -p "$P"; '
                      'cp "$HOME/.wine/drive_c/windows/system32/hostname.exe" "$P/python.exe"; '
                      'cd /w/denoising_live && printf "\\r\\n\\r\\n" | /usr/lib/wine/wine64 cmd /c diagnostica.bat '
                      '2>/dev/null; echo "@@codice=$?"; hostname')
    assert "Python 3.4 non trovato" not in t, t
    # e' partito il "python.exe" di quella cartella (hostname.exe, che rifiuta gli argomenti)
    assert "hostname" in t.split("Diagnostica in corso")[1], t
    os.remove(str(prog / "python_percorso.txt"))
    t = _wine(str(w), 'cd /w/denoising_live && printf "\\r\\n" | /usr/lib/wine/wine64 cmd /c avvia.bat 2>/dev/null; '
                      'echo "@@codice=$?"')
    assert "Python 3.4 non trovato" in t and "@@codice=1" in t, t


def test_icona_simulazione_non_piu_creata():
    v = _leggi("crea_collegamenti.vbs").decode("ascii")
    voci = v.split("vecchie = ")[0]
    assert "simulazione" not in voci.split("voci = ")[1]
    assert 'vecchie = Array("denoising_live (simulazione)")' in v
    assert "avvia_simulazione.bat" not in _leggi("installa.bat").decode("ascii").split("for %%f in (")[1].split(")")[0]


# ---------------------------------------------------------------- la guida rapida alla lettera (Wine a 32 bit)
IMMAGINE_WINE32 = os.environ.get("DLIVE_WINE32_IMMAGINE", "dlive-wine32")
SCRIPT_COLLEGA = r"""
C="$WINEPREFIX/drive_c"
P="/w/$CARTELLA"
wine reg add "HKCU\\Software\\Wine" /v Version /d win10 /f >/dev/null 2>&1
echo "@@passo 2"
cd "$P" && printf '\r\n' | wine cmd /c prepara.bat 2>/dev/null | tr -d '\r'; rm -f curl.bat
wine reg add "HKCU\\Software\\Wine" /v Version /d winxp /f >/dev/null 2>&1
echo "@@passo 2 su XP"
printf '\r\n' | wine cmd /c prepara.bat 2>/dev/null | tr -d '\r'
mkdir -p "$C/WinWCP" && touch "$C/WinWCP/WinWCP.exe" "$C/WinWCP/AxDD132x.dll" "$C/WinWCP/Axoutils32.dll"
touch "$C/windows/system32/drivers/aspi32.sys"
cp -r "$P" "$C/$CARTELLA"
echo "@@passo 7"
cd "$C/$CARTELLA" && printf '\r\n\r\n' | xvfb-run -a wine cmd /c installa.bat 2>/dev/null | tr -d '\r'
echo "@@icone"; ls "$C/users/root/Desktop/" /root/Desktop 2>/dev/null
echo "@@python_percorso"; cat "$C/denoising_live/python_percorso.txt"; echo
echo "@@passo 8"
cd "$C/denoising_live" && printf 'S\r\n\r\n\r\n' | xvfb-run -a wine cmd /c diagnostica.bat --finto --finto-ingresso 4 2>/dev/null | tr -d '\r'
echo "@@config"; grep canale_ingresso config.ini; ls config.ini.bak
echo "@@passi 9-10"
printf '\r\n' | xvfb-run -a wine cmd /c avvia.bat --finto --prova-gui 15 2>/dev/null | tr -d '\r'
grep -h "Prova GUI completata\|ingresso AI\|versione" log/*.log
echo "@@passo 12"
printf '\r\n' | wine cmd /c raccogli_risultati.bat 2>/dev/null | tr -d '\r'
echo "@@risultati"; cd "$C/users/root/Desktop"/risultati_prova_* && find . -type f | sort
"""


def _wine32_e_file_veri():
    c = _cartella_file_veri()
    if c is None:
        return None
    if not shutil.which("docker") or subprocess.call(["docker", "image", "inspect", IMMAGINE_WINE32],
                                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0:
        return None
    return c


def _parti(t):
    return dict((p.split("\n", 1)[0].strip(), p.split("\n", 1)[1] if "\n" in p else "")
                for p in t.split("@@")[1:])


@pytest.mark.skipif(_wine32_e_file_veri() is None,
                    reason="servono l'immagine Docker %s (Wine a 32 bit) e i due file scaricati "
                           "(strumenti/prepara_pacchetto.py)" % IMMAGINE_WINE32)
@pytest.mark.parametrize("cartella", ["denoising-live-main", "denoising-live-main (1)"])
def test_wine32_guida_rapida_alla_lettera(tmp_path, cartella):
    """Il percorso della guida rapida, come lo farebbe il collega: prepara.bat (con
    un curl simulato che 'scarica' il vero MSI e la vera wheel), copia in C:\\,
    installa.bat (vero Python 3.4.4 a 32 bit), Diagnostica con la DLL simulata e il
    segnale su un altro ingresso (risposta S), denoising_live (Digidata) con la DLL
    simulata (anteprima, registrazione, marker), Raccogli risultati.  Le scritte che
    la guida rapida dice di vedere devono comparire identiche."""
    w, c = _cartella_progetto(tmp_path, nome=cartella)
    for nome, *_ in pacchetto.SCARICAMENTI:
        shutil.copy(os.path.join(_wine32_e_file_veri(), nome), str(w / "scaricati"))
    (c / "curl.bat").write_bytes(CURL_FINTO)
    # come con il doppio clic: gli script si rilanciano dentro cmd /k (rilancio=True)
    t = _wine(str(w), "CARTELLA='%s'\n" % cartella + SCRIPT_COLLEGA, immagine=IMMAGINE_WINE32, timeout=1500,
              rilancio=True)
    p = _parti(t)
    g = _leggi("GUIDA_RAPIDA.md").decode("utf-8")
    versione = "denoising_live versione " + _versione()
    for passo in ("passo 2", "passo 7", "passo 8", "passo 12"):
        prima = [r for r in p[passo].splitlines() if r.strip()][0]
        assert prima == versione, (passo, prima)
    # passo 2
    assert "TUTTO A POSTO: copia questa cartella sulla chiavetta" in p["passo 2"], p["passo 2"]
    assert "`TUTTO A POSTO: copia questa cartella sulla chiavetta`" in g
    assert "prepara.bat va usato sul PC con internet" in p["passo 2 su XP"]
    # passo 7
    assert "INSTALLAZIONE COMPLETATA." in p["passo 7"] and "INTERROTTA" not in p["passo 7"], p["passo 7"]
    assert "Python OK: 3.4.4" in p["passo 7"] and "numpy 1.15.4 OK" in p["passo 7"]
    assert "`INSTALLAZIONE COMPLETATA`" in g
    for icona in ("Diagnostica Digidata.lnk", "denoising_live (Digidata).lnk", "Raccogli risultati.lnk"):
        assert icona in p["icone"], p["icone"]
    assert "simulazione" not in p["icone"]
    assert p["python_percorso"].strip() == "C:\\Python34"
    # passo 8
    assert "Il segnale arriva sull'ingresso AI4. Vuoi usarlo? (S/N)" in p["passo 8"], p["passo 8"]
    assert "config.ini aggiornato: ora il programma usa l'ingresso AI4" in p["passo 8"]
    assert "ESITO: nessun errore" in p["passo 8"]
    assert "`Vuoi usarlo? (S/N)`" in g and "`ESITO: nessun errore`" in g
    assert "canale_ingresso = 4" in p["config"] and "config.ini.bak" in p["config"]
    # passi 9-10: il programma parte sull'ingresso scelto e registra
    assert "Prova GUI completata: registrazione" in p["passi 9-10"] and "ingresso AI4" in p["passi 9-10"]
    assert versione + " avviato" in p["passi 9-10"]
    # passo 12
    assert re.search(r"Copia sulla chiavetta la cartella risultati_prova_\d{6}_\d{4} dal Desktop\.", p["passo 12"])
    assert "`Copia sulla chiavetta la cartella risultati_prova_...`" in g
    ris = p["risultati"]
    for f in ("report_diagnostica.txt", "rilevamento_pc.txt", "config.ini", "config.ini.bak", "installa_log.txt",
              "python_msi_log.txt", "elenco.txt", "log/diagnostica.log"):
        assert "./" + f in ris, (f, ris)
    assert re.search(r"\./dati_registrati/\d{6}_001_raw\.wcp", ris) and re.search(r"_001_filt\.wcp", ris)
    assert re.search(r"\./dati_registrati/\d{6}_001\.json", ris)
    assert re.search(r"\./diagnostica_\d{6}_\d{6}\.wcp", ris) and re.search(r"\./diagnostica_\d{6}_\d{6}\.csv", ris)
