const $ = (s) => document.querySelector(s);
const brl = (v) => (v == null ? "—" : v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" }));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const dominio = (url) => { try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; } };
let produtos = [];

async function api(caminho, opcoes = {}) {
  const r = await fetch(caminho, { headers: { "Content-Type": "application/json" }, ...opcoes });
  if (r.status === 204) return null;
  const dados = await r.json();
  if (!r.ok) throw new Error(Array.isArray(dados.detail) ? dados.detail.map((d) => d.msg).join("; ") : dados.detail);
  return dados;
}

function variacao(v) {
  if (v == null || v === 0) return `<span class="var">estável</span>`;
  return v < 0 ? `<span class="var var--queda">▼ ${Math.abs(v)}%</span>` : `<span class="var var--alta">▲ ${v}%</span>`;
}

async function carregar() {
  produtos = await api("/api/produtos");
  const lista = $("#so-favoritos").checked ? produtos.filter((p) => p.favorito) : produtos;
  $("#produtos").innerHTML = lista.length ? lista.map((p) => `
    <article class="produto ${p.no_alvo ? "produto--alvo" : ""}" data-id="${p.id}">
      <div class="produto__topo">
        <button class="estrela ${p.favorito ? "on" : ""}" data-acao="favorito" aria-label="Favoritar">${p.favorito ? "★" : "☆"}</button>
        <span class="loja">${esc(dominio(p.url))}</span>
        ${p.no_alvo ? `<span class="selo">🎯 no alvo</span>` : ""}
      </div>
      <h3>${esc(p.nome)}</h3>
      <div class="preco">${brl(p.atual)} ${variacao(p.variacao)}</div>
      <div class="mini" id="mini-${p.id}"></div>
      <dl class="stats">
        <div><dt>Menor</dt><dd>${brl(p.menor)}</dd></div>
        <div><dt>Maior</dt><dd>${brl(p.maior)}</dd></div>
        <div><dt>Alvo</dt><dd>${brl(p.preco_alvo)}</dd></div>
      </dl>
      ${p.ultimo_erro ? `<p class="erro">⚠️ ${esc(p.ultimo_erro)}</p>` : ""}
    </article>`).join("")
    : `<p class="vazio">${produtos.length ? "Nenhum favorito ainda." : "Cole o link de um produto acima para começar a monitorar. 👆"}</p>`;

  // Minigráficos de cada cartão
  await Promise.all(lista.map(async (p) => {
    const d = await api(`/api/produtos/${p.id}`);
    graficoDePrecos($(`#mini-${p.id}`), d.historico, { alvo: p.preco_alvo, altura: 54, compacto: true });
  }));
  carregarAlertas();
}

async function carregarAlertas() {
  const alertas = await api("/api/alertas");
  const naoLidos = alertas.filter((a) => !a.lido).length;
  $("#contador").hidden = !naoLidos;
  $("#contador").textContent = naoLidos;
  $("#lista-alertas").innerHTML = alertas.length
    ? alertas.map((a) => `<li class="${a.lido ? "" : "novo"}">${esc(a.mensagem)}<small>${new Date(a.em).toLocaleString("pt-BR")}</small></li>`).join("")
    : `<li class="suave">Nenhum alerta ainda.</li>`;
}

async function abrirDetalhe(id) {
  const p = await api(`/api/produtos/${id}`);
  const d = $("#detalhe");
  d.innerHTML = `
    <header class="det__topo">
      <div><h2>${esc(p.nome)}</h2><a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(dominio(p.url))} ↗</a></div>
      <button class="fechar" data-acao="fechar" aria-label="Fechar">✕</button>
    </header>
    <div class="det__precos">
      <div><small>Atual</small><b>${brl(p.atual)}</b>${variacao(p.variacao)}</div>
      <div><small>Menor</small><b>${brl(p.menor)}</b></div>
      <div><small>Média</small><b>${brl(p.media)}</b></div>
      <div><small>Maior</small><b>${brl(p.maior)}</b></div>
    </div>
    <div id="grafico-grande"></div>
    <form class="det__form" id="form-alvo">
      <label>Preço-alvo <input name="preco_alvo" type="number" step="0.01" min="0" value="${p.preco_alvo ?? ""}" /></label>
      <button class="sec">Salvar alvo</button>
    </form>
    <form class="det__form" id="form-manual">
      <label>Registrar preço à mão <input name="preco" type="number" step="0.01" min="0.01" required /></label>
      <button class="sec">Adicionar</button>
    </form>
    <div class="det__acoes">
      <button data-acao="checar">🔄 Checar agora</button>
      <button class="perigo" data-acao="remover">Remover</button>
    </div>
    <p class="mensagem" id="msg-detalhe">${p.ultimo_erro ? "⚠️ " + esc(p.ultimo_erro) : `${p.total_registros} registro(s) de preço.`}</p>`;
  d.dataset.id = id;
  if (!d.open) d.showModal();
  graficoDePrecos($("#grafico-grande"), p.historico, { alvo: p.preco_alvo });

  $("#form-alvo").onsubmit = async (e) => {
    e.preventDefault();
    const valor = e.target.preco_alvo.value;
    await api(`/api/produtos/${id}`, { method: "PATCH", body: JSON.stringify({ preco_alvo: valor ? Number(valor) : null }) });
    await abrirDetalhe(id); carregar();
  };
  $("#form-manual").onsubmit = async (e) => {
    e.preventDefault();
    await api(`/api/produtos/${id}/precos`, { method: "POST", body: JSON.stringify({ preco: Number(e.target.preco.value) }) });
    await abrirDetalhe(id); carregar();
  };
}

// ------------------------------------------------------------------ eventos

$("#form-novo").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target;
  const dados = Object.fromEntries(new FormData(form));
  dados.preco_alvo = dados.preco_alvo ? Number(dados.preco_alvo) : null;
  dados.seletor = dados.seletor || null;
  const botao = form.querySelector("button");
  botao.disabled = true; botao.textContent = "Buscando preço…";
  try {
    const novo = await api("/api/produtos", { method: "POST", body: JSON.stringify(dados) });
    $("#mensagem").textContent = novo.checagem.ok
      ? `✅ Monitorando! Preço atual: ${brl(novo.checagem.preco)} (encontrado via ${novo.checagem.origem}).`
      : `Adicionado, mas: ${novo.checagem.erro} Você pode registrar o preço à mão no detalhe do produto.`;
    form.reset();
    carregar();
  } catch (erro) {
    $("#mensagem").textContent = `❌ ${erro.message}`;
  } finally {
    botao.disabled = false; botao.textContent = "Monitorar";
  }
});

$("#produtos").addEventListener("click", async (e) => {
  const cartao = e.target.closest(".produto");
  if (!cartao) return;
  const id = cartao.dataset.id;
  if (e.target.dataset.acao === "favorito") {
    const p = produtos.find((x) => String(x.id) === id);
    await api(`/api/produtos/${id}`, { method: "PATCH", body: JSON.stringify({ favorito: !p.favorito }) });
    return carregar();
  }
  abrirDetalhe(id);
});

$("#detalhe").addEventListener("click", async (e) => {
  const d = $("#detalhe");
  const id = d.dataset.id;
  if (e.target === d || e.target.dataset.acao === "fechar") return d.close();
  if (e.target.dataset.acao === "checar") {
    $("#msg-detalhe").textContent = "Buscando…";
    const r = await api(`/api/produtos/${id}/checar`, { method: "POST" });
    await abrirDetalhe(id);
    $("#msg-detalhe").textContent = r.ok ? `Preço atualizado: ${brl(r.preco)}` : `⚠️ ${r.erro}`;
    carregar();
  }
  if (e.target.dataset.acao === "remover" && confirm("Parar de monitorar e apagar o histórico?")) {
    await api(`/api/produtos/${id}`, { method: "DELETE" });
    d.close(); carregar();
  }
});

$("#btn-alertas").addEventListener("click", async () => {
  const painel = $("#painel-alertas");
  painel.hidden = !painel.hidden;
  if (!painel.hidden) { await api("/api/alertas/lidos", { method: "POST" }); $("#contador").hidden = true; }
});
$("#so-favoritos").addEventListener("change", carregar);
window.addEventListener("resize", () => { const d = $("#detalhe"); if (d.open) abrirDetalhe(d.dataset.id); });

carregar();
setInterval(carregar, 60000);
