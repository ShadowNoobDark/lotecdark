import json
import math
import os
import random
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime

import requests

URL_BASE = "https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil"
HEADERS  = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

@dataclass(frozen=True)
class FiltroLotofacil:
    pares_min:     int = 6
    pares_max:     int = 9
    impares_min:   int = 6
    impares_max:   int = 9
    soma_min:      int = 170
    soma_max:      int = 220
    repetidas_min: int = 8
    repetidas_max: int = 10

# ─────────────────────────────────────────────────────────────
# 1. COLETA
# ─────────────────────────────────────────────────────────────

def consultar_concurso(numero=None, timeout=10):
    url = URL_BASE if numero is None else f"{URL_BASE}/{numero}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        dados   = resp.json()
        dezenas = sorted(int(n) for n in dados.get("listaDezenas", []))
        if len(dezenas) != 15 or not dados.get("numero"):
            return None
        return {
            "concurso": int(dados["numero"]),
            "data":     dados.get("dataApuracao", ""),
            "dezenas":  dezenas,
        }
    except (requests.RequestException, ValueError, TypeError):
        return None

def carregar_ou_atualizar_historico(
    arquivo_cache="historico_lotofacil.json",
    pausa_seg=0.08,
):
    caminho = Path(arquivo_cache)
    historico_por_num = {}

    if caminho.exists():
        with caminho.open("r", encoding="utf-8") as f:
            for item in json.load(f):
                historico_por_num[int(item["concurso"])] = {
                    "concurso": int(item["concurso"]),
                    "data":     item.get("data", ""),
                    "dezenas":  sorted(int(n) for n in item["dezenas"]),
                }

    ultimo_api = consultar_concurso(None)
    if ultimo_api is None:
        if not historico_por_num:
            raise RuntimeError("API indisponível e sem cache local.")
        print("Aviso: usando cache local.")
        return [historico_por_num[k] for k in sorted(historico_por_num)]

    alvo_max = ultimo_api["concurso"]
    historico_por_num[alvo_max] = ultimo_api

    faltantes = [n for n in range(1, alvo_max + 1) if n not in historico_por_num]
    if faltantes:
        print(f"Baixando {len(faltantes)} concurso(s) até #{alvo_max}...")
        for idx, num in enumerate(faltantes, 1):
            reg = consultar_concurso(num)
            if reg:
                historico_por_num[num] = reg
            if idx % 100 == 0 or idx == len(faltantes):
                print(f"  Progresso: {idx}/{len(faltantes)}")
            time.sleep(pausa_seg)
        ordenado = [historico_por_num[k] for k in sorted(historico_por_num)]
        with caminho.open("w", encoding="utf-8") as f:
            json.dump(ordenado, f, ensure_ascii=False, indent=2)
        return ordenado

    return [historico_por_num[k] for k in sorted(historico_por_num)]

# ─────────────────────────────────────────────────────────────
# 2. ESTATÍSTICAS
# ─────────────────────────────────────────────────────────────

def calcular_estatisticas_completas(historico):
    total    = len(historico)
    universo = list(range(1, 26))
    presenca = [set(s["dezenas"]) for s in historico]
    stats    = {}

    for d in universo:
        aparicoes = [1 if d in presenca[i] else 0 for i in range(total)]
        freq_abs  = sum(aparicoes)
        freq_rel  = freq_abs / total

        atraso = 0
        for i in range(total - 1, -1, -1):
            if aparicoes[i] == 1:
                break
            atraso += 1

        max_seq_saida, seq = 0, 0
        for v in aparicoes:
            seq = seq + 1 if v == 1 else 0
            max_seq_saida = max(max_seq_saida, seq)

        max_seq_ausencia, seq = 0, 0
        for v in aparicoes:
            seq = seq + 1 if v == 0 else 0
            max_seq_ausencia = max(max_seq_ausencia, seq)

        posicoes = [i for i, v in enumerate(aparicoes) if v == 1]
        if len(posicoes) >= 2:
            intervalos       = [posicoes[i+1] - posicoes[i] for i in range(len(posicoes)-1)]
            media_intervalo  = sum(intervalos) / len(intervalos)
            var              = sum((x - media_intervalo)**2 for x in intervalos) / len(intervalos)
            desvio_intervalo = math.sqrt(var)
        else:
            media_intervalo  = float(total)
            desvio_intervalo = 0.0

        janela          = min(50, total)
        freq_recente    = sum(aparicoes[-janela:]) / janela
        tendencia_delta = round((freq_recente - freq_rel) * 100, 2)
        tendencia       = "subindo" if tendencia_delta > 1.5 else "caindo" if tendencia_delta < -1.5 else "estável"

        ciclo_esperado = round(1 / freq_rel, 1) if freq_rel > 0 else 999
        prob_laplace   = (freq_abs + 1) / (total + 2)
        fator_atraso   = min(1.5, 1.0 + max(0, atraso - ciclo_esperado) / ciclo_esperado)
        prob_ajustada  = min(0.99, prob_laplace * fator_atraso)

        stats[d] = {
            "dezena":           d,
            "freq_abs":         freq_abs,
            "freq_rel":         round(freq_rel * 100, 2),
            "atraso":           atraso,
            "max_seq_saida":    max_seq_saida,
            "max_seq_ausencia": max_seq_ausencia,
            "media_intervalo":  round(media_intervalo, 1),
            "desvio_intervalo": round(desvio_intervalo, 1),
            "tendencia":        tendencia,
            "tendencia_delta":  tendencia_delta,
            "ciclo_esperado":   ciclo_esperado,
            "prob_laplace":     round(prob_laplace * 100, 2),
            "prob_ajustada":    round(prob_ajustada * 100, 2),
            "freq_recente":     round(freq_recente * 100, 2),
            "ultimas_saidas":   [historico[i]["concurso"] for i in posicoes[-10:]],
        }

    return stats

def calcular_metricas_historico(historico):
    total                               = len(historico)
    somas, pares_lista, repetidas_lista = [], [], []
    dist_soma  = Counter()
    dist_pares = Counter()
    anterior_set = None

    for sorteio in historico:
        d = sorteio["dezenas"]
        s = sum(d)
        p = sum(1 for n in d if n % 2 == 0)
        somas.append(s)
        pares_lista.append(p)
        dist_soma[s]  += 1
        dist_pares[p] += 1
        atual_set = set(d)
        if anterior_set is not None:
            repetidas_lista.append(len(atual_set & anterior_set))
        anterior_set = atual_set

    def media(lst):   return sum(lst) / len(lst)
    def desvpad(lst):
        m = media(lst)
        return math.sqrt(sum((x - m)**2 for x in lst) / len(lst))
    def mediana(lst):
        s = sorted(lst); n = len(s)
        return (s[n//2-1] + s[n//2]) / 2 if n % 2 == 0 else s[n//2]

    return {
        "total": total,
        "soma": {
            "media":   round(media(somas), 2),
            "desvpad": round(desvpad(somas), 2),
            "mediana": mediana(somas),
            "min":     min(somas),
            "max":     max(somas),
            "dist":    {str(k): v for k, v in sorted(dist_soma.items())},
        },
        "pares": {
            "media":   round(media(pares_lista), 2),
            "desvpad": round(desvpad(pares_lista), 2),
            "dist":    {str(k): v for k, v in sorted(dist_pares.items())},
        },
        "repetidas": {
            "media":   round(media(repetidas_lista), 2) if repetidas_lista else 9.0,
            "desvpad": round(desvpad(repetidas_lista), 2) if repetidas_lista else 0.0,
            "dist":    {str(k): v for k, v in sorted(Counter(repetidas_lista).items())},
        },
        "historico_somas": [
            {"concurso": h["concurso"], "soma": sum(h["dezenas"])} for h in historico[-60:]
        ],
        "historico_pares": [
            {
                "concurso": h["concurso"],
                "pares":    sum(1 for n in h["dezenas"] if n % 2 == 0),
                "impares":  sum(1 for n in h["dezenas"] if n % 2 != 0),
            }
            for h in historico[-30:]
        ],
        "historico_repetidas": [
            {
                "concurso": historico[i]["concurso"],
                "rep":      len(set(historico[i]["dezenas"]) & set(historico[i-1]["dezenas"]))
            }
            for i in range(max(1, total - 30), total)
        ],
    }

# ─────────────────────────────────────────────────────────────
# 3. BACKTESTING
# ─────────────────────────────────────────────────────────────

def backtesting(jogo, historico, janela=50):
    """
    Testa o jogo contra os últimos N concursos históricos.
    Retorna métricas detalhadas de acerto.
    """
    jogo_set   = set(jogo)
    concursos  = historico[-janela:]
    acertos    = []
    dist_acertos = Counter()

    for c in concursos:
        n = len(jogo_set & set(c["dezenas"]))
        acertos.append({"concurso": c["concurso"], "data": c["data"], "acertos": n})
        dist_acertos[n] += 1

    total_bt      = len(acertos)
    media_acertos = sum(a["acertos"] for a in acertos) / total_bt
    max_acertos   = max(a["acertos"] for a in acertos)
    min_acertos   = min(a["acertos"] for a in acertos)

    qt_11  = sum(1 for a in acertos if a["acertos"] >= 11)
    qt_12  = sum(1 for a in acertos if a["acertos"] >= 12)
    qt_13  = sum(1 for a in acertos if a["acertos"] >= 13)
    qt_14  = sum(1 for a in acertos if a["acertos"] >= 14)
    qt_15  = sum(1 for a in acertos if a["acertos"] == 15)

    return {
        "janela":          total_bt,
        "media_acertos":   round(media_acertos, 2),
        "max_acertos":     max_acertos,
        "min_acertos":     min_acertos,
        "pct_11_mais":     round(qt_11 / total_bt * 100, 1),
        "pct_12_mais":     round(qt_12 / total_bt * 100, 1),
        "pct_13_mais":     round(qt_13 / total_bt * 100, 1),
        "pct_14_mais":     round(qt_14 / total_bt * 100, 1),
        "pct_15":          round(qt_15 / total_bt * 100, 1),
        "qt_11":           qt_11,
        "qt_12":           qt_12,
        "qt_13":           qt_13,
        "qt_14":           qt_14,
        "qt_15":           qt_15,
        "dist_acertos":    {str(k): v for k, v in sorted(dist_acertos.items())},
        "historico_bt":    acertos[-20:],
    }

# ─────────────────────────────────────────────────────────────
# 4. GERAÇÃO DO JOGO COM BACKTESTING
# ─────────────────────────────────────────────────────────────

def calcular_peso(dezena, stats):
    s            = stats[dezena]
    freq_norm    = s["freq_rel"] / 100
    atraso_norm  = min(1.0, s["atraso"] / 30)
    prob_norm    = s["prob_ajustada"] / 100
    tend_bonus   = 0.10 if s["tendencia"] == "subindo" else 0.0
    atraso_bonus = 0.15 if s["atraso"] > 15 else 0.0
    return (0.40 * freq_norm) + (0.30 * prob_norm) + (0.20 * atraso_norm) + tend_bonus + atraso_bonus

def gerar_jogo_com_backtesting(
    historico, stats, metricas, filtro,
    janela_bt=50,
    meta_media_acertos=11.5,
    max_tentativas=600_000,
):
    """
    Gera o melhor jogo possível priorizando:
    1. Maior média de acertos no backtesting (últimos N concursos)
    2. Maior número de vezes com 13+ acertos no backtesting
    3. Menor score de desvio das médias históricas
    """
    universo   = list(range(1, 26))
    pesos      = [calcular_peso(d, stats) for d in universo]
    ultimo_set = set(historico[-1]["dezenas"])

    melhor_score   = float("inf")
    melhor_jogo    = None
    melhor_bt      = None
    melhor_media   = 0.0
    melhor_qt13    = 0

    candidatos_avaliados = 0

    for tentativa in range(max_tentativas):
        indices = random.choices(range(25), weights=pesos, k=25)
        vistos, jogo = set(), []
        for i in indices:
            d = universo[i]
            if d not in vistos:
                vistos.add(d)
                jogo.append(d)
            if len(jogo) == 15:
                break
        if len(jogo) < 15:
            continue

        jogo  = sorted(jogo)
        pares = sum(1 for n in jogo if n % 2 == 0)
        soma  = sum(jogo)
        rep   = len(set(jogo) & ultimo_set)

        if not (
            filtro.pares_min     <= pares <= filtro.pares_max
            and filtro.soma_min  <= soma  <= filtro.soma_max
            and filtro.repetidas_min <= rep <= filtro.repetidas_max
        ):
            continue

        # Backtesting rápido (só conta acertos, sem montar dict completo)
        jogo_set = set(jogo)
        acertos_bt = [
            len(jogo_set & set(c["dezenas"]))
            for c in historico[-janela_bt:]
        ]
        media_bt = sum(acertos_bt) / len(acertos_bt)
        qt13_bt  = sum(1 for a in acertos_bt if a >= 13)

        # Score de desvio das médias
        score = (
            abs(soma  - metricas["soma"]["media"])
            + abs(pares - metricas["pares"]["media"]) * 4.0
            + abs(rep   - metricas["repetidas"]["media"]) * 3.0
        )

        candidatos_avaliados += 1

        # Critério principal: maior qt13, desempate por maior média, desempate por menor score
        melhor = False
        if melhor_jogo is None:
            melhor = True
        elif qt13_bt > melhor_qt13:
            melhor = True
        elif qt13_bt == melhor_qt13 and media_bt > melhor_media:
            melhor = True
        elif qt13_bt == melhor_qt13 and media_bt == melhor_media and score < melhor_score:
            melhor = True

        if melhor:
            melhor_jogo  = jogo
            melhor_score = score
            melhor_media = media_bt
            melhor_qt13  = qt13_bt
            melhor_bt    = acertos_bt

        # Para cedo se já encontrou um jogo muito bom
        if qt13_bt >= 8 and media_bt >= meta_media_acertos and candidatos_avaliados >= 500:
            break

    if melhor_jogo is None:
        raise RuntimeError("Nenhum jogo encontrado. Amplie os filtros.")

    bt_completo = backtesting(melhor_jogo, historico, janela_bt)
    return melhor_jogo, melhor_score, bt_completo, candidatos_avaliados

def calcular_prob_jogo(jogo, stats):
    prob = 1.0
    for n in jogo:
        prob *= stats[n]["prob_ajustada"] / 100
    prob_uniforme = 1 / math.comb(25, 15)
    return {
        "prob_independente_pct": round(prob * 100, 8),
        "prob_uniforme_pct":     round(prob_uniforme * 100, 6),
        "razao_vs_uniforme":     round(prob / prob_uniforme, 2),
    }

# ─────────────────────────────────────────────────────────────
# 5. PARECER LLM
# ─────────────────────────────────────────────────────────────

def gerar_parecer_llm(jogo, stats, metricas, historico, score, prob_jogo, bt):
    try:
        from openai import OpenAI
    except ImportError:
        return _parecer_fallback("Execute: pip install openai")

    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        return _parecer_fallback("Defina a variável OPENAI_API_KEY.")

    client     = OpenAI(api_key=api_key)
    ultimo     = historico[-1]
    ultimo_set = set(ultimo["dezenas"])
    total      = metricas["total"]
    jogo_soma  = sum(jogo)
    jogo_pares = sum(1 for n in jogo if n % 2 == 0)
    jogo_rep   = len(set(jogo) & ultimo_set)

    linhas_jogo = []
    for n in jogo:
        s = stats[n]
        linhas_jogo.append(
            f"  {n:02d}: freq={s['freq_rel']}% | recente={s['freq_recente']}% | "
            f"atraso={s['atraso']} | tendencia={s['tendencia']} | "
            f"prob_ajust={s['prob_ajustada']}%"
        )

    fora = sorted(
        [d for d in range(1, 26) if d not in jogo],
        key=lambda d: -stats[d]["prob_ajustada"]
    )[:5]
    linhas_fora = [
        f"  {d:02d}: prob={stats[d]['prob_ajustada']}% | atraso={stats[d]['atraso']} | tendencia={stats[d]['tendencia']}"
        for d in fora
    ]

    prompt = f"""Você é um analista estatístico especializado em análise heurística de loterias.
Escreva um parecer técnico em português sobre o jogo gerado para o concurso #{ultimo['concurso'] + 1} da Lotofácil.

HISTÓRICO GERAL:
Concursos analisados: {total}
Último concurso: #{ultimo['concurso']} ({ultimo['data']})
Resultado anterior: {sorted(ultimo_set)}
Médias: Soma={metricas['soma']['media']} | Pares={metricas['pares']['media']} | Repetidas={metricas['repetidas']['media']}

JOGO GERADO:
Dezenas: {jogo}
Soma={jogo_soma} | Pares={jogo_pares} | Repetidas={jogo_rep} | Score={score:.2f}

BACKTESTING — últimos {bt['janela']} concursos históricos:
Média de acertos por concurso : {bt['media_acertos']}
Máximo de acertos             : {bt['max_acertos']}
Mínimo de acertos             : {bt['min_acertos']}
Concursos com 11+ acertos     : {bt['qt_11']} ({bt['pct_11_mais']}%)
Concursos com 12+ acertos     : {bt['qt_12']} ({bt['pct_12_mais']}%)
Concursos com 13+ acertos     : {bt['qt_13']} ({bt['pct_13_mais']}%)
Concursos com 14+ acertos     : {bt['qt_14']} ({bt['pct_14_mais']}%)
Concursos com 15  acertos     : {bt['qt_15']} ({bt['pct_15']}%)

Dezenas do jogo:
{chr(10).join(linhas_jogo)}

Top 5 dezenas fora do jogo:
{chr(10).join(linhas_fora)}

INSTRUÇÕES — escreva exatamente 4 parágrafos separados por linha em branco:
1. Desempenho no backtesting: interprete os dados de acertos históricos, destaque a taxa de 13+.
2. Justificativa estatística: cite as 3 dezenas com melhor razão para inclusão no jogo.
3. Pontos de atenção: dezenas fora do jogo que poderiam ser alternativas, e limitações do modelo.
4. Avaliação final: grau de confiança heurística, aviso que backtesting não garante resultados futuros.

Seja direto e técnico. NUNCA afirme que o jogo vai ganhar."""

    try:
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.35,
            max_tokens=950,
        )
        texto      = resp.choices[0].message.content.strip()
        paragrafos = [p.strip() for p in texto.split("\n\n") if p.strip()]
        return "".join(f"<p style='margin-bottom:14px'>{p}</p>" for p in paragrafos)
    except Exception as e:
        return _parecer_fallback(f"Erro OpenAI: {e}")

def _parecer_fallback(motivo):
    return (
        f"<div style='background:rgba(224,85,85,.07);border:1px solid rgba(224,85,85,.25);"
        f"border-radius:10px;padding:16px 20px;font-size:.82rem;color:#aaa'>"
        f"⚠️ Parecer LLM indisponível — {motivo}</div>"
    )

# ─────────────────────────────────────────────────────────────
# 6. HTML
# ─────────────────────────────────────────────────────────────

def status_dezena(d, stats):
    s = stats[d]
    if s["atraso"] >= 15:                                   return "atrasada"
    if s["tendencia"] == "subindo" and s["freq_rel"] >= 60: return "quente"
    if s["tendencia"] == "caindo"  and s["freq_rel"] <= 55: return "fria"
    if s["freq_rel"] >= 65:                                 return "quente"
    return "neutra"

def classe_bola(d, stats, ultimo_set):
    st = status_dezena(d, stats)
    if st == "atrasada": return "b-atrasada"
    if st == "quente":   return "b-quente"
    if d in ultimo_set:  return "b-rep"
    return "b-neutra"

def gerar_html(historico, stats, metricas, jogo, score, prob_jogo, bt, parecer_html=""):
    ultimo     = historico[-1]
    ultimo_set = set(ultimo["dezenas"])
    gerado_em  = datetime.now().strftime("%d/%m/%Y às %H:%M")
    total      = metricas["total"]
    universo   = list(range(1, 26))

    freq_vals   = [stats[d]["freq_abs"]       for d in universo]
    atraso_vals = [stats[d]["atraso"]          for d in universo]
    prob_vals   = [stats[d]["prob_ajustada"]   for d in universo]
    tend_vals   = [stats[d]["tendencia_delta"] for d in universo]

    hist_somas = metricas["historico_somas"]
    hist_pares = metricas["historico_pares"]
    hist_rep   = metricas["historico_repetidas"]

    dist_soma_labels  = list(metricas["soma"]["dist"].keys())
    dist_soma_vals    = list(metricas["soma"]["dist"].values())
    dist_pares_labels = list(metricas["pares"]["dist"].keys())
    dist_pares_vals   = list(metricas["pares"]["dist"].values())
    dist_rep_labels   = list(metricas["repetidas"]["dist"].keys())
    dist_rep_vals     = list(metricas["repetidas"]["dist"].values())

    jogo_soma  = sum(jogo)
    jogo_pares = sum(1 for n in jogo if n % 2 == 0)
    jogo_rep   = len(set(jogo) & ultimo_set)
    razao      = prob_jogo["razao_vs_uniforme"]
    razao_txt  = f"{razao:.1f}x" if razao >= 1 else f"1/{1/razao:.0f}x"

    d_mais_freq  = max(universo, key=lambda d: stats[d]["freq_abs"])
    d_mais_atras = max(universo, key=lambda d: stats[d]["atraso"])

    # Cor da barra de confiança do backtesting
    pct13 = bt["pct_13_mais"]
    bt_cor   = "#2ecc71" if pct13 >= 20 else "#f0b429" if pct13 >= 10 else "#e05555"
    bt_nivel = "Alto" if pct13 >= 20 else "Médio" if pct13 >= 10 else "Baixo"

    # Bolas do jogo
    bolas_jogo = ""
    for n in jogo:
        cls = classe_bola(n, stats, ultimo_set)
        st  = status_dezena(n, stats)
        bolas_jogo += (
            f'<div class="bola-wrap">'
            f'<span class="{cls}">{n:02d}</span>'
            f'<span class="bola-tag">{st}</span>'
            f'<span class="bola-prob">{stats[n]["prob_ajustada"]}%</span>'
            f'</div>'
        )

    ultimo_bolas = "".join(
        f'<span class="{"b-ult b-ult-jogo" if n in set(jogo) else "b-ult"}">{n:02d}</span>'
        for n in ultimo["dezenas"]
    )

    t_color = {"subindo": "#2ecc71", "caindo": "#e05555", "estável": "#888"}
    t_icon  = {"subindo": "↑",       "caindo": "↓",       "estável": "→"}
    tag_map = {
        "quente":   '<span class="tag quente">🔥 Quente</span>',
        "fria":     '<span class="tag fria">❄️ Fria</span>',
        "atrasada": '<span class="tag atrasada">⏳ Atrasada</span>',
        "neutra":   '<span class="tag neutra">◎ Neutra</span>',
    }

    # Tabela do jogo
    rows_jogo = ""
    for n in jogo:
        s  = stats[n]
        st = status_dezena(n, stats)
        rows_jogo += f"""
        <tr>
          <td><span class="bola-sm bola-sm-dest">{n:02d}</span></td>
          <td class="num">{s['freq_abs']}</td>
          <td class="num">{s['freq_rel']}%</td>
          <td class="num">{s['freq_recente']}%</td>
          <td class="num">{s['atraso']}</td>
          <td class="num">{s['media_intervalo']}</td>
          <td class="num">{s['ciclo_esperado']}</td>
          <td class="num"><strong style="color:var(--accent)">{s['prob_ajustada']}%</strong></td>
          <td><span style="color:{t_color[s['tendencia']]};font-weight:700">{t_icon[s['tendencia']]} {s['tendencia']}</span></td>
          <td>{tag_map[st]}</td>
          <td class="num">{'✔' if n in ultimo_set else '—'}</td>
        </tr>"""

    # Tabela backtesting histórico
    rows_bt = ""
    for entry in reversed(bt["historico_bt"]):
        a   = entry["acertos"]
        cor = "#2ecc71" if a >= 13 else "#f0b429" if a >= 11 else "#71717a"
        icone = "🏆" if a >= 13 else "✔" if a >= 11 else ""
        rows_bt += f"""
        <tr>
          <td class="num">{entry['concurso']}</td>
          <td>{entry['data']}</td>
          <td class="num"><strong style="color:{cor};font-size:1rem">{a} {icone}</strong></td>
          <td>
            <div style="display:flex;gap:3px">
              {"".join(f'<span style="width:14px;height:14px;border-radius:3px;background:{"#2ecc71" if i < a else "#2e2e35"};display:inline-block"></span>' for i in range(15))}
            </div>
          </td>
        </tr>"""

    # Distribuição acertos BT
    dist_bt_labels = list(bt["dist_acertos"].keys())
    dist_bt_vals   = list(bt["dist_acertos"].values())

    # Tabela todas as dezenas
    rows_all = ""
    for d in sorted(universo, key=lambda x: -stats[x]["prob_ajustada"]):
        s       = stats[d]
        bar_w   = int(s["freq_rel"] / 100 * 160)
        atr_cls = "atraso-alto" if s["atraso"] >= 10 else ""
        dest    = "bola-sm-dest" if d in jogo else ""
        rows_all += f"""
        <tr>
          <td><span class="bola-sm {dest}">{d:02d}</span></td>
          <td class="num">{s['freq_abs']}</td>
          <td class="num">{s['freq_rel']}%</td>
          <td class="num">{s['freq_recente']}%</td>
          <td><div class="bar-cell"><div class="bar-fill" style="width:{bar_w}px"></div></div></td>
          <td class="num {atr_cls}">{s['atraso']}</td>
          <td class="num">{s['max_seq_saida']}</td>
          <td class="num">{s['max_seq_ausencia']}</td>
          <td class="num">{s['media_intervalo']}</td>
          <td class="num">{s['ciclo_esperado']}</td>
          <td class="num"><strong style="color:var(--accent)">{s['prob_laplace']}%</strong></td>
          <td class="num"><strong style="color:var(--verde)">{s['prob_ajustada']}%</strong></td>
          <td><span style="color:{t_color[s['tendencia']]};font-weight:700">{s['tendencia']}</span></td>
          <td class="num" style="color:var(--verde)">{'✔' if d in jogo else ''}</td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>LotecDark — Análise + Backtesting Lotofácil</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
:root{{
  --bg:#111113;--surface:#18181b;--surface2:#1f1f24;--surface3:#27272c;
  --border:#2e2e35;--accent:#f0b429;--accent2:#4f8ef7;
  --verde:#2ecc71;--vermelho:#e05555;--texto:#d4d4d8;--sub:#71717a;--radius:12px;
}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',system-ui,sans-serif;background:var(--bg);color:var(--texto);line-height:1.5}}
::-webkit-scrollbar{{width:6px;height:6px}}
::-webkit-scrollbar-track{{background:var(--surface)}}
::-webkit-scrollbar-thumb{{background:var(--border);border-radius:3px}}
header{{background:linear-gradient(135deg,#18181b,#1a1a20);border-bottom:1px solid var(--border);
  padding:20px 36px;display:flex;align-items:center;justify-content:space-between;
  flex-wrap:wrap;gap:14px;position:sticky;top:0;z-index:100}}
.logo{{display:flex;align-items:center;gap:14px}}
.logo-icon{{width:46px;height:46px;background:linear-gradient(135deg,var(--accent),#e09000);
  border-radius:12px;display:flex;align-items:center;justify-content:center;font-size:1.4rem;
  box-shadow:0 4px 16px rgba(240,180,41,.3)}}
.logo h1{{font-size:1.5rem;font-weight:900;letter-spacing:2px;
  background:linear-gradient(90deg,var(--accent),#f7dc6f);
  -webkit-background-clip:text;-webkit-text-fill-color:transparent}}
.logo p{{font-size:.72rem;color:var(--sub);margin-top:3px}}
.badges{{display:flex;gap:8px;flex-wrap:wrap}}
.badge{{padding:5px 14px;border-radius:20px;font-size:.72rem;font-weight:600;
  border:1px solid var(--border);background:var(--surface2);white-space:nowrap}}
.badge.d{{border-color:rgba(240,180,41,.4);color:var(--accent)}}
.badge.g{{border-color:rgba(46,204,113,.4);color:var(--verde)}}
.badge.b{{border-color:rgba(79,142,247,.4);color:var(--accent2)}}
.container{{max-width:1400px;margin:0 auto;padding:32px 20px}}
.sec{{font-size:.82rem;font-weight:800;color:var(--accent);text-transform:uppercase;
  letter-spacing:2px;margin:44px 0 18px;display:flex;align-items:center;gap:10px}}
.sec::before{{content:'';width:4px;height:18px;
  background:linear-gradient(180deg,var(--accent),transparent);border-radius:2px;display:inline-block}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:22px 26px}}
.card-decisao{{background:linear-gradient(135deg,var(--surface) 0%,#1c1c10 100%);
  border:2px solid rgba(240,180,41,.5);border-radius:16px;padding:32px;
  box-shadow:0 0 40px rgba(240,180,41,.08)}}
.card-bt{{background:linear-gradient(135deg,var(--surface),#0f1a0f);
  border:2px solid rgba(46,204,113,.4);border-radius:16px;padding:28px}}
.card-llm{{background:linear-gradient(135deg,var(--surface),#131320);
  border:1px solid rgba(79,142,247,.3);border-radius:var(--radius);padding:26px}}
.grid-2{{display:grid;grid-template-columns:repeat(auto-fill,minmax(480px,1fr));gap:16px}}
.grid-3{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}}
.grid-4{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}}
.grid-5{{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:12px}}
.bolas-grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:14px;margin-bottom:28px}}
.bola-wrap{{display:flex;flex-direction:column;align-items:center;gap:5px}}
.b-neutra,.b-quente,.b-atrasada,.b-rep{{width:56px;height:56px;border-radius:50%;
  display:flex;align-items:center;justify-content:center;
  font-weight:900;font-size:1.05rem;cursor:default;transition:transform .15s}}
.b-neutra  {{background:#27272c;color:var(--texto);border:1px solid #3a3a40}}
.b-quente  {{background:linear-gradient(135deg,#2ecc71,#27ae60);color:#fff;box-shadow:0 4px 14px rgba(46,204,113,.4)}}
.b-atrasada{{background:linear-gradient(135deg,#f0b429,#e09000);color:#111;box-shadow:0 4px 14px rgba(240,180,41,.4)}}
.b-rep     {{background:linear-gradient(135deg,#4f8ef7,#2563eb);color:#fff;box-shadow:0 4px 14px rgba(79,142,247,.4)}}
.b-neutra:hover,.b-quente:hover,.b-atrasada:hover,.b-rep:hover{{transform:scale(1.1)}}
.bola-tag{{font-size:.6rem;color:var(--sub);text-transform:capitalize}}
.bola-prob{{font-size:.7rem;color:var(--accent);font-weight:700}}
.bola-sm{{width:30px;height:30px;border-radius:50%;display:inline-flex;align-items:center;
  justify-content:center;font-weight:700;font-size:.72rem;
  background:var(--surface3);color:var(--texto);border:1px solid var(--border)}}
.bola-sm-dest{{background:var(--accent);color:#111;border-color:var(--accent)}}
.b-ult{{width:38px;height:38px;border-radius:50%;display:inline-flex;align-items:center;
  justify-content:center;font-weight:800;font-size:.8rem;
  background:var(--surface3);color:var(--texto);border:1px solid var(--border);margin:3px;transition:transform .12s}}
.b-ult:hover{{transform:scale(1.1)}}
.b-ult-jogo{{background:rgba(240,180,41,.2);border-color:var(--accent);color:var(--accent)}}
.inds{{display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:10px}}
.ind{{background:var(--surface2);border:1px solid var(--border);border-radius:10px;padding:16px;text-align:center}}
.ind-v{{font-size:1.7rem;font-weight:900;line-height:1;margin:5px 0 3px}}
.ind-l{{font-size:.68rem;color:var(--sub);text-transform:uppercase;letter-spacing:.5px}}
.ind-s{{font-size:.68rem;color:var(--sub);margin-top:3px;opacity:.7}}
.card-met{{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:20px 24px}}
.met-label{{font-size:.7rem;color:var(--sub);text-transform:uppercase;letter-spacing:1px}}
.met-valor{{font-size:2rem;font-weight:900;color:var(--accent);line-height:1.1}}
.met-sub{{font-size:.72rem;color:var(--sub)}}
.met-line{{display:flex;justify-content:space-between;font-size:.75rem;
  margin-top:8px;padding-top:8px;border-top:1px solid var(--border);color:var(--sub)}}
.met-line span{{color:var(--texto)}}
.bt-stat{{background:var(--surface2);border:1px solid var(--border);border-radius:10px;padding:18px;text-align:center}}
.bt-valor{{font-size:1.8rem;font-weight:900;line-height:1;margin:6px 0 3px}}
.bt-label{{font-size:.7rem;color:var(--sub);text-transform:uppercase;letter-spacing:.5px}}
.bt-sub{{font-size:.72rem;color:var(--sub);margin-top:3px}}
.conf-track{{height:10px;background:var(--surface3);border-radius:10px;overflow:hidden;margin:8px 0}}
.conf-fill{{height:100%;border-radius:10px}}
.prob-box{{background:linear-gradient(135deg,var(--surface2),#1a1a10);
  border:1px solid rgba(240,180,41,.3);border-radius:var(--radius);padding:22px}}
.prob-title{{font-size:.78rem;color:var(--sub);text-transform:uppercase;letter-spacing:1px;margin-bottom:8px}}
.prob-valor{{font-size:1.3rem;font-weight:900;color:var(--accent);margin-bottom:8px}}
.prob-desc{{font-size:.73rem;color:var(--sub);line-height:1.6}}
.legenda{{display:flex;gap:16px;flex-wrap:wrap;font-size:.76rem;color:var(--sub);margin-bottom:16px}}
.leg-item{{display:flex;align-items:center;gap:7px}}
.dot{{width:12px;height:12px;border-radius:50%;display:inline-block}}
.card-tab{{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);overflow:hidden}}
.tab-scroll{{overflow-x:auto}}
table{{width:100%;border-collapse:collapse;min-width:600px}}
thead th{{background:var(--surface2);color:var(--sub);padding:11px 14px;text-align:left;
  font-size:.68rem;text-transform:uppercase;letter-spacing:1px;
  border-bottom:1px solid var(--border);white-space:nowrap}}
tbody td{{padding:9px 14px;border-bottom:1px solid var(--border);
  font-size:.8rem;vertical-align:middle;white-space:nowrap}}
tbody tr:last-child td{{border-bottom:none}}
tbody tr:hover td{{background:var(--surface2)}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.bar-cell{{width:160px}}
.bar-fill{{height:7px;background:linear-gradient(90deg,var(--accent2),#2563eb);border-radius:4px}}
.atraso-alto{{color:var(--vermelho);font-weight:700}}
.tag{{display:inline-block;padding:3px 10px;border-radius:20px;font-size:.68rem;font-weight:700}}
.tag.quente  {{background:rgba(46,204,113,.12);color:#2ecc71;border:1px solid rgba(46,204,113,.2)}}
.tag.fria    {{background:rgba(224,85,85,.12);color:#e05555;border:1px solid rgba(224,85,85,.2)}}
.tag.atrasada{{background:rgba(240,180,41,.12);color:#f0b429;border:1px solid rgba(240,180,41,.2)}}
.tag.neutra  {{background:rgba(136,136,136,.08);color:#888;border:1px solid rgba(136,136,136,.15)}}
.card-g{{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:22px}}
.card-g h3{{font-size:.76rem;font-weight:700;color:var(--sub);margin-bottom:18px;
  text-transform:uppercase;letter-spacing:1px}}
.disclaimer{{background:rgba(224,85,85,.07);border:1px solid rgba(224,85,85,.2);
  border-radius:var(--radius);padding:16px 20px;font-size:.78rem;color:#aaa;line-height:1.7;margin-top:16px}}
footer{{text-align:center;padding:32px;font-size:.73rem;color:var(--sub);
  border-top:1px solid var(--border);margin-top:52px;line-height:1.9}}
@media(max-width:700px){{
  .grid-2,.grid-3,.grid-4,.grid-5{{grid-template-columns:1fr}}
  .bolas-grid{{gap:8px}}
  .b-neutra,.b-quente,.b-atrasada,.b-rep{{width:46px;height:46px;font-size:.88rem}}
  header{{padding:14px 16px}}
  .container{{padding:20px 12px}}
}}
</style>
</head>
<body>
<header>
  <div class="logo">
    <div class="logo-icon">🎲</div>
    <div><h1>LOTECDARK</h1><p>Análise + Backtesting · Lotofácil</p></div>
  </div>
  <div class="badges">
    <span class="badge d">Concurso #{ultimo['concurso']}</span>
    <span class="badge g">{total} sorteios</span>
    <span class="badge b">BT: {bt['pct_13_mais']}% com 13+</span>
    <span class="badge">Gerado em {gerado_em}</span>
  </div>
</header>
<div class="container">

  <div class="sec">Último Resultado — Concurso #{ultimo['concurso']} · {ultimo['data']}</div>
  <div class="card">
    <p style="font-size:.75rem;color:var(--sub);margin-bottom:12px">
      Dezenas em <strong style="color:var(--accent)">dourado</strong> repetem no jogo gerado.
    </p>
    <div style="display:flex;flex-wrap:wrap;gap:8px">{ultimo_bolas}</div>
  </div>

  <div class="sec">🎯 Jogo Recomendado — Concurso #{ultimo['concurso'] + 1}</div>
  <div class="legenda">
    <span class="leg-item"><span class="dot" style="background:linear-gradient(135deg,#2ecc71,#27ae60)"></span>Quente</span>
    <span class="leg-item"><span class="dot" style="background:linear-gradient(135deg,#f0b429,#e09000)"></span>Atrasada</span>
    <span class="leg-item"><span class="dot" style="background:linear-gradient(135deg,#4f8ef7,#2563eb)"></span>Repetida do último</span>
    <span class="leg-item"><span class="dot" style="background:#27272c;border:1px solid #3a3a40"></span>Neutra</span>
  </div>
  <div class="card-decisao">
    <div style="margin-bottom:28px">
      <div style="font-size:1.3rem;font-weight:900;color:var(--accent);margin-bottom:8px">Aposte nestes 15 números</div>
      <div style="font-size:.8rem;color:var(--sub);line-height:1.8">
        Selecionado por maior frequência de 13+ acertos no backtesting dos últimos {bt['janela']} concursos.<br>
        Soma: <strong style="color:var(--texto)">{jogo_soma}</strong> ·
        Pares: <strong style="color:var(--texto)">{jogo_pares}</strong> ·
        Repetidas: <strong style="color:var(--texto)">{jogo_rep}</strong> ·
        Score: <strong style="color:var(--accent)">{score:.2f}</strong>
      </div>
    </div>
    <div class="bolas-grid">{bolas_jogo}</div>
    <div class="inds" style="margin-bottom:24px">
      <div class="ind"><div class="ind-l">Soma</div><div class="ind-v" style="color:var(--accent)">{jogo_soma}</div><div class="ind-s">ideal 170–220</div></div>
      <div class="ind"><div class="ind-l">Pares</div><div class="ind-v" style="color:var(--accent2)">{jogo_pares}</div><div class="ind-s">média {metricas['pares']['media']:.1f}</div></div>
      <div class="ind"><div class="ind-l">Ímpares</div><div class="ind-v" style="color:var(--accent2)">{15-jogo_pares}</div><div class="ind-s">de 15</div></div>
      <div class="ind"><div class="ind-l">Repetidas</div><div class="ind-v" style="color:var(--verde)">{jogo_rep}</div><div class="ind-s">média {metricas['repetidas']['media']:.1f}</div></div>
      <div class="ind"><div class="ind-l">Média BT</div><div class="ind-v" style="color:var(--verde)">{bt['media_acertos']}</div><div class="ind-s">acertos/concurso</div></div>
      <div class="ind"><div class="ind-l">Score</div><div class="ind-v" style="color:var(--accent)">{score:.1f}</div><div class="ind-s">↓ menor = melhor</div></div>
    </div>
    <div class="grid-3">
      <div class="prob-box">
        <div class="prob-title">Prob. empírica combinada</div>
        <div class="prob-valor">{prob_jogo['prob_independente_pct']:.8f}%</div>
        <div class="prob-desc">Produto das probabilidades ajustadas de cada dezena.</div>
      </div>
      <div class="prob-box">
        <div class="prob-title">Prob. uniforme (teórica)</div>
        <div class="prob-valor">{prob_jogo['prob_uniforme_pct']:.6f}%</div>
        <div class="prob-desc">1 em {math.comb(25,15):,} combinações possíveis.</div>
      </div>
      <div class="prob-box">
        <div class="prob-title">Razão heurística vs. uniforme</div>
        <div class="prob-valor" style="color:var(--verde)">{razao_txt}</div>
        <div class="prob-desc">Superioridade do modelo sobre escolha aleatória uniforme.</div>
      </div>
    </div>
    <div class="disclaimer">
      ⚠️ <strong>Transparência:</strong> o backtesting mede desempenho histórico, não garante resultados futuros.
      A probabilidade real de acertar 15 números é sempre <strong>1 em 3.268.760</strong>.
    </div>
  </div>

  <div class="sec">📊 Backtesting — Desempenho nos Últimos {bt['janela']} Concursos</div>
  <div class="card-bt">
    <div style="margin-bottom:24px">
      <div style="font-size:1rem;font-weight:800;color:var(--verde);margin-bottom:6px">
        Resultado do Backtesting
      </div>
      <div style="font-size:.8rem;color:var(--sub);line-height:1.8">
        O jogo foi testado retroativamente contra os últimos {bt['janela']} sorteios reais.
        Cada linha abaixo mostra quantos números do jogo teriam acertado naquele concurso.
      </div>
    </div>
    <div class="grid-4" style="margin-bottom:24px">
      <div class="bt-stat">
        <div class="bt-label">Média de acertos</div>
        <div class="bt-valor" style="color:var(--verde)">{bt['media_acertos']}</div>
        <div class="bt-sub">por concurso</div>
      </div>
      <div class="bt-stat">
        <div class="bt-label">Máximo acertos</div>
        <div class="bt-valor" style="color:var(--accent)">{bt['max_acertos']}</div>
        <div class="bt-sub">melhor resultado</div>
      </div>
      <div class="bt-stat">
        <div class="bt-label">Com 13+ acertos</div>
        <div class="bt-valor" style="color:{bt_cor}">{bt['qt_13']}</div>
        <div class="bt-sub">{bt['pct_13_mais']}% dos concursos</div>
        <div class="conf-track"><div class="conf-fill" style="width:{min(100,bt['pct_13_mais']*3)}%;background:{bt_cor}"></div></div>
        <div style="font-size:.7rem;color:{bt_cor};font-weight:700">Nível {bt_nivel}</div>
      </div>
      <div class="bt-stat">
        <div class="bt-label">Com 12+ acertos</div>
        <div class="bt-valor" style="color:var(--accent2)">{bt['qt_12']}</div>
        <div class="bt-sub">{bt['pct_12_mais']}% dos concursos</div>
      </div>
      <div class="bt-stat">
        <div class="bt-label">Com 11+ acertos</div>
        <div class="bt-valor" style="color:var(--sub)">{bt['qt_11']}</div>
        <div class="bt-sub">{bt['pct_11_mais']}% dos concursos</div>
      </div>
      <div class="bt-stat">
        <div class="bt-label">Com 14+ acertos</div>
        <div class="bt-valor" style="color:var(--accent)">{bt['qt_14']}</div>
        <div class="bt-sub">{bt['pct_14_mais']}% dos concursos</div>
      </div>
      <div class="bt-stat">
        <div class="bt-label">Com 15 acertos</div>
        <div class="bt-valor" style="color:var(--verde)">{bt['qt_15']}</div>
        <div class="bt-sub">{bt['pct_15']}% dos concursos</div>
      </div>
      <div class="bt-stat">
        <div class="bt-label">Mínimo acertos</div>
        <div class="bt-valor" style="color:var(--vermelho)">{bt['min_acertos']}</div>
        <div class="bt-sub">pior resultado</div>
      </div>
    </div>

    <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:24px">
      <div class="card-g"><h3>Distribuição de acertos no backtesting</h3><canvas id="cDistBT"></canvas></div>
      <div class="card-g"><h3>Acertos por concurso (últimos 20)</h3><canvas id="cLineBT"></canvas></div>
    </div>

    <div class="card-tab"><div class="tab-scroll">
      <table>
        <thead><tr>
          <th style="text-align:right">Concurso</th>
          <th>Data</th>
          <th style="text-align:right">Acertos</th>
          <th>Visualização</th>
        </tr></thead>
        <tbody>{rows_bt}</tbody>
      </table>
    </div></div>
  </div>

  <div class="sec">🤖 Parecer Analítico — IA sobre Dados + Backtesting</div>
  <div class="card-llm">
    <div style="display:flex;align-items:center;gap:10px;margin-bottom:20px;flex-wrap:wrap">
      <span style="background:rgba(79,142,247,.15);border:1px solid rgba(79,142,247,.3);
        color:#4f8ef7;padding:4px 14px;border-radius:20px;font-size:.72rem;font-weight:700">
        GPT-4o · Análise + Backtesting
      </span>
      <span style="font-size:.72rem;color:var(--sub)">
        Baseado em {total} sorteios · BT: {bt['janela']} concursos · Concurso #{ultimo['concurso'] + 1}
      </span>
    </div>
    <div style="font-size:.88rem;line-height:1.9;color:var(--texto)">{parecer_html}</div>
  </div>

  <div class="sec">Estatísticas dos Números Escolhidos</div>
  <div class="card-tab"><div class="tab-scroll">
    <table>
      <thead><tr>
        <th>Nº</th><th style="text-align:right">Freq.</th><th style="text-align:right">Freq.%</th>
        <th style="text-align:right">Últ.50%</th><th style="text-align:right">Atraso</th>
        <th style="text-align:right">Intervalo</th><th style="text-align:right">Ciclo</th>
        <th style="text-align:right">Prob.ajust.</th><th>Tendência</th><th>Status</th>
        <th style="text-align:right">Repete</th>
      </tr></thead>
      <tbody>{rows_jogo}</tbody>
    </table>
  </div></div>

  <div class="sec">Análise Gráfica Completa</div>
  <div class="grid-2">
    <div class="card-g"><h3>Probabilidade ajustada por dezena</h3><canvas id="cProb"></canvas></div>
    <div class="card-g"><h3>Frequência histórica por dezena</h3><canvas id="cFreq"></canvas></div>
    <div class="card-g"><h3>Atraso atual por dezena</h3><canvas id="cAtraso"></canvas></div>
    <div class="card-g"><h3>Tendência (últimos 50 vs. histórico geral)</h3><canvas id="cTend"></canvas></div>
    <div class="card-g"><h3>Soma das dezenas — últimos 60 concursos</h3><canvas id="cSoma"></canvas></div>
    <div class="card-g"><h3>Pares × Ímpares — últimos 30 concursos</h3><canvas id="cPar"></canvas></div>
    <div class="card-g"><h3>Distribuição histórica das somas</h3><canvas id="cDistSoma"></canvas></div>
    <div class="card-g"><h3>Distribuição histórica de pares</h3><canvas id="cDistPar"></canvas></div>
    <div class="card-g"><h3>Distribuição histórica de repetidas</h3><canvas id="cDistRep"></canvas></div>
    <div class="card-g"><h3>Repetidas consecutivas — últimos 30</h3><canvas id="cRep"></canvas></div>
  </div>

  <div class="sec">Todas as Dezenas — Estatísticas Completas</div>
  <div class="card-tab"><div class="tab-scroll">
    <table>
      <thead><tr>
        <th>Dezena</th><th style="text-align:right">Freq.</th><th style="text-align:right">Freq.%</th>
        <th style="text-align:right">Últ.50%</th><th>Proporção</th>
        <th style="text-align:right">Atraso</th><th style="text-align:right">Seq.saída</th>
        <th style="text-align:right">Seq.falta</th><th style="text-align:right">Intervalo</th>
        <th style="text-align:right">Ciclo</th><th style="text-align:right">Prob.Laplace</th>
        <th style="text-align:right">Prob.ajust.</th><th>Tendência</th>
        <th style="text-align:right">No jogo</th>
      </tr></thead>
      <tbody>{rows_all}</tbody>
    </table>
  </div></div>

</div>
<footer>
  ⚠️ Análise heurística + backtesting — não garante acertos futuros. Jogue com responsabilidade.<br>
  A probabilidade real de ganhar na Lotofácil (15 acertos) é <strong>1 em 3.268.760</strong>.<br>
  Dados: API Caixa Econômica Federal · LotecDark · {gerado_em}
</footer>

<script>
Chart.defaults.color='#71717a';
Chart.defaults.borderColor='#2e2e35';
const dz={json.dumps(universo)};
const fv={json.dumps(freq_vals)};
const av={json.dumps(atraso_vals)};
const pv={json.dumps(prob_vals)};
const tv={json.dumps(tend_vals)};
const jg={json.dumps(jogo)};
const ls={json.dumps([s['concurso'] for s in hist_somas])};
const vs={json.dumps([s['soma'] for s in hist_somas])};
const lp={json.dumps([p['concurso'] for p in hist_pares])};
const vpa={json.dumps([p['pares'] for p in hist_pares])};
const vim={json.dumps([p['impares'] for p in hist_pares])};
const lr={json.dumps([r['concurso'] for r in hist_rep])};
const vr={json.dumps([r['rep'] for r in hist_rep])};
const dsl={json.dumps(dist_soma_labels)};
const dsv={json.dumps(dist_soma_vals)};
const dpl={json.dumps(dist_pares_labels)};
const dpv={json.dumps(dist_pares_vals)};
const drl={json.dumps(dist_rep_labels)};
const drv={json.dumps(dist_rep_vals)};
const dbl={json.dumps(dist_bt_labels)};
const dbv={json.dumps(dist_bt_vals)};
const btHist={json.dumps([a['acertos'] for a in bt['historico_bt']])};
const btLabels={json.dumps([str(a['concurso']) for a in bt['historico_bt']])};
const jogoSoma={jogo_soma};
const gold='#f0b429',blue='#4f8ef7',green='#2ecc71',red='#e05555',dim='#3a3a40';
const inJ=i=>jg.includes(dz[i]);
const gc={{x:{{grid:{{color:'#1f1f24'}}}},y:{{beginAtZero:true,grid:{{color:'#1f1f24'}}}}}};

new Chart('cDistBT',{{type:'bar',data:{{labels:dbl,datasets:[{{data:dbv,
  backgroundColor:dbl.map(v=>parseInt(v)>=13?green:parseInt(v)>=11?gold:dim),borderRadius:4}}]}},
  options:{{plugins:{{legend:{{display:false}}}},scales:gc}}}});

new Chart('cLineBT',{{type:'line',data:{{labels:btLabels,datasets:[{{data:btHist,
  borderColor:green,backgroundColor:'rgba(46,204,113,.08)',fill:true,tension:.3,pointRadius:4,
  pointBackgroundColor:btHist.map(v=>v>=13?green:v>=11?gold:dim)}},
  {{data:Array(btHist.length).fill(13),borderColor:green,borderDash:[4,4],pointRadius:0,label:'Meta 13'}}
]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12}}}}}},
  scales:{{x:{{ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},
    y:{{min:8,max:15,grid:{{color:'#1f1f24'}}}}}}}}}}}});

new Chart('cProb',{{type:'bar',data:{{labels:dz,datasets:[{{data:pv,
  backgroundColor:pv.map((_,i)=>inJ(i)?gold:dim),borderRadius:4}}]}},
  options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#1f1f24'}}}},
    y:{{beginAtZero:true,grid:{{color:'#1f1f24'}},ticks:{{callback:v=>v+'%'}}}}}}}}}}}});
new Chart('cFreq',{{type:'bar',data:{{labels:dz,datasets:[{{data:fv,backgroundColor:fv.map((_,i)=>inJ(i)?green:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gc}}}});
new Chart('cAtraso',{{type:'bar',data:{{labels:dz,datasets:[{{data:av,backgroundColor:av.map((v,i)=>inJ(i)?gold:v>=10?red:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gc}}}});
new Chart('cTend',{{type:'bar',data:{{labels:dz,datasets:[{{data:tv,backgroundColor:tv.map(v=>v>0?'rgba(46,204,113,.7)':'rgba(224,85,85,.7)'),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#1f1f24'}}}},y:{{grid:{{color:'#1f1f24'}},ticks:{{callback:v=>v+'%'}}}}}}}}}}}});
new Chart('cSoma',{{type:'line',data:{{labels:ls,datasets:[{{data:vs,borderColor:gold,backgroundColor:'rgba(240,180,41,.06)',fill:true,tension:.3,pointRadius:2,label:'Soma'}},{{data:Array(vs.length).fill(170),borderColor:green,borderDash:[4,4],pointRadius:0,label:'Min'}},{{data:Array(vs.length).fill(220),borderColor:red,borderDash:[4,4],pointRadius:0,label:'Max'}},{{data:Array(vs.length).fill(jogoSoma),borderColor:gold,borderDash:[2,2],pointRadius:0,label:'Este jogo'}}]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12,padding:16}}}}}},scales:{{x:{{ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},y:{{min:150,max:240,grid:{{color:'#1f1f24'}}}}}}}}}}}});
new Chart('cPar',{{type:'bar',data:{{labels:lp,datasets:[{{label:'Pares',data:vpa,backgroundColor:blue,borderRadius:4}},{{label:'Ímpares',data:vim,backgroundColor:green,borderRadius:4}}]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12,padding:16}}}}}},scales:{{x:{{stacked:true,ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},y:{{stacked:true,beginAtZero:true,grid:{{color:'#1f1f24'}}}}}}}}}}}});
new Chart('cDistSoma',{{type:'bar',data:{{labels:dsl,datasets:[{{data:dsv,backgroundColor:dsl.map(v=>v==jogoSoma?gold:parseInt(v)>=170&&parseInt(v)<=220?'rgba(79,142,247,.5)':'rgba(224,85,85,.4)'),borderRadius:3}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{ticks:{{maxTicksLimit:20}},grid:{{color:'#1f1f24'}}}},y:{{beginAtZero:true,grid:{{color:'#1f1f24'}}}}}}}}}}}});
new Chart('cDistPar',{{type:'bar',data:{{labels:dpl,datasets:[{{data:dpv,backgroundColor:dpl.map(v=>parseInt(v)>=6&&parseInt(v)<=9?blue:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gc}}}});
new Chart('cDistRep',{{type:'bar',data:{{labels:drl,datasets:[{{data:drv,backgroundColor:drl.map(v=>parseInt(v)>=8&&parseInt(v)<=10?green:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gc}}}});
new Chart('cRep',{{type:'line',data:{{labels:lr,datasets:[{{data:vr,borderColor:green,backgroundColor:'rgba(46,204,113,.06)',fill:true,tension:.3,pointRadius:3}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},y:{{min:4,max:14,grid:{{color:'#1f1f24'}}}}}}}}}}}});
</script>
</body>
</html>"""

# ─────────────────────────────────────────────────────────────
# 7. MAIN
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 60)
    print("   LotecDark — Análise + Backtesting Lotofácil")
    print("=" * 60)

    print("\n[1/6] Carregando / atualizando histórico...")
    historico = carregar_ou_atualizar_historico()

    print("[2/6] Calculando estatísticas por dezena...")
    stats = calcular_estatisticas_completas(historico)

    print("[3/6] Calculando métricas globais...")
    metricas = calcular_metricas_historico(historico)
    print(f"      #{historico[0]['concurso']} → #{historico[-1]['concurso']} ({metricas['total']} sorteios)")

    print("[4/6] Gerando jogo com backtesting (meta: maior 13+ em 50 concursos)...")
    jogo, score, bt, candidatos = gerar_jogo_com_backtesting(
        historico, stats, metricas, FiltroLotofacil(),
        janela_bt=50,
        meta_media_acertos=11.5,
    )
    prob_jogo = calcular_prob_jogo(jogo, stats)
    print(f"      Jogo  : {' · '.join(f'{n:02d}' for n in jogo)}")
    print(f"      Score : {score:.2f} | Candidatos avaliados: {candidatos}")
    print(f"      BT média acertos : {bt['media_acertos']}")
    print(f"      BT 13+ acertos   : {bt['qt_13']}x em {bt['janela']} concursos ({bt['pct_13_mais']}%)")
    print(f"      BT 12+ acertos   : {bt['qt_12']}x ({bt['pct_12_mais']}%)")
    print(f"      BT máximo        : {bt['max_acertos']} acertos")

    print("[5/6] Consultando LLM para parecer analítico...")
    parecer_html = gerar_parecer_llm(jogo, stats, metricas, historico, score, prob_jogo, bt)

    print("[6/6] Gerando index.html...")
    html = gerar_html(historico, stats, metricas, jogo, score, prob_jogo, bt, parecer_html)
    Path("index.html").write_text(html, encoding="utf-8")

    print("\n✅ Pronto!")
    print(f"   Dezenas : {jogo}")
    print(f"   13+ acertos em {bt['pct_13_mais']}% dos últimos {bt['janela']} concursos históricos")
    print("\n   Suba o index.html em Netlify ou GitHub Pages.")
