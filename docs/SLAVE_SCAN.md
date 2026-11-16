# Slave Scan - CL Modbus Studio 0.1.0-beta.4

## Che cosa fa

Ricerca sequenziale degli Unit ID 1-247 su **un endpoint TCP configurato**.
Supporta un server Modbus TCP o un gateway che converte Modbus TCP standard in RTU.
Non usa frame RTU-over-TCP e non apre direttamente porte seriali USB/RS485.
Non effettua scansioni IP, identificazione del modello o discovery dei registri.

La funzione e un'implementazione originale: non incorpora codice Modbus Poll.
Il riferimento funzionale e la ricerca Slave Scan descritta nel manuale del prodotto.

## Uso del pannello

1. Selezionare la connessione e verificare che la linea sia disponibile per la
   manutenzione. Studio non sospende altri client o integrazioni Home Assistant.
2. Confermare la manutenzione, aprire **Discovery / Slave Scan**.
3. Impostare ID iniziale/finale, funzione e un indirizzo di prova documentato.
   Preset disponibili: 1-32 e 1-247. L'offset 0 proposto NON e un registro universale.
4. Partire con quantita 1, timeout 1.5 s, pausa 1 s, nessun tentativo aggiuntivo.
   Per un gateway impostare il timeout in accordo con la sua temporizzazione seriale.
5. Premere **Cerca slave**. I parametri restano bloccati durante la sessione.
6. A ricerca completata/interrotta, **Apri nell'Explorer** trasferisce ID, funzione,
   indirizzo, base e quantita. Non invia automaticamente una nuova lettura.
7. Esportare CSV/JSON prima di avviare un'altra ricerca o riavviare HA.

## Esiti: non sono un inventario certo dei dispositivi

| Esito | Interpretazione corretta |
|---|---|
| Risposta valida | Lo Unit ID ha una risposta alla lettura richiesta. Non prova un dispositivo fisico distinto. |
| Eccezione Modbus, ad esempio 01/02 | Risposta strutturata ricevuta, funzione/registro da verificare; il mittente fisico puo essere il gateway. |
| Gateway 0A | Il gateway non ha un percorso disponibile. Non conteggiato come slave trovato. |
| Gateway 0B | Il gateway non ha ricevuto risposta dal destinatario. Non conteggiato come slave trovato. |
| Timeout | Non rilevato con questi parametri. Non prova l'assenza dello slave. |
| Trasporto/risposta non valida | Connessione fallita o frame incoerente: non si accettano i valori. |

La modalità RTU via hub HA può restituire `None` anche per un errore elaborato
interiormente dal Core. L'esito «Nessuna risposta valida» **non va
considerato prova di timeout**, ed eventuali eccezioni nascoste non appaiono nel
conteggio di Studio. I millisecondi includono attesa lock e retry HA non osservabili.
Lo scan mostra U16/I16/HEX sui valori letti, solo come rappresentazioni numeriche.

Il pannello riporta **letture valide**, **eccezioni Modbus** e **non rilevati/errori**,
non un numero di dispositivi fisici. Quando piu ID restituiscono valori identici
viene mostrato un avviso: puo dipendere da Unit ID ignorato oppure da dati uguali.
Non viene effettuata una deduplicazione automatica.

## Limiti e protezioni della beta

- Solo FC01-FC04; 1-8 registri/bit per richiesta di prova.
- ID 0, 248-255 esclusi dallo scanner. L'Explorer mantiene l'ID TCP 255 manuale.
- Timeout 0.5-5 s e pausa 1-5 s **dopo** ogni transazione.
- Zero oppure un tentativo aggiuntivo; retry solo per timeout o eccezione gateway 0B.
- Una scansione per endpoint, condivisa tra utenti/schede; niente richieste parallele.
- Explorer e monitor Studio esclusi per l'intera scansione, incluse le pause.
- Tre guasti seri consecutivi fermano la scansione e attivano il cooldown di 30 s.
  Timeout su ID assenti e 0B NON fanno scattare il circuito: la ricerca continua.
- Massimo 30 minuti per sessione. Un intervallo ampio con timeout/retry lunghi puo
  terminare per budget prima dell'ultimo ID; l'esito resta esplicitamente parziale.
- La sessione richiede un rinnovo dal pannello dell'account che l'ha avviata.
  Senza rinnovi scade dopo 30 s, piu un breve tempo tecnico di chiusura socket.
  La UI richiede l'arresto quando viene nascosta, rimossa o perde il consenso.
- Se browser/rete si interrompono, l'arresto immediato non e garantito: vale il
  limite server del rinnovo. Tornare alla vista non riavvia una sessione scaduta.
- Controllo utente amministratore attivo e allowlist per ogni API; nuova verifica
  dell'account proprietario prima di ogni richiesta Modbus della scansione.
- Un altro amministratore autorizzato puo osservare e interrompere la sessione,
  ma non rinnovarla al posto dell'account proprietario.
- Ricaricamento/rimozione dell'integrazione o arresto HA cancella il task.

Non c'e garanzia di innocuita universale delle letture: consultare sempre il
manuale e riservare il collegamento alla manutenzione. Non provare su processi critici.

## Simulatore multi-slave incluso

Dal repository, su un PC di banco con Python 3.13 o successivo:

```sh
python tools/simulator.py --bind 192.168.1.50 --port 1502 --units 1,5 --exception 2:2 --silent 4
```

Sostituire l'IP con quello del PC. Autorizzare nel firewall il solo HA verso TCP
1502; non esporre il simulatore in WAN. L'esecuzione senza --bind usa loopback.

Configurare in Studio IP del PC e porta 1502. Ricercare ID **1-5**, FC03, offset 0,
quantita 1, timeout 0.5 s, pausa 1 s, nessun retry. Esiti attesi:

| ID | Esito atteso |
|---:|---|
| 1 | Lettura valida |
| 2 | Eccezione 02, indirizzo non valido |
| 3 | Gateway 0B, slave non raggiunto |
| 4 | Timeout |
| 5 | Lettura valida |

Per simulare un dispositivo che ignora lo Unit ID, avviare invece:

```sh
python tools/simulator.py --bind 192.168.1.50 --port 1502 --ignore-unit-id
```

Usare FC03 offset **1** (valore stabile 487) e ID 1-5: cinque risposte uguali e
avviso, non cinque dispositivi certificati. Non eseguire i due simulatori sulla
stessa porta contemporaneamente. Arrestare con Ctrl+C e rimuovere la regola firewall.

## Accettazione su un vero HA (ancora da eseguire)

Verificare caricamento della beta, simulatore, accesso negato per utente ordinario,
allowlist, due schede concorrenti, arresto manuale, pagina nascosta, disconnessione
browser, revoca ruolo, rimozione/reload integrazione e assenza di regressioni.
Solo dopo passare a un dispositivo non critico con mappa registri nota.

## Riferimenti primari consultati

- Modbus Poll User Manual, sezione 8, Slave Scan:
  `https://www.modbustools.com/mbpoll-user-manual.html`
- Modbus Application Protocol Specification V1.1b3, sezione 7, pp. 48-49,
  eccezioni e codici gateway:
  `https://www.modbus.org/file/secure/modbusprotocolspecification.pdf`
- Lifecycle dei task asincroni Home Assistant:
  `https://contributors.home-assistant.io/core/internals/asyncio/`

I riferimenti non sostituiscono i test sulla versione HA e sul firmware reali.

## Beta.3 — limiti RTU USB tramite hub nativo

Su un endpoint `native_hub`: massimo 32 ID consecutivi, pausa >=2 s, retry Studio
disattivato. HA applica i propri timeout e retry configurati in YAML e usa il
proprio lock sul bus. Prima di una scansione, verificare che tutti gli ID
proposti abbiano un registro di prova documentato: in caso contrario evitare
la ricerca a blocchi e leggere individualmente gli ID noti.
