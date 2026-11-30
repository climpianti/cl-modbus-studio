# Changelog

## Non rilasciato

- Aggiunte letture salvate nell'Explorer e preset diagnostici di esempio.
- Corretto il messaggio sull'intervallo minimo RTU a 2 secondi dalla fine di ogni lettura.
- Aggiornato l'URL del pannello per caricare il JavaScript corretto dopo il riavvio di Home Assistant.

## 0.1.0-beta.4 - 2026-11-17

- Introdotta diagnostica **solo lettura** del runtime del Modbus HA condiviso:
  timeout, numero di retry configurati e pausa tra richieste **se disponibili**.
- Chiarito che la durata di ogni richiesta RTU attraverso l'hub include coda
  lock, eventuali retry e pause interne: **non** e il tempo di risposta puro.
- Corretta classificazione delle risposte `None` dell'hub HA: nuova categoria
  `no_valid_reply`, non attribuita automaticamente a un timeout sul bus.
- Registro sessione con tempo di esecuzione anche per gli errori e categoria
  diagnostica; Slave Scan con indicazioni U16, I16, HEX e CSV piu completo.
- Corretto messaggio «connessione chiusa» mostrato impropriamente dopo RTU,
  poiche il Modbus nativo continua a gestire la porta seriale.
- Conservata compatibilita con beta.3 e limiti di sicurezza: FC01-FC04,
  niente scritture, nessuna nuova porta USB, niente scan all'avvio.
- Test offline aggiornati; nuovo collaudo della beta.4 su USB reale non incluso.


## 0.1.0-beta.3 - 2026-11-16

- Aggiunto trasporto **native_hub** per hub Modbus seriale YAML gia caricato in HA.
- Riuso del `ModbusHub.async_pb_call` e del lock nativo: nessuna seconda apertura USB.
- Preservata compatibilita automatica delle connessioni TCP beta.2.
- Nuovo form configurazione a due passaggi: TCP oppure hub seriale esistente.
- Pannello: percorso `/dev/ttyUSB*`, nome hub e avvisi di traffico su bus condiviso.
- RTU condiviso: FC01-04, 1-247, scansioni max 32 ID, pausa min 2 s,
  nessun retry aggiuntivo Studio e distanza min 2 s fra letture.
- Timeout seriale e retry restano governati da YAML Modbus; frame raw TX/RX non disponibili.
- 303 test Python, 55 controlli browser; no test fisici USB sul sito locale.
- Guida Codex per installazione con rollback e confronto con entita HA esistenti.


## 0.1.0-beta.2 - 2026-11-04

### Aggiunto
- Discovery / Slave Scan: ID 1-247 su un endpoint Modbus TCP configurato.
- FC01-04, quantita 1-8, base indirizzo esplicita, timeout/pausa/retry limitati.
- Esiti distinti: lettura valida, eccezione Modbus, gateway 0A/0B, timeout, trasporto.
- Avanzamento, stop, filtro esiti, CSV/JSON e Apri nell'Explorer senza nuova lettura.
- Sessione riservata per endpoint, rinnovo proprietario a scadenza e controllo ruolo
  aggiornato prima di ogni probe. Integrazione con lifecycle del config entry HA.
- Avviso per campioni identici su piu ID, senza dedurre un numero di apparecchi.
- Simulatore multi-slave, eccezioni, silenzio e modalita Unit ID ignorato.
- Test scanner, API simulate, socket TCP locali e UI; guida dedicata al collaudo.

### Corretto / protetto
- Nessun cooldown causato dai normali timeout/0B dello Slave Scan.
- Monitor ed Explorer non possono accedere allo stesso endpoint durante la ricerca.
- Cancellazione prima dell'avvio del task rilascia comunque la prenotazione.
- Risposte UI tardive non riattivano sessioni arrestate o appartenenti al vecchio account.

### Non incluso / da verificare
- Installazione HA reale e dispositivo fisico non collaudati in questa consegna.
- Nessun discovery registri, FC43/14, SunSpec, RTU diretto, scrittura o entita persistente.
- Nessuna installazione su impianti, pubblicazione GitHub o esecuzione GitHub Actions.

## 0.1.0-beta.1 - 2026-11-04

Prima consegna di sviluppo autonoma. Config flow, pannello sidebar, connessioni TCP
in sola lettura FC01-04, formati numerici, indirizzamento esplicito, scala/offset,
monitor manuale e temporaneo, trace TX/RX, grafico, export CSV/JSON.

Sicurezza: admin attivo e allowlist verificati dal backend, endpoint privati
configurati, nessun override host nell'API, broadcast e scritture esclusi, limiti
richieste, backoff, cancellazione alla rimozione, nessuna connessione all'avvio.

Motore TCP senza dipendenze, diverso dalla proposta preliminare basata su PyModbus.
Inclusi test automatici, simulatore, demo UI e workflow CI non ancora eseguito su GitHub.
Non pubblicata e non installata su HA reale. Discovery e generazione sensori rinviati.
