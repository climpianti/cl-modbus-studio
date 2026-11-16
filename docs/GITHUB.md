# Repository GitHub: preparato, non pubblicato

Nome proposto: `climpianti/cl-modbus-studio`.
Il connettore disponibile durante questa consegna esponeva azioni di lettura, non
creazione repository, commit o release. I repository esistenti non sono stati modificati.
Gli URL del manifest sono quelli previsti per il nuovo progetto, non una conferma che
quel repository sia stato creato.

## Pubblicazione dopo il collaudo

1. Approvare licenza e visibilita. Per iniziare e preferibile un repository privato.
2. Creare un repository vuoto `cl-modbus-studio` nell'account desiderato.
3. Caricare il contenuto dello ZIP REPOSITORY mantenendo `custom_components`, `tests`,
   `tools`, `docs`, `.github`, `.gitignore`, `README.md` e `hacs.json` alla radice.
4. Eseguire la CI inclusa e il collaudo HA reale. Non dichiarare i workflow gia eseguiti:
   sono stati preparati, ma non inviati a GitHub durante questa consegna.
5. Solo dopo i controlli, creare tag/release prerelease `v0.1.0-beta.3`, allegando ZIP
   INSTALLAZIONE, checksum e report aggiornato con il collaudo reale.
6. Per HACS verificare i requisiti di accessibilita del repository e validare il pacchetto.
   La sola presenza di `hacs.json` non equivale all'approvazione del catalogo.

Con Git gia configurato, nella cartella estratta del repository:

```sh
git init -b main
git add .
git commit -m "CL Modbus Studio 0.1.0-beta.3 read-only Slave Scan"
git remote add origin https://github.com/climpianti/cl-modbus-studio.git
git push -u origin main
```

Questi comandi sono istruzioni per il titolare: non sono stati eseguiti sul remoto.
Non usare token nei file del progetto o nella chat.
