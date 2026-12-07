"""Descobre o preço de um produto a partir do HTML da página.

Lojas diferentes mostram o preço de jeitos diferentes, então tentamos várias
estratégias, da mais confiável para a menos confiável:

1. Seletor CSS informado pelo usuário (quando ele sabe exatamente onde está o preço)
2. Dados estruturados JSON-LD (schema.org/Product), que a maioria das lojas usa para o Google
3. Meta tags (og:price:amount, product:price:amount, itemprop="price")
4. Procurar o primeiro "R$ 1.234,56" visível na página
"""

import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from bs4 import BeautifulSoup

REGEX_REAIS = re.compile(r"R\$\s*([\d.]+(?:,\d{1,2})?)")


@dataclass
class Resultado:
    preco: Decimal
    estrategia: str
    titulo: str | None = None


def converter_preco(texto: str | int | float) -> Decimal | None:
    """Converte "R$ 1.299,90", "1299.90", "1,299.90" ou 1299.9 para Decimal("1299.90")."""
    if isinstance(texto, (int, float)):
        return Decimal(str(texto)).quantize(Decimal("0.01"))
    limpo = re.sub(r"[^\d.,]", "", str(texto))
    if not limpo:
        return None
    # Decide qual símbolo é o separador decimal olhando qual aparece por último.
    if "," in limpo and "." in limpo:
        if limpo.rfind(",") > limpo.rfind("."):
            limpo = limpo.replace(".", "").replace(",", ".")  # 1.299,90 (Brasil)
        else:
            limpo = limpo.replace(",", "")                    # 1,299.90 (EUA)
    elif "," in limpo:
        inteiro, _, decimal = limpo.rpartition(",")
        limpo = f"{inteiro}.{decimal}" if len(decimal) <= 2 else limpo.replace(",", "")
    elif limpo.count(".") > 1 or re.fullmatch(r"\d{1,3}\.\d{3}", limpo):
        limpo = limpo.replace(".", "")  # 1.299 = mil duzentos e noventa e nove
    try:
        valor = Decimal(limpo).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return valor if valor > 0 else None


def _ofertas_jsonld(dado) -> list:
    """Percorre o JSON-LD (pode ser lista, @graph, aninhado) atrás de preços de produto."""
    encontrados = []
    if isinstance(dado, list):
        for item in dado:
            encontrados += _ofertas_jsonld(item)
    elif isinstance(dado, dict):
        for chave in ("price", "lowPrice"):
            if chave in dado and dado[chave] not in (None, ""):
                encontrados.append(dado[chave])
        for chave in ("offers", "@graph", "mainEntity"):
            if chave in dado:
                encontrados += _ofertas_jsonld(dado[chave])
    return encontrados


def extrair(html: str, seletor: str | None = None) -> Resultado | None:
    sopa = BeautifulSoup(html, "html.parser")
    titulo = None
    og_titulo = sopa.find("meta", property="og:title")
    if og_titulo and og_titulo.get("content"):
        titulo = og_titulo["content"].strip()
    elif sopa.title and sopa.title.string:
        titulo = sopa.title.string.strip()

    if seletor:
        elemento = sopa.select_one(seletor)
        if elemento:
            preco = converter_preco(elemento.get("content") or elemento.get_text(" "))
            if preco:
                return Resultado(preco, "seletor", titulo)

    for script in sopa.find_all("script", type="application/ld+json"):
        try:
            dado = json.loads(script.string or "")
        except json.JSONDecodeError:
            continue
        for bruto in _ofertas_jsonld(dado):
            preco = converter_preco(bruto)
            if preco:
                return Resultado(preco, "json-ld", titulo)

    for atributos in ({"property": "product:price:amount"}, {"property": "og:price:amount"},
                      {"itemprop": "price"}, {"name": "twitter:data1"}):
        tag = sopa.find(attrs=atributos)
        if tag:
            preco = converter_preco(tag.get("content") or tag.get_text(" "))
            if preco:
                return Resultado(preco, "meta", titulo)

    for script_ou_estilo in sopa(["script", "style", "noscript"]):
        script_ou_estilo.decompose()
    achado = REGEX_REAIS.search(sopa.get_text(" "))
    if achado:
        preco = converter_preco(achado.group(1))
        if preco:
            return Resultado(preco, "texto", titulo)
    return None
