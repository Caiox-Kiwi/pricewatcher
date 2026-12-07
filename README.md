# 🏷️ PriceWatcher: monitor de preços

Cole o link de um produto e o PriceWatcher acompanha o preço para você. Ele guarda o histórico, mostra gráficos e **avisa quando o preço chega no valor que você quer pagar** ou quando cai 10% ou mais.

Feito com **Python + FastAPI + SQLite**, com raspagem de dados (web scraping) usando **httpx + BeautifulSoup**. O gráfico foi desenhado do zero em SVG, sem biblioteca.

![Captura de tela](docs/screenshot.png)

## Funcionalidades

- **Monitoramento automático:** checa todos os produtos a cada N horas, em segundo plano
- **Histórico de preços** salvo em SQLite
- **Gráficos:** minigráfico em cada produto e gráfico detalhado com a linha do preço-alvo
- **Alertas de preço:** 🎯 quando chega no preço-alvo e 📉 quando cai 10% ou mais. Ficam no sininho do painel e podem ir pro Discord ou Slack
- **Lista de favoritos** fixada no topo, com filtro
- **Estatísticas:** menor, maior, média e variação desde que começou a monitorar
- **Preço manual:** se a loja bloquear o robô, você digita o preço que viu e o histórico continua

## Como o preço é encontrado

Cada loja monta a página de um jeito, então o extrator tenta 4 estratégias, da mais confiável para a menos confiável:

1. **Seletor CSS** que você informar (campo "Avançado")
2. **JSON-LD** (`schema.org/Product`): dados estruturados que as lojas publicam para o Google
3. **Meta tags** (`og:price:amount`, `product:price:amount`, `itemprop="price"`)
4. **Texto da página:** primeiro valor no formato `R$ 1.234,56` (ignorando scripts)

Os valores são convertidos com cuidado para formatos BR (`1.299,90`) e US (`1,299.90`) e guardados **em centavos (inteiros)**, para evitar erro de arredondamento com `float`.

## Como rodar

Requisitos: Python 3.10+.

```bash
python -m venv .venv
.venv\Scripts\activate           # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # Linux/Mac: cp .env.example .env

python -m pricewatcher           # http://localhost:8000
python -m pytest                 # 24 testes
```

A documentação interativa da API (Swagger) fica em `http://localhost:8000/docs`.

## API

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/api/produtos` | Lista com resumo de preços |
| `POST` | `/api/produtos` | Adiciona (`nome`, `url`, `preco_alvo?`, `seletor?`) e já busca o preço |
| `GET` | `/api/produtos/{id}` | Detalhe + histórico |
| `PATCH` | `/api/produtos/{id}` | Edita nome, alvo, seletor ou favorito |
| `DELETE` | `/api/produtos/{id}` | Remove |
| `POST` | `/api/produtos/{id}/checar` | Busca o preço agora |
| `POST` | `/api/produtos/{id}/precos` | Registra um preço manualmente |
| `GET` | `/api/alertas` | Alertas recentes |

## Arquitetura

```
pricewatcher/
├── app.py        # FastAPI: rotas, validação com Pydantic, tarefa em segundo plano
├── monitor.py    # baixa a página, registra o preço e aplica as regras de alerta
├── extrator.py   # as 4 estratégias para achar o preço no HTML
├── banco.py      # SQLite: tabelas, consultas com agregação (MIN/MAX/AVG) em SQL
├── config.py     # leitura do .env
└── static/       # painel: HTML, CSS, JS e gráfico SVG feito à mão
tests/            # extrator, regras de alerta e API completa com loja simulada
```

Decisões de projeto:
- **Regras de alerta como função pura** (`avaliar_alertas`): recebe preço anterior, atual e alvo, e devolve as mensagens. É fácil de testar e de mudar.
- **Alerta sem spam:** o aviso de preço-alvo só dispara quando o preço *cruza* o alvo, não toda vez que continua abaixo dele.
- **Loja simulada nos testes:** com `httpx.MockTransport`, os testes simulam lojas mudando de preço, bloqueando com 403 e páginas sem preço, tudo sem internet.
- **Educação com as lojas:** User-Agent de navegador e pausa de 2 segundos entre produtos na checagem automática.

> ⚠️ Use com moderação e respeite os termos de uso de cada loja. Algumas bloqueiam acesso automatizado. Nesses casos, use o registro manual.

## Próximos passos

- [ ] Notificação por e-mail ou Telegram
- [ ] Comparar o mesmo produto em várias lojas
- [ ] Usar Playwright para lojas que carregam o preço via JavaScript
