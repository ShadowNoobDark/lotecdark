# 🎲 LotecDark

Análise estatística heurística da Lotofácil com RAG, análise de temperatura histórica e projeção de acertos. Gera um site HTML estático pronto para hospedar no GitHub Pages ou Netlify.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![License](https://img.shields.io/badge/license-MIT-green)

---

## 🖥️ Demo

Acesse: `https://SEU_USUARIO.github.io/lotecdark`

---

## ✨ Funcionalidades

| Módulo | Descrição |
|---|---|
| **Coleta automática** | Busca histórico completo da API Caixa e salva em cache local |
| **Estatísticas** | Frequência, atraso, ciclo, tendência e probabilidade ajustada de cada dezena |
| **Temperatura** | Score 0–100 calculado desde o concurso #1 (60% freq + 20% tendência + 20% ciclo) |
| **RAG** | Recupera concursos similares ao último e extrai o que saiu depois |
| **Projeção** | % de chance de acertar 11/12/13/14/15 pontos no próximo concurso |
| **Backtesting** | Testa o jogo contra todo o histórico |
| **LLM (opcional)** | GPT-4o analisa os dados e escreve parecer técnico em português |
| **Site estático** | Gera um único `index.html` com gráficos Chart.js embutidos |

---

## 🚀 Como usar

### 1. Clone o repositório

```bash
git clone https://github.com/SEU_USUARIO/lotecdark.git
cd lotecdark
```

### 2. Instale as dependências

```bash
pip install -r requirements.txt
```

### 3. Configure a chave OpenAI (opcional)

Sem a chave o site funciona normalmente. Apenas a seção de parecer LLM fica indisponível.

```bash
# Linux / Mac
export OPENAI_API_KEY="sk-..."

# Windows PowerShell
$env:OPENAI_API_KEY = "sk-..."
```

### 4. Gere o site

```bash
python gerar_site.py
```

Na primeira execução baixa todo o histórico da Lotofácil (~3800 concursos, leva alguns minutos).
Nas execuções seguintes usa o cache local e só baixa os novos concursos.

### 5. Suba o `index.html`

**GitHub Pages:**
```bash
git add index.html
git commit -m "atualiza concurso XXXX"
git push
```

**Netlify:** arraste o `index.html` em [app.netlify.com/drop](https://app.netlify.com/drop)

---

## ⚙️ Configuração dos filtros

Edite a classe `FiltroLotofacil` no início do `gerar_site.py`:

```python
@dataclass(frozen=True)
class FiltroLotofacil:
    pares_min:     int = 6   # mínimo de pares no jogo
    pares_max:     int = 9   # máximo de pares
    impares_min:   int = 6   # mínimo de ímpares
    impares_max:   int = 9   # máximo de ímpares
    soma_min:      int = 170 # soma mínima das 15 dezenas
    soma_max:      int = 220 # soma máxima
    repetidas_min: int = 8   # mínimo de dezenas repetidas do concurso anterior
    repetidas_max: int = 10  # máximo de repetidas
```

---

## 🧠 Como funciona o RAG

```
1. Busca todos os concursos históricos com soma e paridade
   similares ao último concurso (±10 na soma, ±1 no pares)

2. Recupera o que foi sorteado APÓS cada concurso similar

3. Calcula a frequência de cada dezena nesses sorteios seguintes

4. Usa essa frequência como componente adicional no peso
   de seleção das dezenas (15% do peso total)

5. Injeta todos os padrões no prompt do LLM para o parecer
```

---

## 🌡️ Como funciona a Temperatura

```
Score = 60% × (freq_relativa - média_global) / média_global
      + 20% × (tendência_delta / 10)
      + 20% × (aparições - aparições_esperadas) / aparições_esperadas

Score > 0  → dezena QUENTE (acima da média histórica)
Score ≤ 0  → dezena FRIA   (abaixo da média histórica)

Normalizado de 0 a 100 para exibição.
```

---

## 📊 Pesos na geração do jogo

| Componente | Peso |
|---|---|
| Frequência histórica | 30% |
| Probabilidade ajustada (Laplace + atraso) | 25% |
| Atraso normalizado | 20% |
| Frequência após concursos similares (RAG) | 15% |
| Bônus tendência subindo | +10% |
| Bônus atraso > 15 concursos | +15% |
| Bônus dezena quente (score > 0) | +8% |
| Bônus score de temperatura | proporcional |

---

## 📁 Arquivos gerados

| Arquivo | Descrição |
|---|---|
| `index.html` | Site completo — suba este arquivo |
| `historico_lotofacil.json` | Cache local do histórico (não sobe para o git) |

---

## ⚠️ Aviso legal

Esta ferramenta é **puramente estatística e educacional**.

- Não garante acertos em nenhum concurso
- Cada sorteio da Lotofácil é matematicamente independente
- A probabilidade real de acertar 15 números é **1 em 3.268.760**
- Jogue com responsabilidade e dentro do seu orçamento

---

## 🛠️ Tecnologias

- **Python 3.10+** — coleta, análise e geração do HTML
- **Chart.js 4.4** — gráficos interativos no browser
- **OpenAI GPT-4o** — parecer analítico (opcional)
- **API Caixa** — dados oficiais dos sorteios

---

## 📄 Licença

MIT — use, modifique e distribua livremente.