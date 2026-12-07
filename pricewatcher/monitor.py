"""Busca os preços, registra no histórico e decide quando avisar."""

import asyncio
import logging
from decimal import Decimal

import httpx

from .banco import Banco, para_centavos
from .extrator import extrair

log = logging.getLogger("pricewatcher")

CABECALHOS = {
    # Muitas lojas bloqueiam pedidos que não parecem vir de um navegador de verdade.
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept-Language": "pt-BR,pt;q=0.9",
    "Accept": "text/html,application/xhtml+xml",
}
QUEDA_RELEVANTE = Decimal("0.10")  # avisa se o preço cair 10% ou mais de uma vez


def avaliar_alertas(nome: str, anterior: int | None, atual: int, alvo: int | None) -> list[str]:
    """Regras de alerta (valores em centavos). Função pura, fácil de testar."""
    mensagens = []
    fmt = lambda c: f"R$ {c / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if alvo is not None and atual <= alvo and (anterior is None or anterior > alvo):
        mensagens.append(f"🎯 {nome} chegou ao seu preço-alvo: {fmt(atual)} (alvo {fmt(alvo)})")
    if anterior and atual < anterior:
        queda = Decimal(anterior - atual) / Decimal(anterior)
        if queda >= QUEDA_RELEVANTE:
            mensagens.append(f"📉 {nome} caiu {queda * 100:.0f}%: de {fmt(anterior)} para {fmt(atual)}")
    return mensagens


class Monitor:
    def __init__(self, banco: Banco, cliente: httpx.AsyncClient | None = None, webhook: str | None = None):
        self.banco = banco
        self.cliente = cliente or httpx.AsyncClient(headers=CABECALHOS, follow_redirects=True, timeout=20)
        self.webhook = webhook

    async def baixar(self, url: str) -> str:
        resposta = await self.cliente.get(url, headers=CABECALHOS)
        resposta.raise_for_status()
        return resposta.text

    async def checar(self, produto_id: int) -> dict:
        """Busca o preço atual de um produto. Devolve {"ok": bool, ...}."""
        produto = self.banco.produto(produto_id)
        if not produto:
            return {"ok": False, "erro": "Produto não encontrado"}
        try:
            html = await self.baixar(produto["url"])
        except httpx.HTTPStatusError as e:
            return self._falhou(produto_id, f"A loja respondeu {e.response.status_code}")
        except httpx.HTTPError as e:
            return self._falhou(produto_id, f"Não consegui acessar a página ({type(e).__name__})")

        resultado = extrair(html, produto["seletor"])
        if not resultado:
            return self._falhou(produto_id, "Não encontrei o preço na página. Tente informar um seletor CSS.")
        return await self.registrar(produto_id, resultado.preco, resultado.estrategia)

    async def registrar(self, produto_id: int, preco: Decimal, origem: str) -> dict:
        """Grava o preço (vindo da loja ou digitado à mão) e dispara os alertas."""
        produto = self.banco.produto(produto_id)
        anterior = self.banco.ultimo_preco(produto_id)
        self.banco.registrar_preco(produto_id, preco, origem)
        self.banco.atualizar_produto(produto_id, ultimo_erro=None)
        alertas = avaliar_alertas(produto["nome"], anterior, para_centavos(preco), produto["preco_alvo"])
        for mensagem in alertas:
            self.banco.criar_alerta(produto_id, mensagem)
            await self.notificar(mensagem)
        return {"ok": True, "preco": float(preco), "origem": origem, "alertas": alertas}

    def _falhou(self, produto_id: int, erro: str) -> dict:
        self.banco.atualizar_produto(produto_id, ultimo_erro=erro)
        log.warning("Produto %s: %s", produto_id, erro)
        return {"ok": False, "erro": erro}

    async def notificar(self, mensagem: str) -> None:
        log.info(mensagem)
        if not self.webhook:
            return
        try:
            await self.cliente.post(self.webhook, json={"content": mensagem, "text": mensagem})
        except httpx.HTTPError:
            log.exception("Falha ao enviar alerta para o webhook")

    async def checar_todos(self) -> None:
        for produto in self.banco.produtos():
            await self.checar(produto["id"])
            await asyncio.sleep(2)  # educação com as lojas: não dispara tudo ao mesmo tempo

    async def loop(self, intervalo_horas: float) -> None:
        """Roda para sempre em segundo plano, checando todos os produtos de tempos em tempos."""
        while True:
            try:
                await self.checar_todos()
            except Exception:  # nunca deixa o loop morrer por causa de um produto
                log.exception("Erro na checagem automática")
            await asyncio.sleep(intervalo_horas * 3600)
