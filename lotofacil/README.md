 🎲 LotecDark — Análise Estatística Lotofácil

<div align="center">

![LotecDark Banner](https://img.shields.io/badge/LotecDark-Lotofácil-f0b429?style=for-the-badge&logo=python&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-2ecc71?style=for-the-badge)
![Status](https://img.shields.io/badge/Status-Ativo-2ecc71?style=for-the-badge)
![GitHub Pages](https://img.shields.io/badge/GitHub%20Pages-Disponível-4f8ef7?style=for-the-badge&logo=github)

**Sistema de análise heurística completo para a Lotofácil com RAG, análise de temperatura histórica, backtesting e projeção de acertos. Gera um site HTML estático pronto para hospedar.**

[🌐 Ver Demo](#) · [📖 Documentação](#como-usar) · [🐛 Reportar Bug](https://github.com/ShadowNoobDark/lotecdark/issues) · [💡 Sugerir Feature](https://github.com/ShadowNoobDark/lotecdark/issues)

</div>

---

## 📋 Índice

- [Sobre o Projeto](#-sobre-o-projeto)
- [Como Funciona](#-como-funciona)
- [Funcionalidades](#-funcionalidades)
- [Tecnologias](#-tecnologias)
- [Como Usar](#-como-usar)
- [Configuração](#-configuração)
- [Estrutura do Projeto](#-estrutura-do-projeto)
- [Site Gerado](#-site-gerado)
- [Aviso Legal](#-aviso-legal)
- [Licença](#-licença)

---

## 🎯 Sobre o Projeto

O **LotecDark** é um sistema de análise estatística heurística para a **Lotofácil**, desenvolvido em Python. Ele coleta automaticamente o histórico completo de sorteios diretamente da API da Caixa Econômica Federal (desde o concurso #1), processa os dados com múltiplas camadas de análise e gera um **site HTML estático** completo com gráficos interativos, tabelas detalhadas e um jogo recomendado para o próximo concurso.

### O que torna o LotecDark diferente?

| Característica | Descrição |
|---|---|
| **RAG (Retrieval-Augmented Generation)** | Recupera concursos históricos similares ao último e usa esses padrões na geração do jogo |
| **Análise de Temperatura** | Score 0–100 calculado desde o concurso #1 para cada dezena |
| **Backtesting Real** | Testa o jogo gerado contra todo o histórico de sorteios |
| **Projeção Ponderada** | Combina histórico completo + concursos similares para estimar acertos |
| **Parecer LLM** | GPT-4o analisa os dados e escreve um parecer técnico em português |
| **100% Estático** | Gera um único `index.html` — suba em qualquer hosting gratuito |

---

## 🧠 Como Funciona
API Caixa ──► Cache Local ──► Estatísticas ──► Temperatura │ RAG (Similares) ──► Pesos │ Geração do Jogo ──► Backtesting │ Projeção de Acertos │ LLM (GPT-4o) ──► Parecer │ index.html ──► GitHub Pages



### Fluxo detalhado
COLETA └── Busca histórico completo da API Caixa (desde o concurso #1) └── Salva em cache local (historico_lotofacil.json) └── Atualiza apenas os concursos novos nas próximas execuções

ESTATÍSTICAS └── Frequência absoluta e relativa de cada dezena └── Atraso (concursos sem aparecer) └── Tendência (últimos 50 vs. histórico geral) └── Ciclo esperado e probabilidade ajustada (Laplace + atraso)

TEMPERATURA └── Score = 60% frequência + 20% tendência + 20% ciclo └── Normalizado 0–100 para todas as 25 dezenas └── Positivo = quente | Negativo = fria

RAG └── Busca concursos com soma ±10 e paridade ±1 do último └── Recupera o que foi sorteado APÓS cada similar └── Calcula frequência das dezenas nesses sorteios seguintes

GERAÇÃO DO JOGO └── Amostragem ponderada: 30% freq + 25% prob + 20% atraso + 15% RAG └── Bônus: tendência subindo, atraso alto, dezena quente └── Filtros: soma 170–220, pares 6–9, repetidas 8–10 └── Critério: maior nº de vezes com 13+ acertos no backtesting

PROJEÇÃO └── Testa o jogo contra todos os concursos históricos └── Pondera: 60% histórico completo + 40% concursos similares └── Calcula % de 11, 12, 13, 14, 15 acertos

LLM (opcional) └── Injeta todos os dados no prompt do GPT-4o └── Recebe parecer técnico em português

HTML └── Gera index.html com Chart.js embutido └── Pronto para hospedar no GitHub Pages ou Netlify



---

## ✨ Funcionalidades

### 📊 Análise Estatística
- Frequência histórica de cada dezena desde o concurso #1
- Atraso atual (quantos concursos sem sair)
- Tendência recente vs. histórico geral
- Ciclo esperado e desvio do intervalo
- Probabilidade ajustada com suavização de Laplace

### 🌡️ Análise de Temperatura
- Score combinado (frequência + tendência + ciclo)
- Ranking de quentes e frias desde o primeiro concurso
- Visualização gráfica 0–100 para todas as 25 dezenas

### 🔍 RAG (Retrieval-Augmented Generation)
- Busca automática de concursos similares no histórico
- Extrai padrões do que foi sorteado após cada similar
- Influencia diretamente os pesos de seleção das dezenas

### 📈 Projeção de Acertos
- Backtesting contra todo o histórico (todos os concursos)
- Porcentagem projetada de 11, 12, 13, 14, 15 acertos
- Ponderação entre histórico completo e concursos similares

### 🎯 Jogo Recomendado
- 15 dezenas selecionadas por múltiplos critérios heurísticos
- Cor por status: 🟢 Quente | 🟡 Atrasada | 🔵 Repetida | ⚫ Neutra
- Score de temperatura exibido em cada bola
- Indicadores de soma, pares, ímpares, repetidas e projeção

### 🤖 Parecer LLM (opcional)
- GPT-4o recebe histórico completo + dados RAG
- Escreve 5 parágrafos técnicos em português
- Menciona projeção específica para o próximo concurso

### 📉 Gráficos Interativos (Chart.js)
- Score de temperatura por dezena
- Probabilidade ajustada por dezena
- Frequência após concursos similares (RAG)
- Frequência histórica
- Atraso atual
- Tendência (últimos 50 vs. histórico)
- Distribuição de acertos no backtesting
- Soma dos sorteios (últimos 60 concursos)
- Pares × Ímpares (últimos 30 concursos)
- Distribuição histórica das somas

---

## 🛠️ Tecnologias

| Tecnologia | Uso |
|---|---|
| **Python 3.10+** | Coleta, análise, geração do HTML |
| **requests** | Acesso à API da Caixa |
| **Chart.js 4.4** | Gráficos interativos no browser |
| **OpenAI GPT-4o** | Parecer analítico (opcional) |
| **API Caixa** | Dados oficiais dos sorteios |
| **GitHub Pages** | Hospedagem do site estático |

---

## 🚀 Como Usar

### Pré-requisitos

- Python 3.10 ou superior
- pip
- Git
- Conexão com a internet

### Instalação

**1. Clone o repositório**

```bash
git clone https://github.com/ShadowNoobDark/lotecdark.git
cd lotecdark
2. Instale as dependências

bash

pip install -r requirements.txt
3. Configure a chave OpenAI (opcional — sem ela o site funciona normalmente)

bash

# Windows PowerShell
$env:OPENAI_API_KEY = "sk-..."

# Linux / Mac
export OPENAI_API_KEY="sk-..."
4. Gere o site

bash

python gerar_site.py
⏱️ Primeira execução: baixa todo o histórico (~3860 concursos). Leva 5–10 minutos. As execuções seguintes usam o cache e levam menos de 1 minuto.

5. Abra o site localmente

bash

# Abra o arquivo gerado no navegador
start index.html        # Windows
open index.html         # Mac
xdg-open index.html     # Linux
Publicar no GitHub Pages
bash

# Após gerar o index.html
git add index.html
git commit -m "site: concurso #XXXX atualizado"
git push
Ative o GitHub Pages em Settings → Pages → Branch: main → / (root)

O site ficará disponível em:


https://ShadowNoobDark.github.io/lotecdark
Publicar no Netlify (mais fácil)
Acesse app.netlify.com/drop
Arraste o arquivo index.html para a página
Pronto — URL gerada automaticamente
⚙️ Configuração
Filtros Heurísticos
Edite a classe FiltroLotofacil no início do gerar_site.py:

python

@dataclass(frozen=True)
class FiltroLotofacil:
    pares_min:     int = 6    # mínimo de pares no jogo
    pares_max:     int = 9    # máximo de pares
    impares_min:   int = 6    # mínimo de ímpares
    impares_max:   int = 9    # máximo de ímpares
    soma_min:      int = 170  # soma mínima das 15 dezenas
    soma_max:      int = 220  # soma máxima
    repetidas_min: int = 8    # mínimo repetidas do concurso anterior
    repetidas_max: int = 10   # máximo repetidas
Mais restrito (jogo mais próximo da média):

python

FiltroLotofacil(pares_min=7, pares_max=8, soma_min=185, soma_max=205, repetidas_min=9, repetidas_max=10)
Mais aberto (aceita mais variação):

python

FiltroLotofacil(pares_min=5, pares_max=10, soma_min=160, soma_max=230, repetidas_min=7, repetidas_max=11)
Pesos de Seleção
python

def calcular_peso(dezena, stats, rag):
    # Componentes base
    freq_norm    = s["freq_rel"] / 100        # 30% — frequência histórica
    prob_norm    = s["prob_ajustada"] / 100   # 25% — probabilidade ajustada
    atraso_norm  = s["atraso"] / 30           # 20% — atraso normalizado
    freq_apos    = rag[...] / 100             # 15% — frequência após similares (RAG)

    # Bônus
    tend_bonus   = +0.10  # tendência subindo
    atraso_bonus = +0.15  # atraso > 15 concursos
    quente_bonus = +0.08  # dezena quente (score > 0)
📁 Estrutura do Projeto

lotecdark/
│
├── 📄 gerar_site.py              # Script principal
│   ├── consultar_concurso()      # Busca dados da API Caixa
│   ├── carregar_ou_atualizar_historico()  # Cache local
│   ├── calcular_estatisticas_completas()  # Stats por dezena
│   ├── calcular_metricas_historico()      # Médias globais
│   ├── calcular_scores_temperatura()      # Score quente/fria
│   ├── construir_base_rag()               # Base RAG
│   ├── calcular_projecao_acertos()        # % de acerto projetada
│   ├── calcular_peso()                    # Peso de cada dezena
│   ├── gerar_jogo_rag()                   # Geração do jogo
│   ├── calcular_prob_jogo()               # Probabilidades
│   ├── gerar_parecer_llm_rag()            # Consulta OpenAI
│   └── gerar_html()                       # Geração do site
│
├── 📄 requirements.txt           # Dependências Python
├── 📄 .gitignore                 # Arquivos ignorados pelo Git
├── 📄 README.md                  # Esta documentação
│
├── 📄 index.html                 # ← GERADO pelo script (suba este)
└── 📄 historico_lotofacil.json   # ← GERADO (cache local, não sobe)
🌐 Site Gerado
O index.html gerado contém as seguintes seções:

Seção	Conteúdo
Header	Concurso atual, próximo, total de sorteios, similares RAG
Último Resultado	20 dezenas com destaque nas que repetem no jogo
Projeção de Acertos	% de 11–15 acertos para o próximo concurso
Análise de Temperatura	Tabela ranking 0–100 desde o concurso #1
Jogo Recomendado	15 bolas coloridas por status + indicadores
Base RAG	Tabela dos concursos similares e o que saiu depois
Parecer LLM	Análise do GPT-4o (se chave configurada)
Backtesting	Últimos 20 concursos com visualização de acertos
Estatísticas do Jogo	Tabela detalhada dos 15 números escolhidos
10 Gráficos	Temperature, prob, RAG, freq, atraso, tendência, etc.
📊 Exemplo de Output no Terminal

================================================================
   LotecDark — RAG + Temperatura + Projeção Lotofácil
================================================================

[1/8] Carregando / atualizando histórico completo...
[2/8] Calculando estatísticas por dezena...
[3/8] Calculando métricas globais...
      #1 → #3861 (3861 sorteios)
[4/8] Calculando scores de temperatura (histórico completo)...
      Quentes: 10 dezenas | Frias: 15 dezenas
      Top 5 quentes: [5, 23, 16, 15, 13]
      Top 5 frias  : [7, 1, 11, 9, 19]
[5/8] Construindo base RAG...
      Próximo: #3862 | Similares: 1076
[6/8] Gerando jogo com RAG + temperatura + backtesting...
      Jogo     : 03 · 05 · 08 · 10 · 13 · 14 · 15 · 16 · 17 · 18 · 19 · 21 · 22 · 23 · 25
      Score    : 5.42 | Candidatos: 183421
      Proj 13+ : 4.13%
      Média BT : 9.12 acertos
[7/8] Consultando LLM com RAG completo...
[8/8] Gerando index.html...

✅ Pronto! Concurso alvo: #3862
   Dezenas  : [3, 5, 8, 10, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 25]
   Proj 13+ : 4.13%
   Quentes  : [5, 23, 16, 15, 13, 17, 22, 8, 18, 25]
   Frias    : [7, 1, 11, 9, 19, 4, 2, 21, 6, 20, 14, 3, 12, 10, 24]

   Suba o index.html em Netlify ou GitHub Pages.
🔄 Atualização para Novo Concurso
Após cada sorteio, rode:

bash

python gerar_site.py
git add index.html
git commit -m "site: concurso #XXXX"
git push
O script detecta automaticamente o novo concurso e atualiza o cache.

⚠️ Aviso Legal
Este projeto é puramente educacional e estatístico.

Não garante acertos em nenhum concurso
Cada sorteio da Lotofácil é matematicamente independente
A probabilidade real de acertar 15 números é 1 em 3.268.760
Análises heurísticas e backtesting medem o passado, não o futuro
Jogue com responsabilidade e dentro do seu orçamento
Se o jogo estiver causando problemas, busque ajuda: joguecomresponsabilidade.org.br
📄 Licença
Distribuído sob a licença MIT. Veja LICENSE para mais informações.

👤 Autor
ShadowNoobDark

GitHub: @ShadowNoobDark