"""User-facing copy (pt-BR) shared by every renderer: titles, page names and demo texts."""

TITLES: dict[str, str] = {
    "kpis": "Indicadores",
    "monthly_trend": "Receitas e despesas por mês",
    "expenses_by_category": "Despesas por categoria",
    "category_mix": "Composição das despesas por mês",
    "top_income": "Maiores receitas",
    "top_expenses": "Maiores despesas",
    "transactions_table": "Transações",
    "live_feed": "Últimas transações",
    "classifier_demo": "Classificar uma descrição",
    "report_preview": "Resumo executivo",
}

# Page titles keyed by page id (the default pages of `dashboard.toml`).
PAGE_TITLES: dict[str, str] = {
    "overview": "Visão geral",
    "categories": "Categorias",
    "transactions": "Transações",
    "live": "Ao vivo",
    "classifier": "Classificador",
    "report": "Relatório",
}

# Theme switch: every theme TOML is offered except `HIDDEN_THEMES`; labelled themes come first,
# in this order, and any other theme is labelled with its capitalised file name.
THEME_LABELS: dict[str, str] = {"light": "Claro", "dark": "Escuro"}
HIDDEN_THEMES: frozenset[str] = frozenset({"print"})  # the PDF report theme
THEME_SWITCH_LABEL = "Tema"
NAV_LABEL = "Páginas"
EXPORT_CSV_LABEL = "Exportar CSV"

NOT_FOUND_TITLE = "Página não encontrada"
NOT_FOUND_HINT = "O endereço não existe. Escolha uma das páginas abaixo."

CLASSIFIER_MAX_CHARS = 500
CLASSIFIER_PLACEHOLDER = "Ex.: Pix - Enviado - Fulano de Tal - CPF 123.456.789-09"
CLASSIFIER_BUTTON = "Classificar"
CLASSIFIER_HINT = "Digite a descrição de uma transação e clique em Classificar."
CLASSIFIER_SENT_LABEL = "Texto enviado ao modelo"
CLASSIFIER_CATEGORY_LABEL = "Categoria prevista"
CLASSIFIER_CONFIDENCE_LABEL = "Confiança"
CLASSIFIER_CACHED_NOTE = "Resultado do cache — nada foi enviado ao modelo."
CLASSIFIER_PRIVACY_NOTE = (
    "Dados pessoais (CPF, CNPJ, e-mail, cartão, telefone) são mascarados antes de qualquer envio."
)
# Shown instead of the masking promise when FINANLLM_REDACT_PII=false.
CLASSIFIER_NO_REDACTION_NOTE = (
    "Atenção: o mascaramento de dados pessoais está desligado (FINANLLM_REDACT_PII=false); "
    "o texto é enviado como digitado."
)

REPORT_PERIOD_LABEL = "Período"
REPORT_FILTERS_LABEL = "Filtros"
REPORT_CATEGORIES_LABEL = "Maiores categorias de despesa"
REPORT_EXPENSES_LABEL = "Cinco maiores despesas"
REPORT_DOWNLOAD_LABEL = "Baixar PDF"

REPORT_EMPTY = "Sem dados para os filtros selecionados"
REPORT_PDF_TITLE = "Relatório executivo — FinanLLM"
REPORT_GENERATED_LABEL = "Gerado em"
REPORT_NO_FILTERS = "sem filtros"
REPORT_PAGE_LABEL = "Página"
REPORT_PDF_MISSING = 'O download em PDF requer o extra "pdf": pip install "finanllm[pdf]"'
