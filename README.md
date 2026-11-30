# CL Modbus Studio — 0.1.0-beta.4

Pannello di diagnostica **solo lettura** per installatori Home Assistant.

## Trasporti

1. **Modbus TCP** con IP privato, come nelle beta.1/beta.2.
2. **Modbus RTU/seriale via hub nativo HA YAML già configurato**, per esempio
   `modbus_hub` su `/dev/ttyUSB0`. Riutilizza la stessa connessione e lo stesso
   lock del polling Modbus Home Assistant, anziché creare un secondo master.

> Beta di laboratorio: test Python/TCP/Chromium offline completati;
> nessuna prova hardware USB su un impianto reale inclusa nella consegna.
> L'API di condivisione dell'hub è interna a Home Assistant e va ricollaudata
> a ogni upgrade del Core.

## Funzioni

- Pannello locale nella barra laterale HA con autenticazione WebSocket admin
  attivo e allowlist installatori opzionale.
- Explorer FC01/02/03/04: offset/base1/riferimenti 5 cifre, raw dec/HEX/BIN,
  UInt16/Int16/UInt32/Int32/Float32, byte/word order, scaling.
- Diagnostica runtime hub HA (timeout, retry configurati, pausa, se disponibili), tempi totali anche per gli errori: **nessuna misura diretta dei singoli retry o dei frame RTU**.
- Scan con visualizzazione UInt16/Int16/HEX dei registri di prova, senza interpretarne il significato.
- Letture salvate nell'Explorer, per utente e connessione in questo browser.
  «Carica parametri» compila il modulo; «Leggi una volta» avvia la richiesta.
  Per un hub nativo chiamato modbus_hub sono disponibili esempi per fan coil
  INNOVA, ACS e Clivet. Verificare Unit ID e mappa registri prima della lettura.
- Tra letture di Studio, attendere almeno 2 s su RTU condiviso e 1 s su TCP,
  a partire dalla fine della richiesta precedente.
- Monitor temporaneo, differenze tra campioni, grafico, registro operazioni
  temporaneo ed export CSV/JSON.
- Discovery **Slave Scan** per Unit ID, con classificazione di lettura valida,
  eccezioni, timeout ed errori; non è un discovery dei registri.
- TCP: Slave Scan ID 1–247 e eventuale retry singolo su mancata risposta.
- **RTU USB condiviso**: massimo 32 ID/scansione, pausa minima 2 s,
  monitor con distanza minima 2 s, senza retry aggiuntivo Studio; parametri
  seriali e retry sono quelli del Modbus YAML nativo.
- Tutti i comandi di scrittura, raw PDU, broadcast, interrogazioni automatiche
  all'avvio e discovery massivo delle reti sono assenti.

## Installazione

Vedere **[INSTALLAZIONE.md](INSTALLAZIONE.md)** e
**[docs/RTU_USB_NATIVE_HUB.md](docs/RTU_USB_NATIVE_HUB.md)**.

Copiare la sola cartella `custom_components/cl_modbus_studio` nella directory
`/config/custom_components/`, validare e riavviare HA. Le config entry TCP beta.2
restano compatibili. Non modificare il YAML Modbus esistente.

## Test offline

```sh
python -m pip install pytest pytest-asyncio playwright
python -m pytest -q
python tools/test_ui.py --output build/ui
python tools/test_discovery_ui.py --output build/ui
python tools/test_native_hub_ui.py --output build/ui
# Per installazioni locali usare tools/deploy_local.py (dry-run predefinito).
node --check custom_components/cl_modbus_studio/frontend/panel.js
python -m compileall -q custom_components
```

Il test native hub usa un **doppio dell'hub HA** con lo stesso contratto
`async_pb_call`, non comunica con USB. Le prove TCP aprono soltanto socket
loopback. Non eseguire `pip install` sull'istanza Home Assistant: il componente
usa il Modbus già installato dal Core, senza nuove dipendenze nel manifesto.

## Limiti e sicurezza

La modalità USB nativa **non apre la porta**; deve trovare un hub già attivo
e di tipo seriale. Le sue letture si serializzano con il polling dello stesso
hub, ma possono rallentarlo: usare con prudenza e solo in manutenzione.
Non cattura i byte seriali grezzi, non modifica i parametri seriali, non registra
entità persistenti e non aggiorna alcun firmware.

Consulta [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
[docs/TEST_REPORT.md](docs/TEST_REPORT.md) e [CHANGELOG.md](CHANGELOG.md).
Sorgenti disponibili su https://github.com/climpianti/cl-modbus-studio. Il pacchetto
non attesta un nuovo collaudo della beta.4 sulla USB reale. Prima di installarlo
eseguire il backup e verificare le impostazioni dello hub seriale esistente.
