from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from pricewatcher.app import criar_app
from pricewatcher.banco import Banco
from pricewatcher.extrator import converter_preco, extrair
from pricewatcher.monitor import Monitor, avaliar_alertas


# ------------------------------------------------------------------ extrator

@pytest.mark.parametrize("texto,esperado", [
    ("R$ 1.299,90", "1299.90"),
    ("1299.90", "1299.90"),
    ("1,299.90", "1299.90"),
    ("R$ 49,9", "49.90"),
    ("1.299", "1299.00"),
    (89.9, "89.90"),
    ("12.345.678,00", "12345678.00"),
])
def test_converter_preco(texto, esperado):
    assert converter_preco(texto) == Decimal(esperado)


@pytest.mark.parametrize("texto", ["", "grátis", "0,00", "R$"])
def test_converter_preco_invalido(texto):
    assert converter_preco(texto) is None


def test_extrai_json_ld_aninhado():
    html = """<html><head><title>Loja</title>
    <script type="application/ld+json">{"@context":"https://schema.org","@graph":[
      {"@type":"WebSite"},
      {"@type":"Product","name":"Teclado","offers":{"@type":"Offer","price":"349.90","priceCurrency":"BRL"}}]}
    </script></head></html>"""
    r = extrair(html)
    assert (r.preco, r.estrategia, r.titulo) == (Decimal("349.90"), "json-ld", "Loja")


def test_extrai_meta_tag():
    html = '<meta property="og:title" content="Mouse Gamer"><meta property="product:price:amount" content="129.99">'
    r = extrair(html)
    assert (r.preco, r.estrategia, r.titulo) == (Decimal("129.99"), "meta", "Mouse Gamer")


def test_extrai_pelo_texto_ignorando_scripts():
    html = '<script>var x = "R$ 1,00";</script><div>Por apenas <b>R$ 2.499,00</b> à vista</div>'
    r = extrair(html)
    assert (r.preco, r.estrategia) == (Decimal("2499.00"), "texto")


def test_seletor_tem_prioridade():
    html = '<meta itemprop="price" content="10"><span class="preco-pix">R$ 8,50</span>'
    assert extrair(html, ".preco-pix").preco == Decimal("8.50")
    assert extrair(html).preco == Decimal("10.00")


def test_sem_preco():
    assert extrair("<html><body>Produto indisponível</body></html>") is None


# ------------------------------------------------------------------ alertas

def test_alerta_preco_alvo_so_na_primeira_vez():
    assert any("preço-alvo" in m for m in avaliar_alertas("TV", 200000, 180000, 190000))
    # já estava abaixo do alvo: não repete
    assert avaliar_alertas("TV", 185000, 184000, 190000) == []


def test_alerta_queda_de_10_por_cento():
    msgs = avaliar_alertas("Fone", 10000, 8500, None)
    assert msgs == ["📉 Fone caiu 15%: de R$ 100,00 para R$ 85,00"]
    assert avaliar_alertas("Fone", 10000, 9500, None) == []  # só 5%
    assert avaliar_alertas("Fone", 10000, 12000, None) == []  # subiu


def test_alerta_no_primeiro_registro_ja_abaixo_do_alvo():
    assert len(avaliar_alertas("SSD", None, 30000, 35000)) == 1


# ------------------------------------------------------------------ API

PAGINAS = {
    "https://loja.com/teclado": '<script type="application/ld+json">{"@type":"Product","offers":{"price":"300.00"}}</script>',
    "https://loja.com/sem-preco": "<p>Esgotado</p>",
}


@pytest.fixture
def cliente():
    precos = {"https://loja.com/teclado": "300.00"}

    def responder(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url == "https://loja.com/bloqueado":
            return httpx.Response(403)
        html = PAGINAS.get(url, "")
        if url in precos:
            html = html.replace("300.00", precos[url])
        return httpx.Response(200, text=html)

    http = httpx.AsyncClient(transport=httpx.MockTransport(responder))
    banco = Banco(":memory:")
    app = criar_app(banco=banco, monitor=Monitor(banco, cliente=http))
    with TestClient(app) as c:
        c.precos = precos  # permite mudar o preço da "loja" durante o teste
        yield c


def test_fluxo_completo(cliente):
    r = cliente.post("/api/produtos", json={"nome": "Teclado", "url": "https://loja.com/teclado", "preco_alvo": 250})
    assert r.status_code == 201
    produto = r.json()
    assert produto["atual"] == 300.0
    assert produto["checagem"]["origem"] == "json-ld"

    # mesmo link duas vezes não pode
    assert cliente.post("/api/produtos", json={"nome": "X", "url": "https://loja.com/teclado"}).status_code == 409

    # a loja baixa o preço para abaixo do alvo -> 2 alertas (alvo + queda de 20%)
    cliente.precos["https://loja.com/teclado"] = "240.00"
    checagem = cliente.post(f"/api/produtos/{produto['id']}/checar").json()
    assert checagem["ok"] and len(checagem["alertas"]) == 2

    detalhe = cliente.get(f"/api/produtos/{produto['id']}").json()
    assert [h["preco"] for h in detalhe["historico"]] == [300.0, 240.0]
    assert detalhe["menor"] == 240.0 and detalhe["maior"] == 300.0
    assert detalhe["variacao"] == -20.0 and detalhe["no_alvo"] is True

    assert len(cliente.get("/api/alertas").json()) == 2

    cliente.patch(f"/api/produtos/{produto['id']}", json={"favorito": True})
    assert cliente.get("/api/produtos").json()[0]["favorito"] is True

    assert cliente.delete(f"/api/produtos/{produto['id']}").status_code == 204
    assert cliente.get(f"/api/produtos/{produto['id']}").status_code == 404


def test_preco_manual_quando_a_loja_bloqueia(cliente):
    produto = cliente.post("/api/produtos", json={"nome": "Placa", "url": "https://loja.com/bloqueado"}).json()
    assert produto["checagem"] == {"ok": False, "erro": "A loja respondeu 403"}
    assert produto["ultimo_erro"] == "A loja respondeu 403"

    r = cliente.post(f"/api/produtos/{produto['id']}/precos", json={"preco": 1999.9})
    assert r.json()["origem"] == "manual"
    detalhe = cliente.get(f"/api/produtos/{produto['id']}").json()
    assert detalhe["atual"] == 1999.9 and detalhe["ultimo_erro"] is None


def test_pagina_sem_preco(cliente):
    produto = cliente.post("/api/produtos", json={"nome": "Livro", "url": "https://loja.com/sem-preco"}).json()
    assert "Não encontrei o preço" in produto["checagem"]["erro"]


def test_validacao(cliente):
    assert cliente.post("/api/produtos", json={"nome": "", "url": "não é url"}).status_code == 422
    assert cliente.post("/api/produtos", json={"nome": "a", "url": "https://a.com", "preco_alvo": -5}).status_code == 422


def test_painel_abre(cliente):
    assert "PriceWatcher" in cliente.get("/").text
