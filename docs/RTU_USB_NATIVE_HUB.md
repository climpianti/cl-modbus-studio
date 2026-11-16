# RTU USB tramite hub nativo — guida beta.4

## Il caso reale: 3 slave su `/dev/ttyUSB0`

La schermata Modbus di HA mostra una connessione seriale aperta `/dev/ttyUSB0`,
con il nome YAML `modbus_hub` e gli ID 1, 2 e 3 **configurati**. La schermata
non dimostra che tutte e tre le unità rispondano a ogni registro: bisogna
verificarle con richieste documentate.

La beta.4 adotta **riuso dell'hub esistente**, non una seconda sessione sulla USB.
Ecco il flusso:

```text
CL Modbus Studio (pannello riservato admin)
  -> Home Assistant WebSocket (permessi + limiti)
  -> NativeHubReadTransport
  -> hub HA 'modbus_hub' (async_pb_call + stesso lock di polling)
  -> seriale /dev/ttyUSB0 già aperta da HA
  -> bus RS485 / slave 1,2,3
```

### Parametri seriali

Studio NON chiede baudrate, parità, stop bit o porta seriale in questa modalità:
usa quelli già operativi nel tuo `configuration.yaml`. Questo evita errori
per divergenza dei parametri. Per un impianto che non ha hub nativo, al momento
resta disponibile la modalità TCP; la gestione autonoma diretta di USB è futura.

### Protezioni e limiti

- Non apre `/dev/ttyUSB0` con `serial.Serial` o PyModbus diretto.
- Condivide con HA il lock del medesimo `ModbusHub` YAML, non blocca la logica
  della nativa e non sospende il polling; aggiunge traffico alla stessa linea.
- Read-only FC01–04, nessun PDU arbitrario e nessuna scrittura.
- Admin attivo, allowlist, conferma manutenzione; controllo server-side.
- Intervallo minimo 2 s; massimo 32 ID consecutivi e pausa almeno 2 s;
  niente retry aggiuntivo Studio per gli slave assenti.
- I timeout sono gestiti dal Modbus nativo, non dal campo timeout TCP Studio.
- Frame seriali TX/RX grezzi non disponibili tramite l'interfaccia di condivisione.
- Nessuna garanzia che un ID «rispondente» rappresenti sempre un dispositivo
  fisico distinto, specialmente se la comunicazione passa da gateway.

### Diagnostica aggiuntiva beta.4

- La sezione Connessione mostra `timeout` e `retries` **solo se** leggibili
  dal runtime del Modbus nativo, oltre alla pausa tra richieste. Se i campi
  interni cambiano in un aggiornamento Core, appare «Non disponibile».
- Questi valori sono quelli **configurati** sul client HA: non dimostrano il numero
  effettivo di tentativi trasmessi. Lo Studio non intercetta il bus RS485.
- I millisecondi sono il tempo **complessivo** della chiamata `async_pb_call`,
  inclusi coda di attesa del lock, eventuali retry e attese imposte da HA.
  NON sono il tempo di risposta del singolo slave.
- Se il Modbus nativo restituisce `None`, Studio mostra «Nessuna risposta
  valida» (`no_valid_reply`): non e possibile sapere da questa sola API
  se si tratti di timeout, errore CRC/protocollo o eccezione gestita dall'hub.
  Verificare i log `homeassistant.components.modbus` e `pymodbus`.
- Per ogni registro letto dallo Slave Scan appare la rappresentazione raw
  `U16`, `I16`, `HEX` (ad esempio 65026 = -510 come Int16 = 0xFE02).
  La conversione non determina automaticamente un'unità o un significato.
- Registro sessione: stato e durata totale anche in caso di errore.

### Primo collaudo sul sito locale

Prima di inviare richieste, individuare nel YAML esistente un **registro di sola
lettura realmente configurato**. Provare FC03 o FC04, Unit ID noto, quantità 1.
Confrontare il valore con il sensore HA, tenendo conto dello scaling. Verificare
log e aggiornamento continuo delle entità 1,2,3. Solo dopo valutare piccoli
intervalli dello Slave Scan; la conferma manutenzione va data dall'operatore.

### Compatibilità

La struttura del Core Home Assistant 2026.10.4 e 2026.11.1 è stata verificata
per la presenza di `ModbusHub.async_pb_call` e del lock interno, ma il test
runtime sul tuo host locale **resta a carico del collaudo Codex**. Questa API
è interna e può cambiare con gli aggiornamenti di Home Assistant.

Per un impianto con attuatori, protezioni, inverter o processi critici in
esercizio, non usare Slave Scan senza valutazione dell'impatto temporale.
