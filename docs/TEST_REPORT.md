# CL Modbus Studio 0.1.0-beta.4 — rapporto test

Consegna: 17 novembre 2026. Test codice e UI offline, non sul bus reale.

| Verifica | Esito | Ambiente |
|---|---|---|
| Python | **307 superati** | pytest / Python 3.13 (offline) |
| Explorer (browser) | **20 superati** | Chromium con fixture HA |
| Slave Scan (browser) | **26 superati** | Chromium con fixture HA |
| RTU + diagnostica hub (browser) | **11 superati** | Chromium con fixture HA |
| Validazione JS | **superata** | `node --check` |
| Bytecode Python | **superata** | `compileall` |
| Pacchetti ZIP | **verificati** | build deterministica e CRC |
| Verifica su HA/USB RS485 reale beta.4 | **non eseguita** | Richiede installazione locale |

Sono testati i valori di diagnostica del runtime nativo, inclusi il caso in cui
non siano disponibili; la lettura di questi valori non invia richieste Modbus.
La risposta `None` non viene etichettata come timeout provato; e distinta
nel codice come `no_valid_reply`, con registrazione del tempo complessivo.

**Limite fondamentale:** i tempi RTU comprendono coda lock, eventuali retry,
pausa inter-frame; non sono tempi di sola risposta fisica e i retry effettivi non
sono misurabili tramite questa API. Il collaudo reale richiede log HA.

Risultati di dettaglio: `docs/pytest-results.txt`, `docs/*-test-results.json`.
