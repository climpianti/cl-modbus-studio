# PROMPT OPERATIVO PER CODEX — CL Modbus Studio 0.1.0-beta.4

Sei Codex con accesso **SOLO LOCALE** al mio Home Assistant, che è un'istanza
DIVERSA dalla demo CL Control. Devi installare e collaudare **CL Modbus Studio
0.1.0-beta.4** con **supporto RTU USB tramite hub Modbus YAML nativo condiviso**.

## Materiale fornito

- Archivio ZIP: `CL-Modbus-Studio-0.1.0-beta.4-INSTALLAZIONE.zip`, che ti caricherò
  o collocherò in una cartella locale accessibile. Individua il percorso reale
  dello ZIP senza supporre che esista un percorso `sandbox:/mnt/data` sul mio PC.
- All'interno dello ZIP: `custom_components/cl_modbus_studio`, `INSTALLAZIONE.md`,
  `docs/RTU_USB_NATIVE_HUB.md`, `docs/TEST_REPORT.md`, `tools/deploy_local.py`.
- Se hai a disposizione anche il secondo archivio REPOSITORY, contiene i sorgenti,
  i test e le demo, ma **per installare basta lo ZIP INSTALLAZIONE**.

## Dati già conosciuti

- Sul mio HA locale è presente una chiavetta **USB–RS485** che Home Assistant
  vede come **`/dev/ttyUSB0`**.
- La schermata nativa HA **Impostazioni → Connettività → Modbus** mostra una
  connessione seriale aperta, con hub YAML **`modbus_hub`** e unità configurate
  **1, 2, 3**. La schermata non prova che gli slave rispondano.
- Questa NON è la demo collegata da remoto a ChatGPT.
- Non conosco in questa chat baudrate, parità, bit di stop né gli indirizzi
  di prova. **Leggili dalla configurazione effettiva, non inventarli.**

## Vincoli obbligatori

1. **Non modificare, cancellare o sostituire la configurazione nativa `modbus:`
   già funzionante.** Non cambiare baudrate, parity, stopbits, Unit ID, port,
   timeout, sensori o scan_interval di HA.
2. **Non interrompere l'hub nativo `modbus_hub`, non chiamare `modbus.stop`
   o `modbus.reload` e non aprire `/dev/ttyUSB0` con un secondo master**
   (nessun `serial.Serial('/dev/ttyUSB0')`, nessun Modbus Poll parallelo).
   La beta.4 usa `ModbusHub.async_pb_call` e il lock interno di HA.
3. **Sola lettura FC01/FC02/FC03/FC04.** Vietati FC05/06/15/16/23,
   broadcast o scrittura registri; nessun comando che aziona relè, pompe,
   inverter o impianti.
4. Non eseguire discovery massivo 1–247, scansione indiscriminata dei registri
   né interrogazioni cicliche prolungate sull'impianto. Limita ogni sessione
   a una prova documentata, quindi eventualmente a ID 1–3 con registro comune
   verificato. Una richiesta Modbus può influire su un dispositivo anche
   quando è una lettura: controlla la documentazione e il contesto operativo.
5. Non toccare altre integrazioni personalizzate (CL Control, Power Control,
   Irrigation, sicurezza, KNX ecc.), `.storage`, automazioni o dashboard.
6. Non mostrare in output password, token, chiavi o segreti. Non esporre
   Modbus TCP su Internet, non modificare Cloudflare o il firewall.
7. Prima di eventuali modifiche di codice, salva una copia completa della
   cartella originale `cl_modbus_studio`; in assenza della cartella, annotalo.
   Rispetta la policy backup dell'istanza e verifica che sia disponibile un
   punto di ripristino prima di aggiornare. Se l'accesso non permette backup
   o verifica, ferma l'installazione e spiegalo.

## Sequenza richiesta

### A. Preflight (senza cambiare nulla)

- Rileva Home Assistant Core, OS, versione Python, modalità di installazione,
  spazio libero e permessi sul filesystem.
- Verifica `/config/custom_components/cl_modbus_studio` e la versione attuale,
  la presenza del file `configuration.yaml` e la configurazione YAML Modbus.
- Identifica l'hub `modbus_hub`, il vero percorso seriale, baudrate, parità,
  byte/stop bit, timeout e le entità collegate agli slave 1,2,3.
- Verifica che `modbus_hub` sia **seriale** e il suo stato sia operativo.
  Su HA 2026.10/2026.11 controlla che il metodo
  `ModbusHub.async_pb_call` sia presente: la beta usa un'API interna.
- Registra 2–3 sensori Modbus di riferimento con valore e timestamp,
  così possiamo verificare che continuino ad aggiornarsi dopo il collaudo.
- Verifica che il pacchetto sia proprio beta.4, senza dipendenze nuove nel
  manifesto e senza comandi di scrittura nel nuovo frontend/backend.

### B. Installazione a rischio contenuto

- Effettua il backup richiesto e annota la posizione esatta della copia.
- Esegui il **dry-run** del tool incluso, se il runtime Python locale
  e il filesystem `/config` sono accessibili:

  `python3 tools/deploy_local.py --zip /PERCORSO/VERO/CL-Modbus-Studio-0.1.0-beta.4-INSTALLAZIONE.zip --config-dir /config`

- Dopo aver verificato i risultati, esegui l'applicazione:

  `python3 tools/deploy_local.py --zip /PERCORSO/VERO/CL-Modbus-Studio-0.1.0-beta.4-INSTALLAZIONE.zip --config-dir /config --apply`

- Se non puoi utilizzare lo script, estrai lo ZIP in una directory di staging,
  controlla i percorsi, fai il backup e copia **solo**
  `custom_components/cl_modbus_studio` in `/config/custom_components/`.
- Verifica che il manifesto presenti `version: 0.1.0-beta.4`; non
  mischiare file della beta.2 e beta.4.
- Controlla la configurazione Home Assistant. Riavvia solo **Home Assistant Core**
  durante una finestra idonea, dopo aver confermato che le verifiche sono riuscite;
  non riavviare host, Proxmox o altri servizi inutilmente.
- Ricontrolla lo stato RUNNING, i log e l'integrazione nativa Modbus:
  la sua connessione `/dev/ttyUSB0` deve rimanere operativa.

### C. Configurazione CL Modbus Studio

- Se non esiste ancora una entry Studio per l'hub nativo, usa la normale UI
  **Impostazioni → Dispositivi e servizi → Aggiungi integrazione →
  CL Modbus Studio → RTU USB — hub HA esistente** e inserisci:
  * Nome: `RS485 - modbus_hub`
  * Nome hub YAML: `modbus_hub`
  * ID installatori: configurali solo se disponi degli ID amministratori
    corretti, altrimenti lascia vuoto senza fare ipotesi.
- **Non creare né modificare `.storage` direttamente.** Se non hai accesso alla
  UI o alla config flow, indica esattamente il click che devo effettuare.
- Apri `/cl-modbus-studio` con account HA amministratore autorizzato; controlla
  che siano visibili `RTU USB · HA`, `modbus_hub`, `/dev/ttyUSB0`,
  `Gestito da YAML HA`. Verifica che i parametri del pannello TCP precedenti
  (se presenti) siano rimasti intatti.

### D. Collaudo non invasivo e limiti

- Verifica che **nessuna richiesta** avvenga quando apri il pannello o salvi
  la configurazione e che gli slave originali continuino ad aggiornarsi.
- Identifica un **registro già presente nel YAML** come sensore Modbus nativo,
  con funzione, offset, Unit ID, tipo dati, byte/word order e fattore di scala.
- Effettua **una sola lettura manuale** sullo stesso Unit ID e registro,
  con consenso di manutenzione, se lo stato operativo lo consente.
  Non usare automaticamente indirizzo zero. Se non c'è un registro sicuro e
  documentato, non inviare alcuna lettura e segnala l'impedimento.
- Confronta il valore grezzo / interpretato con il sensore nativo, i log
  e il tempo di risposta. Verifica gli aggiornamenti per i tre slave.
- Solo se il registro di prova è valido per gli ID di interesse e la
  manutenzione è autorizzata, valuta una **scansione degli ID 1–3**:
  pausa minima 2 secondi, retry aggiuntivi Studio = 0, massimo 32 ID per
  sessione (meglio 3). Evita scansioni su macchine critiche in esercizio.
- Verifica che un normale utente NON admin non possa leggere attraverso le API
  Studio; verifica anche stop, log, errori di timeout e ripristino del monitor.
- Ricorda: nel trasporto hub condiviso i frame RTU TX/RX **non sono disponibili**
  e i timeout dipendono dal Modbus nativo di HA, non dal form di Studio.

### E. Report finale da consegnarmi

Restituisci una tabella con: versione precedente/nuova, posizione backup,
file copiati, configurazione HA valida, registrazione pannello, stato
`modbus_hub`, porta seriale, valori confronto letture FC03/FC04,
risultati eventuale Slave Scan 1–3, continuità degli slave e log errori.
Scrivi esplicitamente **ESEGUITO / NON ESEGUITO / NON VERIFICABILE** per ogni
passaggio: non dichiarare superato un collaudo se non lo hai misurato.

In caso di errore, interrompi, preserva la configurazione Modbus nativa,
ripristina la precedente sola cartella `cl_modbus_studio` e verifica che
l'hub sia ancora operativo. Se avevi creato una config entry `native_hub`
solo per la beta.4 e torni alla beta.2, rimuovi dalla UI **solo quella entry**,
mai l'integrazione nativa Modbus e mai le sue entità.

**Obiettivo finale:** CL Modbus Studio beta.4 installato sul mio HA locale,
con supporto Modbus RTU USB che riutilizza senza duplicazioni l'hub YAML
`modbus_hub`, e un report di collaudo fedele e riproducibile.
