# -*- coding: utf-8 -*-
"""Scala di lettura identica a WinWCP 5.1.6 (docs/analisi_sorgenti.md, sezione H)
e importazione di tutti i parametri di scala dalle impostazioni di WinWCP."""
import io
import struct

import pytest

from dlive import config, conversione, winwcp_impostazioni as WI

import test_fase5 as F5


# ------------------------------------------------- riferimento dai sorgenti
def _single(x):
    """Variabile Delphi di tipo Single."""
    return struct.unpack("<f", struct.pack("<f", x))[0]


class SESLabIORiferimento(object):
    """Le righe di SESLabIO.pas / dd1320.pas che fanno la scala, ricopiate a
    parte (non usa dlive.conversione)."""

    def __init__(self):
        # dd1320.pas:457-465
        self.ADCVoltageRange = _single(10.0)
        self.ADCMinValue = -32678
        self.ADCMaxValue = -self.ADCMinValue - 1
        self.VoltsPerUnit = _single(0.001)
        self.Gain = _single(1.0)
        self.UnitsPerBit = 0.0
        self._aggiorna()

    def _aggiorna(self):
        # FADCChannelUnitsPerBit[Chan] := FADCChannelVoltageRanges[Chan] /
        #   (FADCChannelVoltsPerUnits[Chan]*FADCChannelGain[Chan]*(FADCMaxValue+1))
        self.UnitsPerBit = _single(self.ADCVoltageRange /
                                   (self.VoltsPerUnit * self.Gain * (self.ADCMaxValue + 1)))

    def SetADCChannelVoltsPerUnits(self, v):
        v = _single(v)
        self.VoltsPerUnit = 1.0 if v == 0.0 else v
        self._aggiorna()

    def SetADCChannelGain(self, v):
        v = _single(v)
        self.Gain = 1.0 if v == 0.0 else v
        self._aggiorna()

    def mostrato(self, adc, zero):
        # ScopeDisplay: (ADC - Zero) * UnitsPerBit
        return (adc - zero) * self.UnitsPerBit


CASI = [(0.001, 1.0, 0), (0.001, 10.0, 0), (0.01, 1.0, -12), (0.0005, 2.0, 7), (1.0, 1.0, 0),
        (0.0, 1.0, 0), (0.001, 0.0, 3), (0.1234567, 3.3, 100)]


@pytest.mark.parametrize("vpu,gain,zero", CASI)
def test_conversione_identica_a_winwcp_su_tutti_i_conteggi(vpu, gain, zero):
    ref = SESLabIORiferimento()
    ref.SetADCChannelVoltsPerUnits(vpu)
    ref.SetADCChannelGain(gain)
    cal = {"ad": 10.0, "adcmax": 32677, "yg": vpu, "guadagno_canale": gain, "yz": zero}
    assert conversione.unita_per_conteggio(cal) == ref.UnitsPerBit
    for c in range(-32768, 32768):
        assert conversione.valore(c, cal) == ref.mostrato(c, zero)


def test_valori_noti_e_differenza_dalla_versione_precedente():
    upb = conversione.unita_per_bit(10.0, 0.001, 1.0)
    assert upb == pytest.approx(10.0 / (0.001 * 32678), rel=1e-7)        # 0,30601628 mV
    vecchio = 10.0 / (32677 * 0.001)
    # 0,003 % (proporzionale); il resto e' l'arrotondamento a Single di 0,001 (5e-8)
    assert (vecchio - upb) / upb == pytest.approx(1.0 / 32677, rel=2e-3)
    assert abs(32677 * (vecchio - upb)) < 0.31                            # meno di 1 conteggio a fondo scala
    assert conversione.valore(0, {"yz": 0.0}) == 0.0                      # nessuna differenza fissa


def test_file_wcp_con_yg_comprensivo_del_guadagno():
    """WinWCP scrive YG = V/unita' e range 10/guadagno; noi YG = V/unita' x
    guadagno e range 10: la scala del file e' la stessa."""
    cal = {"yg": 0.01, "guadagno_canale": 10.0}
    assert conversione.yg_file(cal) == pytest.approx(0.1)
    assert 10.0 / (0.01 * 32678) / 10.0 == pytest.approx(10.0 / (conversione.yg_file(cal) * 32678))


def test_righe_scala_dicono_valore_e_origine():
    cal = {"ad": 10.0, "adcmax": 32677, "yg": 0.001, "guadagno_canale": 1.0, "yz": 5.0, "unita": "mV"}
    r = "\n".join(conversione.righe_scala(cal, {"yz": "WinWCP: lab interface settings.xml, Ch.0 ZEROLEVEL"},
                                          1.002, -1.5))
    assert "ZEROLEVEL" in r and "config.ini [calibrazione] yg" in r and "dd1320.pas" in r
    assert "32677" in r and "1,002" in r and "-1,5" in r and "0,3060162" in r


# --------------------------------------------- impostazioni di WinWCP
def _amp_xml(amp):
    parti = ['<?xml version="1.0"?>\r\n<AMPLIFIERSETTINGS>']
    for n, tipo, x1, scala, unita, sx1, sscala in amp:
        parti.append('<AMPLIFIER><NUMBER>%d</NUMBER><AMPTYPE>%d</AMPTYPE><GAINCOMMANDCHANNEL>0'
                     '</GAINCOMMANDCHANNEL><PRIMARYOUTPUTCHANNEL>%d</PRIMARYOUTPUTCHANNEL>'
                     '<PRIMARYCHANNELSCALEFACTORX1GAIN>%s</PRIMARYCHANNELSCALEFACTORX1GAIN>'
                     '<PRIMARYCHANNELSCALEFACTOR>%s</PRIMARYCHANNELSCALEFACTOR>'
                     '<PRIMARYCHANNELUNITS>%s</PRIMARYCHANNELUNITS>'
                     '<SECONDARYOUTPUTCHANNEL>%d</SECONDARYOUTPUTCHANNEL>'
                     '<SECONDARYCHANNELSCALEFACTORX1GAIN>%s</SECONDARYCHANNELSCALEFACTORX1GAIN>'
                     '<SECONDARYCHANNELSCALEFACTORX1>%s</SECONDARYCHANNELSCALEFACTORX1>'
                     '<SECONDARYCHANNELUNITS>mV</SECONDARYCHANNELUNITS></AMPLIFIER>'
                     % (n, tipo, 2 * n, x1, scala, unita, 2 * n + 1, sx1, sscala))
    parti.append('</AMPLIFIERSETTINGS>\r\n')
    return "".join(parti)


def _doc(tmp_path, xml_canali, amp=None):
    doc = F5._doc_condivisi(tmp_path, xml=xml_canali)
    if amp is not None:
        p = tmp_path / "All Users" / "Documenti" / "WinWCP" / "amplifier settings.xml"
        p.write_bytes(_amp_xml(amp).encode("utf-8"))
    return WI.leggi(WI.cerca(documenti=[doc], programmi=[]))


def test_senza_amplificatore_il_gain_dell_xml_non_conta(tmp_path):
    imp = _doc(tmp_path, F5._xml([("Vm", "mV", "0,001", "10", 2)]))
    v, _, avv = WI.proposta(imp)
    assert v["calibrazione.yg"] == 0.001 and v["calibrazione.guadagno_canale"] == 1.0 and not avv
    assert "non conta" in imp.origini["calibrazione.guadagno_canale"]
    assert v["calibrazione.yz"] == 0.0 and v["digidata.range_v"] == 10.0


def test_amplificatore_manuale(tmp_path):
    imp = _doc(tmp_path, F5._xml([("Im", "pA", "0,001", "1", 0), ("Vm", "mV", "0,001", "1", 1)]),
               amp=[(0, WI.AMP_MANUALE, "0,0005", "0,005", "pA", "0,01", "0,02")])
    assert imp.amplificatori[0]["primaria_x1"] == 0.0005
    v, _, avv = WI.proposta(imp, canale_attuale=0)
    assert v["calibrazione.yg"] == 0.0005 and v["calibrazione.guadagno_canale"] == pytest.approx(10.0)
    assert v["calibrazione.unita"] == "pA" and not avv
    assert "amplifier settings.xml" in imp.origini["calibrazione.yg"]
    v, _, _ = WI.proposta(imp, canale_attuale=1)         # uscita secondaria
    assert v["calibrazione.yg"] == 0.01 and v["calibrazione.guadagno_canale"] == pytest.approx(2.0)


def test_amplificatore_con_telegrafo_avvisa(tmp_path):
    imp = _doc(tmp_path, F5._xml([("Vm", "mV", "0,001", "5", 2)]),
               amp=[(0, 3, "1", "1", "mV", "1", "1")])
    v, _, avv = WI.proposta(imp)
    assert v["calibrazione.guadagno_canale"] == 5.0 and avv and "guadagno" in avv[0]


def test_origini_all_avvio(tmp_path):
    doc = F5._doc_condivisi(tmp_path, xml=F5._xml([("Vm", "mV", "0,002", "1", 2)]))
    for modo, attesa in (("usa", "WinWCP: lab interface settings.xml"),
                         ("ignora", "config.ini [calibrazione] yg; WinWCP direbbe")):
        cfg = config.carica_o_crea(str(tmp_path / ("c_%s.ini" % modo)), base=str(tmp_path))
        cfg.imposta("digidata.impostazioni_winwcp", modo)
        import logging
        orig = WI.cerca
        try:
            WI.cerca = lambda **k: orig(documenti=[doc], programmi=[])
            WI.all_avvio(cfg, logging.getLogger("test"), chiedi=lambda t: True)
        finally:
            WI.cerca = orig
        assert cfg.origini["yg"].startswith(attesa), cfg.origini
        assert cfg["calibrazione.yg"] == (0.002 if modo == "usa" else 0.001)
        cal = conversione.calibrazione_da_config(cfg)
        assert cal["origini"]["adcmax"] == conversione.ORIGINE_ADCMAX
        assert "range" in cfg.origini and "yz" in cfg.origini


def test_config_guadagno_canale():
    assert any(v[1] == "guadagno_canale" for v in config.VOCI)
    assert any(v[1] == "guadagno" and v[0] == "calibrazione" for v in config.VOCI)


def test_diagnostica_scrive_la_scala(tmp_path):
    """La conversione della diagnostica e' quella del programma."""
    t = io.open(F5.__file__.replace("test_fase5.py", "../diagnostica_digidata.py"), encoding="utf-8").read()
    assert "10.0 / 32677" not in t and "conversione.unita_per_conteggio(cal)" in t
    assert "righe_scala" in t
