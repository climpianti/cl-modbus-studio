# CL Modbus Studio 0.1.0-beta.4 — installazione e collaudo

**Target verificato a livello di codice: Home Assistant Core 2026.10.4 e 2026.11.1.**
Questa consegna è stata collaudata offline, con stub HA, server TCP locale e UI Chromium.
**La beta.4 NON è ancora stata provata sulla USB fisica: le precedenti schermate di test beta.3
mostrano risposte valide per Unit ID 1-3, ma richiedono ancora un confronto con il polling HA.** Prima dell'uso
sull'impianto locale, eseguire i controlli con Codex e con il supervisore dell'impianto.

## Cosa cambia nella beta.4

L’opzione **RTU USB — hub HA esistente**, introdotta nella beta.3, permette a Studio di leggere attraverso
l'integrazione Modbus YAML di Home Assistant, per esempio:

```yaml
modbus:
  - name: modbus_hub
    type: serial
    port: /dev/ttyUSB0
    baudrate: 9600
    bytesize: 8
    parity: E
    stopbits: 1
    method: rtu
```

**L'esempio non va copiato nell'installazione esistente.** I valori baudrate/parità/etc.
devono restare quelli già in uso. Se lo hub YAML `modbus_hub` ha 3 slave configurati,
Studio può usare quella medesima connessione seriale; non apre `/dev/ttyUSB0` direttamente,
non cambia i parametri, non arresta il polling e non crea un secondo master. Richiede
che l'integrazione `modbus` sia caricata e l'hub sia del tipo `serial`.

Studio usa il metodo di lettura `ModbusHub.async_pb_call` del Core, che serializza le
richieste tramite lo stesso lock utilizzato dal polling delle entità. Si tratta di
un'API interna di Home Assistant: deve essere ricollaudata dopo gli aggiornamenti Core.
**La scansione aggiunge comunque traffico alla linea RS485**, anche se le richieste
vengono serializzate; eseguirla soltanto durante una finestra di manutenzione.

## Aggiornamento beta.3 → beta.4

1. Effettuare il backup dell'istanza o almeno una copia verificata della cartella
   `/config/custom_components/cl_modbus_studio`. Non toccare `.storage`.
2. Fermare **monitor e Slave Scan** di Studio. Verificare che non siano attivi.
3. Scompattare lo ZIP e copiare **solo** la cartella `custom_components/cl_modbus_studio`
   al percorso `/config/custom_components/cl_modbus_studio`, sostituendo l'intera vecchia
   cartella. Conservare la beta.3 come rollback.
4. Verificare che `/config/custom_components/cl_modbus_studio/manifest.json` riporti
   `"version": "0.1.0-beta.4"` e che tutti i file siano presenti.
5. Validare la configurazione di Home Assistant. Riavviare Core una volta, in una
   finestra appropriata. Ricaricare la pagina frontend (Ctrl+F5).
6. Aprire il pannello con un account amministratore. Controllare che la versione
   sia **0.1.0-beta.4**, che le connessioni TCP già esistenti siano inalterate
   e che i log non presentino errori `cl_modbus_studio`.

**Non eliminare e non ricreare la vecchia connessione TCP:** le config entry beta.2 e beta.3
sono compatibili e continuano a usare la modalità TCP automaticamente. Non modificare
entità, automazioni o il blocco `modbus:` del file YAML.

## Aggiungere lo hub USB/RTU già in uso

1. Impostazioni → Dispositivi e servizi → **Aggiungi integrazione** → **CL Modbus Studio**.
2. Primo passaggio: selezionare **RTU USB — hub HA esistente**.
3. Nome: per esempio `RS485 - modbus_hub`.
4. Nome hub YAML: **`modbus_hub`**, esattamente come dichiarato nell'impianto locale.
5. Lasciare gli ID installatore opzionali vuoti solo se tutti gli amministratori
   HA sono autorizzati; altrimenti inserire gli ID degli amministratori consentiti.
6. Salvare. **Nessuna lettura viene eseguita in questa fase.**
7. Aprire la pagina **CL Modbus Studio** e scegliere `RS485 - modbus_hub`.
   Verificare `Hub YAML: modbus_hub`, `Porta seriale: /dev/ttyUSB0` e
   `Timeout: X s (runtime HA)` se il dato e disponibile, oppure `Non disponibile`.
   Il numero di retry configurati puo essere diverso dai retry effettivi inviati.

Se il pannello dice **hub non disponibile**, non forzare la lettura: verificare
che il componente Modbus nativo sia caricato, che il nome coincida e che la versione
Core supporti la condivisione. Se dice **hub non seriale**, interrompere il test.

## Primo collaudo locale a basso impatto (Codex)

1. Leggere la **vera configurazione YAML** dell'hub `modbus_hub` e i sensori
   esistenti. Confermare il percorso seriale e i parametri.
2. Controllare i registri già presenti nei sensori: identificare **un registro
   documentato, già letto ciclicamente dalla configurazione esistente**, e lo
   Unit ID corrispondente (1, 2 o 3). Non assumere che l'indirizzo 0 sia valido.
3. Effettuare una singola lettura FC03 o FC04 **con esattamente quel registro**,
   quantità 1, dal pannello Studio, dopo aver confermato che l'attività di manutenzione
   è compatibile con l'impianto. Non usare comandi di scrittura.
4. Confrontare risultato, scaling e Unit ID con il sensore HA già esistente,
   tenendo conto degli eventuali aggiornamenti del sensore tra le due letture.
5. Verificare log `cl_modbus_studio`, `homeassistant.components.modbus` e
   `pymodbus`; verificare che gli slave continuino ad aggiornarsi.
6. Solo se la singola lettura è sicura: valutare **Slave Scan 1–3** usando un
   registro di prova documentato e presente in tutti i dispositivi interessati
   (altrimenti NON avviare la scansione). Se i dispositivi hanno mappe diverse,
   usare l'Explorer sui singoli ID anziché scansione.

### Limiti sul seriale condiviso

- Solo letture **FC01, FC02, FC03, FC04**; nessun broadcast, nessuna scrittura.
- Unit ID **1–247**; Unit ID 0 e 255 bloccati per RTU USB.
- Minimo **2 secondi** tra le richieste Studio; monitor solo temporaneo.
- Slave Scan: al massimo **32 ID** per sessione, pausa almeno **2 secondi**,
  **0 tentativi aggiuntivi** di Studio. HA applica già i suoi timeout/retry YAML.
- Non è disponibile la cattura dei **frame TX/RX grezzi** nella modalità hub
  condiviso: sono accessibili soltanto i valori e i codici di errore elaborati.
- La durata di una richiesta native hub è stabilita dai timeout/retry YAML e può
  superare il timeout di Studio: non interrompere una richiesta seriale in corso
  pensando che il valore del form Studio ne modifichi i tempi.
- Nessun discovery automatico degli indirizzi registri, SunSpec o identificazione
  produttore in questa beta. Lo Slave Scan prova gli ID sul registro scelto.

## Test TCP e simulatore

Il funzionamento precedente rimane invariato. Per un controllo isolato senza USB,
consultare `docs/SLAVE_SCAN.md` e utilizzare `tools/simulator.py` o
`tools/simulator_multi.py` su una rete di test autorizzata.

## Rollback immediato

1. Fermare Explorer, monitor e Slave Scan; se necessario, tornare a un unico stato
   di diagnostica inattivo.
2. Ripristinare **solo** la copia della cartella `cl_modbus_studio` beta.3.
3. Riavviare Core, aggiornare la cache del browser.
4. Ricontrollare sensori e hub Modbus originali, annotando gli eventuali errori.
5. Il rollback da beta.4 a beta.3 **conserva** le config entry `native_hub`
   e TCP: non eliminarle. Riavviare HA per completare il rollback.

Il rollback non richiede modifiche ai file `.storage`. Se il resto dell'impianto
continua a funzionare, non ripristinare tutto Home Assistant per un problema locale
al pannello: privilegiare il rollback della sola cartella.
