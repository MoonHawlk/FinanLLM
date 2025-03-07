import io
import streamlit as st
import pandas as pd
import plotly.express as px
from reportlab.pdfgen import canvas

# ON - GOING
# -------------------------------------------------------------------
# Função para gerar PDF com gráficos e informações centralizadas
# -------------------------------------------------------------------
def generate_pdf(entradas, saidas, balanco, df_top5, fig_bar):
    """
    Gera um PDF contendo as métricas financeiras, o gráfico de barras
    (despesas por categoria) e um resumo das top 5 maiores despesas.
    As informações são centralizadas para facilitar a visualização.
    """
    buffer = io.BytesIO()
    p = canvas.Canvas(buffer, pagesize=(600, 850))
    
    # Título centralizado
    p.setFont("Helvetica-Bold", 16)
    p.drawCentredString(300, 820, "Relatório Financeiro - Mês Selecionado")
    
    # Métricas centralizadas
    p.setFont("Helvetica", 12)
    metric_text = f"Entradas: R$ {entradas:,.2f}   |   Saídas: R$ {saidas:,.2f}   |   Balanço: R$ {balanco:,.2f}"
    p.drawCentredString(300, 790, metric_text)
    
    # Insere o gráfico de barras (salvo como imagem PNG)
    try:
        img_buffer = io.BytesIO()
        fig_bar.write_image(img_buffer, format="PNG")
        img_buffer.seek(0)
        # Desenha a imagem centralizada (ajuste a posição e tamanho conforme necessário)
        p.drawImage(img_buffer, 50, 480, width=500, height=280)
    except Exception:
        p.drawCentredString(300, 600, "Erro ao gerar o gráfico.")
    
    # Título para o resumo de despesas
    p.drawCentredString(300, 450, "Top 5 Maiores Despesas")
    
    # Adiciona as linhas da tabela (top 5 despesas) centralizadas
    y_position = 430
    p.setFont("Helvetica", 10)
    for i, row in df_top5.iterrows():
        linha = f"{row['Data']} | {row['Descrição'][:30]}... | R$ {row['Valor']:,.2f} | {row['Categoria']}"
        p.drawCentredString(300, y_position, linha)
        y_position -= 20

    p.save()
    buffer.seek(0)
    return buffer

# -------------------------------------------------------------------
# Função de estilo para valores (verde se >= 0, vermelho se < 0)
# -------------------------------------------------------------------
def style_valor(val):
    """
    Retorna a cor verde se o valor for >= 0,
    ou vermelho se o valor for < 0.
    """
    color = 'red' if val < 0 else 'green'
    return f'color: {color}'

# -------------------------------------------------------------------
# 1) Configuração de página e carregamento dos dados
# -------------------------------------------------------------------
st.set_page_config(layout="wide", page_title="Dashboard Financeiro")

# Carrega o arquivo CSV e remove colunas desnecessárias
df_all = pd.read_csv("dados_sinteticos.csv")
for col in ["ID", "index"]:
    if col in df_all.columns:
        del df_all[col]

# Converte a coluna "Data" para datetime e cria coluna "Mês"
df_all["Data"] = pd.to_datetime(df_all["Data"])
df_all["Mês"] = df_all["Data"].dt.strftime("%Y-%m")
# Mantém somente a parte de data (sem hora)
df_all["Data"] = df_all["Data"].dt.date

# -------------------------------------------------------------------
# 2) Barra lateral: Seleção de Mês
# -------------------------------------------------------------------
st.sidebar.header("Filtros")
meses_disponiveis = sorted(df_all["Mês"].unique())
mes_selecionado = st.sidebar.selectbox("Selecione o Mês:", meses_disponiveis)

# Filtra o dataframe para o mês selecionado
df_mes = df_all[df_all["Mês"] == mes_selecionado].copy()

# -------------------------------------------------------------------
# 3) Cálculos de Entradas, Saídas e Balanço
# -------------------------------------------------------------------
entradas_mes = df_mes[df_mes["Valor"] > 0]["Valor"].sum()
saidas_mes = df_mes[df_mes["Valor"] < 0]["Valor"].sum()
balanco_mes = entradas_mes + saidas_mes

# -------------------------------------------------------------------
# 4) Layout do Dashboard - Título e Métricas
# -------------------------------------------------------------------
st.title("Dashboard de Finanças Pessoais")
st.write(f"**Mês selecionado:** {mes_selecionado}")

col1, col2, col3 = st.columns(3)
col1.metric("Entradas", f"R$ {entradas_mes:,.2f}")
col2.metric("Saídas", f"R$ {saidas_mes:,.2f}")
col3.metric("Balanço", f"R$ {balanco_mes:,.2f}")

# -------------------------------------------------------------------
# Preparação de dados para tabelas de maiores entradas/saídas
# -------------------------------------------------------------------
df_entradas = df_mes[df_mes["Valor"] > 0].copy()
df_saidas = df_mes[df_mes["Valor"] < 0].copy()

if not df_entradas.empty:
    df_entradas["ValorAbs"] = df_entradas["Valor"].abs()
    top5_entradas = df_entradas.nlargest(5, "ValorAbs")[["Data", "Descrição", "Valor", "Categoria"]].reset_index(drop=True)
else:
    top5_entradas = pd.DataFrame(columns=["Data", "Descrição", "Valor", "Categoria"])

if not df_saidas.empty:
    df_saidas["ValorAbs"] = df_saidas["Valor"].abs()
    top5_saidas = df_saidas.nlargest(5, "ValorAbs")[["Data", "Descrição", "Valor", "Categoria"]].reset_index(drop=True)
else:
    top5_saidas = pd.DataFrame(columns=["Data", "Descrição", "Valor", "Categoria"])

# Preparação para PDF: Top 5 maiores despesas (mesmo que top5_saidas)
# (Mantido para compatibilidade com a função generate_pdf)
df_despesas = df_saidas.copy()
top5 = top5_saidas.copy()
df_top5 = top5 if not top5.empty else pd.DataFrame(columns=["Data", "Descrição", "Valor", "Categoria"])

# -------------------------------------------------------------------
# Criação do Gráfico de Barras e Rosquinha (agrupando <5% em "Outros")
# -------------------------------------------------------------------
if not df_despesas.empty:
    # Agrupa as despesas por categoria e calcula o valor absoluto
    despesas_por_categoria = df_despesas.groupby("Categoria")["Valor"].sum().reset_index()
    despesas_por_categoria["ValorAbs"] = despesas_por_categoria["Valor"].abs()

    # Gráfico de barras
    fig_bar = px.bar(
        despesas_por_categoria,
        x="Categoria",
        y="ValorAbs",
        text=despesas_por_categoria["Valor"].apply(lambda x: f"R$ {x:,.2f}"),
        title="Despesas por Categoria"
    )
    fig_bar.update_traces(textposition="outside")
    fig_bar.update_layout(
        xaxis_title="Categoria",
        yaxis_title="Despesas (R$)",
        xaxis={"categoryorder": "total descending"}
    )

    # --- Lógica para agrupar categorias que representem menos de 5% ---
    total = despesas_por_categoria["ValorAbs"].sum()
    despesas_por_categoria["Percentual"] = (despesas_por_categoria["ValorAbs"] / total) * 100
    
    # Separa as categorias em >= 5% (df_maior_5) e < 5% (df_menor_5)
    df_maior_5 = despesas_por_categoria[despesas_por_categoria["Percentual"] >= 5].copy()
    df_menor_5 = despesas_por_categoria[despesas_por_categoria["Percentual"] < 5]

    # Soma o valor das categorias que ficaram abaixo de 5%
    valor_outros = df_menor_5["ValorAbs"].sum()
    # Se houver algo para agrupar em "Outros", adiciona essa nova linha
    if valor_outros > 0:
        new_row = pd.DataFrame({"Categoria": ["Outros"], "ValorAbs": [valor_outros]})
        df_maior_5 = pd.concat([df_maior_5, new_row], ignore_index=True)

    # Cria o gráfico de rosquinha (donut) usando o df_maior_5
    fig_donut = px.pie(
        df_maior_5,
        names="Categoria",
        values="ValorAbs",
        hole=0.4,
        title="Gastos Mensais por Categoria"
    )

else:
    # Caso não haja despesas, cria gráficos vazios
    fig_bar = px.bar(title="Sem despesas registradas para este mês.")
    fig_donut = px.pie(title="Sem despesas registradas para este mês.")

# -------------------------------------------------------------------
# Gera o arquivo PDF (com o gráfico de barras) e exibe botão de download
# -------------------------------------------------------------------
pdf_file = generate_pdf(entradas_mes, saidas_mes, balanco_mes, df_top5, fig_bar)
st.download_button(
    label="Baixar Relatório em PDF",
    data=pdf_file,
    file_name="relatorio_financeiro.pdf",
    mime="application/pdf"
)

# -------------------------------------------------------------------
# 5) Layout de exibição final
# -------------------------------------------------------------------

# Primeira linha de gráficos (barras e rosquinha) lado a lado
col_g1, col_g2 = st.columns(2)
with col_g1:
    st.subheader("Gráfico de Barras (Despesas)")
    if df_despesas.empty:
        st.warning("Não há despesas registradas para este mês.")
    else:
        st.plotly_chart(fig_bar, use_container_width=True)

with col_g2:
    st.subheader("Gráfico de Rosquinha (Gastos Mensais)")
    if df_despesas.empty:
        st.warning("Não há despesas registradas para este mês.")
    else:
        st.plotly_chart(fig_donut, use_container_width=True)

# ---------------------------------------------------------------
# Segunta linha: 3 colunas com largura igual (tabelas)
# ---------------------------------------------------------------
col_t1, col_t2, col_t3 = st.columns(3)

# 1) Tabela de Transações
with col_t1:
    st.subheader("Tabela de Transações")
    df_mes_display = df_mes[["Data", "Descrição", "Valor", "Categoria"]].reset_index(drop=True)
    # Formata a coluna "Valor" com apenas 2 casas decimais e aplica cor
    styled_df = (
        df_mes_display.style
        .applymap(style_valor, subset=['Valor'])
        .format({"Valor": "{:,.2f}"})
    )
    st.write(styled_df)

# 2) Tabela de Maiores Entradas
with col_t2:
    st.subheader("Maiores Entradas")
    if top5_entradas.empty:
        st.info("Não há entradas registradas para este mês.")
    else:
        styled_top5_in = (
            top5_entradas.style
            .applymap(style_valor, subset=['Valor'])
            .format({"Valor": "{:,.2f}"})
        )
        st.table(styled_top5_in)

# 3) Tabela de Maiores Saídas
with col_t3:
    st.subheader("Maiores Saídas")
    if top5_saidas.empty:
        st.info("Não há saídas registradas para este mês.")
    else:
        styled_top5_out = (
            top5_saidas.style
            .applymap(style_valor, subset=['Valor'])
            .format({"Valor": "{:,.2f}"})
        )
        st.table(styled_top5_out)
