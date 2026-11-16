# CL Modbus Studio 0.1.0-beta.3 — rapporto test

Consegna: 16 novembre 2026. Eseguiti in ambiente offline, non su RS485 fisica.

| Verifica | Esito | Ambiente |
|---|---|---|
| Test Python | **303 superati** | pytest 9.0.2, Python 3.13.5 |
| Browser Explorer | **20 superati** | Chromium con HA simulato |
| Browser Slave Scan | **26 superati** | Chromium con HA simulato |
| Browser RTU via hub | **9 superati** | Chromium con HA simulato |
| Sintassi JS | **superata** | Node 22.16.0 `node --check` |
| Compilazione componenti | **superata** | Python `compileall` |
| Scansione TCP | **superata** | Simulatori su loopback, nessun dispositivo reale |
| Modalità hub native | **testata con mock** | Emula `ModbusHub.async_pb_call`, serializzazione e risposte |
| USB `/dev/ttyUSB0` fisica | **non collaudata** | Serve Codex sull'altro HA locale |
| Registrazione config flow e pannello nel Core reale | **non collaudata per beta.3** | Serve Codex sull'altro HA locale |
| Impatto sul polling 1/2/3 | **non misurato** | Test in manutenzione sull'altro HA |

I nuovi test verificano la scelta e la validazione della modalità hub, i codici
FC01–04, i valori di risposta, le eccezioni Modbus, l'hub seriale assente o non
seriale, gli ID riservati, l'assenza di apertura diretta USB, la condivisione di
lock simulata e la frequenza minima; sulla API WebSocket, impongono il limite
32 ID, la pausa 2 s e l'assenza di retry Studio. Il browser visualizza
nome hub, porta seriale e protezioni, senza avviare richieste al caricamento.

**Non significa** che la versione sia certificata o sicura su qualsiasi impianto.
Un vero Modbus hub può fare 3 retry e timeout lunghi; occorre misurare l'effetto
sulle entità HA esistenti prima di uno Slave Scan.

Output verifiche disponibili in `docs/pytest-results.txt` e `docs/*-test-results.json`.
