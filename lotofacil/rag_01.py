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
# 3. SCORES DE TEMPERATURA (QUENTE/FRIA) — HISTÓRICO COMPLETO
# ─────────────────────────────────────────────────────────────

def calcular_scores_temperatura(stats, historico):
    """
    Calcula o score de temperatura de cada dezena
    usando TODO o histórico desde o concurso #1.

    Score = 60% frequência relativa vs média
          + 20% tendência recente
          + 20% ciclo (aparece mais ou menos que o esperado)

    Positivo = quente | Negativo = fria
    """
    total    = len(historico)
    universo = list(range(1, 26))

    freq_media = sum(stats[d]["freq_rel"] for d in universo) / 25

    scores = {}
    for d in universo:
        s = stats[d]

        comp_freq  = (s["freq_rel"] - freq_media) / max(freq_media, 0.001)
        comp_tend  = s["tendencia_delta"] / 10.0
        apare_esp  = total / s["ciclo_esperado"] if s["ciclo_esperado"] > 0 else 0
        comp_ciclo = (s["freq_abs"] - apare_esp) / max(apare_esp, 1)

        scores[d] = round(
            0.60 * comp_freq
            + 0.20 * comp_tend
            + 0.20 * comp_ciclo,
            6
        )

    score_max = max(scores.values())
    score_min = min(scores.values())
    amp       = max(score_max - score_min, 0.001)

    scores_norm = {
        d: round((scores[d] - score_min) / amp * 100, 1)
        for d in universo
    }

    quentes = sorted(
        [d for d in universo if scores[d] > 0],
        key=lambda d: -scores[d]
    )
    frias = sorted(
        [d for d in universo if scores[d] <= 0],
        key=lambda d: scores[d]
    )

    return {
        "scores":       scores,
        "scores_norm":  scores_norm,
        "quentes":      quentes,
        "frias":        frias,
        "freq_media":   round(freq_media, 2),
        "total_quentes": len(quentes),
        "total_frias":   len(frias),
    }

# ─────────────────────────────────────────────────────────────
# 4. RAG — BASE DE CONHECIMENTO
# ─────────────────────────────────────────────────────────────

def construir_base_rag(historico, stats, metricas, temperatura):
    total    = len(historico)
    universo = list(range(1, 26))
    ultimo   = historico[-1]
    soma_ult  = sum(ultimo["dezenas"])
    pares_ult = sum(1 for n in ultimo["dezenas"] if n % 2 == 0)

    somas = [sum(h["dezenas"]) for h in historico]
    dist_soma  = Counter(somas)
    dist_pares = Counter(
        sum(1 for n in h["dezenas"] if n % 2 == 0) for h in historico
    )
    repetidas_list = [
        len(set(historico[i]["dezenas"]) & set(historico[i-1]["dezenas"]))
        for i in range(1, total)
    ]
    dist_rep = Counter(repetidas_list)

    # Concursos similares ao último
    similares = []
    for h in historico[:-1]:
        s = sum(h["dezenas"])
        p = sum(1 for n in h["dezenas"] if n % 2 == 0)
        if abs(s - soma_ult) <= 10 and abs(p - pares_ult) <= 1:
            similares.append(h)

    # O que veio depois dos similares
    proximos_apos = []
    for h in similares[-20:]:
        idx = next((i for i, x in enumerate(historico) if x["concurso"] == h["concurso"]), None)
        if idx is not None and idx + 1 < total:
            prox = historico[idx + 1]
            proximos_apos.append({
                "apos_concurso": h["concurso"],
                "concurso":      prox["concurso"],
                "dezenas":       prox["dezenas"],
                "soma":          sum(prox["dezenas"]),
                "pares":         sum(1 for n in prox["dezenas"] if n % 2 == 0),
            })

    freq_apos = Counter()
    for p in proximos_apos:
        for d in p["dezenas"]:
            freq_apos[d] += 1

    freq_apos_norm = {
        d: round(freq_apos.get(d, 0) / max(len(proximos_apos), 1) * 100, 1)
        for d in universo
    }

    pares_consec = []
    for h in historico[-100:]:
        s = sorted(h["dezenas"])
        c = sum(1 for i in range(len(s)-1) if s[i+1] - s[i] == 1)
        pares_consec.append(c)
    media_consec = round(sum(pares_consec) / len(pares_consec), 1)

    quadrantes = {
        "01-05": list(range(1, 6)),
        "06-10": list(range(6, 11)),
        "11-15": list(range(11, 16)),
        "16-20": list(range(16, 21)),
        "21-25": list(range(21, 26)),
    }
    dist_quad = {}
    for nome, dezs in quadrantes.items():
        counts = [sum(1 for d in h["dezenas"] if d in dezs) for h in historico[-100:]]
        dist_quad[nome] = round(sum(counts) / len(counts), 2)

    return {
        "total_concursos":         total,
        "primeiro_concurso":       historico[0]["concurso"],
        "ultimo_concurso":         ultimo["concurso"],
        "proximo_concurso":        ultimo["concurso"] + 1,
        "ultimo_resultado":        ultimo["dezenas"],
        "ultimo_soma":             soma_ult,
        "ultimo_pares":            pares_ult,
        "soma_mais_comum":         dist_soma.most_common(5),
        "pares_mais_comum":        dist_pares.most_common(5),
        "rep_mais_comum":          dist_rep.most_common(5),
        "similares_encontrados":   len(similares),
        "proximos_apos_similares": proximos_apos[-10:],
        "freq_apos_similares":     freq_apos_norm,
        "quentes_historico":       temperatura["quentes"],
        "frias_historico":         temperatura["frias"],
        "scores_quente":           temperatura["scores"],
        "scores_norm":             temperatura["scores_norm"],
        "freq_media_global":       temperatura["freq_media"],
        "total_quentes":           temperatura["total_quentes"],
        "total_frias":             temperatura["total_frias"],
        "media_consecutivos":      media_consec,
        "dist_quadrantes":         dist_quad,
    }

# ─────────────────────────────────────────────────────────────
# 5. PROJEÇÃO DE ACERTOS
# ─────────────────────────────────────────────────────────────

def calcular_projecao_acertos(jogo, historico, rag):
    jogo_set = set(jogo)
    total    = len(historico)

    acertos_full = [
        len(jogo_set & set(c["dezenas"])) for c in historico
    ]

    proximos  = rag["proximos_apos_similares"]
    acertos_sim = [
        len(jogo_set & set(p["dezenas"])) for p in proximos
    ]

    def pct(lista, minimo):
        if not lista:
            return 0.0
        return round(sum(1 for a in lista if a >= minimo) / len(lista) * 100, 2)

    def pct_pond(minimo):
        p_full = pct(acertos_full, minimo) / 100
        p_sim  = pct(acertos_sim,  minimo) / 100 if acertos_sim else p_full
        return round((0.60 * p_full + 0.40 * p_sim) * 100, 2)

    dist_full = Counter(acertos_full)

    return {
        "proximo_concurso": rag["proximo_concurso"],
        "base_full":        total,
        "base_similares":   len(acertos_sim),
        "full_pct_11":      pct(acertos_full, 11),
        "full_pct_12":      pct(acertos_full, 12),
        "full_pct_13":      pct(acertos_full, 13),
        "full_pct_14":      pct(acertos_full, 14),
        "full_pct_15":      pct(acertos_full, 15),
        "full_media":       round(sum(acertos_full) / total, 2),
        "full_max":         max(acertos_full),
        "sim_pct_13":       pct(acertos_sim, 13),
        "sim_pct_12":       pct(acertos_sim, 12),
        "sim_media":        round(sum(acertos_sim) / len(acertos_sim), 2) if acertos_sim else 0,
        "proj_pct_11":      pct_pond(11),
        "proj_pct_12":      pct_pond(12),
        "proj_pct_13":      pct_pond(13),
        "proj_pct_14":      pct_pond(14),
        "proj_pct_15":      pct_pond(15),
        "historico_bt": [
            {
                "concurso": historico[i]["concurso"],
                "data":     historico[i]["data"],
                "acertos":  acertos_full[i],
            }
            for i in range(max(0, total - 20), total)
        ],
        "dist_full": {str(k): v for k, v in sorted(dist_full.items())},
    }

# ─────────────────────────────────────────────────────────────
# 6. GERAÇÃO DO JOGO
# ─────────────────────────────────────────────────────────────

def calcular_peso(dezena, stats, rag):
    s            = stats[dezena]
    freq_norm    = s["freq_rel"] / 100
    atraso_norm  = min(1.0, s["atraso"] / 30)
    prob_norm    = s["prob_ajustada"] / 100
    freq_apos    = rag["freq_apos_similares"].get(dezena, 0) / 100
    tend_bonus   = 0.10 if s["tendencia"] == "subindo" else 0.0
    atraso_bonus = 0.15 if s["atraso"] > 15 else 0.0
    quente_bonus = 0.08 if dezena in rag["quentes_historico"] else 0.0
    score_bonus  = max(0, rag["scores_quente"].get(dezena, 0)) * 0.05
    return (
        0.30 * freq_norm
        + 0.25 * prob_norm
        + 0.20 * atraso_norm
        + 0.15 * freq_apos
        + tend_bonus + atraso_bonus + quente_bonus + score_bonus
    )

def gerar_jogo_rag(
    historico, stats, metricas, rag, filtro,
    janela_bt=50,
    max_tentativas=600_000,
):
    universo   = list(range(1, 26))
    pesos      = [calcular_peso(d, stats, rag) for d in universo]
    ultimo_set = set(historico[-1]["dezenas"])

    melhor_score = float("inf")
    melhor_jogo  = None
    melhor_qt13  = 0
    melhor_media = 0.0
    candidatos   = 0

    for _ in range(max_tentativas):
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

        jogo_set   = set(jogo)
        acertos_bt = [
            len(jogo_set & set(c["dezenas"]))
            for c in historico[-janela_bt:]
        ]
        media_bt = sum(acertos_bt) / len(acertos_bt)
        qt13_bt  = sum(1 for a in acertos_bt if a >= 13)

        score = (
            abs(soma  - metricas["soma"]["media"])
            + abs(pares - metricas["pares"]["media"]) * 4.0
            + abs(rep   - metricas["repetidas"]["media"]) * 3.0
        )

        candidatos += 1

        melhor = False
        if melhor_jogo is None:                                         melhor = True
        elif qt13_bt > melhor_qt13:                                     melhor = True
        elif qt13_bt == melhor_qt13 and media_bt > melhor_media:        melhor = True
        elif qt13_bt == melhor_qt13 and media_bt == melhor_media and score < melhor_score: melhor = True

        if melhor:
            melhor_jogo  = jogo
            melhor_score = score
            melhor_media = media_bt
            melhor_qt13  = qt13_bt

        if qt13_bt >= 8 and media_bt >= 11.5 and candidatos >= 500:
            break

    if melhor_jogo is None:
        raise RuntimeError("Nenhum jogo encontrado. Amplie os filtros.")

    return melhor_jogo, melhor_score, candidatos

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
# 7. PARECER LLM COM RAG COMPLETO
# ─────────────────────────────────────────────────────────────

def gerar_parecer_llm_rag(jogo, stats, metricas, historico, score, prob_jogo, projecao, rag):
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

    similares_txt = ""
    for p in rag["proximos_apos_similares"][-5:]:
        similares_txt += (
            f"  Após #{p['apos_concurso']} → "
            f"#{p['concurso']}: {p['dezenas']} "
            f"(soma={p['soma']}, pares={p['pares']})\n"
        )

    top_apos = sorted(
        rag["freq_apos_similares"].items(), key=lambda x: -x[1]
    )[:8]
    top_apos_txt = ", ".join(f"{d:02d}({v}%)" for d, v in top_apos)

    top5_quentes = rag["quentes_historico"][:5]
    top5_frias   = rag["frias_historico"][:5]
    scores_jogo  = {n: round(rag["scores_norm"].get(n, 0), 1) for n in jogo}

    linhas_jogo = []
    for n in jogo:
        s = stats[n]
        linhas_jogo.append(
            f"  {n:02d}: freq={s['freq_rel']}% | recente={s['freq_recente']}% | "
            f"atraso={s['atraso']} | tendencia={s['tendencia']} | "
            f"prob={s['prob_ajustada']}% | "
            f"freq_apos_sim={rag['freq_apos_similares'].get(n,0)}% | "
            f"score_temp={rag['scores_norm'].get(n,0)}"
        )

    prompt = f"""Você é um sistema especializado em análise estatística de loterias usando RAG
(Retrieval-Augmented Generation). Você tem acesso ao histórico COMPLETO da Lotofácil
desde o concurso #1 até o #{ultimo['concurso']}, totalizando {total} sorteios.

═══ CONHECIMENTO RECUPERADO (RAG) ═══

[HISTÓRICO COMPLETO — {total} CONCURSOS]
Período: concurso #1 ao #{ultimo['concurso']}
Próximo concurso alvo: #{projecao['proximo_concurso']}
Soma: média={metricas['soma']['media']} | ±{metricas['soma']['desvpad']} | mediana={metricas['soma']['mediana']:.0f}
Pares: média={metricas['pares']['media']} | ±{metricas['pares']['desvpad']}
Repetidas: média={metricas['repetidas']['media']} | ±{metricas['repetidas']['desvpad']}
Somas mais frequentes: {rag['soma_mais_comum'][:3]}
Pares mais frequentes: {rag['pares_mais_comum'][:3]}
Média de consecutivos: {rag['media_consecutivos']}
Distribuição por faixa: {rag['dist_quadrantes']}

[ANÁLISE DE TEMPERATURA — HISTÓRICO COMPLETO]
Frequência média global: {rag['freq_media_global']}%
Total dezenas QUENTES (score > 0): {rag['total_quentes']} dezenas
Total dezenas FRIAS (score <= 0): {rag['total_frias']} dezenas
Top 5 mais quentes: {top5_quentes}
Top 5 mais frias: {top5_frias}
Score de temperatura do jogo (0-100): {scores_jogo}

[CONCURSOS SIMILARES AO #{ultimo['concurso']}]
Similares encontrados: {rag['similares_encontrados']}
Último resultado: {ultimo['dezenas']} (soma={rag['ultimo_soma']}, pares={rag['ultimo_pares']})
O que saiu APÓS concursos similares:
{similares_txt}
Dezenas mais frequentes após similares: {top_apos_txt}

═══ JOGO GERADO PARA #{projecao['proximo_concurso']} ═══
Dezenas: {jogo}
Soma={jogo_soma} | Pares={jogo_pares} | Repetidas={jogo_rep} | Score={score:.2f}

Detalhes de cada dezena:
{chr(10).join(linhas_jogo)}

═══ PROJEÇÃO PARA #{projecao['proximo_concurso']} ═══
Base: {projecao['base_full']} concursos + {projecao['base_similares']} similares

Projeção ponderada (60% histórico + 40% similares):
  11+: {projecao['proj_pct_11']}% | 12+: {projecao['proj_pct_12']}%
  13+: {projecao['proj_pct_13']}% | 14+: {projecao['proj_pct_14']}%
  15:  {projecao['proj_pct_15']}%
Média histórica: {projecao['full_media']} acertos | Máximo: {projecao['full_max']}

═══ INSTRUÇÕES ═══
Escreva exatamente 5 parágrafos separados por linha em branco:

1. CONTEXTO RAG: histórico completo de {total} concursos, análise de temperatura
   (quentes/frias desde o #1), padrões dos similares ao #{ultimo['concurso']}.

2. PROJEÇÃO #{projecao['proximo_concurso']}: interprete as % de acerto projetadas.
   Compare histórico completo vs similares. Seja específico.

3. ANÁLISE DE TEMPERATURA: comente o score de temperatura das dezenas do jogo,
   destacando as mais quentes e explicando por que foram incluídas.

4. PONTOS DE ATENÇÃO: limitações do RAG para loterias, o que os dados não preveem.

5. AVALIAÇÃO FINAL: grau de confiança (alto/médio/baixo) com justificativa.
   Aviso de responsabilidade. NUNCA afirme que o jogo vai ganhar."""

    try:
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Você é um sistema de análise estatística de loterias com RAG. "
                        "Recebe dados recuperados do histórico completo da Lotofácil "
                        "incluindo análise de temperatura desde o concurso #1. "
                        "Seja técnico, preciso e honesto sobre as limitações."
                    )
                },
                {"role": "user", "content": prompt}
            ],
            temperature=0.3,
            max_tokens=1200,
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
        f"⚠️ Parecer RAG indisponível — {motivo}</div>"
    )

# ─────────────────────────────────────────────────────────────
# 8. HTML
# ─────────────────────────────────────────────────────────────

def status_dezena(d, stats, rag):
    s = stats[d]
    score = rag["scores_quente"].get(d, 0)
    if s["atraso"] >= 15:   return "atrasada"
    if score > 0.05:        return "quente"
    if score < -0.05:       return "fria"
    return "neutra"

def classe_bola(d, stats, ultimo_set, rag):
    st = status_dezena(d, stats, rag)
    if st == "atrasada": return "b-atrasada"
    if st == "quente":   return "b-quente"
    if d in ultimo_set:  return "b-rep"
    return "b-neutra"

def gerar_html(historico, stats, metricas, jogo, score, prob_jogo, projecao, rag, parecer_html=""):
    ultimo     = historico[-1]
    ultimo_set = set(ultimo["dezenas"])
    gerado_em  = datetime.now().strftime("%d/%m/%Y às %H:%M")
    total      = metricas["total"]
    universo   = list(range(1, 26))
    proximo    = rag["proximo_concurso"]

    freq_vals      = [stats[d]["freq_abs"]                       for d in universo]
    atraso_vals    = [stats[d]["atraso"]                          for d in universo]
    prob_vals      = [stats[d]["prob_ajustada"]                   for d in universo]
    tend_vals      = [stats[d]["tendencia_delta"]                 for d in universo]
    freq_apos_vals = [rag["freq_apos_similares"].get(d, 0)        for d in universo]
    temp_vals      = [rag["scores_norm"].get(d, 0)                for d in universo]

    hist_somas = metricas["historico_somas"]
    hist_pares = metricas["historico_pares"]

    dist_soma_labels  = list(metricas["soma"]["dist"].keys())
    dist_soma_vals    = list(metricas["soma"]["dist"].values())
    dist_pares_labels = list(metricas["pares"]["dist"].keys())
    dist_pares_vals   = list(metricas["pares"]["dist"].values())
    dist_bt_labels    = list(projecao["dist_full"].keys())
    dist_bt_vals      = list(projecao["dist_full"].values())

    jogo_soma  = sum(jogo)
    jogo_pares = sum(1 for n in jogo if n % 2 == 0)
    jogo_rep   = len(set(jogo) & ultimo_set)
    razao      = prob_jogo["razao_vs_uniforme"]
    razao_txt  = f"{razao:.1f}x" if razao >= 1 else f"1/{1/razao:.0f}x"

    d_mais_freq  = max(universo, key=lambda d: stats[d]["freq_abs"])
    d_mais_atras = max(universo, key=lambda d: stats[d]["atraso"])
    d_mais_quente = rag["quentes_historico"][0] if rag["quentes_historico"] else 1
    d_mais_fria   = rag["frias_historico"][0]   if rag["frias_historico"]   else 25

    def cor_proj(pct):
        if pct >= 20: return "#2ecc71"
        if pct >= 10: return "#f0b429"
        return "#e05555"

    def cor_temp(d):
        sc = rag["scores_quente"].get(d, 0)
        if sc > 0.05:  return "#2ecc71"
        if sc < -0.05: return "#e05555"
        return "#888"

    # Bolas do jogo
    bolas_jogo = ""
    for n in jogo:
        cls = classe_bola(n, stats, ultimo_set, rag)
        st  = status_dezena(n, stats, rag)
        sc  = rag["scores_norm"].get(n, 0)
        bolas_jogo += (
            f'<div class="bola-wrap">'
            f'<span class="{cls}">{n:02d}</span>'
            f'<span class="bola-tag">{st}</span>'
            f'<span class="bola-prob">{stats[n]["prob_ajustada"]}%</span>'
            f'<span class="bola-temp" style="color:{cor_temp(n)}">🌡{sc}</span>'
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
        st = status_dezena(n, stats, rag)
        sc = rag["scores_norm"].get(n, 0)
        rows_jogo += f"""
        <tr>
          <td><span class="bola-sm bola-sm-dest">{n:02d}</span></td>
          <td class="num">{s['freq_abs']}</td>
          <td class="num">{s['freq_rel']}%</td>
          <td class="num">{s['freq_recente']}%</td>
          <td class="num">{rag['freq_apos_similares'].get(n,0)}%</td>
          <td class="num">{s['atraso']}</td>
          <td class="num">{s['ciclo_esperado']}</td>
          <td class="num"><strong style="color:var(--accent)">{s['prob_ajustada']}%</strong></td>
          <td class="num"><strong style="color:{cor_temp(n)}">{sc}</strong></td>
          <td><span style="color:{t_color[s['tendencia']]};font-weight:700">{t_icon[s['tendencia']]} {s['tendencia']}</span></td>
          <td>{tag_map[st]}</td>
          <td class="num">{'✔' if n in ultimo_set else '—'}</td>
        </tr>"""

    # Tabela temperatura — todas as dezenas
    rows_temp = ""
    for d in sorted(universo, key=lambda x: -rag["scores_norm"].get(x, 0)):
        s      = stats[d]
        sc     = rag["scores_norm"].get(d, 0)
        sc_raw = rag["scores_quente"].get(d, 0)
        st     = status_dezena(d, stats, rag)
        dest   = "bola-sm-dest" if d in jogo else ""
        bar_w  = int(sc / 100 * 160)
        rows_temp += f"""
        <tr>
          <td><span class="bola-sm {dest}">{d:02d}</span></td>
          <td class="num">{s['freq_abs']}</td>
          <td class="num">{s['freq_rel']}%</td>
          <td class="num">{s['freq_recente']}%</td>
          <td class="num">{s['atraso']}</td>
          <td class="num">{s['tendencia_delta']:+.2f}%</td>
          <td><div class="bar-cell"><div class="bar-fill" style="width:{bar_w}px;background:{'#2ecc71' if sc_raw>0 else '#e05555'}"></div></div></td>
          <td class="num"><strong style="color:{cor_temp(d)}">{sc}</strong></td>
          <td>{tag_map[st]}</td>
          <td class="num"><strong style="color:var(--accent)">{s['prob_ajustada']}%</strong></td>
          <td class="num" style="color:var(--verde)">{'✔' if d in jogo else ''}</td>
        </tr>"""

    # Backtesting
    rows_bt = ""
    for entry in reversed(projecao["historico_bt"]):
        a     = entry["acertos"]
        cor   = "#2ecc71" if a >= 13 else "#f0b429" if a >= 11 else "#71717a"
        icone = "🏆" if a >= 13 else "✔" if a >= 11 else ""
        rows_bt += f"""
        <tr>
          <td class="num">{entry['concurso']}</td>
          <td>{entry['data']}</td>
          <td class="num"><strong style="color:{cor};font-size:1rem">{a} {icone}</strong></td>
          <td><div style="display:flex;gap:3px">
            {"".join(f'<span style="width:14px;height:14px;border-radius:3px;background:{"#2ecc71" if i<a else "#2e2e35"};display:inline-block"></span>' for i in range(15))}
          </div></td>
        </tr>"""

    # Similares
    rows_sim = ""
    for p in reversed(rag["proximos_apos_similares"][-10:]):
        rows_sim += f"""
        <tr>
          <td class="num">#{p['apos_concurso']}</td>
          <td class="num">#{p['concurso']}</td>
          <td>{' '.join(f'{d:02d}' for d in p['dezenas'])}</td>
          <td class="num">{p['soma']}</td>
          <td class="num">{p['pares']}</td>
        </tr>"""

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>LotecDark — RAG + Temperatura + Projeção #{proximo}</title>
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
.badge.r{{border-color:rgba(240,180,41,.6);color:var(--accent);font-weight:800}}
.container{{max-width:1400px;margin:0 auto;padding:32px 20px}}
.sec{{font-size:.82rem;font-weight:800;color:var(--accent);text-transform:uppercase;
  letter-spacing:2px;margin:44px 0 18px;display:flex;align-items:center;gap:10px}}
.sec::before{{content:'';width:4px;height:18px;
  background:linear-gradient(180deg,var(--accent),transparent);border-radius:2px;display:inline-block}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:22px 26px}}
.card-decisao{{background:linear-gradient(135deg,var(--surface) 0%,#1c1c10 100%);
  border:2px solid rgba(240,180,41,.5);border-radius:16px;padding:32px;
  box-shadow:0 0 40px rgba(240,180,41,.08)}}
.card-proj{{background:linear-gradient(135deg,#0d1a0d,var(--surface));
  border:2px solid rgba(46,204,113,.5);border-radius:16px;padding:28px}}
.card-temp{{background:linear-gradient(135deg,#1a0d0d,var(--surface));
  border:2px solid rgba(240,180,41,.4);border-radius:16px;padding:28px}}
.card-rag{{background:linear-gradient(135deg,#0d0d1a,var(--surface));
  border:2px solid rgba(79,142,247,.4);border-radius:16px;padding:28px}}
.card-llm{{background:linear-gradient(135deg,var(--surface),#131320);
  border:1px solid rgba(79,142,247,.3);border-radius:var(--radius);padding:26px}}
.grid-2{{display:grid;grid-template-columns:repeat(auto-fill,minmax(480px,1fr));gap:16px}}
.grid-3{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}}
.grid-4{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px}}
.grid-5{{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:12px}}
.proj-item{{background:var(--surface2);border:1px solid var(--border);border-radius:12px;padding:20px;text-align:center}}
.proj-valor{{font-size:2.2rem;font-weight:900;line-height:1;margin:8px 0 4px}}
.proj-label{{font-size:.72rem;color:var(--sub);text-transform:uppercase;letter-spacing:1px}}
.proj-sub{{font-size:.75rem;color:var(--sub);margin-top:4px}}
.proj-bar{{height:8px;background:var(--surface3);border-radius:8px;overflow:hidden;margin-top:10px}}
.proj-fill{{height:100%;border-radius:8px}}
.bolas-grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:14px;margin-bottom:28px}}
.bola-wrap{{display:flex;flex-direction:column;align-items:center;gap:4px}}
.b-neutra,.b-quente,.b-atrasada,.b-rep{{width:56px;height:56px;border-radius:50%;
  display:flex;align-items:center;justify-content:center;
  font-weight:900;font-size:1.05rem;cursor:default;transition:transform .15s}}
.b-neutra  {{background:#27272c;color:var(--texto);border:1px solid #3a3a40}}
.b-quente  {{background:linear-gradient(135deg,#2ecc71,#27ae60);color:#fff;box-shadow:0 4px 14px rgba(46,204,113,.4)}}
.b-atrasada{{background:linear-gradient(135deg,#f0b429,#e09000);color:#111;box-shadow:0 4px 14px rgba(240,180,41,.4)}}
.b-rep     {{background:linear-gradient(135deg,#4f8ef7,#2563eb);color:#fff;box-shadow:0 4px 14px rgba(79,142,247,.4)}}
.b-neutra:hover,.b-quente:hover,.b-atrasada:hover,.b-rep:hover{{transform:scale(1.1)}}
.bola-tag  {{font-size:.6rem;color:var(--sub);text-transform:capitalize}}
.bola-prob {{font-size:.68rem;color:var(--accent);font-weight:700}}
.bola-temp {{font-size:.65rem;font-weight:700}}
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
.bar-fill{{height:7px;border-radius:4px}}
.atraso-alto{{color:var(--vermelho);font-weight:700}}
.tag{{display:inline-block;padding:3px 10px;border-radius:20px;font-size:.68rem;font-weight:700}}
.tag.quente  {{background:rgba(46,204,113,.12);color:#2ecc71;border:1px solid rgba(46,204,113,.2)}}
.tag.fria    {{background:rgba(224,85,85,.12);color:#e05555;border:1px solid rgba(224,85,85,.2)}}
.tag.atrasada{{background:rgba(240,180,41,.12);color:#f0b429;border:1px solid rgba(240,180,41,.2)}}
.tag.neutra  {{background:rgba(136,136,136,.08);color:#888;border:1px solid rgba(136,136,136,.15)}}
.card-g{{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:22px}}
.card-g h3{{font-size:.76rem;font-weight:700;color:var(--sub);margin-bottom:18px;text-transform:uppercase;letter-spacing:1px}}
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
    <div><h1>LOTECDARK</h1><p>RAG + Temperatura + Projeção · Lotofácil</p></div>
  </div>
  <div class="badges">
    <span class="badge d">Último: #{ultimo['concurso']}</span>
    <span class="badge r">▶ Próximo: #{proximo}</span>
    <span class="badge g">{total} sorteios</span>
    <span class="badge b">RAG: {rag['similares_encontrados']} similares</span>
    <span class="badge" style="border-color:rgba(46,204,113,.4);color:#2ecc71">🔥 {rag['total_quentes']} quentes</span>
    <span class="badge" style="border-color:rgba(224,85,85,.4);color:#e05555">❄️ {rag['total_frias']} frias</span>
    <span class="badge">Gerado em {gerado_em}</span>
  </div>
</header>
<div class="container">

  <!-- ÚLTIMO RESULTADO -->
  <div class="sec">Último Resultado — Concurso #{ultimo['concurso']} · {ultimo['data']}</div>
  <div class="card">
    <p style="font-size:.75rem;color:var(--sub);margin-bottom:12px">
      Dezenas em <strong style="color:var(--accent)">dourado</strong> repetem no jogo para #{proximo}.
    </p>
    <div style="display:flex;flex-wrap:wrap;gap:8px">{ultimo_bolas}</div>
  </div>

  <!-- PROJEÇÃO -->
  <div class="sec">📈 Projeção de Acertos — Concurso #{proximo}</div>
  <div class="card-proj">
    <div style="margin-bottom:24px">
      <div style="font-size:1.1rem;font-weight:900;color:var(--verde);margin-bottom:6px">
        Probabilidade projetada de acerto para #{proximo}
      </div>
      <div style="font-size:.8rem;color:var(--sub);line-height:1.8">
        Base: <strong style="color:var(--texto)">{projecao['base_full']}</strong> concursos históricos
        + <strong style="color:var(--texto)">{projecao['base_similares']}</strong> similares.
        Ponderação: 60% histórico completo + 40% concursos similares.
      </div>
    </div>
    <div class="grid-5" style="margin-bottom:20px">
      <div class="proj-item">
        <div class="proj-label">11+ acertos</div>
        <div class="proj-valor" style="color:{cor_proj(projecao['proj_pct_11'])}">{projecao['proj_pct_11']}%</div>
        <div class="proj-sub">histórico: {projecao['full_pct_11']}%</div>
        <div class="proj-bar"><div class="proj-fill" style="width:{min(100,projecao['proj_pct_11'])}%;background:{cor_proj(projecao['proj_pct_11'])}"></div></div>
      </div>
      <div class="proj-item">
        <div class="proj-label">12+ acertos</div>
        <div class="proj-valor" style="color:{cor_proj(projecao['proj_pct_12'])}">{projecao['proj_pct_12']}%</div>
        <div class="proj-sub">histórico: {projecao['full_pct_12']}%</div>
        <div class="proj-bar"><div class="proj-fill" style="width:{min(100,projecao['proj_pct_12'])}%;background:{cor_proj(projecao['proj_pct_12'])}"></div></div>
      </div>
      <div class="proj-item" style="border-color:rgba(46,204,113,.4)">
        <div class="proj-label">🎯 13+ acertos</div>
        <div class="proj-valor" style="color:{cor_proj(projecao['proj_pct_13'])}">{projecao['proj_pct_13']}%</div>
        <div class="proj-sub">histórico: {projecao['full_pct_13']}%</div>
        <div class="proj-bar"><div class="proj-fill" style="width:{min(100,projecao['proj_pct_13']*3)}%;background:{cor_proj(projecao['proj_pct_13'])}"></div></div>
      </div>
      <div class="proj-item">
        <div class="proj-label">14+ acertos</div>
        <div class="proj-valor" style="color:{cor_proj(projecao['proj_pct_14'])}">{projecao['proj_pct_14']}%</div>
        <div class="proj-sub">histórico: {projecao['full_pct_14']}%</div>
        <div class="proj-bar"><div class="proj-fill" style="width:{min(100,projecao['proj_pct_14']*5)}%;background:{cor_proj(projecao['proj_pct_14'])}"></div></div>
      </div>
      <div class="proj-item">
        <div class="proj-label">15 acertos</div>
        <div class="proj-valor" style="color:{cor_proj(projecao['proj_pct_15'])}">{projecao['proj_pct_15']}%</div>
        <div class="proj-sub">histórico: {projecao['full_pct_15']}%</div>
        <div class="proj-bar"><div class="proj-fill" style="width:{min(100,projecao['proj_pct_15']*10)}%;background:{cor_proj(projecao['proj_pct_15'])}"></div></div>
      </div>
    </div>
    <div class="grid-3">
      <div class="ind"><div class="ind-l">Média histórica</div><div class="ind-v" style="color:var(--verde)">{projecao['full_media']}</div><div class="ind-s">acertos/{projecao['base_full']} concursos</div></div>
      <div class="ind"><div class="ind-l">Média similares</div><div class="ind-v" style="color:var(--accent2)">{projecao['sim_media']}</div><div class="ind-s">acertos/{projecao['base_similares']} similares</div></div>
      <div class="ind"><div class="ind-l">Máximo histórico</div><div class="ind-v" style="color:var(--accent)">{projecao['full_max']}</div><div class="ind-s">maior acerto registrado</div></div>
    </div>
    <div class="disclaimer">
      ⚠️ Porcentagens medem desempenho histórico deste jogo em concursos passados.
      Não representam garantia de acerto futuro. Cada sorteio é matematicamente independente.
    </div>
  </div>

  <!-- TEMPERATURA -->
  <div class="sec">🌡 Análise de Temperatura — Desde o Concurso #1</div>
  <div class="card-temp">
    <div style="margin-bottom:20px;font-size:.85rem;color:var(--sub);line-height:1.8">
      Score calculado com base em <strong style="color:var(--texto)">{total}</strong> concursos
      (60% freq. relativa + 20% tendência recente + 20% ciclo esperado).
      Score 0–100: 100 = mais quente, 0 = mais fria.
    </div>
    <div class="grid-4" style="margin-bottom:20px">
      <div class="ind">
        <div class="ind-l">🔥 Dezenas quentes</div>
        <div class="ind-v" style="color:var(--verde)">{rag['total_quentes']}</div>
        <div class="ind-s">score > 0</div>
      </div>
      <div class="ind">
        <div class="ind-l">❄️ Dezenas frias</div>
        <div class="ind-v" style="color:var(--vermelho)">{rag['total_frias']}</div>
        <div class="ind-s">score ≤ 0</div>
      </div>
      <div class="ind">
        <div class="ind-l">Mais quente</div>
        <div class="ind-v" style="color:var(--verde)">{d_mais_quente:02d}</div>
        <div class="ind-s">score {rag['scores_norm'].get(d_mais_quente,0)}</div>
      </div>
      <div class="ind">
        <div class="ind-l">Mais fria</div>
        <div class="ind-v" style="color:var(--vermelho)">{d_mais_fria:02d}</div>
        <div class="ind-s">score {rag['scores_norm'].get(d_mais_fria,0)}</div>
      </div>
    </div>
    <div class="card-tab"><div class="tab-scroll">
      <table>
        <thead><tr>
          <th>Dezena</th>
          <th style="text-align:right">Freq. total</th>
          <th style="text-align:right">Freq. %</th>
          <th style="text-align:right">Recente %</th>
          <th style="text-align:right">Atraso</th>
          <th style="text-align:right">Δ Tendência</th>
          <th>Score bar</th>
          <th style="text-align:right">Score (0-100)</th>
          <th>Status</th>
          <th style="text-align:right">Prob. ajust.</th>
          <th style="text-align:right">No jogo</th>
        </tr></thead>
        <tbody>{rows_temp}</tbody>
      </table>
    </div></div>
  </div>

  <!-- JOGO RECOMENDADO -->
  <div class="sec">🎯 Jogo Recomendado — Concurso #{proximo}</div>
  <div class="legenda">
    <span class="leg-item"><span class="dot" style="background:linear-gradient(135deg,#2ecc71,#27ae60)"></span>Quente (score histórico > 0)</span>
    <span class="leg-item"><span class="dot" style="background:linear-gradient(135deg,#f0b429,#e09000)"></span>Atrasada (atraso ≥ 15)</span>
    <span class="leg-item"><span class="dot" style="background:linear-gradient(135deg,#4f8ef7,#2563eb)"></span>Repetida do último</span>
    <span class="leg-item"><span class="dot" style="background:#27272c;border:1px solid #3a3a40"></span>Neutra</span>
  </div>
  <div class="card-decisao">
    <div style="margin-bottom:28px">
      <div style="font-size:1.3rem;font-weight:900;color:var(--accent);margin-bottom:8px">
        Aposte nestes 15 números no Concurso #{proximo}
      </div>
      <div style="font-size:.8rem;color:var(--sub);line-height:1.8">
        Seleção RAG: {total} concursos + {rag['similares_encontrados']} similares + temperatura histórica completa.<br>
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
      <div class="ind"><div class="ind-l">Proj 13+</div><div class="ind-v" style="color:{cor_proj(projecao['proj_pct_13'])}">{projecao['proj_pct_13']}%</div><div class="ind-s">projeção pond.</div></div>
      <div class="ind"><div class="ind-l">Score</div><div class="ind-v" style="color:var(--accent)">{score:.1f}</div><div class="ind-s">↓ menor = melhor</div></div>
    </div>
    <div class="grid-3">
      <div class="prob-box">
        <div class="prob-title">Prob. empírica combinada</div>
        <div class="prob-valor">{prob_jogo['prob_independente_pct']:.8f}%</div>
        <div class="prob-desc">Produto das probabilidades ajustadas.</div>
      </div>
      <div class="prob-box">
        <div class="prob-title">Prob. uniforme (teórica)</div>
        <div class="prob-valor">{prob_jogo['prob_uniforme_pct']:.6f}%</div>
        <div class="prob-desc">1 em {math.comb(25,15):,} combinações.</div>
      </div>
      <div class="prob-box">
        <div class="prob-title">Razão heurística RAG</div>
        <div class="prob-valor" style="color:var(--verde)">{razao_txt}</div>
        <div class="prob-desc">Superioridade do modelo RAG sobre escolha uniforme.</div>
      </div>
    </div>
  </div>

  <!-- RAG SIMILARES -->
  <div class="sec">🔍 Base RAG — Concursos Similares ao #{ultimo['concurso']}</div>
  <div class="card-rag">
    <div style="font-size:.85rem;color:var(--sub);margin-bottom:20px;line-height:1.8">
      <strong style="color:var(--accent2)">{rag['similares_encontrados']}</strong> concursos
      com soma e paridade similares ao #{ultimo['concurso']} encontrados no histórico completo.
    </div>
    <div class="card-tab"><div class="tab-scroll">
      <table>
        <thead><tr>
          <th>Concurso similar</th><th>Concurso seguinte</th>
          <th>Dezenas sorteadas após</th>
          <th style="text-align:right">Soma</th>
          <th style="text-align:right">Pares</th>
        </tr></thead>
        <tbody>{rows_sim}</tbody>
      </table>
    </div></div>
  </div>

  <!-- PARECER LLM -->
  <div class="sec">🤖 Parecer RAG — GPT-4o com Histórico Completo</div>
  <div class="card-llm">
    <div style="display:flex;align-items:center;gap:10px;margin-bottom:20px;flex-wrap:wrap">
      <span style="background:rgba(79,142,247,.15);border:1px solid rgba(79,142,247,.3);
        color:#4f8ef7;padding:4px 14px;border-radius:20px;font-size:.72rem;font-weight:700">
        GPT-4o · RAG · {total} concursos · Temperatura histórica
      </span>
      <span style="font-size:.72rem;color:var(--sub)">
        {rag['similares_encontrados']} similares · Projeção para #{proximo}
      </span>
    </div>
    <div style="font-size:.88rem;line-height:1.9;color:var(--texto)">{parecer_html}</div>
  </div>

  <!-- BACKTESTING -->
  <div class="sec">Backtesting — Últimos 20 Concursos</div>
  <div class="card-tab"><div class="tab-scroll">
    <table>
      <thead><tr>
        <th style="text-align:right">Concurso</th><th>Data</th>
        <th style="text-align:right">Acertos</th><th>Visualização</th>
      </tr></thead>
      <tbody>{rows_bt}</tbody>
    </table>
  </div></div>

  <!-- DETALHES DO JOGO -->
  <div class="sec">Estatísticas dos 15 Números Escolhidos</div>
  <div class="card-tab"><div class="tab-scroll">
    <table>
      <thead><tr>
        <th>Nº</th>
        <th style="text-align:right">Freq.</th>
        <th style="text-align:right">Freq.%</th>
        <th style="text-align:right">Recente%</th>
        <th style="text-align:right">Pós-sim%</th>
        <th style="text-align:right">Atraso</th>
        <th style="text-align:right">Ciclo</th>
        <th style="text-align:right">Prob.ajust.</th>
        <th style="text-align:right">🌡Score</th>
        <th>Tendência</th><th>Status</th>
        <th style="text-align:right">Repete</th>
      </tr></thead>
      <tbody>{rows_jogo}</tbody>
    </table>
  </div></div>

  <!-- GRÁFICOS -->
  <div class="sec">Análise Gráfica</div>
  <div class="grid-2">
    <div class="card-g"><h3>🌡 Score de temperatura — histórico completo</h3><canvas id="cTemp"></canvas></div>
    <div class="card-g"><h3>Probabilidade ajustada por dezena</h3><canvas id="cProb"></canvas></div>
    <div class="card-g"><h3>Frequência após concursos similares (RAG)</h3><canvas id="cFApos"></canvas></div>
    <div class="card-g"><h3>Frequência histórica por dezena</h3><canvas id="cFreq"></canvas></div>
    <div class="card-g"><h3>Atraso atual por dezena</h3><canvas id="cAtraso"></canvas></div>
    <div class="card-g"><h3>Tendência (últimos 50 vs. histórico)</h3><canvas id="cTend"></canvas></div>
    <div class="card-g"><h3>Distribuição acertos backtesting completo</h3><canvas id="cDistBT"></canvas></div>
    <div class="card-g"><h3>Soma das dezenas — últimos 60 concursos</h3><canvas id="cSoma"></canvas></div>
    <div class="card-g"><h3>Pares × Ímpares — últimos 30 concursos</h3><canvas id="cPar"></canvas></div>
    <div class="card-g"><h3>Distribuição histórica das somas</h3><canvas id="cDistSoma"></canvas></div>
  </div>

</div>
<footer>
  ⚠️ Análise heurística + RAG + temperatura + backtesting — não garante acertos futuros.<br>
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
const fap={json.dumps(freq_apos_vals)};
const tmp={json.dumps(temp_vals)};
const jg={json.dumps(jogo)};
const ls={json.dumps([s['concurso'] for s in hist_somas])};
const vs={json.dumps([s['soma'] for s in hist_somas])};
const lp={json.dumps([p['concurso'] for p in hist_pares])};
const vpa={json.dumps([p['pares'] for p in hist_pares])};
const vim={json.dumps([p['impares'] for p in hist_pares])};
const dsl={json.dumps(dist_soma_labels)};
const dsv={json.dumps(dist_soma_vals)};
const dpl={json.dumps(dist_pares_labels)};
const dpv={json.dumps(dist_pares_vals)};
const dbl={json.dumps(dist_bt_labels)};
const dbv={json.dumps(dist_bt_vals)};
const jogoSoma={jogo_soma};
const gold='#f0b429',blue='#4f8ef7',green='#2ecc71',red='#e05555',dim='#3a3a40';
const inJ=i=>jg.includes(dz[i]);
const gc={{x:{{grid:{{color:'#1f1f24'}}}},y:{{beginAtZero:true,grid:{{color:'#1f1f24'}}}}}};

new Chart('cTemp',{{type:'bar',data:{{labels:dz,datasets:[{{data:tmp,
  backgroundColor:tmp.map((v,i)=>inJ(i)?gold:v>=50?green:v>=30?'rgba(46,204,113,.5)':v>=0?dim:red),
  borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},
  scales:{{x:{{grid:{{color:'#1f1f24'}}}},y:{{beginAtZero:true,max:100,grid:{{color:'#1f1f24'}}}}}}}}}}}});

new Chart('cProb',{{type:'bar',data:{{labels:dz,datasets:[{{data:pv,
  backgroundColor:pv.map((_,i)=>inJ(i)?gold:dim),borderRadius:4}}]}},
  options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#1f1f24'}}}},
    y:{{beginAtZero:true,grid:{{color:'#1f1f24'}},ticks:{{callback:v=>v+'%'}}}}}}}}}}}});

new Chart('cFApos',{{type:'bar',data:{{labels:dz,datasets:[{{data:fap,
  backgroundColor:fap.map((_,i)=>inJ(i)?green:dim),borderRadius:4}}]}},
  options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#1f1f24'}}}},
    y:{{beginAtZero:true,grid:{{color:'#1f1f24'}},ticks:{{callback:v=>v+'%'}}}}}}}}}}}});

new Chart('cFreq',{{type:'bar',data:{{labels:dz,datasets:[{{data:fv,
  backgroundColor:fv.map((_,i)=>inJ(i)?blue:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gc}}}});

new Chart('cAtraso',{{type:'bar',data:{{labels:dz,datasets:[{{data:av,
  backgroundColor:av.map((v,i)=>inJ(i)?gold:v>=10?red:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gc}}}});

new Chart('cTend',{{type:'bar',data:{{labels:dz,datasets:[{{data:tv,
  backgroundColor:tv.map(v=>v>0?'rgba(46,204,113,.7)':'rgba(224,85,85,.7)'),borderRadius:4}}]}},
  options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#1f1f24'}}}},
    y:{{grid:{{color:'#1f1f24'}},ticks:{{callback:v=>v+'%'}}}}}}}}}}}});

new Chart('cDistBT',{{type:'bar',data:{{labels:dbl,datasets:[{{data:dbv,
  backgroundColor:dbl.map(v=>parseInt(v)>=13?green:parseInt(v)>=11?gold:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gc}}}});

new Chart('cSoma',{{type:'line',data:{{labels:ls,datasets:[
  {{data:vs,borderColor:gold,backgroundColor:'rgba(240,180,41,.06)',fill:true,tension:.3,pointRadius:2,label:'Soma'}},
  {{data:Array(vs.length).fill(170),borderColor:green,borderDash:[4,4],pointRadius:0,label:'Min 170'}},
  {{data:Array(vs.length).fill(220),borderColor:red,borderDash:[4,4],pointRadius:0,label:'Max 220'}},
  {{data:Array(vs.length).fill(jogoSoma),borderColor:gold,borderDash:[2,2],pointRadius:0,label:'Este jogo'}}
]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12,padding:16}}}}}},
  scales:{{x:{{ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},
    y:{{min:150,max:240,grid:{{color:'#1f1f24'}}}}}}}}}}}});

new Chart('cPar',{{type:'bar',data:{{labels:lp,datasets:[
  {{label:'Pares',data:vpa,backgroundColor:blue,borderRadius:4}},
  {{label:'Ímpares',data:vim,backgroundColor:green,borderRadius:4}}
]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12,padding:16}}}}}},
  scales:{{x:{{stacked:true,ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},
    y:{{stacked:true,beginAtZero:true,grid:{{color:'#1f1f24'}}}}}}}}}}}});

new Chart('cDistSoma',{{type:'bar',data:{{labels:dsl,datasets:[{{data:dsv,
  backgroundColor:dsl.map(v=>v==jogoSoma?gold:parseInt(v)>=170&&parseInt(v)<=220?'rgba(79,142,247,.5)':'rgba(224,85,85,.4)'),
  borderRadius:3}}]}},options:{{plugins:{{legend:{{display:false}}}},
  scales:{{x:{{ticks:{{maxTicksLimit:20}},grid:{{color:'#1f1f24'}}}},
    y:{{beginAtZero:true,grid:{{color:'#1f1f24'}}}}}}}}}}}});
</script>
</body>
</html>"""

# ─────────────────────────────────────────────────────────────
# 9. MAIN
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 64)
    print("   LotecDark — RAG + Temperatura + Projeção Lotofácil")
    print("=" * 64)

    print("\n[1/8] Carregando / atualizando histórico completo...")
    historico = carregar_ou_atualizar_historico()

    print("[2/8] Calculando estatísticas por dezena...")
    stats = calcular_estatisticas_completas(historico)

    print("[3/8] Calculando métricas globais...")
    metricas = calcular_metricas_historico(historico)
    print(f"      #{historico[0]['concurso']} → #{historico[-1]['concurso']} ({metricas['total']} sorteios)")

    print("[4/8] Calculando scores de temperatura (histórico completo)...")
    temperatura = calcular_scores_temperatura(stats, historico)
    print(f"      Quentes: {temperatura['total_quentes']} dezenas | Frias: {temperatura['total_frias']} dezenas")
    print(f"      Top 5 quentes: {temperatura['quentes'][:5]}")
    print(f"      Top 5 frias  : {temperatura['frias'][:5]}")

    print("[5/8] Construindo base RAG...")
    rag = construir_base_rag(historico, stats, metricas, temperatura)
    print(f"      Próximo: #{rag['proximo_concurso']} | Similares: {rag['similares_encontrados']}")

    print("[6/8] Gerando jogo com RAG + temperatura + backtesting...")
    jogo, score, candidatos = gerar_jogo_rag(
        historico, stats, metricas, rag, FiltroLotofacil()
    )
    prob_jogo = calcular_prob_jogo(jogo, stats)
    projecao  = calcular_projecao_acertos(jogo, historico, rag)

    print(f"      Jogo     : {' · '.join(f'{n:02d}' for n in jogo)}")
    print(f"      Score    : {score:.2f} | Candidatos: {candidatos}")
    print(f"      Proj 13+ : {projecao['proj_pct_13']}%")
    print(f"      Proj 12+ : {projecao['proj_pct_12']}%")
    print(f"      Média BT : {projecao['full_media']} acertos")

    print("[7/8] Consultando LLM com RAG completo...")
    parecer_html = gerar_parecer_llm_rag(
        jogo, stats, metricas, historico, score, prob_jogo, projecao, rag
    )

    print("[8/8] Gerando index.html...")
    html = gerar_html(
        historico, stats, metricas, jogo, score,
        prob_jogo, projecao, rag, parecer_html
    )
    Path("index.html").write_text(html, encoding="utf-8")

    print(f"\n✅ Pronto! Concurso alvo: #{rag['proximo_concurso']}")
    print(f"   Dezenas  : {jogo}")
    print(f"   Proj 13+ : {projecao['proj_pct_13']}%")
    print(f"   Quentes  : {temperatura['quentes']}")
    print(f"   Frias    : {temperatura['frias']}")
    print("\n   Suba o index.html em Netlify ou GitHub Pages.")
