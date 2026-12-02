# Guida per l'utente: usare denoising_live

Questa guida spiega **tutte le funzioni** del programma, per chi non programma.
Vale per `denoising_live versione 2026-12-02` (la versione è scritta nella finestra nera
e nel file di log). Come installarlo: GUIDA_COMPLETA. La prima prova in laboratorio:
GUIDA_RAPIDA. Questa guida si apre anche dal programma: pulsante **Guida (F1)**.

## 1. A cosa serve

denoising_live legge il segnale dal Digidata 1322A (lo stesso che usa WinWCP), lo mostra
in un grafico e lo pulisce dal rumore mentre arriva. Durante la registrazione salva:

* il segnale **grezzo**, intatto, a 1000 campioni al secondo (file `_raw.wcp`);
* il segnale **filtrato**, pulito, a 125 campioni al secondo (file `_filt.wcp`);
* un file `.json` con le impostazioni e gli eventi (marker, pause, cambi);
* un file `.csv` per Excel con quello che si vedeva a schermo.

I file `.wcp` si aprono con WinWCP. Il programma legge soltanto dal Digidata: non manda
stimoli.

## 2. Avviare il programma

* **Col Digidata**: doppio clic sull'icona **denoising_live (Digidata)** del desktop (o su
  `avvia.bat` nella cartella `C:\denoising_live`). Accendere il Digidata prima del PC e
  chiudere WinWCP, AxoScope e Clampex: la scheda si usa da un solo programma alla volta.
* All'avvio può comparire **Impostazioni di WinWCP**: il programma ha letto le impostazioni
  di WinWCP (canale, scala, zero) e chiede se usarle. Rispondere **Sì** (vedi il punto 9).
* **Simulazione** (per provare senza scheda): `avvia_simulazione.bat`. Riproduce un file
  `.wcp` già registrato; il pulsante **Sorgente...** sceglie file, record,
  canale, velocità e se aggiungere rumore finto. In simulazione tutto il resto funziona
  come col Digidata.

## 3. La finestra

* **Barra in alto**: avvio e fine, pausa, salva con nome, filtro ON/OFF, offset, guadagno,
  marker, guida. Se la finestra è stretta va a capo da sola.
* **Barra sopra il grafico**: scala Y, durata mostrata, passato (punto 6).
* **Grafico**: in grigio il grezzo, in rosso il filtrato. A sinistra i valori (mV), sotto i
  secondi.
* **Pannello a destra**: valore attuale in grande, filtro digitale, filtro LPF-8, grafico;
  in fondo **Cartella dati...**, **Nome automatico** e **Dimensione**. Se non ci sta in
  altezza scorre con la rotella.
* **Barra di stato in basso**: modalità; `fermo`, `anteprima`, `REGISTRAZIONE` o `PAUSA`;
  nome del file (quando non si registra, `Prossimo:` e il nome della prossima
  registrazione); tempo; `Persi` (campioni che il PC non ha letto in tempo: deve restare
  0); spazio libero su disco; `Saturazioni`; filtro LPF-8 dichiarato; `numpy` o
  `Python puro` (modo di calcolo, cambia solo la velocità).
* **Avvisi**: compaiono in una striscia rossa o arancione sotto la barra in alto; un clic
  la nasconde.
* **Dimensione interfaccia** (menu **Dimensione** in fondo al pannello a destra):
  ingrandisce o rimpicciolisce scritte e pulsanti; resta salvata.

## 4. Anteprima, registrazione, pausa

* **Avvia anteprima**: il segnale scorre nel grafico ma **non si salva nulla**.
* **Avvia registrazione**: salva i file (se l'anteprima non era partita, parte da sola).
  Prima controlla che nella cartella dei dati ci siano almeno 200 MB liberi.
* **Pausa (F3)**: durante la registrazione. L'acquisizione e il grafico continuano, ma non
  si scrive **nulla** in nessun file. Il pulsante diventa **Riprendi (F3)**: la
  registrazione continua **negli stessi file**, da un nuovo record (come in WinWCP).
  Pausa e ripresa, con l'ora, sono scritte nel log, nel `.json` e nel `.csv`; il record
  chiuso dalla pausa ha come nome `pausa ...s` (la sua durata).
* **Ferma**: chiede conferma, chiude i file e ferma l'acquisizione.
* **Marker**: scrivere un testo nella casella **Marker:** e premere **Invio** (o
  **Aggiungi marker**); vuota = l'ora. Il marker va nel `.json`, nel `.csv` e diventa il
  nome del record in WinWCP (`M:testo`).
* I file si scrivono ogni secondo: se il PC si spegne di colpo si perde al massimo
  l'ultimo secondo, e i file restano leggibili.

## 5. Il filtro

Il filtro lavora sempre, anche quando non si vede; i cambi valgono subito, anche durante
la registrazione (sono annotati nel `.json` e nel `.csv`).

* **Filtro ON/OFF (F2)**, in alto: cambia **solo il grafico**. Con OFF si vede solo il
  grezzo (traccia scura) e il valore a destra diventa "Grezzo attuale". Si salvano sempre
  grezzo e filtrato; il `.csv` annota ogni cambio (`filtro ON` / `filtro OFF`).
* **Passa-basso** (riquadro **Filtro digitale**): toglie le oscillazioni veloci.
  * **Tipo**: `bessel` (predefinito: i gradini non sovraelongano) o `butterworth` (taglia
    di più ma sovraelonga).
  * **Ordine**: da 1 a 10 (predefinito 4). Più alto = taglio più netto, più ritardo.
  * **Taglio (Hz)**: il cursore (da 0,5 a 30 Hz) o i pulsanti 1, 2, 5, 10 Hz. Più basso =
    più pulito ma più lento. Predefinito 5 Hz.
  * Sotto c'è scritto il **ritardo** del filtrato rispetto al grezzo (circa 65 ms con le
    impostazioni predefinite) e quanto attenua il rumore.
* **Notch (Hz)**: toglie una frequenza precisa, di solito il **50 Hz** della rete
  elettrica. Più frequenze separate da `;` (es. `50 ; 8,7`); vuoto = nessun notch.
  Premere **Applica**.
* **Picchi e saturazione**: automatici. Un picco isolato (oltre 500 mV, più breve di
  50 ms) o un valore fuori scala della scheda non entra nel filtrato: si usa l'ultimo
  valore buono. Il **grezzo resta intatto**. Il numero di eventi è in `Saturazioni`.
* **Filtro analogico LPF-8**: il programma **non comanda** l'LPF-8. Nella casella
  **Taglio LPF-8 (Hz)** si scrive il taglio impostato sullo strumento (o `Bypass`) e si
  preme **Applica**: serve
  solo ad annotarlo nei file e ad avvisare se il segnale rischia di essere falsato
  (aliasing) o se il taglio digitale è più alto di quello dell'LPF-8.

## 6. Il grafico: scala, durata, passato

Barra sopra il grafico (il tasto è tra parentesi):

* **Scala Y**: **+** ingrandisce (2 volte), **-** rimpicciolisce, **▲ (↑)** e **▼ (↓)**
  spostano la finestra in alto o in basso di un quarto. Questi pulsanti passano alla
  **scala fissa** e scrivono i limiti nel riquadro **Grafico**. **Auto (A)** torna alla
  scala automatica.
* Nel riquadro **Grafico** (a destra) si sceglie **Scala Y automatica** o **Scala Y fissa**
  (con **min** e **max** scritti a mano, poi Invio). La scala fissa serve a confrontare
  filtro ON e OFF.
* **Durata**: **- (Ctrl -)** e **+ (Ctrl +)** scelgono quanti secondi mostrare: 2, 5, 10,
  30 s, 1, 2, 5, 10 minuti.
* **Passato**: **◄ (←)** torna indietro di mezza finestra, **► (→)** va avanti. Il
  grafico si ferma, in alto compare in arancione `PASSATO (non in diretta)` con i minuti
  dall'avvio, e il pulsante **Torna al live (Fine)** diventa arancione. Acquisizione e
  registrazione intanto **continuano**. In memoria ci sono gli **ultimi 10 minuti**.
  **Torna al live (Fine)** (o andare avanti fino in fondo) riporta il grafico in diretta.
* **Aggiornamento (Hz)**: quante volte al secondo si ridisegna (2, 5 o 10). Se il PC è
  lento scegliere 2.
* I tasti del grafico non funzionano mentre si scrive in una casella (offset, marker...):
  cliccare sul grafico o su uno spazio vuoto prima.

## 7. Nome e cartella dei file

* Senza scelte il nome è automatico, come in WinWCP: `AAMMGG_NNN` (data del PC e un
  numero), per esempio `261202_001_raw.wcp`.
* **Salva con nome... (Ctrl+S)**: prima di registrare si scelgono cartella e nome, per
  esempio `esperimento1`. I file saranno `esperimento1_raw.wcp`, `esperimento1_filt.wcp`,
  `esperimento1.json` e `esperimento1.csv`. Si scrive solo il nome (eventuali estensioni
  come `.wcp` si tolgono da sole).
* **I file non si sovrascrivono mai**: se il nome esiste già il programma lo dice e
  propone `esperimento1_2` (Sì) oppure di sceglierne un altro (No). Le registrazioni
  successive con lo stesso nome diventano `_2`, `_3`, ...
* La barra di stato in basso, quando non si registra, mostra **Prossimo file**
  (`Prossimo: esperimento1`, oppure `(auto)` per il nome automatico). In fondo al pannello
  a destra: **Nome automatico** torna ai nomi `AAMMGG_NNN`; **Cartella dati...** cambia solo
  la cartella (anche una chiavetta).
* Il nome usato è scritto nel log e nel `.json` (`nome_base`, `nome_scelto`).

## 8. I file prodotti e come aprirli

Cartella predefinita: `C:\denoising_live\dati_registrati`.

* **`_raw.wcp`** (grezzo, 1000 Hz) e **`_filt.wcp`** (filtrato, 125 Hz): in WinWCP menu
  **File → Open**. Hanno gli stessi record da circa 59 s: il record N del grezzo copre lo
  stesso tempo del record N del filtrato. L'ultimo record e quello chiuso da una pausa
  sono completati ripetendo l'ultimo valore; la parte vera è scritta nel loro nome
  (`parz 12,3s`, `pausa 12,3s`). Il filtrato contiene offset e guadagno (punto 10), il
  grezzo mai.
* **`.json`**: testo con tutte le impostazioni, i marker, le pause, i cambi di filtro,
  offset e guadagno, la scala di lettura e da dove viene. Si apre con il Blocco note.
* **`.csv`** ("come lo vede l'operatore"): doppio clic lo apre in Excel in italiano. Le
  prime righe, con `#`, dicono data, versione, nomi dei due `.wcp`, frequenza e ritardo
  del filtro. Poi una riga ogni 8 ms (125 al secondo) con le colonne:
  * `tempo_s`: secondi dall'inizio della registrazione (le pause sono comprese: dopo una
    pausa il tempo salta);
  * `mostrato_mV`: il valore che si vedeva, cioè il filtrato con il filtro ON e il grezzo
    con il filtro OFF;
  * `grezzo_mV` e `filtrato_mV`: entrambi, dello **stesso istante** di acquisizione (come
    nei `.wcp` e nel grafico): il filtrato è quindi in ritardo sul grezzo di circa 65 ms;
  * `filtro`: ON o OFF; `offset_mV` e `guadagno` in uso;
  * `marker`: `filtro ON`/`filtro OFF`, cambi del filtro, di offset e guadagno, `PAUSA`,
    `RIPRESA` e i marker scritti a mano.

  Tutti i valori del CSV sono come a schermo (letto x guadagno + offset). Separatore `;`
  e virgola decimale (modificabili in config.ini). Se il PC si spegne di colpo il file
  resta valido: manca al massimo l'ultimo secondo.
* **Log** (`C:\denoising_live\log`): cosa è successo, con l'ora. Serve per capire i
  problemi; **Raccogli risultati** lo copia insieme al resto.

## 9. Lettura uguale a WinWCP

Il programma trasforma i numeri della scheda in mV con **la stessa formula di WinWCP
5.1.6**, ricavata dal suo codice sorgente:

* valore = (conteggi - zero) x 10 V / (V per unità x guadagno x 32678).
* Zero, V per unità, guadagno e unità vengono dalle impostazioni di WinWCP (`winwcp.ini`,
  `lab interface settings.xml`, `amplifier settings.xml`), se all'avvio si risponde
  **Sì** (o se in config.ini `impostazioni_winwcp = usa`); altrimenti da config.ini.
* All'avvio il log elenca **ogni parametro della scala e da dove viene**; lo stesso fa la
  diagnostica (`report_diagnostica.txt`, passo 1b) e il `.json` della registrazione.
* Un conteggio della scheda vale circa **0,3 mV** (0,306 mV con 1 mV per unità): è la
  **risoluzione**, cioè la differenza più piccola che si può vedere.

## 10. Offset, guadagno e calibrazione

Servono solo se il valore letto non coincide con un riferimento sicuro (per esempio un
elettrometro). Si regolano **una volta**, prima di registrare, e restano salvati in
config.ini. Valgono per lo schermo, il file filtrato e il CSV; **il file grezzo non
cambia mai**.

* valore mostrato = letto x **guadagno** + **offset**.
* **Errore fisso** (sempre uguale, per esempio sempre 2 mV in più) = **offset**. Casella
  **Offset (mV)**: frecce (passi di 0,1 mV) o scrivere il valore e premere **Applica**;
  da -200 a +200 mV. **Azzera offset** lo riporta a 0.
* **Errore proporzionale** (cresce col segnale, per esempio 1 % in più) = **guadagno**.
  Casella **Guadagno**: frecce (passi di 0,001) o scrivere e premere **Applica**; da 0,5 a
  2; predefinito 1,000 (nessuna correzione).
* Accanto è scritto cosa è **in uso**. Ogni cambio è nel log; durante la registrazione
  anche nel `.json` e nel `.csv`. Cambiarli **durante** la registrazione lascia un gradino
  nel file filtrato.
* **Calibra...** (calibrazione a due punti), ad anteprima avviata:
  1. applicare all'ingresso un primo valore vero noto, scriverlo in **Punto 1** e premere
     **Misura** (media di 2 secondi);
  2. lo stesso con un secondo valore, distante almeno 20 mV (**Punto 2**);
  3. il programma calcola guadagno e offset e li mostra; si applicano solo premendo
     **Applica** (**Annulla** non cambia nulla).

  Punti troppo vicini o risultati assurdi (guadagno fuori da 0,5-2, offset oltre 200 mV)
  vengono rifiutati con la spiegazione. Funziona solo per i canali in mV.

## 11. Tasti

* **F1** guida; **F2** filtro ON/OFF; **F3** pausa / riprendi; **Ctrl+S** salva con nome.
* **+** e **-** scala Y; **↑** e **↓** sposta la scala Y; **A** scala automatica.
* **Ctrl +** e **Ctrl -** durata mostrata; **←** e **→** passato; **Fine** torna al live.
* **Invio** nelle caselle (offset, guadagno, marker, notch, LPF-8, min e max) = Applica.

## 12. config.ini

Il file `C:\denoising_live\config.ini` contiene le impostazioni; si apre con il Blocco
note. Quasi tutto si cambia dalla finestra, che lo salva da sola. Ogni voce ha sopra una
spiegazione. Le voci principali:

* `[generale]` `modalita` (chiedi, simulazione, digidata); `cartella_dati`;
  `cartella_log`; `spazio_minimo_mb` (200).
* `[digidata]` `canale_ingresso` (ingresso del segnale, di solito 2; lo controlla la
  diagnostica); `frequenza_acquisizione_hz` (1000); `range_v` (10);
  `impostazioni_winwcp` (chiedi, usa, ignora); `percorso_dll` (vuoto = ricerca
  automatica); le altre voci sono tecniche.
* `[filtro]` `tipo`, `ordine`, `taglio_hz`, `notch_hz`, `q_notch`;
  `soglia_saturazione`, `soglia_picchi_mv`, `durata_max_picco_ms` (picchi).
* `[salvataggio]` `frequenza_salvataggio_hz` (125); `durata_record_s` (60);
  `intervallo_scrittura_s` (1); `csv` (si / no); `separatore_csv` (punto_e_virgola,
  virgola, tab); `decimale_csv` (virgola, punto); `separatore_decimale` (dei `.wcp`).
* `[calibrazione]` scala di WinWCP: `yg` (V per unità), `guadagno_canale`, `yz` (zero),
  `unita`, `nome_canale`; correzione: `offset_mv` e `guadagno`.
* `[lpf8]` `taglio_hz` (dichiarato); `guadagno` (quello impostato sull'LPF-8).
* `[grafico]` `finestra_s`; `aggiornamento_hz`; `scala_y` (auto, fissa); `y_min`, `y_max`.
* `[interfaccia]` `dimensione` (auto o una percentuale).

Se un valore è sbagliato il programma all'avvio dice quale e non parte: correggerlo e
riavviare.

## 13. Errori comuni

* **Scheda occupata** / nessun campione: chiudere WinWCP, AxoScope o Clampex e riprovare.
* **Driver Digidata** (DLL non trovata): eseguire **Diagnostica Digidata** e mandare
  `report_diagnostica.txt`.
* **Spazio insufficiente** o **Cartella non scrivibile**: scegliere un'altra cartella
  (**Cartella dati...** o **Salva con nome...**).
* **ERRORE DI SCRITTURA SU DISCO** (striscia rossa): l'acquisizione continua, i dati
  restano in memoria e si riprova; controllare il disco o fermare e cambiare cartella.
* **Campioni persi**: il PC non ha letto in tempo; chiudere altri programmi e mettere
  **Aggiornamento (Hz)** a 2.
* **Offset non applicato**: il canale non è in mV (l'offset vale solo per le tensioni).
* **valori troncati**: offset o guadagno portano il filtrato fuori dal massimo del file;
  ridurli.
* **Nome non valido** (Salva con nome): niente caratteri `\ / : * ? " < > |`.
* **Il grafico non si muove** ma la barra in basso dice che l'acquisizione è attiva:
  forse si sta guardando il **passato**: premere **Torna al live (Fine)**.
* **Il grafico è piatto o solo rumore**: forse l'ingresso è sbagliato; rifare la
  diagnostica (GUIDA_COMPLETA, B7b).
* Per qualsiasi problema: foto dello schermo, poi **Raccogli risultati** e mandare la
  cartella.
