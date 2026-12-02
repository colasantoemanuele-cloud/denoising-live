# Guida per l'utente: usare denoising_live

denoising_live legge il segnale dal Digidata 1322A, lo mostra, lo pulisce dal rumore e lo
salva per WinWCP ed Excel; non manda stimoli. Sessione tipica: **avvia**, **controlla** il
segnale in anteprima, **regola** filtro e scala, **registra**, **ferma**, **apri i file**.
Versione `2026-12-02`. Installazione: GUIDA_COMPLETA; prima prova: GUIDA_RAPIDA.

## 1. Avvio
* **Col Digidata**: icona **denoising_live (Digidata)** sul desktop (o `avvia.bat`).
  Prima chiudere WinWCP, AxoScope e Clampex.
* **Simulazione**, senza scheda: `avvia_simulazione.bat` (serve un file `.wcp` da riprodurre).
* Se chiede la modalità: **Digidata 1322A** o **Simulazione**.
* **Impostazioni di WinWCP** (canale, scala, zero): rispondere **Sì**.
* Le scelte fatte nella finestra restano salvate.

## 2. Barra in alto
* **Avvia anteprima**: mostra il segnale senza salvare, per controllarlo.
* **Avvia registrazione**: salva i file. Servono 200 MB liberi.
* **Pausa (F3)**: non si scrive nulla. **Riprendi (F3)**: stessi file, nuovo record.
* **Ferma**: chiede conferma e chiude i file.
* **Salva con nome... (Ctrl+S)**: prima di registrare, cartella e nome (es. `esp1`). Non
  sovrascrive mai: propone `esp1_2` o un altro nome.
* **Filtro: ON (tasto F2)**: OFF mostra solo il grezzo; si salvano sempre entrambi.
* **Offset (mV)**, **Azzera offset**, **Guadagno**, **Calibra...**: punto 7. Accanto, i
  valori **in uso**.
* **Sorgente...** (solo simulazione): file (**Sfoglia...**), record, canale, velocità,
  salta la coda costante, sovracampiona, aggiungi rumore sintetico.
* **Marker:** testo, poi Invio o **Aggiungi marker** (vuoto = l'ora), per segnare stimoli
  e cambi. Va in `.json`, `.csv` e nome del record WinWCP.
* **Guida (F1)**: questa guida.
* Avvisi: striscia rossa o arancione; un clic la nasconde.

## 3. Barra sopra il grafico
* **Scala Y**: **+** ingrandisce, **-** rimpicciolisce, **▲ (↑)** e **▼ (↓)** spostano
  (scala fissa). **Auto (A)**: scala automatica.
* **Durata**: **- (Ctrl -)** e **+ (Ctrl +)** mostrano da 2 s a 10 minuti.
* **Passato**: **◄ (←)** indietro, **► (→)** avanti, fino a 10 minuti. Il grafico si
  ferma (`PASSATO (non in diretta)`), la registrazione no. **Torna al live (Fine)**.
* Grezzo grigio, filtrato rosso.

## 4. Pannello a destra
* **Filtrato attuale** (**Grezzo attuale** con filtro OFF): il valore di adesso.
* **Filtro digitale**: **Tipo**, **Ordine**, **Taglio (Hz)** (cursore o 1, 2, 5, 10 Hz),
  **Notch (Hz)** con **Applica**; sotto, il ritardo. Punto 6.
* **Filtro analogico LPF-8**: non è comandato. In **Taglio LPF-8 (Hz)** scrivere il
  taglio dello strumento (o `Bypass`), **Applica**: va nei file, con avviso se inadatto.
* **Grafico**: **Aggiornamento (Hz)** (2, 5, 10; 2 se il PC è lento). **Scala Y**
  **automatica** o **fissa:** **min** e **max** (Invio), per confrontare filtro ON e OFF.
* **Cartella dati...** (anche una chiavetta). **Nome automatico**: nomi `AAMMGG_NNN`.
* **Dimensione**: grandezza di scritte e pulsanti.

## 5. Barra di stato
Modalità; `fermo`, `anteprima`, `REGISTRAZIONE` o `PAUSA`; file (prima di registrare
`Prossimo:` e il nome); tempo; `Persi` (deve restare 0); disco libero; `Saturazioni`;
LPF-8; `numpy` o `Python puro` (solo velocità).

## 6. Filtro, notch e picchi
* **Passa-basso**: toglie le oscillazioni veloci. Il predefinito (`bessel`, ordine 4, 5
  Hz, ritardo 65 ms) va bene quasi sempre. Taglio più basso: più pulito, più lento;
  alzarlo per variazioni rapide. Ordine più alto: taglio più netto, più ritardo.
  `butterworth` pulisce di più ma deforma i gradini.
* **Notch**: toglie i 50 Hz della rete; lasciarlo. Altre frequenze con `;` (`50 ; 8,7`).
* **Picchi**: un picco isolato (oltre 500 mV, meno di 50 ms) o un fuori scala non entra
  nel filtrato; automatico, il grezzo resta intatto.
* Ogni cambio vale subito ed è annotato nei file.

## 7. Offset, guadagno e calibrazione
Di solito **non si toccano**: si legge come WinWCP 5.1.6 (risoluzione 0,3 mV). Servono
solo se un riferimento sicuro dà un valore diverso. Valgono per schermo, filtrato e CSV,
mai per il grezzo. Regolarli prima di registrare.
* Errore fisso (es. sempre 2 mV in più): **Offset (mV)**, frecce o valore e **Applica**
  (da -200 a +200 mV). **Azzera offset** lo riporta a 0.
* Errore che cresce col segnale: **Guadagno** (0,5-2, passo 0,001) e **Applica**.
* **Calibra...** (in anteprima): dare all'ingresso un valore noto, scriverlo in **Punto
  1**, **Misura** (2 s); idem **Punto 2**, almeno 20 mV più in là; **Applica** o **Annulla**.

## 8. File prodotti
Cartella `C:\denoising_live\dati_registrati`; nome automatico o scelto.
* `_raw.wcp`: grezzo intatto, 1000 Hz. Si apre con WinWCP (**File → Open**).
* `_filt.wcp`: filtrato, 125 Hz, con offset e guadagno; stessi record del grezzo. WinWCP.
* `.csv`: come si vedeva, una riga ogni 8 ms (tempo, mostrato, grezzo, filtrato, filtro,
  offset, guadagno, marker). Excel. Il filtrato è in ritardo di 65 ms.
* `.json`: impostazioni, marker, pause e cambi. Blocco note.
* Log (`C:\denoising_live\log`): cosa è successo.
* Scrittura ogni secondo: se il PC si spegne si perde al massimo un secondo.

## 9. Problemi comuni
* `Scheda occupata`: chiudere WinWCP e simili.
* `Nessun Digidata trovato`: scheda spenta o scollegata; accenderla, riavviare il PC.
* `Driver Digidata`: driver mancante; **Diagnostica Digidata**, mandare il report.
* `Spazio insufficiente`, `Cartella non scrivibile`: **Cartella dati...** e sceglierne un'altra.
* `ERRORE DI SCRITTURA SU DISCO`: l'acquisizione continua; fermare e cambiare cartella.
* `Campioni persi`: PC lento; chiudere altri programmi, **Aggiornamento (Hz)** 2.
* `Offset non applicato`: il canale non è in mV.
* `Valori troncati`: offset o guadagno troppo grandi; ridurli.
* `Nome non valido`: togliere `\ / : * ? < > |` e virgolette.
* Grafico fermo: si guarda il passato; **Torna al live (Fine)**.
* Grafico piatto o solo rumore: ingresso sbagliato; rifare la diagnostica.
* Altro: foto dello schermo, poi **Raccogli risultati** e mandare la cartella.

## 10. Scorciatoie
* **F1** guida; **F2** filtro ON/OFF; **F3** pausa e ripresa; **Ctrl+S** salva con nome.
* **+** e **-** scala Y; **↑** e **↓** sposta la scala; **A** scala automatica.
* **Ctrl +** e **Ctrl -** durata; **←** e **→** passato; **Fine** torna al live.
* **Invio** in una casella = **Applica**. Scrivendo in una casella i tasti del grafico
  non valgono: cliccare prima sul grafico.
