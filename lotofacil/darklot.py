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
        print("Aviso: API indisponível; usando cache.")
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

        if tendencia_delta > 1.5:
            tendencia = "subindo"
        elif tendencia_delta < -1.5:
            tendencia = "caindo"
        else:
            tendencia = "estável"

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

def calcular_peso(dezena, stats):
    s            = stats[dezena]
    freq_norm    = s["freq_rel"] / 100
    atraso_norm  = min(1.0, s["atraso"] / 30)
    prob_norm    = s["prob_ajustada"] / 100
    tend_bonus   = 0.10 if s["tendencia"] == "subindo" else 0.0
    atraso_bonus = 0.15 if s["atraso"] > 15 else 0.0
    return (0.40 * freq_norm) + (0.30 * prob_norm) + (0.20 * atraso_norm) + tend_bonus + atraso_bonus

def gerar_jogo(historico, stats, metricas, filtro, max_tentativas=400_000):
    universo   = list(range(1, 26))
    pesos      = [calcular_peso(d, stats) for d in universo]
    ultimo_set = set(historico[-1]["dezenas"])
    melhor_score = float("inf")
    melhor_jogo  = None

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

        score = (
            abs(soma  - metricas["soma"]["media"])
            + abs(pares - metricas["pares"]["media"]) * 4.0
            + abs(rep   - metricas["repetidas"]["media"]) * 3.0
        )
        if score < melhor_score:
            melhor_score = score
            melhor_jogo  = jogo

    if melhor_jogo is None:
        raise RuntimeError("Nenhum jogo encontrado. Amplie os filtros.")
    return melhor_jogo, melhor_score

def calcular_prob_jogo(jogo, stats, total_concursos):
    prob = 1.0
    for n in jogo:
        prob *= stats[n]["prob_ajustada"] / 100
    prob_uniforme = 1 / math.comb(25, 15)
    return {
        "prob_independente_pct": round(prob * 100, 8),
        "prob_uniforme_pct":     round(prob_uniforme * 100, 6),
        "razao_vs_uniforme":     round(prob / prob_uniforme, 2),
    }

def gerar_parecer_llm(jogo, stats, metricas, historico, score, prob_jogo):
    try:
        from openai import OpenAI
    except ImportError:
        return _parecer_fallback("Biblioteca openai não instalada. Execute: pip install openai")

    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key:
        return _parecer_fallback("Defina a variável de ambiente OPENAI_API_KEY antes de rodar.")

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
            f"  {n:02d}: freq={s['freq_rel']}% | freq_recente={s['freq_recente']}% | "
            f"atraso={s['atraso']} | tendencia={s['tendencia']} (D{s['tendencia_delta']:+.1f}%) | "
            f"ciclo_esp={s['ciclo_esperado']} | prob_ajust={s['prob_ajustada']}% | "
            f"repetida={'sim' if n in ultimo_set else 'nao'}"
        )

    fora = sorted(
        [d for d in range(1, 26) if d not in jogo],
        key=lambda d: -stats[d]["prob_ajustada"]
    )[:5]
    linhas_fora = [
        f"  {d:02d}: prob_ajust={stats[d]['prob_ajustada']}% | "
        f"atraso={stats[d]['atraso']} | tendencia={stats[d]['tendencia']}"
        for d in fora
    ]

    prompt = f"""Você é um analista estatístico especializado em análise heurística de loterias.
Analise os dados abaixo e escreva um parecer técnico em português sobre o jogo gerado
para o concurso #{ultimo['concurso'] + 1} da Lotofácil.

HISTORICO:
Concursos analisados: {total}
Ultimo concurso: #{ultimo['concurso']} ({ultimo['data']})
Ultimo resultado: {sorted(ultimo_set)}
Medias historicas:
  Soma: media={metricas['soma']['media']} | desvpad={metricas['soma']['desvpad']} | faixa usual 170-220
  Pares: media={metricas['pares']['media']} | desvpad={metricas['pares']['desvpad']}
  Repetidas: media={metricas['repetidas']['media']} | desvpad={metricas['repetidas']['desvpad']}

JOGO GERADO:
Dezenas: {jogo}
Soma: {jogo_soma} | Pares: {jogo_pares} | Repetidas: {jogo_rep}
Score desvio das medias: {score:.2f}
Razao heuristica vs uniforme: {prob_jogo['razao_vs_uniforme']:.2f}x

Estatisticas de cada dezena:
{chr(10).join(linhas_jogo)}

Top 5 dezenas fora do jogo com maior probabilidade:
{chr(10).join(linhas_fora)}

INSTRUCOES:
Escreva exatamente 4 paragrafos separados por linha em branco:
1. Resumo geral: alinhamento do jogo com o padrao historico (soma, pares, repetidas).
2. Destaques: cite as 3 dezenas com melhor justificativa estatistica para inclusao.
3. Pontos de atencao: dezenas fora do jogo que poderiam ser alternativas validas.
4. Avaliacao final: grau de confianca heuristica (alto/medio/baixo), limitacoes e aviso de responsabilidade.

Use linguagem tecnica mas acessivel. Seja direto. NUNCA afirme que o jogo vai ganhar."""

    try:
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.35,
            max_tokens=900,
        )
        texto      = resp.choices[0].message.content.strip()
        paragrafos = [p.strip() for p in texto.split("\n\n") if p.strip()]
        return "".join(f"<p style='margin-bottom:14px'>{p}</p>" for p in paragrafos)
    except Exception as e:
        return _parecer_fallback(f"Erro ao consultar OpenAI: {e}")

def _parecer_fallback(motivo):
    return (
        f"<div style='background:rgba(224,85,85,.07);border:1px solid rgba(224,85,85,.25);"
        f"border-radius:10px;padding:16px 20px;font-size:.82rem;color:#aaa'>"
        f"⚠️ Parecer LLM indisponível — {motivo}</div>"
    )

def status_dezena(d, stats):
    s = stats[d]
    if s["atraso"] >= 15:                                       return "atrasada"
    if s["tendencia"] == "subindo" and s["freq_rel"] >= 60:     return "quente"
    if s["tendencia"] == "caindo"  and s["freq_rel"] <= 55:     return "fria"
    if s["freq_rel"] >= 65:                                     return "quente"
    return "neutra"

def classe_bola(d, stats, ultimo_set):
    st = status_dezena(d, stats)
    if st == "atrasada": return "b-atrasada"
    if st == "quente":   return "b-quente"
    if d in ultimo_set:  return "b-rep"
    return "b-neutra"

def gerar_html(historico, stats, metricas, jogo, score, prob_jogo, parecer_html=""):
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

    # Bolas jogo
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

    # Bolas último resultado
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
          <td class="num">{s['desvio_intervalo']}</td>
          <td class="num">{s['ciclo_esperado']}</td>
          <td class="num"><strong style="color:var(--accent)">{s['prob_ajustada']}%</strong></td>
          <td><span style="color:{t_color[s['tendencia']]};font-weight:700">{t_icon[s['tendencia']]} {s['tendencia']}</span></td>
          <td>{tag_map[st]}</td>
          <td class="num">{'✔' if n in ultimo_set else '—'}</td>
        </tr>"""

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
          <td class="num">{s['desvio_intervalo']}</td>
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
<title>LotecDark — Análise Estatística Lotofácil</title>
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
.container{{max-width:1400px;margin:0 auto;padding:32px 20px}}
.sec{{font-size:.82rem;font-weight:800;color:var(--accent);text-transform:uppercase;
  letter-spacing:2px;margin:44px 0 18px;display:flex;align-items:center;gap:10px}}
.sec::before{{content:'';width:4px;height:18px;
  background:linear-gradient(180deg,var(--accent),transparent);
  border-radius:2px;display:inline-block}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:22px 26px}}
.card-decisao{{background:linear-gradient(135deg,var(--surface) 0%,#1c1c10 100%);
  border:2px solid rgba(240,180,41,.5);border-radius:16px;padding:32px;
  box-shadow:0 0 40px rgba(240,180,41,.08)}}
.card-llm{{background:linear-gradient(135deg,var(--surface),#131320);
  border:1px solid rgba(79,142,247,.3);border-radius:var(--radius);padding:26px}}
.grid-2{{display:grid;grid-template-columns:repeat(auto-fill,minmax(480px,1fr));gap:16px}}
.grid-3{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}}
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
  .grid-2,.grid-3,.grid-5{{grid-template-columns:1fr}}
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
    <div><h1>LOTECDARK</h1><p>Análise estatística completa · Lotofácil</p></div>
  </div>
  <div class="badges">
    <span class="badge d">Concurso #{ultimo['concurso']}</span>
    <span class="badge g">{total} sorteios analisados</span>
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

  <div class="sec">Estatísticas Globais do Histórico</div>
  <div class="grid-5">
    <div class="card-met">
      <div class="met-label">Soma média</div>
      <div class="met-valor">{metricas['soma']['media']:.0f}</div>
      <div class="met-sub">das dezenas sorteadas</div>
      <div class="met-line">Desvio padrão <span>±{metricas['soma']['desvpad']}</span></div>
      <div class="met-line">Mediana <span>{metricas['soma']['mediana']:.0f}</span></div>
      <div class="met-line">Min / Max <span>{metricas['soma']['min']} – {metricas['soma']['max']}</span></div>
    </div>
    <div class="card-met">
      <div class="met-label">Pares médios</div>
      <div class="met-valor">{metricas['pares']['media']:.1f}</div>
      <div class="met-sub">de 15 dezenas por sorteio</div>
      <div class="met-line">Desvio padrão <span>±{metricas['pares']['desvpad']}</span></div>
      <div class="met-line">Ímpares médios <span>{15 - metricas['pares']['media']:.1f}</span></div>
    </div>
    <div class="card-met">
      <div class="met-label">Repetidas médias</div>
      <div class="met-valor">{metricas['repetidas']['media']:.1f}</div>
      <div class="met-sub">do concurso anterior</div>
      <div class="met-line">Desvio padrão <span>±{metricas['repetidas']['desvpad']}</span></div>
    </div>
    <div class="card-met">
      <div class="met-label">Dezena mais frequente</div>
      <div class="met-valor">{d_mais_freq:02d}</div>
      <div class="met-sub">{stats[d_mais_freq]['freq_abs']}× sorteada</div>
      <div class="met-line">Freq. relativa <span>{stats[d_mais_freq]['freq_rel']}%</span></div>
    </div>
    <div class="card-met">
      <div class="met-label">Dezena mais atrasada</div>
      <div class="met-valor">{d_mais_atras:02d}</div>
      <div class="met-sub">{stats[d_mais_atras]['atraso']} concursos sem sair</div>
      <div class="met-line">Prob. ajustada <span>{stats[d_mais_atras]['prob_ajustada']}%</span></div>
    </div>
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
        Pesos: 40% frequência · 30% probabilidade ajustada · 20% atraso · bônus tendência/ciclo.<br>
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
      <div class="ind"><div class="ind-l">Score</div><div class="ind-v" style="color:var(--accent)">{score:.1f}</div><div class="ind-s">↓ menor = melhor</div></div>
    </div>
    <div class="grid-3">
      <div class="prob-box">
        <div class="prob-title">Prob. empírica combinada</div>
        <div class="prob-valor">{prob_jogo['prob_independente_pct']:.8f}%</div>
        <div class="prob-desc">Produto das probabilidades ajustadas. Mede alinhamento com o padrão histórico.</div>
      </div>
      <div class="prob-box">
        <div class="prob-title">Prob. uniforme (teórica)</div>
        <div class="prob-valor">{prob_jogo['prob_uniforme_pct']:.6f}%</div>
        <div class="prob-desc">1 em {math.comb(25,15):,} combinações possíveis.</div>
      </div>
      <div class="prob-box">
        <div class="prob-title">Razão heurística vs. uniforme</div>
        <div class="prob-valor" style="color:var(--verde)">{razao_txt}</div>
        <div class="prob-desc">Quanto este jogo supera uma escolha aleatória pelo modelo de pesos.</div>
      </div>
    </div>
    <div class="disclaimer">
      ⚠️ <strong>Transparência:</strong> probabilidades são estimativas heurísticas.
      A probabilidade real de acertar 15 números é sempre <strong>1 em 3.268.760</strong>.
    </div>
  </div>

  <div class="sec">🤖 Parecer Analítico — IA sobre os Dados</div>
  <div class="card-llm">
    <div style="display:flex;align-items:center;gap:10px;margin-bottom:20px;flex-wrap:wrap">
      <span style="background:rgba(79,142,247,.15);border:1px solid rgba(79,142,247,.3);
        color:#4f8ef7;padding:4px 14px;border-radius:20px;font-size:.72rem;font-weight:700">
        GPT-4o · Análise Heurística
      </span>
      <span style="font-size:.72rem;color:var(--sub)">
        Baseado em {total} sorteios · Concurso #{ultimo['concurso'] + 1}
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
        <th style="text-align:right">Intervalo</th><th style="text-align:right">Desv.</th>
        <th style="text-align:right">Ciclo</th><th style="text-align:right">Prob.ajust.</th>
        <th>Tendência</th><th>Status</th><th style="text-align:right">Repete</th>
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
    <div class="card-g"><h3>Repetidas consecutivas — últimos 30 concursos</h3><canvas id="cRep"></canvas></div>
  </div>

  <div class="sec">Todas as Dezenas — Estatísticas Completas</div>
  <div class="card-tab"><div class="tab-scroll">
    <table>
      <thead><tr>
        <th>Dezena</th><th style="text-align:right">Freq.</th><th style="text-align:right">Freq.%</th>
        <th style="text-align:right">Últ.50%</th><th>Proporção</th>
        <th style="text-align:right">Atraso</th><th style="text-align:right">Seq.saída</th>
        <th style="text-align:right">Seq.falta</th><th style="text-align:right">Intervalo</th>
        <th style="text-align:right">Desv.</th><th style="text-align:right">Ciclo</th>
        <th style="text-align:right">Prob.Laplace</th><th style="text-align:right">Prob.ajust.</th>
        <th>Tendência</th><th style="text-align:right">No jogo</th>
      </tr></thead>
      <tbody>{rows_all}</tbody>
    </table>
  </div></div>

</div>
<footer>
  ⚠️ Análise estatística heurística — não garante acertos. Jogue com responsabilidade.<br>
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
const jogoSoma={jogo_soma};
const gold='#f0b429',blue='#4f8ef7',green='#2ecc71',red='#e05555',dim='#3a3a40';
const inJ=i=>jg.includes(dz[i]);
const gridOpt={{x:{{grid:{{color:'#1f1f24'}}}},y:{{beginAtZero:true,grid:{{color:'#1f1f24'}}}}}};
new Chart('cProb',{{type:'bar',data:{{labels:dz,datasets:[{{data:pv,backgroundColor:pv.map((_,i)=>inJ(i)?gold:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#1f1f24'}}}},y:{{beginAtZero:true,grid:{{color:'#1f1f24'}},ticks:{{callback:v=>v+'%'}}}}}}}}}}}});
new Chart('cFreq',{{type:'bar',data:{{labels:dz,datasets:[{{data:fv,backgroundColor:fv.map((_,i)=>inJ(i)?green:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gridOpt}}}});
new Chart('cAtraso',{{type:'bar',data:{{labels:dz,datasets:[{{data:av,backgroundColor:av.map((v,i)=>inJ(i)?gold:v>=10?red:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gridOpt}}}});
new Chart('cTend',{{type:'bar',data:{{labels:dz,datasets:[{{label:'D freq(%)',data:tv,backgroundColor:tv.map(v=>v>0?'rgba(46,204,113,.7)':'rgba(224,85,85,.7)'),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#1f1f24'}}}},y:{{grid:{{color:'#1f1f24'}},ticks:{{callback:v=>v+'%'}}}}}}}}}}}});
new Chart('cSoma',{{type:'line',data:{{labels:ls,datasets:[{{data:vs,borderColor:gold,backgroundColor:'rgba(240,180,41,.06)',fill:true,tension:.3,pointRadius:2,label:'Soma'}},{{data:Array(vs.length).fill(170),borderColor:green,borderDash:[4,4],pointRadius:0,label:'Min 170'}},{{data:Array(vs.length).fill(220),borderColor:red,borderDash:[4,4],pointRadius:0,label:'Max 220'}},{{data:Array(vs.length).fill(jogoSoma),borderColor:gold,borderDash:[2,2],pointRadius:0,label:'Este jogo'}}]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12,padding:16}}}}}},scales:{{x:{{ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},y:{{min:150,max:240,grid:{{color:'#1f1f24'}}}}}}}}}}}});
new Chart('cPar',{{type:'bar',data:{{labels:lp,datasets:[{{label:'Pares',data:vpa,backgroundColor:blue,borderRadius:4}},{{label:'Impares',data:vim,backgroundColor:green,borderRadius:4}}]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12,padding:16}}}}}},scales:{{x:{{stacked:true,ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},y:{{stacked:true,beginAtZero:true,grid:{{color:'#1f1f24'}}}}}}}}}}}});
new Chart('cDistSoma',{{type:'bar',data:{{labels:dsl,datasets:[{{data:dsv,backgroundColor:dsl.map(v=>v==jogoSoma?gold:parseInt(v)>=170&&parseInt(v)<=220?'rgba(79,142,247,.5)':'rgba(224,85,85,.4)'),borderRadius:3}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{ticks:{{maxTicksLimit:20}},grid:{{color:'#1f1f24'}}}},y:{{beginAtZero:true,grid:{{color:'#1f1f24'}}}}}}}}}}}});
new Chart('cDistPar',{{type:'bar',data:{{labels:dpl,datasets:[{{data:dpv,backgroundColor:dpl.map(v=>parseInt(v)>=6&&parseInt(v)<=9?blue:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gridOpt}}}});
new Chart('cDistRep',{{type:'bar',data:{{labels:drl,datasets:[{{data:drv,backgroundColor:drl.map(v=>parseInt(v)>=8&&parseInt(v)<=10?green:dim),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:gridOpt}}}});
new Chart('cRep',{{type:'line',data:{{labels:lr,datasets:[{{data:vr,borderColor:green,backgroundColor:'rgba(46,204,113,.06)',fill:true,tension:.3,pointRadius:3}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{ticks:{{maxTicksLimit:10}},grid:{{color:'#1f1f24'}}}},y:{{min:4,max:14,grid:{{color:'#1f1f24'}}}}}}}}}}}});
</script>
</body>
</html>"""

if __name__ == "__main__":
    print("=" * 56)
    print("   LotecDark — Análise Estatística Lotofácil")
    print("=" * 56)

    print("\n[1/6] Carregando / atualizando histórico...")
    historico = carregar_ou_atualizar_historico()

    print("[2/6] Calculando estatísticas por dezena...")
    stats = calcular_estatisticas_completas(historico)

    print("[3/6] Calculando métricas globais...")
    metricas = calcular_metricas_historico(historico)
    print(f"      #{historico[0]['concurso']} → #{historico[-1]['concurso']} ({metricas['total']} sorteios)")
    print(f"      Soma:      média={metricas['soma']['media']}  ±{metricas['soma']['desvpad']}")
    print(f"      Pares:     média={metricas['pares']['media']} ±{metricas['pares']['desvpad']}")
    print(f"      Repetidas: média={metricas['repetidas']['media']} ±{metricas['repetidas']['desvpad']}")

    print("[4/6] Gerando jogo recomendado...")
    jogo, score = gerar_jogo(historico, stats, metricas, FiltroLotofacil())
    prob_jogo   = calcular_prob_jogo(jogo, stats, metricas["total"])
    print(f"      {' · '.join(f'{n:02d}' for n in jogo)}")
    print(f"      Score: {score:.2f}  |  Razão vs. uniforme: {prob_jogo['razao_vs_uniforme']:.2f}×")

    print("[5/6] Consultando LLM para parecer analítico...")
    parecer_html = gerar_parecer_llm(jogo, stats, metricas, historico, score, prob_jogo)

    print("[6/6] Gerando index.html...")
    html = gerar_html(historico, stats, metricas, jogo, score, prob_jogo, parecer_html)
    Path("index.html").write_text(html, encoding="utf-8")

    print("\n✅ Pronto! index.html gerado.")
    print(f"   Dezenas : {jogo}")
    print(f"   Prob. ajustada : {prob_jogo['prob_independente_pct']:.8f}%")
    print(f"   Prob. uniforme : {prob_jogo['prob_uniforme_pct']:.6f}%")
    print("\n   Suba o index.html em Netlify ou GitHub Pages.")
