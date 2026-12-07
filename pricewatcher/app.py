"""API e painel web do PriceWatcher (FastAPI)."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, HttpUrl

from .banco import Banco, para_reais
from .monitor import Monitor

ESTATICOS = Path(__file__).parent / "static"


class NovoProduto(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    url: HttpUrl
    seletor: str | None = Field(default=None, max_length=200)
    preco_alvo: float | None = Field(default=None, gt=0)


class EdicaoProduto(BaseModel):
    nome: str | None = Field(default=None, min_length=1, max_length=120)
    seletor: str | None = Field(default=None, max_length=200)
    preco_alvo: float | None = Field(default=None, gt=0)
    favorito: bool | None = None


class PrecoManual(BaseModel):
    preco: float = Field(gt=0)


def resumo(p: dict) -> dict:
    """Converte centavos em reais e calcula a variação desde o primeiro registro."""
    variacao = None
    if p["inicial"] and p["atual"] is not None:
        variacao = round((p["atual"] - p["inicial"]) / p["inicial"] * 100, 1)
    return {
        "id": p["id"], "nome": p["nome"], "url": p["url"], "seletor": p["seletor"],
        "favorito": bool(p["favorito"]), "ultimo_erro": p["ultimo_erro"], "criado_em": p["criado_em"],
        "preco_alvo": para_reais(p["preco_alvo"]), "atual": para_reais(p["atual"]),
        "menor": para_reais(p["menor"]), "maior": para_reais(p["maior"]), "media": para_reais(p["media"]),
        "variacao": variacao, "total_registros": p["total_registros"], "atualizado_em": p["atualizado_em"],
        "no_alvo": p["preco_alvo"] is not None and p["atual"] is not None and p["atual"] <= p["preco_alvo"],
    }


def criar_app(banco: Banco | None = None, monitor: Monitor | None = None, intervalo_horas: float | None = None) -> FastAPI:
    banco = banco or Banco(os.getenv("PW_BANCO", "dados/pricewatcher.db"))
    monitor = monitor or Monitor(banco, webhook=os.getenv("WEBHOOK_URL") or None)

    @asynccontextmanager
    async def ciclo_de_vida(_app: FastAPI):
        tarefa = asyncio.create_task(monitor.loop(intervalo_horas)) if intervalo_horas else None
        yield
        if tarefa:
            tarefa.cancel()

    app = FastAPI(title="PriceWatcher", description="Monitor de preços", lifespan=ciclo_de_vida)
    app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")

    def obter(produto_id: int) -> dict:
        produto = next((p for p in banco.produtos() if p["id"] == produto_id), None)
        if not produto:
            raise HTTPException(404, "Produto não encontrado")
        return produto

    @app.get("/", include_in_schema=False)
    def painel():
        return FileResponse(ESTATICOS / "index.html")

    @app.get("/api/produtos")
    def listar():
        return [resumo(p) for p in banco.produtos()]

    @app.post("/api/produtos", status_code=201)
    async def criar(dados: NovoProduto):
        url = str(dados.url)
        if any(p["url"] == url for p in banco.produtos()):
            raise HTTPException(409, "Esse produto já está sendo monitorado")
        produto_id = banco.criar_produto(dados.nome.strip(), url, dados.seletor or None, dados.preco_alvo)
        checagem = await monitor.checar(produto_id)  # já busca o primeiro preço
        return {**resumo(obter(produto_id)), "checagem": checagem}

    @app.get("/api/produtos/{produto_id}")
    def detalhe(produto_id: int):
        return {**resumo(obter(produto_id)), "historico": banco.historico(produto_id)}

    @app.patch("/api/produtos/{produto_id}")
    def editar(produto_id: int, dados: EdicaoProduto):
        obter(produto_id)
        banco.atualizar_produto(produto_id, **dados.model_dump(exclude_unset=True))
        return resumo(obter(produto_id))

    @app.delete("/api/produtos/{produto_id}", status_code=204)
    def remover(produto_id: int):
        if not banco.remover_produto(produto_id):
            raise HTTPException(404, "Produto não encontrado")

    @app.post("/api/produtos/{produto_id}/checar")
    async def checar(produto_id: int):
        obter(produto_id)
        return await monitor.checar(produto_id)

    @app.post("/api/produtos/{produto_id}/precos")
    async def preco_manual(produto_id: int, dados: PrecoManual):
        """Para lojas que bloqueiam robôs: você digita o preço que viu."""
        obter(produto_id)
        return await monitor.registrar(produto_id, Decimal(str(dados.preco)), "manual")

    @app.get("/api/alertas")
    def alertas():
        return banco.alertas()

    @app.post("/api/alertas/lidos", status_code=204)
    def marcar_lidos():
        banco.marcar_alertas_lidos()

    return app


def principal() -> None:
    """Ponto de entrada: python -m pricewatcher"""
    import uvicorn

    from .config import carregar_env
    carregar_env()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    horas = float(os.getenv("PW_INTERVALO_HORAS", "6"))
    porta = int(os.getenv("PORTA", "8000"))
    print(f"PriceWatcher em http://localhost:{porta}  (checagem automática a cada {horas:g} h)")
    uvicorn.run(criar_app(intervalo_horas=horas), host="127.0.0.1", port=porta, log_level="warning")
