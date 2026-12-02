# -*- coding: utf-8 -*-
"""Lettura (SOLO lettura) delle impostazioni di WinWCP sul PC del laboratorio.

Dove WinWCP 5.1.6 salva le impostazioni (dai sorgenti, vedi
docs/analisi_sorgenti.md, sezione B):

  * <Documenti condivisi>\\WinWCP\\winwcp.ini  (WCPFIleUnit.pas,
    DataModuleCreate: SettingsDirectory = CSIDL_COMMON_DOCUMENTS + '\\WinWCP\\',
    da V4.6.3 del 26/08/13; prima nella cartella del programma).  Righe
    CHIAVE=valore (TStringList, ANSI, CR LF): FILE= ultimo file, RF0..RF3 file
    recenti, DDIR= cartella dati, NC=, NSAMP=, RECDUR=, DT=, RECMODE= (0
    protocollo di stimolazione, 1 free run, 2 trigger esterno, 3 eventi),
    FILEVPR= protocollo, VPDIR= cartella dei protocolli, LABINT= (solo se
    manca il file XML);
  * <Documenti condivisi>\\SESLABIO\\lab interface settings.xml
    (SESLabIO.pas, TSESLabIO.Create, dal 20/08/13): LABINTERFACESETTINGS con
    INTERFACETYPE (6 = Digidata 132X), ADCNUMCHANNELS, ADCVOLTAGERANGE e, per
    ogni canale ADCCHANNEL: NAME, UNITS, VOLTSPERUNIT, GAIN, ZEROLEVEL,
    CHANNELOFFSET, INPUTNUMBER (ingresso fisico, mappatura dal 05.12.13);
  * <Documenti condivisi>\\WinWCP\\amplifier settings.xml (AmpModule.pas).

<Documenti condivisi> e' CSIDL_COMMON_DOCUMENTS: su XP in italiano
"C:\\Documents and Settings\\All Users\\Documenti".

Il modulo non scrive MAI nei file o nel registro di WinWCP.
"""
import io
import os
import xml.etree.ElementTree as ET

from .compat import SU_WINDOWS

INTERFACCE = {
    0: "nessuna (12 bit)", 1: "National Instruments", 2: "Digidata 1200", 3: "CED 1401 (12 bit)",
    4: "CED 1401 (16 bit)", 5: "nessuna (16 bit)", 6: "Axon Instruments (Digidata 132X)",
    7: "Instrutech", 8: "ITC-16", 9: "ITC-18", 10: "VP500", 11: "NI DAQmx", 12: "Digidata 1440",
    13: "Tecella Triton", 14: "CED 1401 (10 V)", 15: "Wireless EEG", 16: "Heka EPC9",
    17: "Heka EPC10", 18: "Heka EPC10 plus", 19: "Heka EPC10 USB", 20: "Heka ITC16",
    21: "Heka ITC18", 22: "Heka ITC1600", 23: "Heka LIH88", 24: "Heka ITC18 USB",
    25: "Heka ITC16 USB", 26: "Digidata 1550", 27: "Digidata 1550A", 28: "Heka EPC9 USB",
    29: "Digidata 1550B", 30: "Measurement Computing",
}
DIGIDATA132X = 6
MODI_REGISTRAZIONE = {0: "Stimulus protocol (stimolazione dal Digidata)", 1: "Free run",
                      2: "Ext. triggered (trigger esterno)", 3: "Detect events"}
NOMI_FILE = ("winwcp.ini", "lab interface settings.xml", "amplifier settings.xml")


# ---------------------------------------------------------------------------
# dove cercare
# ---------------------------------------------------------------------------
def documenti_condivisi():
    """Cartelle candidate per CSIDL_COMMON_DOCUMENTS (la prima e' quella
    che usa WinWCP)."""
    cand = []

    def agg(p):
        if p and p not in cand:
            cand.append(p)
    if SU_WINDOWS:
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(520)
            # SHGetFolderPathW(NULL, CSIDL_COMMON_DOCUMENTS=0x2E, NULL, 0, buf)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x2E, None, 0, buf) == 0:
                agg(buf.value)
        except Exception:
            pass
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders")
            agg(winreg.QueryValueEx(k, "Common Documents")[0])
            winreg.CloseKey(k)
        except Exception:
            pass
    for var, sub in (("ALLUSERSPROFILE", "Documenti"), ("ALLUSERSPROFILE", "Documents"),
                     ("PUBLIC", "Documents")):
        v = os.environ.get(var)
        if v:
            agg(os.path.join(v, sub))
    return cand


def cartelle_programma_winwcp():
    """Cartelle di installazione di WinWCP (le versioni prima della V4.6.3
    tenevano winwcp.ini qui)."""
    import glob
    from . import sysinfo
    out = []
    radici = list(sysinfo.cartelle_programmi()) + ["C:\\"]
    for r in radici:
        for p in sorted(glob.glob(os.path.join(r, "WinWCP*"))):
            if os.path.isdir(p) and p not in out:
                out.append(p)
    return out


def cerca(documenti=None, programmi=None):
    """Percorsi dei file di impostazioni trovati: dict nome -> percorso.
    documenti/programmi: elenchi di cartelle (per i test); None = quelle vere."""
    if documenti is None:
        documenti = documenti_condivisi()
    if programmi is None:
        programmi = cartelle_programma_winwcp()
    trovati = {}
    for d in documenti:
        for nome, sub in (("winwcp.ini", "WinWCP"), ("lab interface settings.xml", "SESLABIO"),
                          ("amplifier settings.xml", "WinWCP")):
            p = os.path.join(d, sub, nome)
            if nome not in trovati and os.path.isfile(p):
                trovati[nome] = p
    for d in programmi:
        for nome in NOMI_FILE:
            p = os.path.join(d, nome)
            if nome not in trovati and os.path.isfile(p):
                trovati[nome] = p
    return trovati


# ---------------------------------------------------------------------------
# lettura
# ---------------------------------------------------------------------------
def _testo(percorso):
    with open(percorso, "rb") as f:            # sola lettura
        raw = f.read()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def numero(s, predefinito=None):
    try:
        return float(("%s" % s).strip().replace(",", "."))
    except (ValueError, TypeError):
        return predefinito


def leggi_ini(percorso):
    """winwcp.ini -> dict CHIAVE (maiuscola) -> valore (testo).  Per le chiavi
    ripetute (NC compare due volte) vale la prima, come GetKeyValue di WinWCP."""
    return leggi_ini_testo(_testo(percorso))


def leggi_ini_testo(testo):
    """Come leggi_ini, dal testo del file."""
    d = {}
    for riga in testo.replace("\x00", "").splitlines():
        if "=" not in riga:
            continue
        k, v = riga.split("=", 1)
        k = k.strip().upper()
        if k and k not in d:
            d[k] = v.strip()
    return d


def _figlio(nodo, nome):
    for c in list(nodo):
        if c.tag.upper() == nome.upper():
            return c
    return None


def _txt(nodo, nome, predefinito=""):
    c = _figlio(nodo, nome)
    return (c.text or "").strip() if c is not None and c.text is not None else predefinito


def leggi_xml_interfaccia(percorso):
    """lab interface settings.xml -> dict (vedi SESLabIO.SaveToXMLFile1)."""
    return leggi_xml_interfaccia_testo(_testo(percorso), percorso)


def leggi_xml_interfaccia_testo(testo, origine="(testo)"):
    """Come leggi_xml_interfaccia, dal testo del file."""
    testo = testo.replace("\x00", "").strip()
    radice = ET.fromstring(testo.encode("utf-8") if not testo.lstrip().startswith("<?xml") else
                           testo.split("?>", 1)[1].encode("utf-8"))
    nodo = radice if radice.tag.upper() == "LABINTERFACESETTINGS" else _figlio(radice, "LABINTERFACESETTINGS")
    if nodo is None:
        raise ValueError("manca LABINTERFACESETTINGS in %s" % origine)
    tipo = int(numero(_txt(nodo, "INTERFACETYPE"), -1))
    ranges = {}
    for c in list(nodo):
        if c.tag.upper() == "ADCVOLTAGERANGE" and len(list(c)):
            n = numero(_txt(c, "NUMBER"))
            r = numero(_txt(c, "RANGE"))
            if n is not None and r is not None:
                ranges[int(n)] = r
    indice = int(numero(_txt(nodo, "ADCVOLTAGERANGEINDEX"), 0))
    canali = []
    for c in list(nodo):
        if c.tag.upper() != "ADCCHANNEL":
            continue
        n = int(numero(_txt(c, "NUMBER"), len(canali)))
        canali.append({
            "numero": n,
            "nome": _txt(c, "NAME", "Ch.%d" % n),
            "unita": _txt(c, "UNITS", "mV"),
            "volt_per_unita": numero(_txt(c, "VOLTSPERUNIT"), 0.001),
            "guadagno": numero(_txt(c, "GAIN"), 1.0),
            "zero": int(numero(_txt(c, "ZEROLEVEL"), 0)),
            "offset": int(numero(_txt(c, "CHANNELOFFSET"), n)),
            "ingresso": int(numero(_txt(c, "INPUTNUMBER"), n)),
            "range_v": numero(_txt(c, "ADCVOLTAGERANGE"), None),
        })
    canali.sort(key=lambda c: c["numero"])
    return {"tipo": tipo, "nome_interfaccia": INTERFACCE.get(tipo, "sconosciuta (%d)" % tipo),
            "n_canali": int(numero(_txt(nodo, "ADCNUMCHANNELS"), 0)),
            "n_campioni": int(numero(_txt(nodo, "ADCNUMSamples"), 0)),
            "range_v": ranges.get(indice, ranges.get(0)), "canali": canali}


# Amplificatori (AmpModule.pas di WinWCP 5.1.6): MaxAmplifiers = 4, amNone = 0,
# amManual = 15, amTriton = 27; il canale ch appartiene all'amplificatore
# ch div 2 (AmpNumberOfChannel), salvo il Triton (sempre lo 0).
MAX_AMPLIFICATORI = 4
AMP_NESSUNO = 0
AMP_MANUALE = 15
AMP_TRITON = 27


def leggi_xml_amplificatori(percorso):
    """amplifier settings.xml -> {numero: dict} (vedi AmpModule.LoadFromXMLFile1)."""
    return leggi_xml_amplificatori_testo(_testo(percorso), percorso)


def leggi_xml_amplificatori_testo(testo, origine="(testo)"):
    """Come leggi_xml_amplificatori, dal testo del file."""
    testo = testo.replace("\x00", "").strip()
    radice = ET.fromstring(testo.encode("utf-8") if not testo.lstrip().startswith("<?xml") else
                           testo.split("?>", 1)[1].encode("utf-8"))
    nodo = radice if radice.tag.upper() == "AMPLIFIERSETTINGS" else _figlio(radice, "AMPLIFIERSETTINGS")
    if nodo is None:
        raise ValueError("manca AMPLIFIERSETTINGS in %s" % origine)
    amp = {}
    for a in list(nodo):
        if a.tag.upper() != "AMPLIFIER":
            continue
        n = numero(_txt(a, "NUMBER"))
        if n is None or not (0 <= int(n) < MAX_AMPLIFICATORI):
            continue
        n = int(n)
        amp[n] = {
            "numero": n,
            "tipo": int(numero(_txt(a, "AMPTYPE"), AMP_NESSUNO)),
            "uscita_primaria": int(numero(_txt(a, "PRIMARYOUTPUTCHANNEL"), 2 * n)),
            "uscita_secondaria": int(numero(_txt(a, "SECONDARYOUTPUTCHANNEL"), 2 * n + 1)),
            "primaria_x1": numero(_txt(a, "PRIMARYCHANNELSCALEFACTORX1GAIN"), 1.0),
            "primaria_scala": numero(_txt(a, "PRIMARYCHANNELSCALEFACTOR"), 1.0),
            "primaria_unita": _txt(a, "PRIMARYCHANNELUNITS", ""),
            # AmpModule salva il fattore della secondaria come ...SCALEFACTORX1
            "secondaria_x1": numero(_txt(a, "SECONDARYCHANNELSCALEFACTORX1GAIN"), 1.0),
            "secondaria_scala": numero(_txt(a, "SECONDARYCHANNELSCALEFACTORX1"), 1.0),
            "secondaria_unita": _txt(a, "SECONDARYCHANNELUNITS", ""),
        }
    return amp


def _non_zero(v):
    """AmpModule.ForceNonZero."""
    return 1.0 if not v else v


def scala_canale(canale, amplificatori=None):
    """V/unita', guadagno e unita' che WinWCP 5.1.6 usa durante la registrazione
    per un canale di lab interface settings.xml, rifacendo
    REC.UpdateChannelSettings -> Amplifier.GetChannelSettings (AmpModule.pas):

      * nessun amplificatore (o file assente): V/unita' del canale, guadagno 1
        (il GAIN del file XML viene sovrascritto con 1);
      * amplificatore manuale: V/unita' = fattore a guadagno 1, guadagno =
        fattore attuale / fattore a guadagno 1, unita' dell'amplificatore;
      * amplificatori con telegrafo: dipende dallo strumento; si usa l'ultimo
        guadagno salvato da WinWCP nel file XML e si avvisa.

    Restituisce dict(vpu, guadagno, unita, origine_vpu, origine_guadagno,
    origine_unita, avviso)."""
    ch = canale["numero"]
    amplificatori = amplificatori or {}
    file_amp = "amplifier settings.xml"
    file_int = "lab interface settings.xml"
    tipo0 = amplificatori.get(0, {}).get("tipo", AMP_NESSUNO)
    n_amp = 0 if tipo0 == AMP_TRITON else ch // 2
    a = amplificatori.get(n_amp)
    tipo = a["tipo"] if a is not None else AMP_NESSUNO
    vpu, unita = canale["volt_per_unita"], canale["unita"]
    o_vpu = "%s, Ch.%d VOLTSPERUNIT" % (file_int, ch)
    o_un = "%s, Ch.%d UNITS" % (file_int, ch)
    avviso = ""
    if tipo == AMP_NESSUNO:
        g = 1.0
        if a is None:
            o_g = "nessun amplificatore per Ch.%d (%s): WinWCP usa 1" % (
                ch, ("senza l'amplificatore %d in %s" % (n_amp + 1, file_amp)) if amplificatori
                else "%s assente" % file_amp)
        else:
            o_g = "%s: amplificatore %d 'nessuno', WinWCP usa 1" % (file_amp, n_amp + 1)
        if abs((canale.get("guadagno") or 1.0) - 1.0) > 1e-9:
            o_g += " (il GAIN %s di %s non conta)" % (_g(canale["guadagno"]), file_int)
    elif tipo == AMP_MANUALE and ch in (a["uscita_primaria"], a["uscita_secondaria"]):
        quale = "primaria" if ch == a["uscita_primaria"] else "secondaria"
        x1 = _non_zero(a[quale + "_x1"])
        vpu = x1
        g = a[quale + "_scala"] / x1
        unita = a[quale + "_unita"] or unita
        o_vpu = "%s: amplificatore %d manuale, uscita %s, fattore a guadagno 1" % (file_amp, n_amp + 1, quale)
        o_g = "%s: amplificatore %d manuale, fattore %s / fattore a guadagno 1 %s" % (
            file_amp, n_amp + 1, _g(a[quale + "_scala"]), _g(x1))
        o_un = "%s: amplificatore %d, uscita %s" % (file_amp, n_amp + 1, quale)
    else:
        g = canale.get("guadagno") or 1.0
        o_g = "%s, Ch.%d GAIN (ultimo valore salvato da WinWCP)" % (file_int, ch)
        if tipo == AMP_MANUALE:
            avviso = ("Ch.%d non e' un'uscita dell'amplificatore manuale %d di WinWCP: si usano V/unita' e "
                      "guadagno di lab interface settings.xml" % (ch, n_amp + 1))
        else:
            avviso = ("In WinWCP c'e' un amplificatore (tipo %d) che comunica il guadagno mentre registra: "
                      "si usa l'ultimo guadagno salvato da WinWCP (%s); se lo si cambia sullo strumento va "
                      "cambiato anche [calibrazione] guadagno_canale" % (tipo, _g(g)))
    return {"vpu": vpu, "guadagno": g, "unita": unita or "mV", "origine_vpu": o_vpu,
            "origine_guadagno": o_g, "origine_unita": o_un, "avviso": avviso}


class Impostazioni(object):
    def __init__(self):
        self.percorsi = {}
        self.ini = None
        self.interfaccia = None
        self.amplificatori = None
        self.errori = []
        self.origini = {}          # chiave di config.ini -> da dove viene (riempito da proposta)

    @property
    def trovate(self):
        return bool(self.ini or self.interfaccia)

    def modo_registrazione(self):
        if not self.ini or "RECMODE" not in self.ini:
            return None
        m = numero(self.ini["RECMODE"])
        return int(m) if m is not None else None

    def righe(self):
        """Descrizione leggibile (per log, report e finestra)."""
        r = []
        if not self.percorsi:
            r.append("Impostazioni di WinWCP non trovate (winwcp.ini, lab interface settings.xml).")
            return r
        for nome, p in sorted(self.percorsi.items()):
            r.append("file: %s" % p)
        for e in self.errori:
            r.append("ERRORE di lettura: %s" % e)
        if self.interfaccia:
            i = self.interfaccia
            r.append("interfaccia: %s (tipo %d); canali registrati: %d; range %s V"
                     % (i["nome_interfaccia"], i["tipo"], i["n_canali"], _g(i["range_v"])))
            for c in i["canali"][:max(i["n_canali"], 1)]:
                r.append("  Ch.%d '%s' %s: ingresso AI%d, %s V/%s, guadagno %s, zero %d conteggi"
                         % (c["numero"], c["nome"], c["unita"], c["ingresso"], _g(c["volt_per_unita"]),
                            c["unita"], _g(c["guadagno"]), c["zero"]))
        if self.amplificatori is not None:
            if not self.amplificatori:
                r.append("amplifier settings.xml: nessun amplificatore")
            for n, a in sorted(self.amplificatori.items()):
                nome = {AMP_NESSUNO: "nessuno", AMP_MANUALE: "manuale"}.get(a["tipo"], "tipo %d" % a["tipo"])
                r.append("amplificatore %d: %s (uscite Ch.%d e Ch.%d)" % (n + 1, nome, a["uscita_primaria"],
                                                                        a["uscita_secondaria"]))
        if self.ini:
            ini = self.ini
            dt = numero(ini.get("DT"))
            r.append("winwcp.ini: NC=%s DT=%s s (%s Hz) NSAMP=%s RECDUR=%s s"
                     % (ini.get("NC", "?"), ini.get("DT", "?"), _g(1.0 / dt) if dt else "?",
                        ini.get("NSAMP", "?"), ini.get("RECDUR", "?")))
            m = self.modo_registrazione()
            if m is not None:
                r.append("modo di registrazione (RECMODE=%d): %s" % (m, MODI_REGISTRAZIONE.get(m, "?")))
            for k in ("FILEVPR", "DDIR", "FILE", "RF0", "RF1", "RF2", "RF3"):
                if ini.get(k):
                    r.append("%s=%s" % (k, ini[k]))
        return r


def leggi(percorsi=None):
    """Cerca (se percorsi e' None) e legge le impostazioni.  Non solleva:
    gli errori finiscono in Impostazioni.errori."""
    imp = Impostazioni()
    imp.percorsi = cerca() if percorsi is None else dict(percorsi)
    p = imp.percorsi.get("winwcp.ini")
    if p:
        try:
            imp.ini = leggi_ini(p)
        except Exception as e:
            imp.errori.append("%s: %s" % (p, e))
    p = imp.percorsi.get("lab interface settings.xml")
    if p:
        try:
            imp.interfaccia = leggi_xml_interfaccia(p)
        except Exception as e:
            imp.errori.append("%s: %s" % (p, e))
    p = imp.percorsi.get("amplifier settings.xml")
    if p:
        try:
            imp.amplificatori = leggi_xml_amplificatori(p)
        except Exception as e:
            imp.errori.append("%s: %s" % (p, e))
    return imp


# ---------------------------------------------------------------------------
# proposta di valori iniziali per config.ini
# ---------------------------------------------------------------------------
def proposta(imp, canale_attuale=2, fs_acquisizione=1000.0):
    """Valori proposti per config.ini dalle impostazioni di WinWCP.
    Restituisce (valori, note, avvisi): valori = {chiave config: valore}."""
    valori = {}
    note = []
    avvisi = []
    if not imp.trovate:
        return valori, note, avvisi
    m = imp.modo_registrazione()
    if m == 0:
        avvisi.append("WinWCP e' impostato in modalita' 'Stimulus protocol' (RECMODE=0, protocollo %s): "
                      "denoising_live NON genera stimoli (tiene le uscite a 0 V). Chiedere al "
                      "laboratorio se le registrazioni usano la stimolazione."
                      % ((imp.ini or {}).get("FILEVPR") or "?"))
    elif m == 2:
        avvisi.append("WinWCP e' impostato con trigger esterno (RECMODE=2): forse c'e' uno "
                      "stimolatore esterno; denoising_live registra in continuo senza trigger.")
    i = imp.interfaccia
    if i is not None:
        if i["tipo"] != DIGIDATA132X:
            avvisi.append("In WinWCP l'interfaccia selezionata e' '%s', non il Digidata 132X: "
                          "canali e calibrazione di WinWCP potrebbero non riguardare questa scheda."
                          % i["nome_interfaccia"])
        attivi = i["canali"][:max(i["n_canali"], 1)]
        scelto = None
        if len(attivi) == 1:
            scelto = attivi[0]
            note.append("WinWCP registra un solo canale (Ch.%d '%s'): e' quello del segnale"
                        % (scelto["numero"], scelto["nome"]))
        else:
            sul = [c for c in attivi if c["ingresso"] == canale_attuale]
            if sul:
                scelto = sul[0]
                note.append("WinWCP registra %d canali; Ch.%d '%s' e' sull'ingresso AI%d di config.ini"
                            % (len(attivi), scelto["numero"], scelto["nome"], canale_attuale))
            else:
                avvisi.append("WinWCP registra %d canali e nessuno e' sull'ingresso AI%d di config.ini: "
                              "scegliere a mano il canale (%s)"
                              % (len(attivi), canale_attuale,
                                 ", ".join("Ch.%d '%s'=AI%d" % (c["numero"], c["nome"], c["ingresso"])
                                           for c in attivi)))
        if scelto is not None and i["tipo"] == DIGIDATA132X:
            ch = scelto["numero"]
            fi = "lab interface settings.xml"
            valori["digidata.canale_ingresso"] = scelto["ingresso"]
            imp.origini["digidata.canale_ingresso"] = "%s, Ch.%d INPUTNUMBER" % (fi, ch)
            # scala come REC.UpdateChannelSettings di WinWCP 5.1.6 (amplificatore
            # compreso); yg = V/unita', guadagno_canale = guadagno di WinWCP
            s = scala_canale(scelto, imp.amplificatori)
            valori["calibrazione.yg"] = s["vpu"]
            valori["calibrazione.guadagno_canale"] = s["guadagno"]
            valori["calibrazione.unita"] = s["unita"]
            valori["calibrazione.nome_canale"] = (scelto["nome"] or "AI%d" % scelto["ingresso"])[:8]
            valori["calibrazione.yz"] = float(scelto["zero"])
            # dd1320.pas: un solo range (10 V); SESLabIO limita il range del canale a quello
            valori["digidata.range_v"] = 10.0
            imp.origini.update({
                "calibrazione.yg": s["origine_vpu"], "calibrazione.guadagno_canale": s["origine_guadagno"],
                "calibrazione.unita": s["origine_unita"], "calibrazione.nome_canale": "%s, Ch.%d NAME" % (fi, ch),
                "calibrazione.yz": "%s, Ch.%d ZEROLEVEL" % (fi, ch),
                "digidata.range_v": "dd1320.pas: unico range del Digidata 132x (%s: %s V)"
                                    % (fi, _g(scelto["range_v"] or i["range_v"]))})
            if s["avviso"]:
                avvisi.append(s["avviso"])
            if s["guadagno"] != 1:
                note.append("guadagno %s del canale in WinWCP (%s)" % (_g(s["guadagno"]), s["origine_guadagno"]))
            elif abs((scelto.get("guadagno") or 1.0) - 1.0) > 1e-9:
                note.append("guadagno 1: %s" % s["origine_guadagno"])
        if i["range_v"] and abs(i["range_v"] - 10.0) > 1e-6 and i["tipo"] == DIGIDATA132X:
            avvisi.append("Range ADC in WinWCP %s V (il Digidata 1322A lavora a 10 V)" % _g(i["range_v"]))
    if imp.ini:
        dt = numero(imp.ini.get("DT"))
        if dt and dt > 0:
            f = 1.0 / dt
            dec = fs_acquisizione / f
            if abs(dec - round(dec)) < 1e-6 and round(dec) >= 1:
                valori["salvataggio.frequenza_salvataggio_hz"] = round(f, 6)
                imp.origini["salvataggio.frequenza_salvataggio_hz"] = "winwcp.ini, DT"
                note.append("campionamento di WinWCP %s Hz (DT=%s s): usato per il file filtrato"
                            % (_g(f), imp.ini.get("DT")))
            else:
                note.append("campionamento di WinWCP %s Hz (DT=%s s): non divide %s Hz, il filtrato "
                            "resta a quello di config.ini" % (_g(f), imp.ini.get("DT"), _g(fs_acquisizione)))
    return valori, note, avvisi


def differenze(cfg, valori):
    """[(chiave, valore attuale, valore proposto)] per le sole voci diverse."""
    out = []
    for k, v in sorted(valori.items()):
        a = cfg[k]
        if isinstance(v, float) or isinstance(a, float):
            try:
                if abs(float(a) - float(v)) <= 1e-9 * max(1.0, abs(float(v))):
                    continue
            except (TypeError, ValueError):
                pass
        elif a == v:
            continue
        out.append((k, a, v))
    return out


def applica(cfg, valori):
    """Imposta in cfg (in memoria) i valori proposti; restituisce le differenze."""
    diff = differenze(cfg, valori)
    for k, _, v in diff:
        cfg.imposta(k, v)
    return diff


def _g(v):
    if v is None:
        return "?"
    return ("%g" % v).replace(".", ",")


def all_avvio(cfg, log, chiedi=None, imp=None):
    """Da chiamare all'avvio in modalita' Digidata.  Legge le impostazioni di
    WinWCP, le scrive nel log e, secondo [digidata] impostazioni_winwcp:
      * ignora: non cambia nulla;
      * usa:    applica i valori proposti (in memoria);
      * chiedi: chiama chiedi(testo) -> True/False; con True applica e imposta
                'usa', con False imposta 'ignora' (la scelta va salvata in
                config.ini dal chiamante).
    Restituisce (imp, differenze_applicate, avvisi)."""
    if imp is None:
        imp = leggi()
    for r in imp.righe():
        log.info("WinWCP: %s", r)
    if not imp.trovate:
        return imp, [], []
    valori, note, avvisi = proposta(imp, cfg["digidata.canale_ingresso"],
                                    cfg["digidata.frequenza_acquisizione_hz"])
    for n in note:
        log.info("WinWCP: %s", n)
    for a in avvisi:
        log.warning("WinWCP: %s", a)
    diff = differenze(cfg, valori)
    modo = cfg["digidata.impostazioni_winwcp"]
    diversi = dict((k, v) for k, _, v in diff)
    if not diff or modo == "ignora":
        segna_origini(cfg, imp, valori, diversi, usate=False)
        if diff:
            log.info("WinWCP: valori diversi da config.ini ignorati (impostazioni_winwcp = ignora): %s",
                     ", ".join("%s=%r" % (k, v) for k, _, v in diff))
        return imp, [], avvisi
    if modo == "chiedi":
        testo = ("Ho trovato le impostazioni di WinWCP su questo PC:\n\n%s\n\n"
                 "Valori proposti al posto di quelli di config.ini:\n%s\n\n"
                 "Usarli?  (Si' = usali ora e alle prossime aperture; No = tieni config.ini.  "
                 "Si cambia con [digidata] impostazioni_winwcp in config.ini.)"
                 % ("\n".join(imp.righe()[-12:]),
                    "\n".join("  %s: %s -> %s" % (k, a, v) for k, a, v in diff)))
        if avvisi:
            testo += "\n\nATTENZIONE:\n" + "\n".join("- " + a for a in avvisi)
        si = bool(chiedi(testo)) if chiedi is not None else False
        cfg.imposta("digidata.impostazioni_winwcp", "usa" if si else "ignora")
        if not si:
            segna_origini(cfg, imp, valori, diversi, usate=False)
            log.info("WinWCP: proposta rifiutata, si usa config.ini")
            return imp, [], avvisi
    segna_origini(cfg, imp, valori, diversi, usate=True)
    applicate = applica(cfg, valori)
    for k, a, v in applicate:
        log.info("WinWCP: %s %r -> %r", k, a, v)
    return imp, applicate, avvisi


# chiave di config.ini -> nome del parametro di scala (conversione.righe_scala)
PARAMETRI_SCALA = {"digidata.range_v": "range", "calibrazione.yg": "yg",
                   "calibrazione.guadagno_canale": "guadagno_canale", "calibrazione.yz": "yz",
                   "calibrazione.unita": "unita"}


def scala_per_diagnostica(cfg, canale, fs):
    """Come all'avvio del programma ma senza domande ne' log: con
    impostazioni_winwcp = usa mette in cfg (solo in memoria) i parametri di
    scala di WinWCP; in ogni caso segna in cfg.origini da dove vengono.
    Restituisce le righe di WinWCP lette (o un messaggio)."""
    imp = leggi()
    if not imp.trovate:
        return imp.righe()
    valori, _, _ = proposta(imp, canale, fs)
    diversi = dict((k, v) for k, _, v in differenze(cfg, valori))
    usate = cfg["digidata.impostazioni_winwcp"] == "usa"
    segna_origini(cfg, imp, valori, diversi, usate)
    if usate:
        for k in PARAMETRI_SCALA:
            if k in valori:
                cfg.imposta(k, valori[k])
    return []


def segna_origini(cfg, imp, valori, diversi, usate):
    """Scrive in cfg.origini da dove vengono i parametri di scala (per log e report)."""
    origini = getattr(cfg, "origini", None)
    if origini is None:
        return
    for k, nome in PARAMETRI_SCALA.items():
        if k not in valori:
            continue
        sez, chiave = k.split(".")
        da = imp.origini.get(k, "WinWCP")
        if usate:
            origini[nome] = "WinWCP: %s" % da
        elif k in diversi:
            origini[nome] = "config.ini [%s] %s; WinWCP direbbe %s (%s), non usato" % (
                sez, chiave, _g(valori[k]) if isinstance(valori[k], float) else valori[k], da)
        else:
            origini[nome] = "config.ini [%s] %s, uguale a WinWCP (%s)" % (sez, chiave, da)
