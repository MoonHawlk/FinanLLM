# FinanLLM — Design da Arquitetura Modular (Fase 1)

| Campo | Valor |
|---|---|
| Data | 2026-12-23 |
| Status | Rascunho para aprovação |
| Abordagem escolhida | **B** — Python de ponta a ponta com Dash |
| Branch | `feat/arquitetura-modular` |

---

## 1. Intenção e porquê

O FinanLLM é uma **peça de portfólio**. Ele deve mostrar a recrutadores e desenvolvedores três coisas:

1. O autor constrói soluções robustas com agentes de IA.
2. O autor entende integração com outros sistemas (Databricks, MCP, CSV/OFX, streaming).
3. O autor documenta com clareza e desenvolve com agentes de forma rastreável.

O repositório também é um **laboratório de aprendizado**. Cada integração deve ser fácil de entender e de rodar localmente, sem infraestrutura paga.

Princípio orientador, definido pelo autor: **resolver o problema real com a menor solução suficiente.** Não construir capacidade que nenhum consumidor usa hoje. A escolha pela abordagem B segue esse princípio. O débito técnico dessa escolha deve ficar **explícito e documentado**.

## 2. Estado atual (diagnóstico)

| # | Achado | Impacto |
|---|---|---|
| D1 | `classificador_llm.py` é um script sem funções; executa tudo no import. | Não testável, não reutilizável. |
| D2 | Modelo (`llama3.1`), diretório OFX e filtro de data (`2024-03-01`) estão fixos no código. | Sem configuração; comportamento oculto. |
| D3 | Classificação é feita uma transação por vez, sem cache e sem saída estruturada. Respostas fora da lista viram "Não categorizado". | Lento, frágil, sem medida de qualidade. |
| D4 | O classificador grava `finances.csv`; o dashboard lê `dados_sinteticos.csv`, com colunas extras (`index`, `ID`). | Os dois módulos não se conectam. |
| D5 | A lista de categorias do classificador (11) difere das categorias do CSV (12; inclui `Combustível`). | Esquema inconsistente. |
| D6 | `dashboard.py` mistura carga, cálculo, gráficos e PDF em 258 linhas no escopo global. | Alto acoplamento; nada é testável isoladamente. |
| D7 | PDF depende de `kaleido` (não declarado); erro é engolido por `except Exception`. `Styler.applymap` está depreciado. | Funcionalidade quebrada em silêncio. |
| D8 | Sem `pyproject`, lockfile, testes, lint, CI ou configuração externa. | Sem reprodutibilidade. |
| D9 | README instrui `streamlit run dashboard_financeiro.py` (arquivo inexistente). | Primeira impressão ruim para o recrutador. |
| D10 | **Rótulos do CSV sintético são quase aleatórios para despesas**: a concordância entre o prefixo da descrição e a categoria é de ~20% (ex.: "Cobrança de I.O.F." aparece distribuída entre todas as categorias). Apenas `Receitas` é consistente. | O CSV **não serve** como gabarito para medir acurácia do agente. |
| D11 | Ollama está instalado nesta máquina, mas o diretório de modelos configurado (`E:\Models`) não existe; nenhum modelo está disponível. | O projeto deve funcionar e ser demonstrável **sem** LLM local. |

## 3. Objetivos, não-objetivos e anti-objetivos

### Objetivos (Fase 1)

- G1. Núcleo de domínio desacoplado, com **portas e adaptadores**.
- G2. Um modelo canônico `Transaction` usado por todas as fontes e consumidores.
- G3. Adaptadores de fonte: CSV, OFX, Databricks SQL, streaming (simulado; Kafka opcional).
- G4. Agente classificador com saída estruturada, provedor de LLM plugável, cache e avaliação medida.
- G5. Servidor MCP que expõe os dados e o classificador para agentes externos.
- G6. Dashboard Dash **modular**: widgets registrados e selecionáveis por configuração.
- G7. Testes automatizados, lint, type-check e CI no GitHub Actions.
- G8. Documentação no estilo de manual de aviação (ASD-STE100), ADRs, roadmap e relatório de melhorias.
- G9. Desenvolvimento com agentes rastreável: specs, planos e `AGENTS.md` versionados.

### Não-objetivos (Fase 1)

- N1. Frontend React/TypeScript (fica no roadmap da abordagem A).
- N2. API HTTP REST (ver §6.6 — proposta de adiar).
- N3. Autenticação, multiusuário, deploy em nuvem.
- N4. Banco de dados persistente (DuckDB/Postgres ficam no roadmap).
- N5. Relatório em PDF (substituído por exportação CSV; PDF vai ao roadmap).

### Anti-objetivos (falha mesmo que "funcione")

- X1. Exigir Databricks, Kafka, Ollama ou chave de API para rodar a demo ou os testes.
- X2. Testes que chamam LLM real ou rede.
- X3. Widget que acessa fonte de dados diretamente (quebra o desacoplamento).
- X4. Documentação vaga, narrativa ou em voz passiva nos procedimentos.
- X5. Arquitetura "de vitrine" com camadas sem consumidor real.

## 4. Restrições

- Python 3.12; gerenciador `uv` (ambos disponíveis na máquina).
- Windows como ambiente de desenvolvimento; CI em Linux. Caminhos via `pathlib`.
- Dependências pesadas e opcionais vão para *extras*: `[databricks]`, `[kafka]`, `[ollama]`, `[anthropic]`.
- Dados de exemplo são sintéticos. Nenhum dado financeiro real entra no repositório.

## 5. Abordagens consideradas

| | Abordagem | Prós | Contras |
|---|---|---|---|
| A | FastAPI + MCP + React/TS (Vite + ECharts) com registro de widgets | Full-stack visível; contrato OpenAPI; máxima customização visual | Duas linguagens; mais código; capacidade além da necessidade atual |
| **B** | **Python de ponta a ponta: núcleo + Dash + MCP** | Menor; reaproveita Plotly; roda nativo no Databricks Apps; resolve o problema atual | Débito técnico de UI (ver §7); não demonstra frontend |
| C | Manter Streamlit, refatorado | Mais rápido | Diferencia pouco o portfólio; modularidade de UI limitada |

**Escolha do autor: B.** Razão do autor: é a menor solução que resolve o problema sem extrapolar necessidades que não existem. A abordagem A fica documentada como evolução, com caminho de migração (ADR 0001).

## 6. Design

### 6.1 Arquitetura (portas e adaptadores)

```
 Fontes (adaptadores)            Núcleo                         Consumidores
 ┌──────────────┐        ┌───────────────────────┐        ┌──────────────────┐
 │ CSV          │──┐     │ domain/               │     ┌──│ Dash (ui/)       │
 │ OFX          │──┤     │   Transaction         │     │  └──────────────────┘
 │ Databricks   │──┼──►  │   metrics (puras)     │ ◄───┤  ┌──────────────────┐
 │ Stream sim.  │──┤     │ services/             │     ├──│ MCP server       │
 │ Kafka (opt.) │──┘     │   ingestion           │     │  └──────────────────┘
 └──────────────┘        │   classification agent│     │  ┌──────────────────┐
 ┌──────────────┐        │   insights            │     └──│ CLI (Typer)      │
 │ LLM: Fake    │──────► │ ports/ (Protocols)    │        └──────────────────┘
 │ Ollama/Claude│        └───────────────────────┘
 └──────────────┘
```

Regra de dependência: `domain` não importa nada do projeto. `services` importa `domain` e `ports`. `adapters` e consumidores importam `services`. **Nenhum consumidor importa um adaptador diretamente**; a composição acontece em um único módulo (`bootstrap.py`) a partir da configuração.

### 6.2 Estrutura de diretórios

```
src/finanllm/
  domain/        transaction.py, categories.py, metrics.py
  ports/         sources.py, llm.py, repository.py
  adapters/
    sources/     csv_source.py, ofx_source.py, databricks_source.py,
                 simulated_stream.py, kafka_stream.py
    llm/         fake.py, ollama.py, anthropic.py
    repository/  memory.py
  services/      ingestion.py, classification.py, insights.py
  ui/            app.py, filters.py, widgets/ (registry.py + um arquivo por widget)
  mcp/           server.py
  cli.py         bootstrap.py   config.py
tests/           unit/, contract/, integration/
data/sample/     transactions_sample.csv, golden_labels.csv
docs/            manual/, adr/, superpowers/specs|plans/, ROADMAP.md, RELATORIO-MELHORIAS.md
```

### 6.3 Domínio

- `Transaction` (Pydantic v2, imutável): `id: str`, `date: date`, `amount: Decimal`, `description: str`, `category: Category | None`, `source: str`, `confidence: float | None`.
- `Category`: enum único com as 12 categorias do CSV (inclui `Combustível`) + `NAO_CATEGORIZADO`. Resolve D5.
- `metrics.py`: funções puras sobre `Sequence[Transaction]` ou `DataFrame`: `summary` (entradas, saídas, balanço, taxa de poupança), `by_category`, `top_n`, `monthly_trend`, `group_small_into_other(threshold)`.
- Valores monetários em `Decimal` no domínio; conversão para `float` apenas na borda de visualização.

### 6.4 Portas e adaptadores de fonte

- `TransactionSource` (Protocol): `read() -> Iterator[Transaction]`.
- `TransactionStream` (Protocol): `subscribe() -> Iterator[Transaction]` (bloqueante, infinito ou até parar).
- **CSV**: mapeamento de colunas configurável (padrão: `Data, Valor, Descrição, Categoria`); ignora `index`; aceita `ID` opcional; gera `id` determinístico (hash) quando ausente. Resolve D4.
- **OFX**: lógica do script atual, encapsulada; encoding configurável.
- **Databricks**: `databricks-sql-connector` (extra opcional). Recebe `host`, `http_path`, `token` via ambiente e uma query/tabela. Testado com cursor falso (teste de contrato); nunca contra workspace real no CI.
- **Stream simulado**: gera transações sintéticas em intervalo configurável, a partir de uma semente. Kafka (extra opcional, `confluent-kafka`) implementa a mesma porta.
- **Teste de contrato**: uma única suíte parametrizada roda contra todos os adaptadores de fonte e garante que todos emitem `Transaction` válidos.

### 6.5 Agente classificador

- Porta `LLMClient`: `classify(batch: list[str], categories: list[Category]) -> list[Prediction]`, onde `Prediction = {category, confidence, rationale}`.
- Saída estruturada validada por Pydantic; resposta inválida → nova tentativa limitada (1x) → `NAO_CATEGORIZADO`.
- Processa em lotes; cache em disco por hash da descrição normalizada (remove datas/horas/IDs numéricos do texto antes do hash).
- Adaptadores: `FakeLLM` (regras por palavra-chave, determinístico; usado em testes e na demo), `OllamaLLM`, `AnthropicLLM` (extras opcionais). O modelo e o provedor vêm da configuração.
- **Avaliação**: `finanllm eval --provider <p>` compara as previsões com `data/sample/golden_labels.csv`. Esse arquivo terá ~60–100 descrições rotuladas manualmente com rótulos coerentes, porque o CSV sintético não serve como gabarito (D10). O comando gera acurácia, matriz de confusão e latência em `reports/eval-<provider>-<data>.md`. A avaliação é opt-in e não roda no CI.

### 6.6 Consumidores

- **Dash** (`finanllm dashboard`): chama `services.insights` em processo.
- **MCP server** (`finanllm mcp`, SDK oficial `mcp`, transporte stdio): chama os mesmos serviços em processo. Tools: `get_summary`, `list_transactions(filtros)`, `spending_by_category`, `monthly_trend`, `classify_transaction(description)`, `ingest(source, params)`.
- **CLI** (Typer): `ingest`, `classify`, `eval`, `dashboard`, `mcp`, `stream-demo`.
- **FastAPI: proposta de adiar** (decisão do autor; ver §10). Na abordagem B, Dash e MCP consomem os serviços em processo. Nenhum consumidor precisa de HTTP hoje. A API entra no roadmap junto com a abordagem A, onde o React passa a ser seu consumidor real.

### 6.7 Dashboard modular

- **Registro de widgets**: cada widget é uma classe com `id`, `title`, `size` e `render(view: InsightsView) -> Component`. `render` é uma função pura de dados para componente e não registra callbacks.
- **Um único callback central**: filtros (intervalo de meses, categorias, fonte) → `InsightsView` → re-renderiza os widgets ativos. Isso concentra o acoplamento do Dash em um ponto só e mitiga o débito do §7.
- **Seleção por configuração**: `dashboard.toml` lista os widgets ativos e a ordem deles. Adicionar um widget = criar um arquivo + registrar o id.
- Widgets da Fase 1: KPIs (entradas, saídas, balanço, taxa de poupança, variação vs mês anterior); tendência mensal entradas × saídas; despesas por categoria (barras horizontais ordenadas); composição de gastos por categoria ao longo dos meses; top 5 entradas e top 5 saídas; tabela de transações filtrável com exportação CSV; feed ao vivo do stream (quando a fonte é stream, atualizado por `dcc.Interval`).
- Visual e paleta seguem a skill `dataviz` (será carregada antes de escrever código de gráfico); o tema é um único módulo.

### 6.8 Configuração

`pydantic-settings`; variáveis `FINANLLM_*` e arquivo `.env` (no `.gitignore`); `.env.example` versionado. Fonte, provedor de LLM, modelo, caminhos e widgets ativos são todos configuráveis.

### 6.9 Qualidade

- `pytest` + `pytest-cov`; meta de cobertura ≥ 85% em `domain` e `services`.
- `ruff` (lint + format), `mypy --strict` em `domain`, `ports` e `services`.
- `pre-commit`; GitHub Actions: lint, type-check, testes em Linux e Windows.
- Testes de UI: testes unitários de `render` de cada widget + smoke test de montagem do app.

### 6.10 Documentação (estilo manual de aviação)

- **Padrão**: ASD-STE100 (Simplified Technical English), adaptado ao português. `docs/manual/00-guia-de-estilo.md` define as regras verificáveis:
  - uma instrução por frase;
  - voz ativa, modo imperativo nos procedimentos;
  - frases procedimentais com até 20 palavras;
  - termos fixos (um termo = um significado);
  - blocos **ATENÇÃO** (risco de perda de dados/segurança), **CUIDADO** (risco de mau funcionamento) e **NOTA** (informação de apoio), posicionados **antes** do passo a que se referem;
  - checklists com formato `ITEM ........ ESTADO`.
- **Manual de operação** (`docs/manual/`): 01 Descrição do sistema; 02 Procedimentos normais (instalação, execução); 03 Procedimentos de integração (CSV, OFX, Databricks, Stream, MCP, provedores de LLM); 04 Procedimentos anormais (diagnóstico de falhas); 05 Checklists.
- **ADRs** (`docs/adr/`):
  - 0001 Dash em vez de React (com débito e caminho de migração);
  - 0002 Portas e adaptadores;
  - 0003 Abstração de provedor de LLM e avaliação;
  - 0004 FastAPI adiado;
  - 0005 Gabarito curado em vez do CSV sintético.
- `README.md` voltado ao recrutador: o que é, GIF/print do dashboard, diagrama, "rode em 3 comandos", links para manual, ADRs e relatório.
- `docs/ROADMAP.md` e `docs/RELATORIO-MELHORIAS.md` (o relatório lista apenas o que foi **efetivamente implementado e verificado**, com evidência).

### 6.11 Desenvolvimento guiado por agentes

- Fluxo: spec (este documento) → plano (`docs/superpowers/plans/`) → execução com `superpowers:subagent-driven-development`, com TDD e revisão por tarefa.
- `AGENTS.md` (com `CLAUDE.md` apontando para ele) versionado. Conteúdo: regras de arquitetura (regra de dependência), comandos, padrão de documentação e definição de pronto.
- Commits pequenos, um por tarefa do plano, com co-autoria registrada. O histórico do git vira evidência do processo.

## 7. Débito técnico assumido pela abordagem B

Registrado no ADR 0001, em linguagem direta:

| # | Débito | Consequência | Mitigação na Fase 1 |
|---|---|---|---|
| T1 | Callbacks do Dash acoplam estado da UI e lógica de atualização. | Interações complexas (drill-down encadeado, cross-filter) crescem em callbacks difíceis de testar. | Callback central único; widgets como funções puras. |
| T2 | Customização visual limitada ao que Dash/Plotly expõem. | Layouts e interações sob medida exigem componentes React customizados. | Tema centralizado; registro de widgets. |
| T3 | Sem contrato HTTP público. | Outros sistemas só integram via MCP ou importando o pacote. | MCP cobre agentes; API está no roadmap. |
| T4 | Não demonstra habilidade de frontend. | Menor alcance do portfólio em vagas full-stack. | Roadmap explícito da abordagem A. |
| T5 | Estado em memória por processo. | Não escala horizontalmente; stream e dashboard precisam rodar no mesmo processo. | Porta `Repository` permite trocar por DuckDB/Delta sem tocar na UI. |
| T6 | Entender a solução exige compreender portas/adaptadores + modelo de callbacks do Dash. | Curva de entrada para contribuidores. | Manual + ADRs + diagrama. |

**Caminho de migração para A:** os serviços não mudam. Adiciona-se FastAPI sobre `services/`. Cada widget do registro vira um componente React que consome um endpoint com o mesmo nome do `id`. O `dashboard.toml` passa a ser servido pela API. O Dash pode coexistir durante a transição.

## 8. Roadmap (resumo; detalhado em `docs/ROADMAP.md`)

- **Fase 1** (este design): tudo no §3 Objetivos.
- **Fase 2 — Dados**: repositório DuckDB; Delta Lake/Unity Catalog via Databricks; ingestão incremental; detecção de anomalias e recorrências (assinaturas).
- **Fase 3 — Agentes**: agente de insights em linguagem natural ("por que gastei mais em maio?") usando as tools MCP; FinanLLM como **cliente** MCP de fontes externas; observabilidade (traces e custo por chamada).
- **Fase 4 — Abordagem A**: FastAPI + React/TS + ECharts; deploy no Databricks Apps; autenticação.
- **Fase 5 — Produto**: relatório PDF; multiusuário; orçamento e metas.

## 9. Decisões tomadas pelo designer (podem ser revistas)

- `uv` + `src/` layout + Typer + pydantic-settings.
- Repositório em memória na Fase 1 (DuckDB no roadmap), seguindo o princípio de menor solução.
- PDF removido da Fase 1; exportação CSV no lugar.
- CSV de exemplo movido para `data/sample/`; arquivos antigos (`dashboard.py`, `classificador_llm.py`) removidos após a migração. O histórico do git preserva a versão original.
- `FakeLLM` determinístico é o provedor padrão da demo, porque nenhum LLM local está disponível nesta máquina (D11).
- Transporte MCP: stdio (o mais simples para Claude Desktop/Claude Code).

## 10. Pendências do autor

Ver mensagem associada. Respostas serão incorporadas aqui antes da aprovação.

## 11. Fica a critério do implementador

Nomes internos de funções, escolha exata de componentes Dash (`dash_table` vs `dash-ag-grid`), layout fino da grade, formato do cache em disco, palavras-chave do `FakeLLM`.
