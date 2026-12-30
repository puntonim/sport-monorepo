- considera i segg intervals_plan:
  - TSPLITS 8x 1000m+-11m@FAST|TIME+PACE|HRMAM 180s+-60s@SLOW|PACE+PACEDROP|HRDROP  (or TYPED-SPLITS)
  - AUTO 8x 1000m+-11m@FAST|PACE|HRMAM 180s+-60s@REST|TIME|HRDROP  (or AUTODETECTION)
  - DIST 2440-7425@FAST|PACE|HRMAM -8020@SLOW|PACE+DROP|HRDROP -9020@FAST|PACE|HRMAM -12000@SLOW|PACE+DROP|HRDROP  (or DISTANCE)

- riscrivere tutta la logica in (interval run) CMD usando
   IntervalsPlan.charts_config_for_groups
   poi cambiare tutte le stringhe tipo "3x 800m+-10m@FAST 60s+-30s@REST" introducendo |PACE+TIME|HR_MAM

(ora sono pronto a lavorare su l caso "DIST 2440-7425@FAST|PACE|HRMAM ...")

- rename `PlotIntervalRunApiCmd._collect_intervals_data_from_garmin_typed_splits()` and the other 2 methods to:
         `PlotIntervalRunApiCmd._collect_intervals_data_from_garmin_typed_splits_plan`

- implementa caso DIST, cioè metodo `PlotIntervalRunApiCmd._collect_intervals_data_by_distance()`
  per TEST_ACTIVITIES[12]

- intervals_data_df: rinomina gli attributi che sono specifici per tsplits con
  (e che sono usati solo per print) prefix "extra_tsplits_type".
  Questi attributi non hanno senso per AUTO e DIST, e forse è solo "type_original".

- quando c'è 1 solo interval, non devo scrivere "HR min escluso nel 1st interval"
  sia nell'immagine che nella console
- se c'è 1 solo intervallo, non ha senso plottare avg nei 2 grafici

------------

- implmenta caso AUTO, cioè metodo `PlotIntervalRunApiCmd._collect_intervals_data_with_autodetection()`
  test e test generate
- commit e push

- hr zones plot: scrivi quanti hh:mm:ss in ogni zona?
- proporzioni tra le righe nella figure configurabili via kwargs
- interfaccia HTML per generare la cli (da cui fare copia/incolla nel terminale)
- punk colors?
- san print-activity strava-123
  console print summary e details

--------------

- move base_plot.make_png_file_path() to utils/file_system_utils?
- UserWarning: Attempt to set non-positive xlim on a log-scaled axis will be ignored.
  in interval run


- usa ConsoleAdapterMock() come in test_search_strava_api_cmd.py?

- san print-activity garmin-123
  che fa un console print summary e details

- Main menu in questionary:
   $ san
    o plot (a run or a ride)
    o print (Garmin Typed Splits, strava and garmin urls)
    o search (search Strava)
    o count (count Strava)  TODO rinomina il comando `san count` in `san count-strava` )
   e dopo aver scelto plot, sottomenu:
    o plot-simple-run
    o plot-interval-run
    o plot-simple-ride
    o plot-climb-ride
   e poi lancia direttamente il comando
  Magari aggiungere una nota che esistono anche altri comandi, solo non elencati qui

- in tutti i plot, metti distance su asse x basso (gia fatto in run, non i ride)
   e time su asse x alto


EOY feature
- add "per week" data
- controlla se i PR per la corsa e bici sono giusti
- HR max per sport
   Mean e std-err del top 10% e 5% HR del top 10% di attività ordinate per HR max
- aggiungi emoji tipo trophy per PR e bike per Ride e heart per HR?
    https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.figimage.html
    https://pillow.readthedocs.io/en/stable/reference/Image.html#PIL.Image.open
    https://stackoverflow.com/questions/3609585/how-to-insert-a-small-image-on-the-corner-of-a-plot-with-matplotlib
- avg weight per month, and diff peso finale - peso iniziale con g/month
- non dve essere un cli, perche ci sono cose da fare a mano o ad hoc,
   es i PR di powerlifting che non possono essere estratti da garmin o strava
- quindi forse meglio fare dei files tipo:
  - base_eoy_recap_api.py
    eoy_recap_2025_api.py
    eoy_recap_2024_api.py
- cancella branch eoy e eoy-new

REFACTORING
- san search-db <text> (invece di db-search-text)
- san get-segment-strava <id>|selvino|stelvio  (NEW)

SEARCH CLI per trovare il migliore 10km|HM (run)
- cerco le corse di almeno 10km
- prendo le prime 5 per passo medio
- chiedo activity details e vedo il best_efforts sui 10km 

SEARCH CLI per trovare i migliori 300m (run)
- posso cercare in garmin quando ho fatto quel workout
- e pure in strava per titolo
- estraggo i tempi, come faccio nel plot

=================

- Usa le nuove feature di datetime_utils in strava_client e garmin_client
   e rinomina tutto in start_date_after|before e start_day_after|before

- rename `count` dir to `stats|generic_stats|misc_stats|basic_stats|other_stats`?
  and use it as a container of anything that does not fit in other dirs?

- aggiungi plot pace per km al Fosso?

- plot_half_marathon_api.py
  - hr histogram tot, con indicaz di avg, min, max
  - velocita con moving average e magari linea verticale coi tempi ogni 5 km
  - hr con moving average e linea verticale con media ogni 5 km
  - confronto con un'attivita preimpostata e magari la precedente gara HM
    che cerca su strava e chiede conferma in modo interattivo

- strava-client: stesa cosa che ho fatto in garmin: ensure data coherent

- aggiungi tests per le fz esistenti e get rid of notebook file 

- strava client: ho fatto tt le modifiche richiesta in qs notebook?
- strava client: committalo

- strava client: aggiornalo in tutti i progetti che lo usano e committali
  - cambiamento: strava token managers
  - cambiamento: tutte le risposte come oggetti

- strava tags manager:
  - per ogni nuova attivita (webhook from strava)
  - mi manda un link via email/telegram
  - che apre una webpage che mi fa scegliere i tag
  - e poi li scrive su strava
  - aggiunge anche la corrispondete attivita garmin

- estrai peso da bilancia e aggiungilo come tag a strava
- estrai sleep score da garmin e aggiungilo come tag a strava
