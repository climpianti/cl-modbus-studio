# Roadmap

## 0.1.0-beta.1 - Implementato, da collaudare su HA reale

Explorer TCP read-only, pannello amministratore/allowlist, monitor temporaneo,
decodifica, diagnostica, export, test protocollo e UI.

Gate di uscita: installazione/config flow/lifecycle reali; confronto valori con un
dispositivo noto; verifica impatto sugli altri client; test utente non autorizzato
contro le API effettive di HA. Non promuovere a stabile prima di questo gate.

## 0.1.0-beta.2 - Implementato, da collaudare su HA reale

Slave Scan TCP su endpoint configurato: ID 1-247, probe read-only configurabile,
classificazione gateway, risultati progressivi, stop, heartbeat autenticato,
accesso all'Explorer, export e simulatore multi-slave.
Non include discovery automatico di modello o significato dei registri.
Gate: collaudo di tutti i casi di INSTALLAZIONE.md e docs/SLAVE_SCAN.md su HA reale.

## 0.2 - Discovery assistito (non presente nel codice attuale)

FC43/14 con esito non supportato distinto da dispositivo assente; riconoscimento
SunSpec e profili noti; estensione dello Slave Scan gia presente; scansione di intervalli
stretti con budget di richieste, annullamento e backoff.
Nessuna scansione completa di rete o 65536 registri come comportamento predefinito.
Separare sempre indirizzo leggibile, valore plausibile e significato documentato.

## 0.3 - Profili e sensori

Mappe versionate con produttore, modello, firmware, fonte e livello di verifica.
Creazione selettiva di sensori HA con unique_id stabili e piano di polling unico.
Import/export dei profili con anteprima e validazione, senza eseguire codice importato.

## Fasi successive

Trasporto RTU diretto e ulteriori gateway verificati; importazione manuali/CSV; proposta AI con revisione umana;
integrazione del pannello nell'area installatore CL Control.
Le eventuali scritture richiederanno un progetto di autorizzazione separato, conferme,
limiti per registro e registrazione persistente. Non aggiungere un generico raw-write
alla API di questa beta.

## 0.1.0-beta.3 — sviluppo locale completato

RTU USB tramite hub seriale YAML nativo gia esistente. Riuso del lock,
scansione ridotta, compatibilita TCP beta.2. Collaudo HA locale e
regressione su bus fisico in attesa di Codex sul sito.

## Sviluppi futuri

Porta RTU autonoma SOLO quando non utilizzata da un hub HA;
discovery registri basato su profili/manuali con conferma dell'installatore.
