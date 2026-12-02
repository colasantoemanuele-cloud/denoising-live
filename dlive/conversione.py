# -*- coding: utf-8 -*-
"""Conversione conteggi ADC -> unita' del canale (mV), IDENTICA a WinWCP 5.1.6.

Dai sorgenti di WinWCP 5.1.6 (WinWCPXE, commit "V5.1.6 on web site" del
16/03/2016, e SESComponentsXE dello stesso giorno; dettagli e righe in
docs/analisi_sorgenti.md, sezione H):

  * dd1320.pas, Digidata 132x: un solo range di +/-10 V, ADCMinValue = -32678,
    ADCMaxValue = -ADCMinValue - 1 = 32677;
  * SESLabIO.pas, SetADCChannelVoltsPerUnits / SetADCChannelGain:
        UnitsPerBit := Range / (VoltsPerUnit * Gain * (ADCMaxValue + 1))
    (tutti Single; VoltsPerUnit = 0 o Gain = 0 diventano 1);
  * REC.PAS, UpdateChannelSettings (a ogni giro del timer in attesa e a ogni
    sweep): VoltsPerUnit e Gain vengono da Amplifier.GetChannelSettings
    (AmpModule.pas): senza amplificatore Gain = 1 e V/unita' quella del
    canale (lab interface settings.xml); con l'amplificatore "manuale" V/unita'
    e guadagno sono quelli di amplifier settings.xml;
  * ScopeDisplay: valore mostrato = (conteggi - zero) * UnitsPerBit, con zero =
    ZEROLEVEL del canale (intero, conteggi).

Quindi, per il Digidata 1322A:

    valore = (conteggi - YZ) * 10 / (V_per_unita * guadagno * 32678)

Il programma usava ADCMAX = 32677 al denominatore (come la guida di WinWCP e
neo): differenza proporzionale di 1/32678 = 0,0031 %.  Ora usa la formula
del codice, con il fattore arrotondato a Single come fa WinWCP.
"""
import struct

ADCMAX_1322A = 32677          # dd1320.pas: ADCMaxValue = -ADCMinValue - 1, ADCMinValue = -32678
RANGE_1322A_V = 10.0          # dd1320.pas: ADCVoltageRanges[0] := 10.0 (unico range)
ORIGINE_ADCMAX = "dd1320.pas di WinWCP 5.1.6 (Digidata 132x: ADCMaxValue = 32677)"


def singolo(x):
    """x arrotondato a Single (float32), il tipo dei fattori di scala di WinWCP."""
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


def unita_per_bit(range_v=RANGE_1322A_V, volt_per_unita=0.001, guadagno=1.0, adcmax=ADCMAX_1322A):
    """Unita' per conteggio come SESLabIO.GetADCChannelUnitsPerBit (Single)."""
    vpu = singolo(volt_per_unita)
    if vpu == 0.0:                       # SetADCChannelVoltsPerUnits: if Value = 0.0 then Value := 1.0
        vpu = 1.0
    g = singolo(guadagno)
    if abs(g) < 1e-10:                   # SetADCChannelGain: if Value = 0.0 then Value := 1.0
        g = 1.0
    return singolo(singolo(range_v) / (vpu * g * (int(adcmax) + 1)))


def unita_per_conteggio(cal):
    """Fattore della calibrazione di un dispositivo (dict con ad, adcmax, yg,
    guadagno_canale): yg = V per unita', guadagno_canale = guadagno di WinWCP."""
    cal = cal or {}
    return unita_per_bit(cal.get("ad", RANGE_1322A_V), cal.get("yg", 0.001),
                         cal.get("guadagno_canale", 1.0), cal.get("adcmax", ADCMAX_1322A))


def valore(conteggi, cal):
    """Valore letto (come lo mostra WinWCP) per un conteggio ADC."""
    return (conteggi - (cal or {}).get("yz", 0.0)) * unita_per_conteggio(cal)


def yg_file(cal):
    """YG da scrivere nei .wcp (V per unita' comprensivo del guadagno): WinWCP
    scrive YG = V/unita' e mette il guadagno nel range del record (10 V /
    guadagno); con YG = V/unita' x guadagno e range 10 V la scala e' identica."""
    cal = cal or {}
    return cal.get("yg", 0.001) * (cal.get("guadagno_canale", 1.0) or 1.0)


def calibrazione_da_config(cfg):
    """Calibrazione del Digidata dai valori di config.ini (eventualmente presi da
    WinWCP all'avvio), con l'origine di ogni parametro di scala."""
    origini = dict(getattr(cfg, "origini", {}) or {})
    origini["adcmax"] = ORIGINE_ADCMAX
    return {"yg": cfg["calibrazione.yg"], "guadagno_canale": cfg["calibrazione.guadagno_canale"],
            "yz": cfg["calibrazione.yz"], "unita": cfg["calibrazione.unita"],
            "nome": cfg["calibrazione.nome_canale"], "ad": cfg["digidata.range_v"],
            "adcmax": ADCMAX_1322A, "origini": origini}


def _g(v, cifre=8):
    return (("%." + str(cifre) + "g") % v).replace(".", ",")


def righe_scala(cal, origini=None, guadagno=1.0, offset_mv=0.0):
    """Descrizione dei parametri di scala in uso e della loro origine (log,
    report della diagnostica, JSON).  origini: {parametro: testo}."""
    cal = cal or {}
    o = dict(origini or {})
    upb = unita_per_conteggio(cal)
    unita = cal.get("unita", "mV")
    r = ["Scala di lettura (formula di WinWCP 5.1.6): valore = (conteggi - YZ) x range / "
         "(V/unita' x guadagno x (ADCMAX + 1))",
         "  range         = %s V   [%s]" % (_g(cal.get("ad", RANGE_1322A_V)), o.get("range", "config.ini [digidata] range_v")),
         "  ADCMAX        = %d    [%s]" % (cal.get("adcmax", ADCMAX_1322A), o.get("adcmax", ORIGINE_ADCMAX)),
         "  V/unita' (YG) = %s V/%s   [%s]" % (_g(cal.get("yg", 0.001)), unita,
                                              o.get("yg", "config.ini [calibrazione] yg")),
         "  guadagno      = %s   [%s]" % (_g(cal.get("guadagno_canale", 1.0)),
                                         o.get("guadagno_canale", "config.ini [calibrazione] guadagno_canale")),
         "  zero (YZ)     = %s conteggi   [%s]" % (_g(cal.get("yz", 0.0)), o.get("yz", "config.ini [calibrazione] yz")),
         "  unita'        = %s   [%s]" % (unita, o.get("unita", "config.ini [calibrazione] unita")),
         "  => 1 conteggio = %s %s (fattore Single come WinWCP)" % (_g(upb, 9), unita),
         "Correzione facoltativa: mostrato = letto x guadagno + offset; guadagno %s, offset %s mV   "
         "[config.ini [calibrazione] guadagno e offset_mv]" % (("%.3f" % guadagno).replace(".", ","),
                                                                 _g(offset_mv, 6))]
    return r
