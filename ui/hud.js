// HUD do JARVIS: relógio em tempo real + ponte de estado com o Python.

(function () {
  "use strict";

  const CLOCK_24H = true; // espelha config/settings.CLOCK_24H
  const DIAS = [
    "domingo", "segunda-feira", "terça-feira", "quarta-feira",
    "quinta-feira", "sexta-feira", "sábado",
  ];
  const MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
  ];

  const $ = (id) => document.getElementById(id);
  const pad = (n) => String(n).padStart(2, "0");

  function tick() {
    const now = new Date();
    let h = now.getHours();
    if (!CLOCK_24H) h = h % 12 || 12;
    $("hh").textContent = pad(h);
    $("mm").textContent = pad(now.getMinutes());

    const d = DIAS[now.getDay()];
    const m = MESES[now.getMonth()];
    $("date").textContent =
      `${d}, ${now.getDate()} de ${m} de ${now.getFullYear()}`.toUpperCase();
  }
  tick();
  setInterval(tick, 1000);

  // --- Estado do assistente (idle | listening | thinking | speaking) ---
  const LABELS = {
    idle: "",
    listening: "OUVINDO",
    thinking: "PROCESSANDO",
    speaking: "RESPONDENDO",
  };
  const STATES = Object.keys(LABELS);

  window.setJarvisState = function (state) {
    if (!STATES.includes(state)) return;
    document.body.classList.remove(...STATES);
    document.body.classList.add(state);
    $("status").textContent = LABELS[state] || "";
  };

  // ====================== MAPA (Leaflet + CARTO) ======================
  let mapa = null;      // instância do Leaflet
  let pino = null;      // marcador do lugar atual

  function criarMapa() {
    if (mapa) return mapa;
    mapa = L.map("mapa", {
      zoomControl: false,
      attributionControl: false,
      zoomSnap: 0.25,          // enquadramento mais preciso no fitBounds
      fadeAnimation: true,
    }).setView([-14.2, -51.9], 4);   // Brasil, só como estado inicial

    // Tiles escuros "Dark Matter" — gratuitos e sem chave de API.
    L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
      { subdomains: "abcd", maxZoom: 19, detectRetina: true }
    ).addTo(mapa);

    mapa.on("zoomend", () => {
      const z = $("mapaZoom");
      if (z) z.textContent = mapa.getZoom().toFixed(0);
    });
    return mapa;
  }

  function grausParaTexto(lat, lon) {
    const ns = lat >= 0 ? "N" : "S";
    const ew = lon >= 0 ? "E" : "W";
    return `${Math.abs(lat).toFixed(4)}° ${ns}   ${Math.abs(lon).toFixed(4)}° ${ew}`;
  }

  /**
   * Mostra um lugar no mapa. Chamado pelo Python (via ponte) com um JSON:
   * { nome, lat, lon, zoom, bbox }
   */
  window.mostrarMapa = function (payload) {
    let d;
    try { d = typeof payload === "string" ? JSON.parse(payload) : payload; }
    catch (e) { return; }
    if (!d || typeof d.lat !== "number") return;

    document.body.classList.remove("dossie-aberto");     // um painel por vez
    document.body.classList.add("mapa-aberto", "painel-aberto");
    const m = criarMapa();
    // O container acabou de ficar visível: o Leaflet precisa remedir.
    setTimeout(() => m.invalidateSize(), 60);

    // Dispara a linha de varredura (reinicia a animação a cada novo lugar).
    const scan = document.querySelector(".mapa-scan");
    if (scan) {
      scan.classList.remove("ativo");
      void scan.offsetWidth;          // força o navegador a "reiniciar"
      scan.classList.add("ativo");
    }

    if (pino) { m.removeLayer(pino); pino = null; }
    pino = L.marker([d.lat, d.lon], {
      icon: L.divIcon({ className: "pino", html: "<span></span>",
                        iconSize: [13, 13] }),
      interactive: false,
    }).addTo(m);

    // Prefere enquadrar pelo bbox (país abre longe, monumento abre perto).
    setTimeout(() => {
      if (d.bbox && d.bbox.length === 2) {
        m.flyToBounds(d.bbox, { padding: [70, 70], duration: 1.15,
                                maxZoom: 17, easeLinearity: 0.25 });
      } else {
        m.flyTo([d.lat, d.lon], d.zoom || 12,
                { duration: 1.15, easeLinearity: 0.25 });
      }
    }, 120);

    const t = $("mapaTitulo"), c = $("mapaCoords"), z = $("mapaZoom");
    if (t) t.textContent = d.nome || "—";
    if (c) c.textContent = grausParaTexto(d.lat, d.lon);
    if (z) z.textContent = String(d.zoom || "—");
  };

  window.fecharMapa = function () {
    document.body.classList.remove("mapa-aberto", "painel-aberto");
  };

  // ====================== FICHA / "ME MOSTRE" ======================
  /**
   * Mostra a ficha de um assunto. Payload: { titulo, resumo, imagem, url }.
   */
  window.mostrarDossie = function (payload) {
    let d;
    try { d = typeof payload === "string" ? JSON.parse(payload) : payload; }
    catch (e) { return; }
    if (!d || !d.titulo) return;

    document.body.classList.remove("mapa-aberto");       // um painel por vez
    document.body.classList.add("dossie-aberto", "painel-aberto");

    const t = $("dossieTitulo"), r = $("dossieResumo"),
          f = $("dossieFonte"), img = $("dossieImg");
    if (t) t.textContent = d.titulo;
    if (r) r.textContent = d.resumo || "";
    if (f) f.textContent = "FONTE: WIKIPÉDIA";
    if (img) {
      if (d.imagem) { img.src = d.imagem; img.style.display = ""; }
      else { img.removeAttribute("src"); img.style.display = "none"; }
    }

    const scan = document.querySelector(".dossie-scan");
    if (scan) {
      scan.classList.remove("ativo");
      void scan.offsetWidth;
      scan.classList.add("ativo");
    }
  };

  window.fecharDossie = function () {
    document.body.classList.remove("dossie-aberto", "painel-aberto");
  };

  // --- Ponte QWebChannel (só existe quando rodando dentro do PySide6) ---
  function connectBridge() {
    if (typeof QWebChannel === "undefined" || !window.qt || !qt.webChannelTransport) {
      return; // rodando no navegador comum: sem ponte, tudo bem.
    }
    new QWebChannel(qt.webChannelTransport, function (channel) {
      const bridge = channel.objects.bridge;
      if (!bridge) return;
      if (bridge.stateChanged) {
        bridge.stateChanged.connect(window.setJarvisState);
      }
      if (bridge.mapaSolicitado) {
        bridge.mapaSolicitado.connect(window.mostrarMapa);
      }
      if (bridge.mapaFechado) {
        bridge.mapaFechado.connect(window.fecharMapa);
      }
      if (bridge.dossieSolicitado) {
        bridge.dossieSolicitado.connect(window.mostrarDossie);
      }
      if (bridge.dossieFechado) {
        bridge.dossieFechado.connect(window.fecharDossie);
      }
    });
  }
  window.addEventListener("load", connectBridge);
})();
