"""Acesso ao banco SQLite (já vem com o Python, não precisa instalar nada)."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS produtos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    nome          TEXT NOT NULL,
    url           TEXT NOT NULL UNIQUE,
    seletor       TEXT,
    preco_alvo    INTEGER,           -- em centavos, para não ter erro de arredondamento
    favorito      INTEGER NOT NULL DEFAULT 0,
    ultimo_erro   TEXT,
    criado_em     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS precos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    produto_id  INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
    centavos    INTEGER NOT NULL,
    origem      TEXT NOT NULL,       -- json-ld, meta, seletor, texto ou manual
    em          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_precos_produto ON precos(produto_id, em);
CREATE TABLE IF NOT EXISTS alertas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    produto_id  INTEGER NOT NULL REFERENCES produtos(id) ON DELETE CASCADE,
    mensagem    TEXT NOT NULL,
    lido        INTEGER NOT NULL DEFAULT 0,
    em          TEXT NOT NULL
);
"""


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def para_centavos(valor: Decimal | float | None) -> int | None:
    return None if valor is None else int((Decimal(str(valor)) * 100).to_integral_value())


def para_reais(centavos: int | None) -> float | None:
    return None if centavos is None else centavos / 100


class Banco:
    def __init__(self, caminho: str | Path = "dados/pricewatcher.db"):
        self.caminho = str(caminho)
        if self.caminho != ":memory:":
            Path(self.caminho).parent.mkdir(parents=True, exist_ok=True)
        # Em memória precisamos manter uma única conexão aberta (senão o banco some).
        self._conexao_fixa = sqlite3.connect(":memory:", check_same_thread=False) if self.caminho == ":memory:" else None
        with self.conectar() as c:
            c.executescript(ESQUEMA)

    @contextmanager
    def conectar(self):
        conexao = self._conexao_fixa or sqlite3.connect(self.caminho)
        conexao.row_factory = sqlite3.Row
        conexao.execute("PRAGMA foreign_keys = ON")
        try:
            yield conexao
            conexao.commit()
        finally:
            if not self._conexao_fixa:
                conexao.close()

    # ---------------------------------------------------------------- produtos

    def criar_produto(self, nome: str, url: str, seletor: str | None, preco_alvo: float | None) -> int:
        with self.conectar() as c:
            cursor = c.execute(
                "INSERT INTO produtos (nome, url, seletor, preco_alvo, criado_em) VALUES (?, ?, ?, ?, ?)",
                (nome, url, seletor, para_centavos(preco_alvo), agora()),
            )
            return cursor.lastrowid

    def atualizar_produto(self, produto_id: int, **campos) -> bool:
        if "preco_alvo" in campos:
            campos["preco_alvo"] = para_centavos(campos["preco_alvo"])
        if "favorito" in campos:
            campos["favorito"] = int(bool(campos["favorito"]))
        permitidos = {k: v for k, v in campos.items() if k in {"nome", "seletor", "preco_alvo", "favorito", "ultimo_erro"}}
        if not permitidos:
            return self.produto(produto_id) is not None
        sets = ", ".join(f"{k} = ?" for k in permitidos)
        with self.conectar() as c:
            return c.execute(f"UPDATE produtos SET {sets} WHERE id = ?", (*permitidos.values(), produto_id)).rowcount > 0

    def remover_produto(self, produto_id: int) -> bool:
        with self.conectar() as c:
            return c.execute("DELETE FROM produtos WHERE id = ?", (produto_id,)).rowcount > 0

    def produto(self, produto_id: int) -> dict | None:
        with self.conectar() as c:
            linha = c.execute("SELECT * FROM produtos WHERE id = ?", (produto_id,)).fetchone()
        return dict(linha) if linha else None

    def produtos(self) -> list[dict]:
        """Lista com resumo de preços calculado direto no SQL."""
        sql = """
        SELECT p.*,
               (SELECT centavos FROM precos WHERE produto_id = p.id ORDER BY em DESC, id DESC LIMIT 1) AS atual,
               (SELECT centavos FROM precos WHERE produto_id = p.id ORDER BY em ASC, id ASC LIMIT 1)  AS inicial,
               (SELECT MIN(centavos) FROM precos WHERE produto_id = p.id) AS menor,
               (SELECT MAX(centavos) FROM precos WHERE produto_id = p.id) AS maior,
               (SELECT ROUND(AVG(centavos)) FROM precos WHERE produto_id = p.id) AS media,
               (SELECT COUNT(*) FROM precos WHERE produto_id = p.id) AS total_registros,
               (SELECT MAX(em) FROM precos WHERE produto_id = p.id) AS atualizado_em
        FROM produtos p
        ORDER BY p.favorito DESC, p.criado_em DESC
        """
        with self.conectar() as c:
            return [dict(l) for l in c.execute(sql).fetchall()]

    # ---------------------------------------------------------------- preços

    def registrar_preco(self, produto_id: int, preco: Decimal | float, origem: str, em: str | None = None) -> None:
        with self.conectar() as c:
            c.execute("INSERT INTO precos (produto_id, centavos, origem, em) VALUES (?, ?, ?, ?)",
                      (produto_id, para_centavos(preco), origem, em or agora()))

    def historico(self, produto_id: int) -> list[dict]:
        with self.conectar() as c:
            linhas = c.execute("SELECT centavos, origem, em FROM precos WHERE produto_id = ? ORDER BY em, id",
                               (produto_id,)).fetchall()
        return [{"preco": para_reais(l["centavos"]), "origem": l["origem"], "em": l["em"]} for l in linhas]

    def ultimo_preco(self, produto_id: int) -> int | None:
        with self.conectar() as c:
            linha = c.execute("SELECT centavos FROM precos WHERE produto_id = ? ORDER BY em DESC, id DESC LIMIT 1",
                              (produto_id,)).fetchone()
        return linha["centavos"] if linha else None

    # ---------------------------------------------------------------- alertas

    def criar_alerta(self, produto_id: int, mensagem: str) -> None:
        with self.conectar() as c:
            c.execute("INSERT INTO alertas (produto_id, mensagem, em) VALUES (?, ?, ?)", (produto_id, mensagem, agora()))

    def alertas(self, limite: int = 30) -> list[dict]:
        with self.conectar() as c:
            linhas = c.execute(
                "SELECT a.*, p.nome FROM alertas a JOIN produtos p ON p.id = a.produto_id ORDER BY a.em DESC, a.id DESC LIMIT ?",
                (limite,)).fetchall()
        return [dict(l) for l in linhas]

    def marcar_alertas_lidos(self) -> None:
        with self.conectar() as c:
            c.execute("UPDATE alertas SET lido = 1 WHERE lido = 0")
