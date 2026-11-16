# Pubblicazione GitHub (beta.3)

**Stato:** repository `climpianti/cl-modbus-studio` non creato al momento della preparazione. Questo file e il pacchetto Git non rappresentano una pubblicazione online.

1. Aprire https://github.com/new, proprietario `climpianti`, nome `cl-modbus-studio`.
2. Per il collaudo iniziale usare **Private**. Non inizializzare con README, .gitignore o licenza: il bundle li contiene gia dove necessario.
3. Dopo aver creato il repository, far proseguire ChatGPT con il connettore GitHub oppure, su PC con Git autenticato, importare il bundle:

   ```sh
   git clone CL-Modbus-Studio-v0.1.0-beta.3.bundle cl-modbus-studio
   cd cl-modbus-studio
   git remote set-url origin https://github.com/climpianti/cl-modbus-studio.git
   git push -u origin main
   git push origin v0.1.0-beta.3
   ```

4. Il workflow `.github/workflows/release.yml` verifica i test e crea automaticamente una **prerelease** con gli ZIP, usando il token temporaneo di GitHub Actions. Non inserire PAT o credenziali in chat o nei file.
5. Verificare il workflow sotto Actions e la pagina Releases. La beta e testata offline; non dichiarare collaudato RTU fisico prima dei test sull'altro Home Assistant.

La licenza open-source non e stata ancora scelta. Prima di rendere il repository **pubblico**, decidere licenza e termini di distribuzione.
