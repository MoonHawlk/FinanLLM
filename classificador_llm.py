"""
Script para Análise e Categorização Automática de Transações Financeiras

Este script:
- Lê arquivos OFX de transações financeiras pessoais.
- Consolida transações em um único CSV.
- Utiliza um LLM (Llama 3 via Ollama) para categorizar automaticamente cada transação.
- Salva o resultado final categorizado em um arquivo CSV.

Dependências:
- ofxparse
- pandas
- langchain
- ollama

Certifique-se que o servidor Ollama está executando localmente com o modelo "llama3.1" baixado:
ollama pull llama3.1
ollama serve
"""

import os
import ofxparse
import pandas as pd
from datetime import datetime
from langchain.llms.ollama import Ollama
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers.string import StrOutputParser
from langchain.callbacks import StreamingStdOutCallbackHandler

# Diretório contendo arquivos OFX
OFX_DIRECTORY = "extratos"
OUTPUT_CSV = "finances.csv"

# Categorias possíveis
CATEGORIAS = [
    "Alimentação", "Receitas", "Saúde", "Mercado", "Educação", "Compras",
    "Transporte", "Investimento", "Transferências para terceiros", "Telefone", "Moradia"
]

# Passo 1: Ler e consolidar arquivos OFX
transacoes = []
for arquivo_ofx in os.listdir(OFX_DIRECTORY):
    with open(os.path.join(OFX_DIRECTORY, arquivo_ofx), encoding='ISO-8859-1') as ofx_file:
        ofx = ofxparse.OfxParser.parse(ofx_file)

    for account in ofx.accounts:
        for transaction in account.statement.transactions:
            transacoes.append({
                "Data": transaction.date.date(),
                "Valor": float(transaction.amount),
                "Descrição": transaction.memo,
                "ID": transaction.id,
            })

df = pd.DataFrame(transacoes).set_index("ID")
df.to_csv(OUTPUT_CSV)
print(f"Consolidação concluída. CSV salvo em '{OUTPUT_CSV}'.")

# Passo 2: Categorização usando LLM
# Definição do template do prompt
prompt_template = """
Você é um analista financeiro especialista em categorização de despesas pessoais.
Classifique a transação abaixo em apenas UMA das seguintes categorias:

{categorias}

Transação:
{text}

Responda apenas o nome exato da categoria.
""".format(categorias='\n'.join(f'- {cat}' for cat in CATEGORIAS), text="{text}")

prompt = PromptTemplate.from_template(prompt_template)
callback_handler = StreamingStdOutCallbackHandler()
llm = Ollama(model="llama3.1:latest", callbacks=[callback_handler])
chain = prompt | llm | StrOutputParser()

# Carregar novamente o CSV para categorização
print("Iniciando categorização automática das transações...")
df = pd.read_csv(OUTPUT_CSV)

categorias_preditas = []
for descricao in df["Descrição"]:
    print(f"\nProcessando: {descricao}")
    categoria = chain.invoke({"text": descricao}).strip()
    if categoria not in CATEGORIAS:
        print(f"Categoria '{categoria}' inválida. Marcando como 'Não categorizado'.")
        categoria = "Não categorizado"
    categorias_preditas.append(categoria)
    print(f"Categoria atribuída: {categoria}")

df["Categoria"] = categorias_preditas

# Filtrando transações posteriores a 01/03/2024
df["Data"] = pd.to_datetime(df["Data"]).dt.date
df = df[df["Data"] >= datetime(2024, 3, 1).date()]

# Salvar CSV final categorizado
df.to_csv(OUTPUT_CSV, index=False)
print(f"Categorização concluída. CSV final atualizado salvo em '{OUTPUT_CSV}'")