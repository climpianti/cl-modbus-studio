# Architettura e limiti di sicurezza

## Percorso di una richiesta

Pannello custom -> `hass.callWS` autenticato -> `require_admin` -> verifica utente
aggiornato e allowlist -> validazione rigida -> scheduling endpoint -> trasporto TCP (MBAP) oppure
trasporto hub seriale condiviso (async_pb_call + lock HA) -> verifica risposta -> decodifica -> nuova verifica permessi -> risultato.

Comandi esposti: `cl_modbus_studio/connections`, `cl_modbus_studio/read`,
`cl_modbus_studio/logs`, `cl_modbus_studio/scan/start`,
`cl_modbus_studio/scan/status`, `cl_modbus_studio/scan/stop`. Non esiste un servizio generico per PDU o scritture.
Nessuna chiave API, token HA o credenziale cloud viene salvata dal frontend.

## Separazione moduli

- `models.py`: IP ammessi, tipi, limiti, indirizzi e autorizzazione.
- `transport.py`: FC01-04 via TCP standard MBAP, senza dipendenze terze.
- `native_hub.py`: FC01-04 via hub Modbus nativo YAML, lock seriale condiviso; non apre USB.
- `codec.py`: conversioni numeriche esplicite e gestione NaN/infinito come null.
- `engine.py`: un'operazione per endpoint, rate limit e circuito di protezione.
- `discovery.py`: job di scansione bounded, lease proprietario, classificazione esiti.
- `websocket.py`: comandi HA e controlli di accesso lato server.
- `config_flow.py`: endpoint e opzioni salvati dal meccanismo config entries di HA.
- `__init__.py`: lifecycle, registrazione asset e pannello. Nessuna lettura all'avvio.
- `frontend/`: Web Component vanilla, nessun CDN o framework da installare.

## Scelte della beta

Trasporto TCP originale e limitato: non dipende dalla versione PyModbus del Core.
Ogni operazione apre un socket temporaneo, lo correla con transaction ID/protocol ID/
unit ID/function/byte count e lo chiude. Una risposta non valida non viene presentata
come dato corretto. Il timeout include apertura connessione e ricezione della risposta.

Questo motore non e una reimplementazione generale di Modbus.
La beta.3 aggiunge seriale SOLO tramite un hub nativo Modbus YAML gia configurato.
Non offre una porta USB diretta autonoma. TLS, RTU-over-TCP e funzioni arbitrarie
non sono implementate. Il metodo `async_pb_call` e interno al Core e la sua
compatibilita va ricontrollata sugli aggiornamenti di Home Assistant.

La UI non viene ricreata a ogni aggiornamento di `hass`: mantiene focus e input.
I risultati di richieste precedenti vengono scartati quando cambiano parametri o
account. Al cambio utente vengono cancellati dati, log e dettagli della connessione
mostrati nel pannello. I nomi dei dispositivi sono inseriti come testo, non HTML.

## Confini da non confondere

`require_admin` sul pannello e un filtro UI; le API verificano i permessi separatamente.
La lista installatori restringe gli amministratori ammessi a un endpoint, ma non
protegge contro il proprietario HA che puo modificare i file e la configurazione.

L'esclusione reciproca del motore riguarda SOLO questa integrazione. Non esiste un
lock distribuito con Modbus nativo o altre integrazioni; non si usano API private per
sospenderle. La conferma manutenzione e una dichiarazione dell'operatore, non un
rilevamento automatico della disponibilita del bus.

L'accesso TCP viene limitato a endpoint privati configurati. Non sono accettati
host o porte sostitutivi nella richiesta WebSocket, hostname o URL. Nessuna scansione
parte all'installazione. Gli Unit ID vengono esplorati solo dopo avvio esplicito
dello Slave Scan e consenso di manutenzione, non al caricamento del pannello.
Le porte Modbus non devono essere esposte pubblicamente.

## Persistenza

Solo impostazioni connessione/opzioni sono persistenti (config entry HA). Log,
risultati e grafici sono volatili. Non vengono create entita o scritture nel Recorder.
Il log operativo conserva 100 tentativi, esito, timestamp UTC e ID utente; non e un
audit trail persistente o antimanomissione. I rifiuti preventivi (busy/rate-limit/auth)
non sono inclusi nel log dei tentativi di comunicazione.

## Documentazione consultata

- Home Assistant custom panels:
  `https://contributors.home-assistant.io/frontend/custom-ui/panel/`
- Home Assistant WebSocket commands:
  `https://contributors.home-assistant.io/frontend/extending/websocket-api/`
- Core 2026.10.4 `panel_custom/__init__.py`, `websocket_api/decorators.py`,
  `modbus/manifest.json`, verificati tramite GitHub.
- PyModbus client API, consultata per il confronto progettuale:
  `https://pymodbus.readthedocs.io/en/stable/source/client.html`

Queste verifiche non sostituiscono il collaudo sulla specifica versione HA installata.

## Sessioni Slave Scan (beta.2)

Lo scanner riserva il motore prima di creare il task, anche durante pause/retry.
Il task e legato al config entry tramite `entry.async_create_background_task`;
`engine.close()` lo cancella anche esplicitamente. Il callback di completamento
libera la prenotazione anche se il task e cancellato prima del primo await.
Ogni prenotazione ha un UUID; stop/heartbeat obsoleti non agiscono su un nuovo job.

L'account proprietario e verificato prima di ogni probe. Il rinnovo avviene soltanto
tramite API autenticata del proprietario. API status/stop verificano anche l'allowlist.
La revoca non puo ritirare una richiesta gia inviata, ma impedisce la successiva.
Le API non possono cambiare host/porta o inviare PDU arbitrari.

Una sola sessione/risultato corrente per endpoint, al massimo 247 righe con due
esiti di tentativo per riga, log limitato a 100. Nessuna coda o resume persistente.
Timeout/0B durante ricerca non fanno scattare il circuito globale, mentre guasti
seri ripetuti lo mantengono attivo. L'Explorer conserva il proprio comportamento.
Il JSON esportato include IP, timestamp e ID dell'account proprietario: controllare
prima di condividerlo. Le catture UI sono demo, non dati di impianti reali.

## Modalita RTU USB condivisa — beta.3

Le letture avvengono tramite `hass.data[DATA_MODBUS_HUBS][hub_name].async_pb_call`
solo per hub YAML con endpoint `("serial", port)`. E lo stesso hub che coordina
il polling dei sensori e gli altri utenti della connessione nativa.
Non sono modificate proprieta, opzioni o configurazioni del suo client seriale.
Un errore/timeout del hub puo essere riportato come mancanza di risposta
valida senza attribuire la colpa allo slave.

No frame RTU raw, nessuna API di scrittura. La sessione non interrompe polling,
ma consuma tempo sul bus e va gestita durante manutenzione.
