/* CL Modbus Studio. No remote assets, tokens, cloud calls or persistent polling. */
const VERSION = "0.1.0-beta.4";
const scanValuePreview = (values, func) => {
  if (!Array.isArray(values) || !values.length) return "--";
  if (func <= 2) return "Bit: " + values.map(v => v ? 1 : 0).slice(0, 4).join(", ") + (values.length > 4 ? " ..." : "");
  const out = values.slice(0, 2).map(v => {
    const n = Number(v);
    if (!Number.isInteger(n) || n < 0 || n > 65535) return "dato non valido";
    const signed = n >= 32768 ? n - 65536 : n;
    return `U16 ${n} · I16 ${signed} · 0x${n.toString(16).toUpperCase().padStart(4,"0")}`;
  });
  return out.join(" | ") + (values.length > 2 ? ` ... (${values.length} registri)` : "");
};
const PREFIX = "cl_modbus_studio/";
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]));
const number = value => value === null || value === undefined ? "--" : new Intl.NumberFormat("it-IT", {maximumFractionDigits:6}).format(value);
const scanFields = ["start_id","end_id","function","address","count","address_mode","timeout","delay","retries"];
const schemaFields = ["function","unit_id","address","count","address_mode","data_type","byte_order","word_order","scale","offset"];

const SITE_PRESETS = [
  {name:"Fan coil · Soglie acqua (°C)", unit_id:3, address:510, count:2, scale:0.1},
  {name:"Fan coil · Programma e standby", unit_id:3, address:553, count:1, scale:1},
  {name:"ACS · Stato operativo", unit_id:2, address:100, count:1, scale:1},
  {name:"Clivet · Temperatura esterna (°C)", unit_id:1, address:107, count:1, scale:1, data_type:"int16"},
].map(({name,...fields}) => ({
  name,
  request:{function:3,address_mode:"offset",data_type:"uint16",byte_order:"big",word_order:"big",offset:0,...fields},
}));

class CLModbusStudioPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this._connections = [];
    this._polling = false;
    this._busy = false;
    this._generation = 0;
    this._authGeneration = 0;
    this._failures = 0;
    this._scan = null;
    this._scanGeneration = 0;
    this._scanPending = false;
    this._scanStatusBusy = false;
    this._samples = new Map();
    this._previous = new Map();
    this._onVisibility = () => { if (document.hidden) {
      this._stop("Aggiornamento arrestato: pagina non visibile.");
      this._cancelOwnScan();
    } };
  }
  set hass(value) {
    const userChanged = this._hass && this._hass.user?.id !== value.user?.id;
    if (userChanged) { this._cancelOwnScan(); this._clearScan(); }
    this._hass = value;
    if (userChanged) {
      this._authGeneration++; this._loaded = false; this._connections = []; this._reset();
      if (this._rendered) {
        this._el("connection").replaceChildren(); this._el("maintenance").checked=false;
        this._el("user-id").textContent="--"; this._updateConnection();
      }
    }
    if (value.connection?.connected === false) {
      this._stop("Collegamento con Home Assistant interrotto.");
      clearTimeout(this._scanTimer);
    }
    this._boot();
  }
  set panel(value) { this._panel = value; }
  set narrow(value) { this._narrow = value; }
  connectedCallback() {
    if (!this._rendered) this._render();
    document.addEventListener("visibilitychange", this._onVisibility);
    this._boot();
  }
  disconnectedCallback() {
    document.removeEventListener("visibilitychange", this._onVisibility);
    this._stop();
    this._cancelOwnScan();
    this._scanGeneration++;
    this._generation++;
    this._loaded = false;
  }
  _el(id) { return this.shadowRoot.getElementById(id); }
  async _boot() {
    if (!this.isConnected || !this._hass || !this._rendered) return;
    const denied = !this._hass.user?.is_admin;
    this._el("access-denied").hidden = !denied;
    this._el("app").hidden = denied;
    if (denied) { this._stop(); this._cancelOwnScan(); this._clearScan(); return; }
    if (!this._loaded && !this._loading) await this._loadConnections();
  }
  _render() {
    this._rendered = true;
    this.shadowRoot.innerHTML = `
      <link rel="stylesheet" href="/cl_modbus_studio_static/panel.css?v=${VERSION}">
      <style>
        .saved-readings { border-bottom: 1px solid var(--line); padding-bottom: 12px; }
        .saved-readings summary { cursor: pointer; font-weight: 650; }
        .saved-reading-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 12px 0; }
        @media (max-width: 600px) { .saved-reading-grid { grid-template-columns: 1fr; } }
      </style>
      <section id="access-denied" class="card" hidden><h2>Accesso riservato</h2><p>Occorre un account amministratore Home Assistant attivo e autorizzato.</p></section>
      <div class="app" id="app"><div class="wrap">
        <header><div class="brand"><button class="menu" id="menu" aria-label="Apri menu Home Assistant">&#9776;</button><div class="monogram" aria-hidden="true">CL</div><div><div class="brand-name">CL IMPIANTI</div><div class="eyebrow">Installer workspace</div></div></div><div class="version"><span class="pill">BETA 0.1 / 4</span><span class="pill safe"><span class="dot"></span>Sola lettura</span></div></header>
        <div class="hero"><div><div class="eyebrow">Diagnostica locale / Modbus TCP e RTU USB</div><h1>Modbus Studio</h1><p class="subtitle">Interroga, interpreta e verifica. Direttamente dal tuo impianto.</p></div><div class="hero-note">Nessuna scrittura. Discovery solo su richiesta.<br>Il controllo della sessione resta a te.</div></div>
        <div class="metrics" aria-label="Riepilogo sessione"><div class="metric"><span class="metric-label">LETTURE RIUSCITE</span><span class="metric-value good" id="metric-reads">0</span><span class="metric-detail">Sessione del pannello</span></div><div class="metric"><span class="metric-label">ULTIMA RISPOSTA</span><span class="metric-value" id="metric-latency">--</span><span class="metric-detail">ms totali / chiamata o richiesta</span></div><div class="metric"><span class="metric-label">VALORI LETTI</span><span class="metric-value" id="metric-values">--</span><span class="metric-detail" id="metric-range">Nessuna richiesta inviata</span></div></div>
        <div id="empty-connections" class="banner" hidden>Nessuna connessione disponibile per questo account. Aggiungi CL Modbus Studio in Impostazioni &gt; Dispositivi e servizi o verifica l'elenco installatori autorizzati.</div>
        <div class="workspace"><aside class="card connection"><div class="card-head"><h2>Connessione</h2><span class="tag" id="transport-tag">TCP</span></div><div class="card-body">
          <label class="field">Dispositivo<select id="connection" aria-label="Connessione configurata"></select></label>
          <div class="connection-details"><span id="host-label">Indirizzo</span><strong id="host">--</strong><span id="port-label">Porta</span><strong id="port">--</strong><span>Timeout</span><strong id="timeout">--</strong><span>Retry hub</span><strong id="hub-retries">--</strong><span>Pausa hub</span><strong id="hub-wait">--</strong><span>Unit ID</span><strong id="unit-preview">1</strong></div>
          <div class="warning"><strong>Prima di iniziare</strong><span id="connection-warning">Riserva la linea alla diagnostica. Altre integrazioni o master non sono coordinati da Studio. Anche le letture possono interferire con dispositivi occupati.</span></div>
          <label class="check"><input type="checkbox" id="maintenance"><span id="maintenance-label">Ho verificato che la connessione possa essere usata per questa sessione di manutenzione.</span></label>
          <button class="small-button full" id="refresh">Aggiorna connessioni</button>
          <p class="note" id="connection-note">La selezione non apre la connessione. Ogni lettura TCP usa una sessione temporanea, poi la chiude.</p><p class="note" id="hub-diagnostic-note">Tempo totale comprensivo della connessione, non tempo di sola risposta dello slave.</p>
          <details><summary>Identita installatore</summary><p class="note">ID account HA per la lista autorizzati:</p><pre id="user-id">--</pre></details>
        </div></aside>
        <main class="main"><section class="card"><nav class="tabs" aria-label="Strumenti" role="tablist"><button class="tab" id="tab-explorer" role="tab" aria-selected="true" aria-controls="explorer-view">Esplora registri</button><button class="tab" id="tab-discovery" role="tab" aria-selected="false" aria-controls="discovery-view">Discovery / Slave Scan</button><button class="tab" id="tab-log" role="tab" aria-selected="false" aria-controls="log-view">Registro sessione</button></nav>
          <div id="explorer-view" role="tabpanel" aria-labelledby="tab-explorer"><form id="read-form" class="card-body">
            <details class="saved-readings" open>
              <summary>Letture salvate</summary>
              <div class="saved-reading-grid">
                <label class="field">Lettura<select id="saved-reading"></select></label>
                <label class="field">Nome per salvare i parametri<input id="reading-name" maxlength="60" placeholder="Es. Temperatura acqua"></label>
              </div>
              <div class="action-group">
                <button type="button" class="button" id="load-reading">Carica parametri</button>
                <button type="button" class="button" id="save-reading">Salva lettura</button>
                <button type="button" class="button" id="delete-reading">Elimina lettura salvata</button>
              </div>
              <p class="note" id="saved-reading-note" role="status">Il caricamento compila il modulo. Avvia la lettura con «Leggi una volta».</p>
            </details>
            <div class="form-grid"><label class="field">Funzione<select id="function"><option value="3">FC03 / Holding registers</option><option value="4">FC04 / Input registers</option><option value="1">FC01 / Coils</option><option value="2">FC02 / Discrete inputs</option></select></label><label class="field">Unit ID<input id="unit_id" type="number" min="1" max="255" step="1" value="1" required></label><label class="field">Indirizzo iniziale<input id="address" type="number" min="0" max="65535" step="1" value="0" required></label><label class="field">Quantita<input id="count" type="number" min="1" max="64" step="1" value="8" required></label></div>
            <div class="form-grid second"><label class="field">Indirizzamento<select id="address_mode"><option value="offset">Offset / base 0</option><option value="one_based">Base 1</option><option value="reference">Riferimento 5 cifre</option></select></label><label class="field">Tipo dati<select id="data_type"><option value="uint16">UInt16</option><option value="int16">Int16</option><option value="uint32">UInt32</option><option value="int32">Int32</option><option value="float32">Float32</option></select></label><label class="field">Ordine byte<select id="byte_order"><option value="big">Big-endian / AB</option><option value="little">Little-endian / BA</option></select></label><label class="field">Ordine word<select id="word_order"><option value="big">High word prima</option><option value="little">Low word prima</option></select></label><label class="field">Fattore di scala<input id="scale" type="number" step="any" min="-1000000000" max="1000000000" value="1" required></label><label class="field">Offset valore<input id="offset" type="number" step="any" min="-1000000000" max="1000000000" value="0" required></label></div>
            <p class="note" id="read-spacing"></p>
            <div class="address-hint" id="address-hint">Offset trasmesso: 0. Il riferimento tradizionale 40001 corrisponde a offset 0 / FC03.</div>
            <div class="actions"><div class="action-group"><button type="submit" class="button primary" id="read">Leggi una volta</button><button type="button" class="button" id="poll">Avvia monitor</button><button type="button" class="button stop" id="stop" disabled>Arresta</button></div><label class="interval">Intervallo<select id="interval"><option value="2">2 s</option><option value="5" selected>5 s</option><option value="10">10 s</option><option value="30">30 s</option></select></label></div>
          </form></div>
          <div id="discovery-view" role="tabpanel" aria-labelledby="tab-discovery" hidden>
            <div class="card-head"><div><h2>Ricerca slave</h2><span class="note" id="scan-subtitle">Interroga gli Unit ID di una connessione TCP o di un gateway TCP / RTU.</span></div><span class="tag">FC01 - FC04</span></div>
            <form id="scan-form" class="card-body">
              <div class="scan-presets"><span class="note">Intervallo</span><button type="button" class="small-button" id="scan-quick">Rapido 1 - 32</button><button type="button" class="small-button" id="scan-full">Completo 1 - 247</button></div>
              <div class="scan-grid">
                <label class="field">ID iniziale<input id="scan-start_id" type="number" min="1" max="247" step="1" value="1" required></label>
                <label class="field">ID finale<input id="scan-end_id" type="number" min="1" max="247" step="1" value="32" required></label>
                <label class="field">Funzione di prova<select id="scan-function"><option value="3">FC03 / Holding</option><option value="4">FC04 / Input</option><option value="1">FC01 / Coils</option><option value="2">FC02 / Discrete</option></select></label>
                <label class="field">Indirizzo di prova<input id="scan-address" type="number" min="0" max="65535" step="1" value="0" required></label>
                <label class="field">Indirizzamento<select id="scan-address_mode"><option value="offset">Offset / base 0</option><option value="one_based">Base 1</option><option value="reference">Riferimento 5 cifre</option></select></label>
                <label class="field">Quantita di prova<input id="scan-count" type="number" min="1" max="8" step="1" value="1" required></label>
                <label class="field">Timeout / secondi<input id="scan-timeout" type="number" min="0.5" max="5" step="0.1" value="1.5" required></label>
                <label class="field">Pausa / secondi<input id="scan-delay" type="number" min="1" max="5" step="0.1" value="1" required></label>
                <label class="field">Tentativi aggiuntivi<select id="scan-retries"><option value="0">Nessuno</option><option value="1">1 su mancata risposta</option></select></label>
              </div>
              <p class="address-hint" id="scan-hint">L'indirizzo 0 e solo una proposta: scegli un registro documentato. Broadcast 0 escluso.</p>
              <div class="warning"><strong>Un ID rispondente non equivale sempre a uno slave distinto.</strong><br>Un dispositivo TCP puo ignorare lo Unit ID. Un gateway puo generare eccezioni per conto degli slave. Nessuna identificazione automatica di modello o significato dei registri.</div>
              <div class="actions section-gap"><div class="action-group"><button type="submit" class="button primary" id="scan-start">Cerca slave</button><button type="button" class="button stop" id="scan-stop" disabled>Interrompi ricerca</button><button type="button" class="small-button" id="scan-refresh">Aggiorna esiti</button></div></div>
              <p class="note" id="scan-safety">Explorer e monitor sono sospesi su questo endpoint durante la ricerca. Chiudendo o nascondendo il pannello la ricerca viene interrotta; senza contatto con il browser scade dopo 30 secondi. Non coordina altre integrazioni.</p>
            </form>
            <div class="scan-results">
              <div class="scan-progress-head"><strong id="scan-state">Nessuna ricerca avviata</strong><span id="scan-progress-text">0 / 0 ID</span></div>
              <progress id="scan-progress" value="0" max="1" aria-label="Avanzamento ricerca slave"></progress>
              <div class="scan-summary"><div><strong id="scan-valid">0</strong><span>Letture valide</span></div><div><strong id="scan-exceptions">0</strong><span>Eccezioni Modbus</span></div><div><strong id="scan-missing">0</strong><span>Non rilevati / errori</span></div></div>
              <p class="note" id="scan-session-note">Risultati temporanei, conservati fino alla prossima ricerca o al riavvio.</p><p class="note" id="scan-latency-note">ms = durata della richiesta completa. I tentativi mostrati sono quelli inviati da Studio.</p>
              <div class="warning" id="scan-identical" hidden></div>
              <div class="scan-result-actions"><label class="check"><input type="checkbox" id="scan-only-replies"><span>Solo letture valide o eccezioni non gateway</span></label><div class="export-actions"><button id="scan-csv" class="small-button" disabled>CSV</button><button id="scan-json" class="small-button" disabled>JSON</button></div></div>
            </div>
            <div class="table-wrap scan-table"><table><thead><tr><th>Unit ID</th><th>Esito</th><th>ms totali / prove Studio</th><th>U16 / I16 / HEX o codice</th><th>Azione</th></tr></thead><tbody id="scan-rows"><tr><td colspan="5" class="empty">Scegli un intervallo e un registro di prova. Nessuna interrogazione viene inviata all'apertura.</td></tr></tbody></table></div>
          </div>
          <div id="log-view" role="tabpanel" aria-labelledby="tab-log" hidden><div class="card-head"><div><h2>Ultime operazioni</h2><span class="note">Massimo 100 eventi in memoria per connessione.</span></div><button id="refresh-log" class="small-button">Aggiorna</button></div><div class="table-wrap"><table><thead><tr><th>Ora</th><th>Funzione</th><th>Unit</th><th>Offset</th><th>Esito</th><th>ms totali</th></tr></thead><tbody id="logs"><tr><td colspan="6" class="empty">Apri il registro per caricare gli eventi.</td></tr></tbody></table></div></div>
        </section>
        <div id="status" class="status" role="status" aria-live="polite"><span class="dot"></span><span id="status-text">Pronto. Nessuna connessione attiva.</span></div>
        <section class="card" id="results-card"><div class="card-head"><div><h2>Risultati</h2><span class="note" id="result-subtitle">I valori compaiono soltanto dopo una lettura.</span></div><div class="export-actions"><button id="csv" class="small-button" disabled>CSV</button><button id="json" class="small-button" disabled>JSON</button></div></div>
          <div class="table-wrap"><table><thead><tr><th>Offset</th><th>Valore interpretato</th><th>Raw</th><th>Formato</th></tr></thead><tbody id="decoded"><tr><td colspan="4" class="empty"><strong>Il tuo banco di prova Modbus</strong>Seleziona la connessione, conferma la manutenzione e leggi il primo intervallo.</td></tr></tbody></table></div><div class="decoded-note" id="decode-note">Un valore decodificato non identifica automaticamente il significato del registro.</div>
          <div class="raw-header">Dati grezzi</div><div class="table-wrap"><table><thead><tr><th>Offset</th><th>UInt16 / bit</th><th>Int16</th><th>HEX</th><th>BIN</th></tr></thead><tbody id="raw"><tr><td colspan="5" class="empty">Nessun dato letto.</td></tr></tbody></table></div>
          <details class="details"><summary id="frames-title">Frame Modbus TCP della sola ultima lettura</summary><pre id="frames">Nessun frame.</pre></details>
        </section>
        <section class="card" id="trend-card"><div class="card-head"><div><h2>Andamento temporaneo</h2><span class="note" id="chart-title">Seleziona un offset nella tabella risultati.</span></div><span class="tag">Locale / 120 punti</span></div><div class="chart"><svg id="chart" viewBox="0 0 700 100" preserveAspectRatio="none" role="img" aria-label="Andamento temporaneo dei valori"><text x="350" y="54" text-anchor="middle" fill="#9badc6" font-size="12">Servono almeno due letture dello stesso intervallo.</text></svg></div><div class="chart-note">Campioni equidistanti per lettura, non uno storico HA. Modificando i parametri, il grafico si azzera.</div></section>
        </main></div><footer class="footer"><span><strong>CL Modbus Studio</strong> / ${VERSION} / Esecuzione locale</span><span>Slave Scan TCP e hub RTU YAML inclusi. Scritture e RTU USB autonomo esclusi.</span></footer>
      </div></div>`;
    this._el("menu").onclick = () => this.dispatchEvent(new CustomEvent("hass-toggle-menu", {bubbles:true,composed:true}));
    this._el("read-form").onsubmit = event => { event.preventDefault(); this._read(); };
    this._el("saved-reading").onchange = () => this._buttons();
    this._el("reading-name").oninput = () => this._buttons();
    this._el("load-reading").onclick = () => this._applyReading();
    this._el("save-reading").onclick = () => this._saveReading();
    this._el("delete-reading").onclick = () => this._deleteReading();
    this._el("refresh").onclick = () => this._loadConnections();
    this._el("connection").onchange = () => { this._cancelOwnScan(); this._clearScan(); this._reset(); this._el("maintenance").checked=false; this._updateConnection(); this._refreshScan(); };
    this._el("poll").onclick = () => this._startPolling();
    this._el("stop").onclick = () => this._stop("Monitor arrestato. Un'eventuale lettura in corso termina entro il timeout.");
    this._el("interval").onchange = () => this._stop("Intervallo modificato. Riavvia il monitor per applicarlo.");
    this._el("maintenance").onchange = () => { if (!this._el("maintenance").checked) { this._stop("Conferma di manutenzione rimossa."); this._cancelOwnScan(); } this._buttons(); };
    for (const id of schemaFields) this._el(id).addEventListener("input", () => { this._reset(); this._updateHint(); });
    this._el("tab-explorer").onclick = () => this._tab("explorer");
    this._el("tab-discovery").onclick = () => { this._tab("discovery"); this._refreshScan(); };
    this._el("scan-form").onsubmit = event => { event.preventDefault(); this._startScan(); };
    this._el("scan-stop").onclick = () => this._stopScan();
    this._el("scan-refresh").onclick = () => this._refreshScan();
    this._el("scan-quick").onclick = () => { this._el("scan-start_id").value=1; this._el("scan-end_id").value=32; this._scanHint(); };
    this._el("scan-full").onclick = () => { this._el("scan-start_id").value=1; this._el("scan-end_id").value=247; this._scanHint(); };
    for (const id of scanFields) this._el("scan-"+id).addEventListener("input", () => this._scanHint());
    this._el("scan-only-replies").onchange = () => this._showScan();
    this._el("scan-csv").onclick = () => this._exportScan("csv");
    this._el("scan-json").onclick = () => this._exportScan("json");
    this._el("scan-rows").onclick = event => { const button=event.target.closest("button[data-unit]"); if(button) this._openSlave(Number(button.dataset.unit)); };
    this._el("tab-log").onclick = () => { this._tab("log"); this._loadLogs(); };
    this._el("refresh-log").onclick = () => this._loadLogs();
    this._el("csv").onclick = () => this._export("csv");
    this._el("json").onclick = () => this._export("json");
    this._el("decoded").onclick = event => { const button=event.target.closest("button[data-address]"); if (button) { this._chartAddress=Number(button.dataset.address); this._drawChart(); } };
    this._buttons();
  }
  _tab(name) {
    this._el("results-card").hidden=name==="discovery";
    this._el("trend-card").hidden=name==="discovery";
    for (const tab of ["explorer","discovery","log"]) { this._el(`${tab}-view`).hidden=tab!==name; this._el(`tab-${tab}`).setAttribute("aria-selected",String(tab===name)); }
  }
  async _loadConnections() {
    if (this._loading || !this._hass?.user?.is_admin) return;
    this._loading=true; this._stop();
    const authGeneration=this._authGeneration;
    try {
      const data=await this._hass.callWS({type:PREFIX+"connections"});
      if (!this.isConnected || authGeneration!==this._authGeneration) return;
      const previous=this._el("connection").value;
      this._connections=data.connections;
      this._el("connection").replaceChildren(...data.connections.map(item => { const option=document.createElement("option"); option.value=item.entry_id; option.textContent=item.name; return option; }));
      if (data.connections.some(item => item.entry_id===previous)) this._el("connection").value=previous;
      else { this._cancelOwnScan(); this._clearScan(); this._reset(); }
      this._el("user-id").textContent=data.user_id;
      this._el("empty-connections").hidden=data.connections.length!==0;
      this._loaded=true; this._updateConnection(); this._refreshScan();
    } catch(error) { this._status(error.message || "Impossibile caricare le connessioni.","error"); }
    finally { this._loading=false; this._buttons(); if(authGeneration!==this._authGeneration) this._boot(); }
  }
  _connection() { return this._connections.find(item => item.entry_id===this._el("connection").value); }
  _updateConnection() {
    const item=this._connection();
    const nativeHub = item?.transport === "native_hub";
    this._el("read-spacing").textContent=item
      ? (nativeHub ? "RTU: attendi almeno 2 secondi dalla fine di ogni lettura." : "TCP: attendi almeno 1 secondo dalla fine di ogni lettura.")
      : "";
    this._refreshSavedReadings();
    this._el("transport-tag").textContent = nativeHub ? "RTU USB · HA" : "TCP";
    this._el("host-label").textContent = nativeHub ? "Hub YAML" : "Indirizzo";
    this._el("port-label").textContent = nativeHub ? "Porta seriale" : "Porta";
    this._el("connection-warning").textContent = nativeHub
      ? "La linea RTU e gia in uso dal Modbus nativo HA. Studio condivide il suo lock ma le letture aggiuntive possono rallentare il polling. Evita attivita su impianti critici."
      : "Riserva la linea alla diagnostica. Altre integrazioni o master non sono coordinati da Studio. Anche le letture possono interferire con dispositivi occupati.";
    this._el("connection-note").textContent = nativeHub
      ? "Studio NON apre la USB: invia letture allo stesso hub YAML che HA sta gia usando; timeout e retry seguono il suo YAML."
      : "La selezione non apre la connessione. Ogni lettura TCP usa una sessione temporanea, poi la chiude.";
    this._el("scan-subtitle").textContent = nativeHub
      ? "Scansione RTU USB su hub HA condiviso: soltanto piccoli intervalli, con registro noto."
      : "Interroga gli Unit ID di una connessione TCP o di un gateway TCP / RTU.";
    this._el("frames-title").textContent = nativeHub
      ? "Frame grezzi non disponibili per il hub nativo di Home Assistant"
      : "Frame Modbus TCP della sola ultima lettura";
    this._el("unit_id").max = nativeHub ? "247" : "255";
    this._el("host").textContent = nativeHub ? (item?.hub_name || "--") : (item?.host || "--");
    this._el("port").textContent = nativeHub ? (item?.serial_port || "Non disponibile") : (item?.port ?? "--");
    this._el("maintenance-label").textContent = nativeHub
      ? "Ho verificato che le letture diagnostiche aggiuntive siano sicure per questa linea RS485 gia in uso da Home Assistant."
      : "Ho verificato che la connessione possa essere usata per questa sessione di manutenzione.";
    const diagnostic = item?.diagnostics || {};
    this._el("timeout").textContent = nativeHub
      ? (diagnostic.timeout_s === null || diagnostic.timeout_s === undefined ? "Non disponibile" : number(diagnostic.timeout_s) + " s (runtime HA)")
      : (item ? item.timeout + " s" : "--");
    this._el("hub-retries").textContent = nativeHub
      ? (Number.isInteger(diagnostic.retries_configured) ? String(diagnostic.retries_configured) + " configurati" : "Non disponibili")
      : "0 (Studio TCP)";
    this._el("hub-wait").textContent = nativeHub
      ? (diagnostic.message_wait_ms === null || diagnostic.message_wait_ms === undefined ? "Non disponibile" : number(diagnostic.message_wait_ms) + " ms")
      : "--";
    this._el("hub-diagnostic-note").textContent = nativeHub
      ? "Parametri letti dal runtime HA, se esposti: non modificati da Studio. Retry configurati != retry effettivi. Tempo totale include attesa lock, eventuali retry e pause HA. Se N/D consultare YAML e log Modbus."
      : "Studio TCP: un tentativo per lettura, senza retry. Il tempo comprende collegamento e risposta.";
    this._el("scan-latency-note").textContent = nativeHub
      ? "ms = durata chiamata HA completa (coda lock, timeout, eventuali retry). Le prove mostrate sono solo quelle di Studio: i retry HA NON sono contati. HA puo restituire nessuna risposta valida senza distinguere timeout/CRC/eccezione: consultare i log Modbus."
      : "ms = tempo complessivo richiesta TCP. Prove = tentativi Studio; l'eccezione non dimostra che risponda uno slave fisico.";
    this._el("scan-safety").textContent = nativeHub
      ? "RTU condiviso: richieste serializzate dal lock Modbus di Home Assistant; intervallo minimo 2 s, massimo 32 ID per ricerca, pausa minima 2 s e nessun retry Studio. Il polling HA continua: eseguire solo in manutenzione. Chiudendo il pannello la scansione si interrompe."
      : "Explorer e monitor sono sospesi durante la ricerca. Il pannello interrompe la scansione alla chiusura; non coordina altre integrazioni.";
    this._el("scan-full").disabled = nativeHub;
    this._el("scan-full").title = nativeHub ? "Intervallo completo non consentito su RTU condiviso" : "";
    if (nativeHub && Number(this._el("scan-delay").value) < 2) this._el("scan-delay").value = 2;
    if (nativeHub) this._el("scan-retries").value = 0;
    if (nativeHub && Number(this._el("scan-end_id").value) - Number(this._el("scan-start_id").value) >= 32) this._el("scan-end_id").value = Number(this._el("scan-start_id").value) + 31;
    this._buttons();
  }
  _readingStorageKey() {
    const endpoint=this._connection(), user=this._hass?.user?.id;
    return endpoint && user ? "cl-modbus-studio.readings.v1:"+user+":"+endpoint.entry_id : null;
  }
  _customReadings() {
    const key=this._readingStorageKey();
    if (!key) return [];
    try {
      const records=JSON.parse(localStorage.getItem(key) || "[]");
      return Array.isArray(records) ? records.filter(item =>
        typeof item?.name==="string" && item.name.length<=60 &&
        item.request && schemaFields.every(field => Object.hasOwn(item.request,field))).slice(0,30) : [];
    } catch { return []; }
  }
  _writeCustomReadings(records) {
    const key=this._readingStorageKey();
    if (!key) return false;
    try {
      localStorage.setItem(key,JSON.stringify(records));
      return true;
    } catch {
      this._el("saved-reading-note").textContent="Il browser non consente di salvare le letture.";
      return false;
    }
  }
  _refreshSavedReadings(selected) {
    const endpoint=this._connection(), list=this._el("saved-reading");
    const previous=selected ?? list.value;
    const builtin=endpoint?.transport==="native_hub" && endpoint.hub_name==="modbus_hub" ? SITE_PRESETS : [];
    const custom=this._customReadings();
    this._savedReadings=[...builtin.map((item,index)=>({...item,id:"preset:"+index})),...custom.map(item=>({...item,id:"user:"+item.name}))];
    list.replaceChildren(new Option("Scegli una lettura",""),...this._savedReadings.map(item=>new Option(item.name,item.id)));
    if (this._savedReadings.some(item=>item.id===previous)) list.value=previous;
  }
  _selectedReading() {
    return this._savedReadings?.find(item=>item.id===this._el("saved-reading").value);
  }
  _applyReading() {
    const item=this._selectedReading();
    if (!item || this._el("load-reading").disabled) return;
    for (const id of schemaFields) this._el(id).value=item.request[id];
    this._reset();
    this._updateHint();
    this._el("saved-reading-note").textContent="Parametri caricati. Premi «Leggi una volta» per interrogare il dispositivo.";
  }
  _saveReading() {
    if (this._el("save-reading").disabled || !this._el("read-form").reportValidity()) return;
    const name=this._el("reading-name").value.trim();
    const records=this._customReadings();
    const existing=records.findIndex(item=>item.name===name);
    if (existing<0 && records.length>=30) {
      this._el("saved-reading-note").textContent="Hai raggiunto il limite di 30 letture salvate per questa connessione.";
      return;
    }
    const request=Object.fromEntries(Object.entries(this._request()).filter(([key])=>schemaFields.includes(key)));
    const record={name,request};
    if (existing<0) records.push(record);
    else records[existing]=record;
    if (!this._writeCustomReadings(records)) return;
    this._refreshSavedReadings("user:"+name);
    this._el("reading-name").value="";
    this._el("saved-reading-note").textContent="Lettura salvata in questo browser.";
    this._buttons();
  }
  _deleteReading() {
    const item=this._selectedReading();
    if (!item?.id.startsWith("user:") || this._el("delete-reading").disabled) return;
    if (!this._writeCustomReadings(this._customReadings().filter(record=>record.name!==item.name))) return;
    this._refreshSavedReadings("");
    this._el("saved-reading-note").textContent="Lettura rimossa da questo browser.";
    this._buttons();
  }
  _request() {
    const request={maintenance_confirmed:this._el("maintenance").checked};
    for(const id of schemaFields) request[id]=["address_mode","data_type","byte_order","word_order"].includes(id) ? this._el(id).value : Number(this._el(id).value);
    return request;
  }
  _updateHint() {
    const request=this._request();
    const ref={1:1,2:10001,3:40001,4:30001}[request.function];
    let address=request.address;
    if(request.address_mode==="one_based") address--;
    if(request.address_mode==="reference") address-=ref;
    const bits=request.function<=2;
    this._el("count").max=bits ? "256" : "64";
    this._el("address").min=request.address_mode==="offset" ? "0" : request.address_mode==="one_based" ? "1" : String(ref);
    this._el("address").max=request.address_mode==="offset" ? "65535" : request.address_mode==="one_based" ? "65536" : String(ref+9998);
    for(const id of ["data_type","byte_order","word_order","scale","offset"]) this._el(id).disabled=bits;
    this._el("unit-preview").textContent=request.unit_id;
    this._el("address-hint").textContent=`Offset trasmesso: ${address}. Riferimento tradizionale iniziale per FC0${request.function}: ${ref}. Unit ID 0 escluso; ${this._connection()?.transport==="native_hub" ? "su RTU ammessi 1-247" : "ammessi 1-247 e 255"}.`;
  }
  _status(message,tone="") {
    if (!this._rendered) return;
    this._el("status-text").textContent=message;
    this._el("status").dataset.tone=tone;
  }
  _buttons() {
    if (!this._rendered) return;
    const ready=!!this._connection() && this._el("maintenance").checked;
    const scanning=this._scan?.state==="running" || this._scanPending;
    this._el("read").disabled=!ready || this._busy || this._polling || scanning;
    const canManage=!!this._connection() && !this._busy && !this._polling && !scanning;
    const saved=this._selectedReading();
    this._el("load-reading").disabled=!canManage || !saved;
    this._el("save-reading").disabled=!canManage || !this._el("reading-name").value.trim();
    this._el("delete-reading").disabled=!canManage || !saved?.id.startsWith("user:");
    this._el("poll").disabled=!ready || this._busy || this._polling || scanning;
    this._el("stop").disabled=!this._polling;
    this._el("csv").disabled=!this._result;
    this._el("json").disabled=!this._result;
    this._el("scan-start").disabled=!ready || this._busy || scanning;
    this._el("scan-stop").disabled=this._scan?.state!=="running" || this._scanStopping;
    this._el("connection").disabled=scanning;
    for(const id of scanFields) this._el("scan-"+id).disabled=scanning;
    this._el("scan-quick").disabled=scanning;
    this._el("scan-full").disabled=scanning || this._connection()?.transport==="native_hub";
    this._el("scan-refresh").disabled=!this._connection() || this._scanPending;
    this._el("scan-csv").disabled=!this._scan?.results?.length;
    this._el("scan-json").disabled=!this._scan?.scan_id;
  }
  _reset() {
    this._stop(); this._generation++; this._result=null; this._samples.clear(); this._previous.clear(); this._chartAddress=undefined; this._sessionReads=0;
    if (!this._rendered) return;
    this._el("decoded").innerHTML='<tr><td colspan="4" class="empty">Parametri impostati. Esegui una lettura per ottenere nuovi dati.</td></tr>';
    this._el("raw").innerHTML='<tr><td colspan="5" class="empty">Nessun dato per i parametri attuali.</td></tr>';
    this._el("frames").textContent="Nessun frame per i parametri attuali.";
    this._el("logs").innerHTML='<tr><td colspan="5" class="empty">Ricarica il registro della connessione selezionata.</td></tr>';
    this._status("Parametri impostati. Nessuna nuova richiesta inviata.");
    this._el("result-subtitle").textContent="In attesa di una lettura.";
    this._el("metric-reads").textContent="0"; this._el("metric-latency").textContent="--"; this._el("metric-values").textContent="--"; this._el("metric-range").textContent="Nessuna richiesta inviata";
    this._drawChart(); this._buttons();
  }
  async _read() {
    if(this._busy || this._scan?.state==="running" || this._scanPending || !this._el("read-form").reportValidity()) return false;
    const connection=this._connection(), request=this._request(), generation=this._generation;
    if(!connection || !request.maintenance_confirmed) { this._status("Scegli una connessione e conferma la sessione di manutenzione.","error"); return false; }
    this._busy=true; this._buttons(); this._status("Lettura in corso. Nessun comando di scrittura.","info");
    try {
      const result=await this._hass.callWS({type:PREFIX+"read",entry_id:connection.entry_id,request});
      if(generation!==this._generation || !this.isConnected) return false;
      this._result={...result, connection:{name:connection.name,host:connection.host,port:connection.port}, request};
      this._failures=0; this._sessionReads=(this._sessionReads||0)+1;
      this._showResult();
      this._status(`Lettura riuscita: ${result.count} valori, offset ${result.address}-${result.address+result.count-1}, ${number(result.elapsed_ms)} ms totali. ${this._polling ? "Monitor attivo." : connection.transport === "native_hub" ? "Hub HA condiviso, connessione mantenuta da HA." : "Connessione TCP chiusa."}`,"success");
      return true;
    } catch(error) {
      if(generation!==this._generation || !this.isConnected) return false;
      if (error.code!=="rate_limited") this._failures++;
      if (error.code==="rate_limited") {
        this._status(connection.transport==="native_hub"
          ? "Attendi almeno 2 secondi dalla fine della lettura precedente su RTU."
          : "Attendi almeno 1 secondo dalla fine della lettura precedente su TCP.","info");
        return false;
      }
      this._status(error.message || "Lettura non riuscita.","error");
      if(this._failures>=3 || ["unauthorized","not_loaded","cooldown","invalid_request","maintenance_required","scan_active"].includes(error.code)) this._stop();
      return false;
    } finally { this._busy=false; this._buttons(); }
  }
  _startPolling() {
    if(this._busy || this._scan?.state==="running" || this._scanPending || !this._el("read-form").reportValidity() || !this._connection() || !this._el("maintenance").checked) return;
    this._polling=true; this._failures=0;
    const generation=this._generation;
    const tick=async()=>{ if(!this._polling || document.hidden || generation!==this._generation) return; await this._read(); if(this._polling && generation===this._generation) this._timer=setTimeout(tick,Number(this._el("interval").value)*1000+50); };
    tick(); this._buttons();
  }
  _stop(message) { this._polling=false; clearTimeout(this._timer); this._timer=null; this._buttons(); if(message) this._status(message); }
  _showResult() {
    const data=this._result, bits=data.function<=2;
    this._el("metric-reads").textContent=this._sessionReads;
    this._el("metric-latency").textContent=number(data.elapsed_ms);
    this._el("metric-values").textContent=data.count;
    this._el("metric-range").textContent=`FC0${data.function} / offset ${data.address}-${data.address+data.count-1}`;
    this._el("result-subtitle").textContent=`Ultima lettura ${new Date(data.time).toLocaleTimeString("it-IT")} / Unit ID ${data.unit_id} / ${number(data.elapsed_ms)} ms totali (${this._connection()?.transport === "native_hub" ? "chiamata hub HA, non tempo puro dello slave" : "richiesta TCP"})`;
    const rows=bits ? data.values.map((value,i)=>({address:data.address+i,value:Number(value),raw:Number(value),quality:"interpretation"})) : data.decoded.rows;
    this._el("decoded").innerHTML=rows.length ? rows.map(row=>{
      const changed=this._previous.has(row.address) && this._previous.get(row.address)!==row.value;
      this._previous.set(row.address,row.value);
      if(Number.isFinite(row.value)){ const samples=this._samples.get(row.address)||[]; samples.push(row.value); if(samples.length>120)samples.shift(); this._samples.set(row.address,samples); }
      return `<tr><td><button class="row-button" data-address="${row.address}" title="Mostra andamento">${row.address}</button></td><td class="value-cell ${changed?"changed":""}">${number(row.value)}</td><td class="mono">${number(row.raw)}</td><td><span class="tag">${bits?"bit":esc(data.request.data_type)}</span>${row.quality==="non_finite" ? " / NaN o infinito" : ""}</td></tr>`;
    }).join("") : '<tr><td colspan="4" class="empty">Registri insufficienti per il tipo dati selezionato.</td></tr>';
    this._el("decode-note").textContent=data.decoded?.trailing_registers ? "Ultimo registro non interpretato: il formato selezionato richiede coppie complete. Nessuna deduzione automatica del significato." : "Interpretazione secondo i parametri scelti; significato e unita di misura da verificare sul manuale.";
    if (this._connection()?.hub_name==="modbus_hub" && data.function===3 && data.unit_id===3) {
      if (data.address===510 && data.count===2 && data.values.length===2) {
        this._el("decode-note").textContent="510 · Minima in riscaldamento: "+number(data.values[0]/10)+
          " °C. 511 · Massima in raffrescamento: "+number(data.values[1]/10)+" °C.";
      } else if (data.address===553 && data.count===1 && data.values.length===1) {
        const word=data.values[0];
        const program=["Auto","Notte","Max"][word & 7] ?? "non riconosciuto";
        this._el("decode-note").textContent="Programma: "+program+" · Standby: "+((word & 16) ? "attivo" : "disattivato")+
          " · Tastiera: "+((word & 8) ? "bloccata" : "sbloccata")+".";
      }
    }
    this._el("raw").innerHTML=data.values.map((value,i)=>{const n=Number(value); return `<tr><td>${data.address+i}</td><td>${n}</td><td>${bits?"--":n>32767?n-65536:n}</td><td class="mono">${bits?"--":"0x"+n.toString(16).toUpperCase().padStart(4,"0")}</td><td class="mono">${n.toString(2).padStart(bits?1:16,"0")}</td></tr>`;}).join("");
    this._el("frames").textContent=(data.tx || data.rx)
      ? `TX: ${data.tx}\nRX: ${data.rx}`
      : "Il hub nativo Home Assistant non espone frame Modbus RTU grezzi a Studio.";
    if(this._chartAddress===undefined && rows.length) this._chartAddress=rows[0].address;
    this._drawChart(); this._buttons();
  }
  _drawChart() {
    if(!this._rendered) return;
    const values=this._samples.get(this._chartAddress)||[];
    this._el("chart-title").textContent=this._chartAddress===undefined ? "Seleziona un offset nella tabella risultati." : `Offset ${this._chartAddress} / ${values.length} campioni / ultimo ${number(values.at(-1))}`;
    if(values.length<2) { this._el("chart").innerHTML='<text x="350" y="54" text-anchor="middle" fill="#9badc6" font-size="12">In attesa di almeno due campioni.</text>'; return; }
    const min=Math.min(...values), max=Math.max(...values), spread=max-min || 1;
    const points=values.map((v,i)=>`${(i/(values.length-1)*680+10).toFixed(2)},${(85-(v-min)/spread*70).toFixed(2)}`).join(" ");
    this._el("chart").innerHTML=`<line x1="0" y1="85" x2="700" y2="85" stroke="#2a3a52"/><line x1="0" y1="15" x2="700" y2="15" stroke="#1f3046"/><polyline fill="none" stroke="#71b7ff" stroke-width="2" vector-effect="non-scaling-stroke" points="${points}"/>`;
  }
  async _loadLogs() {
    const connection=this._connection(); if(!connection) return;
    const authGeneration=this._authGeneration;
    try { const data=await this._hass.callWS({type:PREFIX+"logs",entry_id:connection.entry_id});
      if(authGeneration!==this._authGeneration || connection.entry_id!==this._connection()?.entry_id) return;
      this._el("logs").innerHTML=data.entries.length ? data.entries.slice().reverse().map(item=>`<tr><td>${esc(new Date(item.time).toLocaleTimeString("it-IT"))}</td><td>FC0${esc(item.function)}</td><td>${esc(item.unit_id)}</td><td>${esc(item.address)}</td><td>${esc(item.status)}${item.diagnostic_category ? " / " + esc(item.diagnostic_category) : ""}</td><td>${number(item.elapsed_ms)}</td></tr>`).join("") : '<tr><td colspan="6" class="empty">Nessuna operazione registrata.</td></tr>';
    } catch(error) { this._status(error.message || "Registro non disponibile.","error"); }
  }
  _scanRequest() {
    const request={maintenance_confirmed:this._el("maintenance").checked};
    for(const id of scanFields) request[id]=id==="address_mode" ? this._el("scan-"+id).value : Number(this._el("scan-"+id).value);
    return request;
  }
  _scanHint() {
    const r=this._scanRequest(), base={1:1,2:10001,3:40001,4:30001}[r.function];
    const offset=r.address-(r.address_mode==="one_based"?1:r.address_mode==="reference"?base:0);
    this._el("scan-address").min=r.address_mode==="offset"?"0":r.address_mode==="one_based"?"1":String(base);
    this._el("scan-address").max=r.address_mode==="offset"?"65535":r.address_mode==="one_based"?"65536":String(base+9998);
    this._el("scan-hint").textContent=`${Math.max(0,r.end_id-r.start_id+1)} ID / FC0${r.function} / offset trasmesso ${offset} / ${r.count} valori. L'indirizzo deve essere verificato sul manuale. Nessun broadcast o ricerca IP.`;
  }
  _clearScan() {
    clearTimeout(this._scanTimer); this._scanGeneration++;
    this._scan=null; this._scanEntry=null; this._scanPending=false;
    if(this._rendered) this._showScan();
  }
  _cancelOwnScan() {
    clearTimeout(this._scanTimer);
    if(this._scanPending) { this._scanGeneration++; this._scanPending=false; this._buttons(); }
    if(this._scan?.state==="running" && this._scan.owner_user_id===this._hass?.user?.id) this._stopScan();
  }
  async _startScan() {
    if(this._scanPending || this._scan?.state==="running" || this._busy || !this._el("scan-form").reportValidity()) return;
    const connection=this._connection(), request=this._scanRequest(), hass=this._hass;
    if(!connection || !request.maintenance_confirmed) return;
    if(request.start_id>request.end_id) { this._status("ID iniziale maggiore dell'ID finale.","error"); return; }
    this._stop(); clearTimeout(this._scanTimer);
    const generation=++this._scanGeneration;
    this._scanPending=true; this._buttons();
    try {
      const data=await hass.callWS({type:PREFIX+"scan/start",entry_id:connection.entry_id,request});
      if(generation!==this._scanGeneration || !this.isConnected || document.hidden || !this._el("maintenance").checked) {
        await hass.callWS({type:PREFIX+"scan/stop",entry_id:connection.entry_id,scan_id:data.scan_id}).catch(()=>{});
        return;
      }
      this._scan=data; this._scanEntry=connection.entry_id; this._showScan(); this._scheduleScan();
      this._status("Ricerca slave avviata. Nessuna scrittura; monitor sospeso.","info");
    } catch(error) {
      if(generation===this._scanGeneration) this._status(error.message || "Avvio ricerca non riuscito.","error");
    } finally { if(generation===this._scanGeneration) this._scanPending=false; this._buttons(); }
  }
  _scheduleScan() {
    clearTimeout(this._scanTimer);
    if(this.isConnected && !document.hidden && this._hass?.connection?.connected!==false && this._scan?.state==="running") this._scanTimer=setTimeout(()=>this._refreshScan(true),1000);
  }
  async _refreshScan(renew=false) {
    const connection=this._connection();
    if(!connection || this._scanStatusBusy || this._scanPending || !this.isConnected || !this._hass?.user?.is_admin || this._hass?.connection?.connected===false) return;
    const generation=this._scanGeneration;
    this._scanStatusBusy=true;
    const same=this._scanEntry===connection.entry_id;
    const keepAlive=renew && same && this._scan?.state==="running" && this._scan.owner_user_id===this._hass.user.id && !document.hidden && this._el("maintenance").checked;
    try {
      const data=await this._hass.callWS({type:PREFIX+"scan/status",entry_id:connection.entry_id,scan_id:same?(this._scan?.scan_id||""):"",keep_alive:!!keepAlive});
      if(generation!==this._scanGeneration || !this.isConnected || connection.entry_id!==this._connection()?.entry_id) return;
      this._scan=data; this._scanEntry=connection.entry_id;
      if(data.state==="running") this._stop();
      this._showScan(); this._scheduleScan();
    } catch(error) {
      if(generation!==this._scanGeneration) return;
      clearTimeout(this._scanTimer);
      if(error.code==="scan_not_found") { this._scan=null; this._scanEntry=null; this._showScan(); }
      if(error.code==="unauthorized") this._clearScan();
      this._status(error.message || "Stato ricerca non aggiornato. Senza rinnovo la sessione scade entro 30 secondi.","error");
    } finally { this._scanStatusBusy=false; this._buttons(); }
  }
  async _stopScan() {
    clearTimeout(this._scanTimer);
    const data=this._scan, entry=this._scanEntry;
    if(!data?.scan_id || !entry || this._scanStopping) return;
    const generation=++this._scanGeneration;
    this._scanStopping=true; this._buttons();
    try {
      const result=await this._hass.callWS({type:PREFIX+"scan/stop",entry_id:entry,scan_id:data.scan_id});
      if(generation===this._scanGeneration && this.isConnected) {
        this._scan=result; this._showScan(); this._status("Ricerca interrotta. Risultati parziali conservati.");
      }
    } catch(error) {
      if(generation===this._scanGeneration) this._status(error.message || "Arresto non confermato: la sessione scade senza rinnovi entro 30 secondi.","error");
    } finally { this._scanStopping=false; this._buttons(); }
  }
  _showScan() {
    if(!this._rendered) return;
    const data=this._scan||{state:"idle",results:[],total:0,completed:0,counts:{}}, c=data.counts||{};
    const stateLabels={idle:"Nessuna ricerca avviata",running:"Ricerca in corso",completed:"Ricerca completata",cancelled:"Ricerca interrotta",expired:"Sessione scaduta",aborted:"Ricerca arrestata per protezione"};
    const reasons={operator_stop:"arresto richiesto",entry_unloaded:"connessione ricaricata",task_cancelled:"servizio arrestato",scan_lease_expired:"pannello non attivo",scan_time_limit:"limite di durata",unauthorized:"permessi revocati",cooldown:"errori di comunicazione ripetuti",internal_error:"errore interno"};
    this._el("scan-state").textContent=stateLabels[data.state]||data.state;
    this._el("scan-progress-text").textContent=`${data.completed||0} / ${data.total||0} ID${data.active_unit?" / prova ID "+data.active_unit:""}`;
    this._el("scan-progress").max=data.total||1; this._el("scan-progress").value=data.completed||0;
    this._el("scan-valid").textContent=c.valid||0; this._el("scan-exceptions").textContent=c.modbus_exception||0;
    this._el("scan-missing").textContent=(data.completed||0)-(c.valid||0)-(c.modbus_exception||0);
    const r=data.request;
    this._el("scan-session-note").textContent=r ? `Sessione: ID ${r.start_id}-${r.end_id}, FC0${r.function}, indirizzo ${r.address} (${r.address_mode}), ${r.count} valori. ${data.attempts_sent||0} richieste.${data.reason?" Arresto: "+(reasons[data.reason]||data.reason)+".":""}${data.state==="running" && data.owner_user_id!==this._hass?.user?.id ? " Avviata da un altro installatore; questo pannello non rinnova la sessione." : ""}` : "Risultati temporanei, conservati fino alla prossima ricerca o al riavvio.";
    const groups=data.identical_value_groups||[];
    this._el("scan-identical").hidden=groups.length===0;
    this._el("scan-identical").textContent=groups.length ? "Valori identici su piu ID: "+groups.map(g=>g.join(", ")).join(" / ")+". Possibile Unit ID ignorato o dati uguali: non prova dispositivi duplicati e non consente di contarli." : "";
    const rows=(data.results||[]).filter(row=>!this._el("scan-only-replies").checked || ["valid","modbus_exception"].includes(row.status));
    this._el("scan-rows").innerHTML=rows.length ? rows.map(row=>`<tr><td class="value-cell">${esc(row.unit_id)}</td><td class="scan-outcome"><span class="scan-badge ${row.status==="valid"?"ok":row.status==="modbus_exception"?"warn":"muted"}">${esc(row.label)}</span><small>${esc(row.message)}${row.error_code ? " / codice: " + esc(row.error_code) : ""}</small></td><td>${number(row.elapsed_ms)} / ${row.attempts?.length||1}</td><td class="mono">${row.exception_code!==null&&row.exception_code!==undefined?"0x"+Number(row.exception_code).toString(16).toUpperCase().padStart(2,"0"):esc(scanValuePreview(row.values||[], row.function))}</td><td><button class="small-button" data-unit="${esc(row.unit_id)}" ${data.state==="running"?"disabled":""}>Apri nell'Explorer</button></td></tr>`).join("") : '<tr><td colspan="5" class="empty">Nessun risultato per questa ricerca o per il filtro selezionato.</td></tr>';
    this._buttons();
  }
  _openSlave(unit) {
    if(!this._scan?.request || this._scan.state==="running") return;
    const r=this._scan.request;
    this._reset();
    this._el("unit_id").value=unit;
    for(const id of ["function","address","count","address_mode"]) this._el(id).value=r[id];
    this._el("data_type").value="uint16"; this._el("scale").value=1; this._el("offset").value=0;
    this._el("byte_order").value="big"; this._el("word_order").value="big";
    this._updateHint(); this._tab("explorer");
    this._status(`Unit ID ${unit} pronto nell'Explorer. Nessuna lettura inviata: premi Leggi una volta.`);
  }
  _exportScan(kind) {
    if(!this._scan?.scan_id) return;
    const connection=this._connection(), scan=this._scan;
    let content, mime;
    if(kind==="json") {
      content=JSON.stringify({studio_version:VERSION,connection:{name:connection?.name,host:connection?.host,port:connection?.port},...scan},null,2); mime="application/json";
    } else {
      const cell=value=>'"'+String(value??"").replace(/"/g,'""')+'"';
      content="unit_id;status;error_code;exception_code;elapsed_ms_total;studio_attempts;function;wire_offset;count;values;u16_i16_hex\r\n"+scan.results.map(row=>[row.unit_id,row.status,row.error_code,row.exception_code,row.elapsed_ms,row.attempts.length,row.function,row.address,row.count,(row.values||[]).join(","),scanValuePreview(row.values||[],row.function)].map(cell).join(";")).join("\r\n"); mime="text/csv;charset=utf-8";
    }
    const url=URL.createObjectURL(new Blob([content],{type:mime})), link=document.createElement("a");
    link.href=url; link.download=`cl-modbus-slave-scan-${scan.scan_id}.${kind}`; link.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  _export(kind) {
    if(!this._result) return;
    const data=this._result;
    let content,mime;
    if(kind==="json") { content=JSON.stringify({studio_version:VERSION,...data},null,2); mime="application/json"; }
    else { content="offset;function;unit_id;raw_unsigned;raw_signed;hex\r\n"+data.values.map((value,i)=>{const n=Number(value);return [data.address+i,data.function,data.unit_id,n,data.function<=2?"":n>32767?n-65536:n,data.function<=2?"":"0x"+n.toString(16).padStart(4,"0")].join(";");}).join("\r\n"); mime="text/csv;charset=utf-8"; }
    const url=URL.createObjectURL(new Blob([content],{type:mime})); const link=document.createElement("a"); link.href=url; link.download=`cl-modbus-${new Date().toISOString().replace(/[:.]/g,"-")}.${kind}`; link.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
}
if(!customElements.get("cl-modbus-studio-panel")) customElements.define("cl-modbus-studio-panel",CLModbusStudioPanel);
