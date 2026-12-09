# perf_compare: confronto di due PerfTable

Strumento a sé stante: non usa né modifica l'app `python/kpimeta` né i file MATLAB del repository.

Confronta due Excel `Res_PerfTable_*.xlsx` (stesso formato: colonna `TestName` + una colonna per KPI con codici A, B, C…):

1. **Scarta le righe** il cui `TestName` è scritto in rosso. Di default, un test rosso in un file viene tolto anche dall'altro, così si confrontano le stesse manovre.
2. **Raggruppa le manovre** in base al prefisso del nome:

   | Il nome inizia con | Cluster | Sotto-cluster (dopo `_`) |
   |---|---|---|
   | `CRC` | Constant Radius Cornering | |
   | `DLC` | Double Lane Change | |
   | `MeshR0_` | Longitudinale | `Jp` Jump · `Sp` Split · `Un` Uniform |
   | `MeshRxx_` (xx > 0) | Laterale | `Jp` Jump · `Sp` Split · `Un` Uniform |
   | `ObsBp` | Bump | |
   | `SWD` | Sine With Dwell | |
   | `TCS` | Traction Control | |
   | `PSDC` | RoughRoad | |
   | altro | Altro (non classificato) | |

   Le regole sono in `perfcompare/clusters.py` e si possono estendere.
3. **Box plot** del file A contro il file B, per ogni cluster e per ogni KPI. I punti sono le singole manovre e le linee grigie uniscono la stessa manovra nei due file.
4. **Suggerimenti**: indica i cluster, i KPI, le manovre e le coppie manovra × KPI più rappresentativi per il confronto (vedi sotto).

## Installazione

```bat
cd perf_compare
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Uso

**GUI** (si apre nel browser, solo su questo PC):

```bat
streamlit run app.py
```
oppure `python compare.py --gui`.

- **Barra laterale.** Si scelgono i due file (percorso, "Sfoglia…" o trascinamento), il mapping, il raggruppamento (cluster o sotto-cluster) e le esportazioni (Excel con tutte le tabelle, report HTML).
- **Raggruppa per (barra laterale).** Cluster, sotto-cluster, aderenza, sotto-cluster × aderenza o singola manovra: vale per suggerimenti, heatmap, box plot ed Excel.
  - Le **aderenze** si leggono dal nome del test: `Mu02to04` → µ1 = 0.2, µ2 = 0.4 (uno zero iniziale indica i decimali; `Mu1to1` → 1 e 1). Le manovre senza aderenza nel nome sono «µ n.d.».
  - I Jump sono divisi in **Jump positive** (la seconda aderenza è maggiore della prima, es. `JpMu01to04`) e **Jump negative** (il contrario, es. `JpMu1to02`).
- **Ordine dei KPI (barra laterale).** Ordine di base (come nel file, dal più rappresentativo o alfabetico) e, in «In cima, in quest'ordine», i KPI da mettere per primi nell'ordine in cui li selezioni. Vale per matrici, tabelle, box plot del report ed Excel; viene ricordato al riavvio. Il «💾 Salva / carica set di KPI e ordine» (sotto l'ordine) salva insieme i KPI inclusi e il loro ordine; togli la spunta «Salva anche l'ordine dei KPI nel preset» per salvare solo il set (caricandolo, l'ordine corrente non cambia).
- **Filtro KPI (barra laterale).** Scrivi codici o parti del nome separati da virgola (es. `D, I, accel`), poi usa "Solo questi", "Aggiungi" o "Togli". "Tutti" e "Tutti tranne i costanti" ripristinano la selezione; l'elenco completo è in "KPI inclusi". Il filtro vale per tutte le viste, i suggerimenti e le esportazioni. All'apertura sono esclusi i KPI sempre costanti.
- **Preset salvati.** Nel filtro KPI e nella scheda Time series c'è "💾 Salva / carica": dai un nome alle impostazioni correnti (KPI inclusi; righe, colonne, altezza, asse condiviso, variabili e "mostra" di ogni subplot) e salvale. Puoi ricaricarle o eliminarle. L'ultimo preset salvato o caricato viene riapplicato quando rilanci l'app ("Avvio senza preset" lo disattiva). I preset sono in `impostazioni_utente.json`, nella cartella `perf_compare` (escluso da git). Le variabili o i KPI del preset che non esistono nei file aperti vengono ignorati, con un avviso.
- **💡 Suggerimenti.** Contiene il riepilogo in parole, la heatmap e le classifiche. La heatmap può essere **per cluster** (mediana del Δ%) o **run per run** (Δ% di ogni manovra, righe raggruppate per cluster, con filtro sui cluster). Il blu indica un miglioramento secondo la colonna "Migliore" del mapping; senza direzione rosso = aumento, blu = diminuzione.
- **📦 Per KPI.** Si sceglie un KPI e si vedono i box plot di tutti i cluster. I KPI sono ordinati dal più rappresentativo, ⭐ indica i consigliati e c'è un campo di ricerca. Sono preselezionati solo i cluster in cui quel KPI varia.
- **🗂️ Per cluster.** Si sceglie un cluster e si vedono i box plot di più KPI: i consigliati, tutti quelli informativi o una selezione propria. Si possono anche togliere singole manovre.
- **🎯 Singola manovra.** Mostra il Δ% di ogni KPI per la manovra scelta e il dettaglio di un KPI confrontato con le altre manovre dello stesso sotto-cluster.
- **📉 Trend aderenza.** Mostra se i KPI cambiano con l'aderenza. Scegli le manovre (sotto-cluster: conviene un tipo alla volta) e l'asse x (µ1, µ2, µ medio o Δµ = µ2 − µ1).
  - Il grafico dei trend dà per ogni KPI la correlazione di rango di Spearman ρ tra aderenza e valore di A, di B e del Δ%: +1 = il KPI cresce sempre con µ, −1 = cala sempre, oltre ±0.7 il trend è marcato. ρ Δ% dice se la differenza tra B e A dipende dall'aderenza.
  - Per il KPI scelto: i valori di A e B di ogni manovra rispetto all'aderenza, con la linea delle mediane, e il Δ%.
- **📈 Time series.** In "Sorgente dei segnali" scegli tra:
  - **📁 Cartelle delle manovre.** Indica le due cartelle con i log (es. `BL18_1_NN_mu02` e `BL18_1_SS_mu02`), con il percorso o con "Sfoglia…". In ogni cartella c'è una sottocartella per manovra con i suoi `.mat` (es. `<manovra>.mat` e `<manovra>_Sensify.mat`); gli altri file (`.rep`, `.res`…) vengono ignorati.
    - **I `.mat` della stessa manovra vengono uniti**: nei subplot hai i segnali di tutti i file. In "File .mat da unire" scegli quali usare: «principale» = `<manovra>.mat`, «Sensify» = `<manovra>_Sensify.mat`. La scelta viene ricordata.
    - Se lo stesso nome c'è in due file, quello del file che viene dopo nell'elenco diventa `<etichetta>.<nome>`, per esempio `Sensify.Ax` (nei calcoli `Sensify_Ax`). In "Segnali letti" la colonna "file" indica da dove viene ogni segnale.
    - Le manovre delle due cartelle sono appaiate per nome. Si filtrano per tipologia (cluster o sotto-cluster) e si scorrono con ◀ ▶.
    - Il grafico e i calcoli restano gli stessi quando cambi manovra. Un segnale assente in una manovra torna da solo nelle manovre che lo hanno.
    - "Crea report HTML" produce un unico file con il grafico di tutte le manovre filtrate, impostazioni e calcoli correnti compresi.
    - Le cartelle e la sorgente scelta vengono riproposte al riavvio. Le etichette A e B sono quelle della barra laterale.
  - **📄 Due file .mat**, uno per opzione.

  Nello stesso file `.mat` possono convivere:
  - **array** con il tempo nella variabile `time` (una matrice N×k diventa `nome[1]`…`nome[k]`);
  - **struct con tempo proprio**: `Ax.time` + `Ax.signals.values` (formato Simulink "Structure with time") diventa il segnale `Ax`. Se `signals` contiene più segnali, i nomi sono `Ax.<label>` oppure `Ax(1)`, `Ax(2)`… Vale anche `Ax.time` + `Ax.values`;
  - **struct di array** (`veh.Ax`, `veh.Ay`…): ogni campo è un segnale, con il `time` della struct o, se manca, quello del file.

  Ogni segnale usa il suo tempo, anche se le frequenze di campionamento sono diverse. "Segnali letti" elenca i segnali con campioni e intervallo di tempo. Gli **oggetti MATLAB** (`timeseries`, Simulink `Dataset`, `table`/`timetable`) si leggono con la libreria `mat-io` (`pip install mat-io`, è in `requirements.txt`): un timeseries `X` diventa il segnale `X` con il suo tempo (anche a passo costante, da `TimeInfo`); i timeseries dentro struct e Dataset diventano `nome.campo`. Senza `mat-io` restano tra le "variabili non plottabili". In alternativa, senza `mat-io`, converti i timeseries una volta sola con lo script MATLAB `tools/converti_timeseries.m` (vedi sotto). Imposti la griglia dei subplot (righe × colonne, numerati per righe) e, per ognuno, le variabili e se mostrare entrambe le opzioni o solo una. Ogni subplot ha l'asse tempo con i valori; con "Asse tempo condiviso" lo zoom vale per tutti. Con una variabile i colori sono quelli dei file; con più variabili ogni variabile ha un colore e B è tratteggiato. Legge i `.mat` v5/v7 (scipy) e v7.3 (h5py).
- **🧮 Calcoli (nella scheda Time series).** Una definizione per riga, `nome = espressione`, calcolata su entrambi i file:
  - statistiche `mean`, `std` (N−1, come MATLAB), `rms`, `min`, `max`, `p2p`, con intervallo di tempo facoltativo: `stdAx = std(Ax, 10, 50)` è la deviazione standard di Ax tra t = 10 e t = 50;
  - nuovi segnali: `JerkAx = derivative(Ax)`, `integral(x)`, `lowpass(x, fc)` (Butterworth a fase zero), `movmean(x, finestra_s)`, `abs`, `sqrt`, e aritmetica `+ - * / **` (es. `Axg = Ax / 9.81`, `JerkF = derivative(lowpass(Ax, 10))`).
  I nomi definiti compaiono tra le variabili dei subplot (ƒ) e si plottano normalmente; una statistica è una linea costante. La tabella "Valori statistici" confronta A e B. C'è anche un costruttore guidato (funzione, segnale, intervallo con cursore). I calcoli sono salvati nei preset delle time series. Ogni riga usa il tempo del primo segnale che compare: se combina segnali con tempi diversi (es. `vx + Ax`), gli altri vengono interpolati su quel tempo, con un avviso. Nomi con caratteri speciali: `wheelspeed[1]` → `wheelspeed_1`.
- **📄 Report.** Crea un unico report HTML (funziona offline) con le sezioni scelte, KPI nell'ordine scelto:
  - per ogni **raggruppamento** scelto (cluster, sotto-cluster, aderenza, sotto-cluster × aderenza, singola manovra): **matrice KPI** (mediana del Δ%), **run per run**, **box plot per KPI** e **per gruppo** (menu a tendina); per la singola manovra solo la matrice;
  - **trend con l'aderenza**: grafico dei ρ, tabella e, per ogni KPI, valori e Δ% rispetto a µ (impostazioni del tab 📉 Trend aderenza);
  - **singole manovre**: per ogni manovra la matrice KPI (A, B, Δ, Δ% colorato come nelle heatmap, esito) e, se vuoi, il grafico **time series**.
  Le manovre si filtrano per cluster o si scelgono una per una; nell'indice sono raggruppate per cluster. "Nascondi KPI nulli in entrambi" toglie dalla matrice i KPI che valgono 0 in A e in B. Per le time series serve la sorgente "Cartelle delle manovre" del tab 📈 Time series: il grafico usa le impostazioni e i calcoli correnti, e le manovre della PerfTable sono cercate per nome nelle cartelle (maiuscole, spazi e `-` ignorati). Valgono il filtro KPI e il raggruppamento della barra laterale.
- **📋 Dati e log.** Contiene i test scartati, la classificazione e i dati appaiati.

**Riga di comando** (crea un report HTML che funziona offline e un Excel in `output/`):

```bat
python compare.py                                  rem usa i file in perfcompare\defaults.py
python compare.py A.xlsx B.xlsx -m mapping_KPI.xlsx --level subcluster
python compare.py --kpi "D,I,accel"                rem solo i KPI indicati
```

Se non si indicano file e quelli in `perfcompare/defaults.py` non esistono, si apre la finestra di scelta file.

## Convertire i timeseries in array (MATLAB, una volta sola)

`tools/converti_timeseries.m` prepara i `.mat` in modo che il tool li legga senza `mat-io`:

```matlab
addpath('...\perf_compare\tools')
converti_timeseries          % chiede la cartella, es. BL18_1_NN_mu02
```

- Cerca tutti i `.mat` nella cartella scelta e in tutte le sottocartelle, come la scheda Time series.
- All'avvio chiede se **sovrascrivere** i file o salvare una **copia `<nome>_array.mat`** accanto all'originale. Con la copia, in "File .mat da unire" togli i file originali per non avere segnali doppi.
- Ogni timeseries `X` diventa l'array `X` (N×k, una colonna per canale), anche dentro struct, cell o Simulink Dataset. Il suo tempo non viene salvato: si usa la variabile `time` già presente nel `.mat`, a cui i timeseries sono allineati. Le altre variabili restano invariate.
- I file senza timeseries non vengono riscritti. Ogni file viene salvato prima in un file temporaneo, così un errore non rovina l'originale. Alla fine compare un riepilogo, con gli eventuali errori.
- Va lanciato una volta per cartella: per NN e per SS.
- Se hai scelto la copia, **`tools/rinomina_array.m`** mette le copie al posto degli originali, nella cartella indicata e in tutte le sottocartelle (`rinomina_array` chiede la cartella; oppure `rinomina_array('C:\\...\\BL18_1_NN_mu02')`):
  1. `<nome>_Sensify.mat` diventa `<nome>_Sensify_timeseries.mat` (l'originale resta, con un altro nome);
  2. `<nome>_array.mat` diventa `<nome>.mat`. Se quel nome è già occupato (es. dal file principale), il file presente diventa prima `<nome>_timeseries.mat`.

  Nessun file viene sovrascritto. Prima di rinominare mostra l'elenco nella Command Window e chiede conferma. Nel tool, in "File .mat da unire", lascia «principale» e «Sensify» e togli quelli `_timeseries`.

## Mapping dei KPI

Il mapping è un Excel con le colonne `Colonna | KPI | Unità | Migliore`. Le ultime due sono facoltative.

- Si crea il modello con `python compare.py --template mapping_KPI.xlsx`, oppure con "Scarica template mapping" nella GUI.
- Se si salva il file come `perf_compare/mapping_KPI.xlsx`, viene caricato da solo.
- Se `Migliore` vale `basso` o `alto`, i suggerimenti dicono anche se B è migliore o peggiore di A.
- Senza mapping si usano i codici delle colonne.

## Come vengono scelti i suggerimenti

- **Δ% robusto = (B − A) / max(media di |A| e |B|; 5% del 95° percentile di |KPI|).** La soglia evita percentuali enormi su valori vicini a zero.
- **Per ogni cluster × KPI** si calcolano la mediana del Δ%, la coerenza del segno (|aumenti − diminuzioni| / n) e il test dei segni.
- **Punteggio = |mediana Δ%| × coerenza × √(min(n, 5)/5).** È alto quando la differenza è grande, va sempre nello stesso verso ed è misurata su più manovre.
- **KPI non informativo:** costante (es. sempre 0) nel cluster. Non viene proposto.
- **KPI ridondante:** correlato con |r| ≥ 0.95 a un KPI già consigliato nello stesso cluster. Viene saltato.
- **Cluster:** prima quelli con almeno 3 manovre, poi per la media dei 5 punteggi KPI migliori. Se i sotto-cluster si comportano in modo diverso, il riepilogo consiglia di confrontarli separatamente.
- **Manovre:** sono ordinate per mediana di |Δ%| sui KPI informativi. La colonna "× cluster" dice quante volte la manovra differisce più della mediana del suo cluster.

## Test

```bat
pip install pytest
python -m pytest
```
