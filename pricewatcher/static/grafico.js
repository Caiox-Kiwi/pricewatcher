// Gráfico de linha em SVG feito do zero (sem biblioteca), com linha do preço-alvo e tooltip.

function graficoDePrecos(container, historico, { alvo = null, altura = 220, compacto = false } = {}) {
  const largura = container.clientWidth || 600;
  const m = compacto ? { t: 4, r: 4, b: 4, l: 4 } : { t: 16, r: 16, b: 28, l: 64 };
  const w = largura - m.l - m.r;
  const h = altura - m.t - m.b;

  if (historico.length === 0) {
    container.innerHTML = compacto ? "" : `<p class="suave centro">Sem preços ainda.</p>`;
    return;
  }

  const precos = historico.map((p) => p.preco);
  const valores = alvo ? [...precos, alvo] : precos;
  let min = Math.min(...valores), max = Math.max(...valores);
  if (min === max) { min *= 0.95; max *= 1.05; }
  const folga = (max - min) * 0.1;
  min -= folga; max += folga;

  const tempos = historico.map((p) => new Date(p.em).getTime());
  const t0 = tempos[0], t1 = tempos.at(-1);
  const x = (t) => m.l + (t1 === t0 ? w / 2 : ((t - t0) / (t1 - t0)) * w);
  const y = (v) => m.t + h - ((v - min) / (max - min)) * h;

  const pontos = historico.map((p, i) => [x(tempos[i]), y(p.preco)]);
  // Gráfico em "degraus": o preço fica igual até a próxima medição.
  let caminho = `M${pontos[0][0]},${pontos[0][1]}`;
  for (let i = 1; i < pontos.length; i++) caminho += ` H${pontos[i][0]} V${pontos[i][1]}`;
  const area = `${caminho} V${m.t + h} H${pontos[0][0]} Z`;

  const subiu = precos.at(-1) > precos[0];
  const cor = subiu ? "var(--vermelho)" : "var(--verde)";
  const brl = (v) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

  let svg = `<svg viewBox="0 0 ${largura} ${altura}" width="100%" height="${altura}" role="img" aria-label="Histórico de preços">`;
  svg += `<defs><linearGradient id="g${container.id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${cor}" stop-opacity=".25"/><stop offset="1" stop-color="${cor}" stop-opacity="0"/></linearGradient></defs>`;

  if (!compacto) {
    for (let i = 0; i <= 4; i++) {
      const v = min + ((max - min) * i) / 4;
      svg += `<line x1="${m.l}" x2="${m.l + w}" y1="${y(v)}" y2="${y(v)}" class="grade-linha"/>`;
      svg += `<text x="${m.l - 8}" y="${y(v) + 4}" text-anchor="end" class="eixo">${brl(v)}</text>`;
    }
    const data = (t) => new Date(t).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
    svg += `<text x="${m.l}" y="${altura - 6}" class="eixo">${data(t0)}</text>`;
    svg += `<text x="${m.l + w}" y="${altura - 6}" text-anchor="end" class="eixo">${data(t1)}</text>`;
  }
  if (alvo) {
    svg += `<line x1="${m.l}" x2="${m.l + w}" y1="${y(alvo)}" y2="${y(alvo)}" class="linha-alvo"/>`;
    if (!compacto) svg += `<text x="${m.l + w}" y="${y(alvo) - 6}" text-anchor="end" class="rotulo-alvo">alvo ${brl(alvo)}</text>`;
  }
  svg += `<path d="${area}" fill="url(#g${container.id})"/>`;
  svg += `<path d="${caminho}" fill="none" stroke="${cor}" stroke-width="${compacto ? 2 : 2.5}"/>`;
  if (!compacto) {
    historico.forEach((p, i) => {
      svg += `<circle cx="${pontos[i][0]}" cy="${pontos[i][1]}" r="4" fill="${cor}" class="ponto"><title>${brl(p.preco)} · ${new Date(p.em).toLocaleString("pt-BR")}${p.origem === "manual" ? " (manual)" : ""}</title></circle>`;
    });
  }
  svg += `</svg>`;
  container.innerHTML = svg;
}
