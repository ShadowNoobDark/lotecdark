import json
import random
import time
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
import requests

URL_BASE = "https://servicebus2.caixa.gov.br/portaldeloterias/api/lotofacil"
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

@dataclass(frozen=True)
class FiltroLotofacil:
    pares_min: int = 6
    pares_max: int = 9
    impares_min: int = 6
    impares_max: int = 9
    soma_min: int = 170
    soma_max: int = 220
    repetidas_min: int = 8
    repetidas_max: int = 10

def consultar_concurso(numero=None, timeout=10):
    url = URL_BASE if numero is None else f"{URL_BASE}/{numero}"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        dados = resp.json()
        dezenas = sorted(int(n) for n in dados.get("listaDezenas", []))
        if len(dezenas) != 15 or not dados.get("numero"):
            return None
        return {
            "concurso": int(dados["numero"]),
            "data": dados.get("dataApuracao", ""),
            "dezenas": dezenas,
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
            salvos = json.load(f)
            for item in salvos:
                historico_por_num[int(item["concurso"])] = {
                    "concurso": int(item["concurso"]),
                    "data": item.get("data", ""),
                    "dezenas": sorted(int(n) for n in item["dezenas"]),
                }

    ultimo_api = consultar_concurso(None)
    if ultimo_api is None:
        if not historico_por_num:
            raise RuntimeError("Não foi possível acessar a API nem carregar cache local.")
        print("Aviso: API indisponível; usando histórico salvo em disco.")
        return [historico_por_num[k] for k in sorted(historico_por_num)]

    alvo_max = ultimo_api["concurso"]
    historico_por_num[alvo_max] = ultimo_api

    faltantes = [n for n in range(1, alvo_max + 1) if n not in historico_por_num]
    if faltantes:
        print(f"Baixando {len(faltantes)} concurso(s) até o #{alvo_max}...")
        for idx, num in enumerate(faltantes, start=1):
            registro = consultar_concurso(num)
            if registro is not None:
                historico_por_num[num] = registro
            if idx % 100 == 0 or idx == len(faltantes):
                print(f"  Progresso: {idx}/{len(faltantes)}")
            time.sleep(pausa_seg)

        ordenado = [historico_por_num[k] for k in sorted(historico_por_num)]
        with caminho.open("w", encoding="utf-8") as f:
            json.dump(ordenado, f, ensure_ascii=False, indent=2)
        return ordenado

    return [historico_por_num[k] for k in sorted(historico_por_num)]

def analisar_historico(historico):
    if not historico:
        raise ValueError("Histórico vazio.")

    frequencia = {n: 0 for n in range(1, 26)}
    ultimo_sorteio_em = {n: 0 for n in range(1, 26)}
    somas, pares_lista, repetidas_lista = [], [], []
    anterior_set = None
    total = len(historico)

    for indice, sorteio in enumerate(historico, start=1):
        dezenas = sorteio["dezenas"]
        somas.append(sum(dezenas))
        pares_lista.append(sum(1 for n in dezenas if n % 2 == 0))
        for n in dezenas:
            frequencia[n] += 1
            ultimo_sorteio_em[n] = indice
        atual_set = set(dezenas)
        if anterior_set is not None:
            repetidas_lista.append(len(atual_set & anterior_set))
        anterior_set = atual_set

    atraso = {n: (total - ultimo_sorteio_em[n]) for n in range(1, 26)}

    return {
        "total_concursos": total,
        "primeiro_concurso": historico[0]["concurso"],
        "ultimo_concurso": historico[-1]["concurso"],
        "ultimo_resultado": historico[-1]["dezenas"],
        "ultimo_data": historico[-1]["data"],
        "frequencia": frequencia,
        "atraso": atraso,
        "media_soma": sum(somas) / len(somas),
        "media_pares": sum(pares_lista) / len(pares_lista),
        "media_repetidas": (
            sum(repetidas_lista) / len(repetidas_lista) if repetidas_lista else 9.0
        ),
        "historico_somas": [
            {"concurso": h["concurso"], "soma": sum(h["dezenas"])}
            for h in historico[-50:]
        ],
        "historico_pares": [
            {
                "concurso": h["concurso"],
                "pares": sum(1 for n in h["dezenas"] if n % 2 == 0),
                "impares": sum(1 for n in h["dezenas"] if n % 2 != 0),
            }
            for h in historico[-20:]
        ],
    }

# ─────────────────────────────────────────
# NÚCLEO HEURÍSTICO
# ─────────────────────────────────────────

def calcular_peso(dezena, frequencia, atraso, total):
    freq_norm  = frequencia[dezena] / total
    atraso_norm = atraso[dezena] / total
    bonus = 0.15 if atraso[dezena] > 15 else 0.0
    return (0.60 * freq_norm) + (0.40 * atraso_norm) + bonus

def gerar_jogo_por_peso(resumo, filtro, max_tentativas=300_000):
    frequencia = resumo["frequencia"]
    atraso     = resumo["atraso"]
    total      = resumo["total_concursos"]
    ultimo_set = set(resumo["ultimo_resultado"])
    universo   = list(range(1, 26))
    pesos      = [calcular_peso(d, frequencia, atraso, total) for d in universo]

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

        jogo   = sorted(jogo)
        pares  = sum(1 for n in jogo if n % 2 == 0)
        soma   = sum(jogo)
        rep    = len(set(jogo) & ultimo_set)

        if not (
            filtro.pares_min  <= pares       <= filtro.pares_max
            and filtro.soma_min   <= soma        <= filtro.soma_max
            and filtro.repetidas_min <= rep      <= filtro.repetidas_max
        ):
            continue

        score = (
            abs(soma  - resumo["media_soma"])
            + abs(pares - resumo["media_pares"]) * 4.0
            + abs(rep   - resumo["media_repetidas"]) * 3.0
        )
        if score < melhor_score:
            melhor_score = score
            melhor_jogo  = jogo

    if melhor_jogo is None:
        raise RuntimeError("Nenhum jogo encontrado. Amplie os filtros.")

    return melhor_jogo, melhor_score

def avaliar_jogo(jogo, resumo):
    ultimo_set = set(resumo["ultimo_resultado"])
    frequencia = resumo["frequencia"]
    atraso     = resumo["atraso"]
    total      = resumo["total_concursos"]

    pares = sum(1 for n in jogo if n % 2 == 0)
    soma  = sum(jogo)
    rep   = len(set(jogo) & ultimo_set)

    detalhes = []
    for n in jogo:
        freq_pct = round(frequencia[n] / total * 100, 1)
        atr      = atraso[n]
        peso     = round(calcular_peso(n, frequencia, atraso, total) * 1000, 1)

        if atr >= 10:
            status = "atrasada"
        elif freq_pct >= 65:
            status = "quente"
        elif freq_pct <= 50:
            status = "fria"
        else:
            status = "neutra"

        motivo_map = {
            "atrasada": f"Sem sair há {atr} concursos — bônus heurístico aplicado",
            "quente":   f"Presente em {freq_pct}% dos sorteios históricos",
            "fria":     f"Aparece em apenas {freq_pct}% dos sorteios",
            "neutra":   f"Frequência moderada ({freq_pct}%), atraso de {atr}",
        }

        detalhes.append({
            "dezena":   n,
            "freq_pct": freq_pct,
            "atraso":   atr,
            "peso":     peso,
            "repetida": n in ultimo_set,
            "status":   status,
            "motivo":   motivo_map[status],
        })

    quentes   = sum(1 for d in detalhes if d["status"] == "quente")
    atrasadas = sum(1 for d in detalhes if d["status"] == "atrasada")

    confianca = 0
    if 170 <= soma  <= 220: confianca += 25
    if 6   <= pares <= 9:   confianca += 25
    if 8   <= rep   <= 10:  confianca += 25
    if quentes   >= 5:      confianca += 15
    if atrasadas >= 1:      confianca += 10

    return {
        "pares": pares, "impares": 15 - pares,
        "soma": soma, "repetidas": rep,
        "quentes": quentes, "atrasadas": atrasadas,
        "confianca": confianca,
        "detalhes": detalhes,
    }

# ─────────────────────────────────────────
# HTML
# ─────────────────────────────────────────

def gerar_html(resumo, jogo, score, av):
    ultimo_set  = set(resumo["ultimo_resultado"])
    dezenas_lst = list(range(1, 26))
    freq_vals   = [resumo["frequencia"][d] for d in dezenas_lst]
    atraso_vals = [resumo["atraso"][d] for d in dezenas_lst]
    peso_vals   = [
        round(calcular_peso(d, resumo["frequencia"], resumo["atraso"], resumo["total_concursos"]) * 1000, 2)
        for d in dezenas_lst
    ]

    hist_somas  = resumo["historico_somas"]
    labels_soma = [str(s["concurso"]) for s in hist_somas]
    vals_soma   = [s["soma"] for s in hist_somas]

    hist_pares   = resumo["historico_pares"]
    labels_par   = [str(p["concurso"]) for p in hist_pares]
    vals_pares   = [p["pares"]   for p in hist_pares]
    vals_impares = [p["impares"] for p in hist_pares]

    conf     = av["confianca"]
    conf_cor = "#3dba6e" if conf >= 80 else "#c8a84b" if conf >= 50 else "#e05555"
    conf_txt = "Alta"   if conf >= 80 else "Média"   if conf >= 50 else "Baixa"

    # ── Bolas do jogo ──
    def classe_bola(n):
        st = next(d["status"] for d in av["detalhes"] if d["dezena"] == n)
        if st == "atrasada": return "b-atrasada"
        if st == "quente":   return "b-quente"
        if n in ultimo_set:  return "b-rep"
        return "b-neutra"

    bolas_jogo = "".join(
        f'<div class="bola-wrap"><span class="{classe_bola(n)}">{n:02d}</span>'
        f'<span class="bola-tag">{next(d["status"] for d in av["detalhes"] if d["dezena"]==n)}</span></div>'
        for n in jogo
    )

    # ── Bolas último resultado ──
    ultimo_bolas = "".join(
        f'<span class="b-ult">{n:02d}</span>' for n in resumo["ultimo_resultado"]
    )

    # ── Tabela detalhes jogo ──
    rows_jogo = ""
    for d in av["detalhes"]:
        tag_map = {
            "quente":   '<span class="tag quente">Quente</span>',
            "fria":     '<span class="tag fria">Fria</span>',
            "atrasada": '<span class="tag atrasada">Atrasada</span>',
            "neutra":   '<span class="tag neutra">Neutra</span>',
        }
        rep_icon = "✔" if d["repetida"] else "—"
        rows_jogo += f"""
        <tr>
          <td><span class="bola-sm">{d['dezena']:02d}</span></td>
          <td class="num">{d['freq_pct']}%</td>
          <td class="num">{d['atraso']}</td>
          <td class="num">{d['peso']}</td>
          <td>{tag_map[d['status']]}</td>
          <td class="num">{rep_icon}</td>
          <td class="motivo">{d['motivo']}</td>
        </tr>"""

    # ── Tabela geral ──
    freq_sorted = sorted(resumo["frequencia"].items(), key=lambda x: -x[1])
    max_freq    = max(resumo["frequencia"].values())
    tabela_rows = ""
    for d, f in freq_sorted:
        pct   = round(f / resumo["total_concursos"] * 100, 1)
        bar_w = int(f / max_freq * 180)
        atr   = resumo["atraso"][d]
        no_jogo = "✔" if d in jogo else ""
        tabela_rows += f"""
        <tr>
          <td><span class="bola-sm {'bola-sm-dest' if d in jogo else ''}">{d:02d}</span></td>
          <td class="num">{f}</td>
          <td class="num">{pct}%</td>
          <td><div class="bar-cell"><div class="bar-fill" style="width:{bar_w}px"></div></div></td>
          <td class="num {'atraso-alto' if atr >= 5 else ''}">{atr}</td>
          <td class="num" style="color:var(--verde)">{no_jogo}</td>
        </tr>"""

    gerado_em = datetime.now().strftime("%d/%m/%Y às %H:%M")

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>LotecDark — Tomada de Decisão Lotofácil</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<style>
:root{{
  --bg:#1a1a1a;--surface:#242424;--surface2:#2e2e2e;
  --border:#3a3a3a;--accent:#c8a84b;--accent2:#4b8ec8;
  --verde:#3dba6e;--vermelho:#e05555;
  --texto:#e0e0e0;--sub:#888;
}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:'Segoe UI',system-ui,sans-serif;background:var(--bg);color:var(--texto)}}

/* HEADER */
header{{background:var(--surface);border-bottom:1px solid var(--border);padding:18px 32px;display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px}}
.logo{{display:flex;align-items:center;gap:12px}}
.logo-icon{{width:42px;height:42px;background:var(--accent);border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:1.3rem}}
.logo h1{{font-size:1.4rem;font-weight:800;letter-spacing:1px;color:var(--accent)}}
.logo p{{font-size:.75rem;color:var(--sub);margin-top:2px}}
.badges{{display:flex;gap:8px;flex-wrap:wrap}}
.badge{{padding:5px 13px;border-radius:20px;font-size:.75rem;font-weight:600;border:1px solid var(--border);background:var(--surface2)}}
.badge.d{{border-color:var(--accent);color:var(--accent)}}

/* LAYOUT */
.container{{max-width:1280px;margin:0 auto;padding:28px 16px}}
.sec{{font-size:.9rem;font-weight:700;color:var(--accent);text-transform:uppercase;letter-spacing:1.5px;margin:36px 0 16px;display:flex;align-items:center;gap:8px}}
.sec::before{{content:'';width:3px;height:16px;background:var(--accent);border-radius:2px;display:inline-block}}

/* CARD DECISÃO PRINCIPAL */
.card-decisao{{
  background:var(--surface);border:2px solid var(--accent);
  border-radius:16px;padding:32px;
}}
.dec-top{{display:flex;justify-content:space-between;align-items:flex-start;flex-wrap:wrap;gap:20px;margin-bottom:28px}}
.dec-titulo{{font-size:1.3rem;font-weight:800;color:var(--accent)}}
.dec-sub{{font-size:.82rem;color:var(--sub);margin-top:6px;line-height:1.5}}

/* BARRA CONFIANÇA */
.conf-wrap{{min-width:200px}}
.conf-label{{font-size:.75rem;color:var(--sub);margin-bottom:8px}}
.conf-track{{height:12px;background:var(--surface2);border-radius:10px;overflow:hidden}}
.conf-fill{{height:100%;border-radius:10px}}
.conf-valor{{font-size:1.5rem;font-weight:800;margin-top:8px}}
.conf-desc{{font-size:.75rem;color:var(--sub)}}

/* BOLAS GRANDES */
.bolas-grid{{
  display:grid;
  grid-template-columns:repeat(5,1fr);
  gap:12px;
  margin-bottom:28px;
}}
.bola-wrap{{display:flex;flex-direction:column;align-items:center;gap:6px}}
.b-neutra,.b-quente,.b-atrasada,.b-rep,.b-ult{{
  width:52px;height:52px;border-radius:50%;
  display:flex;align-items:center;justify-content:center;
  font-weight:800;font-size:1rem;
  transition:transform .15s;cursor:default;
}}
.b-neutra,.b-quente,.b-atrasada,.b-rep,.b-ult:hover{{transform:scale(1.08)}}
.b-neutra  {{background:#2e2e2e;color:var(--texto);border:1px solid #3a3a3a}}
.b-quente  {{background:#3dba6e;color:#fff}}
.b-atrasada{{background:#c8a84b;color:#1a1a1a}}
.b-rep     {{background:#4b8ec8;color:#fff}}
.b-ult     {{width:36px;height:36px;font-size:.8rem;background:#4b8ec8;color:#fff}}
.bola-tag  {{font-size:.65rem;color:var(--sub);text-transform:capitalize}}
.bola-sm   {{width:28px;height:28px;border-radius:50%;display:inline-flex;align-items:center;justify-content:center;font-weight:700;font-size:.72rem;background:#2e2e2e;color:var(--texto);border:1px solid #3a3a3a}}
.bola-sm-dest{{background:var(--accent);color:#1a1a1a}}

/* INDICADORES */
.inds{{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:10px}}
.ind{{background:var(--surface2);border:1px solid var(--border);border-radius:10px;padding:14px;text-align:center}}
.ind-v{{font-size:1.6rem;font-weight:800;line-height:1;margin:4px 0}}
.ind-l{{font-size:.7rem;color:var(--sub)}}

/* LEGENDA */
.legenda{{display:flex;gap:14px;flex-wrap:wrap;font-size:.78rem;color:var(--sub);margin-bottom:14px}}
.leg-item{{display:flex;align-items:center;gap:6px}}
.dot{{width:12px;height:12px;border-radius:50%;display:inline-block}}

/* ÚLTIMO RESULTADO */
.card{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:20px 24px}}
.ult-label{{font-size:.8rem;color:var(--sub);margin-bottom:10px}}

/* MÉTRICAS */
.grid-met{{display:grid;grid-template-columns:repeat(auto-fill,minmax(185px,1fr));gap:14px}}
.card-met{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px 20px;text-align:center}}
.met-v{{font-size:1.9rem;font-weight:800;color:var(--accent);line-height:1;margin:6px 0 4px}}
.met-l{{font-size:.75rem;color:var(--sub)}}
.met-s{{font-size:.7rem;color:var(--sub);margin-top:4px;opacity:.7}}

/* TABELAS */
.card-tab{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:20px;overflow-x:auto}}
table{{width:100%;border-collapse:collapse}}
thead th{{background:var(--surface2);color:var(--sub);padding:10px 12px;text-align:left;font-size:.73rem;text-transform:uppercase;letter-spacing:1px;border-bottom:1px solid var(--border)}}
tbody td{{padding:8px 12px;border-bottom:1px solid var(--border);font-size:.82rem;vertical-align:middle}}
tbody tr:hover td{{background:var(--surface2)}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.bar-cell{{width:180px}}
.bar-fill{{height:8px;background:var(--accent2);border-radius:4px}}
.atraso-alto{{color:var(--vermelho);font-weight:700}}
.motivo{{font-size:.75rem;color:var(--sub);max-width:260px}}

/* TAGS */
.tag{{display:inline-block;padding:2px 10px;border-radius:20px;font-size:.7rem;font-weight:600}}
.tag.quente  {{background:rgba(61,186,110,.15);color:#3dba6e}}
.tag.fria    {{background:rgba(224,85,85,.15);color:#e05555}}
.tag.atrasada{{background:rgba(200,168,75,.15);color:#c8a84b}}
.tag.neutra  {{background:rgba(136,136,136,.1);color:#888}}

/* GRÁFICOS */
.grid-g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(500px,1fr));gap:16px}}
.card-g{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:20px}}
.card-g h3{{font-size:.82rem;font-weight:600;color:var(--sub);margin-bottom:16px;text-transform:uppercase;letter-spacing:1px}}

footer{{text-align:center;padding:28px;font-size:.75rem;color:var(--sub);border-top:1px solid var(--border);margin-top:48px}}

@media(max-width:650px){{
  .grid-g{{grid-template-columns:1fr}}
  .bolas-grid{{grid-template-columns:repeat(5,1fr);gap:8px}}
  .b-neutra,.b-quente,.b-atrasada,.b-rep{{width:42px;height:42px;font-size:.85rem}}
}}
</style>
</head>
<body>

<header>
  <div class="logo">
    <div class="logo-icon">🎲</div>
    <div>
      <h1>LotecDark</h1>
      <p>Tomada de decisão heurística · Lotofácil</p>
    </div>
  </div>
  <div class="badges">
    <span class="badge d">Concurso #{resumo['ultimo_concurso']}</span>
    <span class="badge">{resumo['total_concursos']} sorteios analisados</span>
    <span class="badge">Gerado em {gerado_em}</span>
  </div>
</header>

<div class="container">

  <!-- ══ ÚLTIMO RESULTADO ══ -->
  <div class="sec">Último Resultado — Concurso #{resumo['ultimo_concurso']}</div>
  <div class="card">
    <div class="ult-label">Data: {resumo['ultimo_data']}</div>
    <div style="display:flex;flex-wrap:wrap;gap:6px">{ultimo_bolas}</div>
  </div>

  <!-- ══ MÉDIAS HISTÓRICAS ══ -->
  <div class="sec">Médias Históricas</div>
  <div class="grid-met">
    <div class="card-met">
      <div class="met-l">Soma média</div>
      <div class="met-v">{resumo['media_soma']:.0f}</div>
      <div class="met-s">faixa ideal 170–220</div>
    </div>
    <div class="card-met">
      <div class="met-l">Média de pares</div>
      <div class="met-v">{resumo['media_pares']:.1f}</div>
      <div class="met-s">de 15 dezenas</div>
    </div>
    <div class="card-met">
      <div class="met-l">Média de repetidas</div>
      <div class="met-v">{resumo['media_repetidas']:.1f}</div>
      <div class="met-s">do concurso anterior</div>
    </div>
    <div class="card-met">
      <div class="met-l">Dezena mais frequente</div>
      <div class="met-v">{max(resumo['frequencia'], key=resumo['frequencia'].get):02d}</div>
      <div class="met-s">{max(resumo['frequencia'].values())}x sorteada</div>
    </div>
    <div class="card-met">
      <div class="met-l">Dezena mais atrasada</div>
      <div class="met-v">{max(resumo['atraso'], key=resumo['atraso'].get):02d}</div>
      <div class="met-s">{max(resumo['atraso'].values())} concursos sem sair</div>
    </div>
  </div>

  <!-- ══ TOMADA DE DECISÃO ══ -->
  <div class="sec">🎯 Tomada de Decisão — Jogo para o Concurso #{resumo['ultimo_concurso'] + 1}</div>

  <div class="legenda">
    <span class="leg-item"><span class="dot" style="background:#3dba6e"></span>Quente — alta frequência histórica</span>
    <span class="leg-item"><span class="dot" style="background:#c8a84b"></span>Atrasada — bônus heurístico ativo</span>
    <span class="leg-item"><span class="dot" style="background:#4b8ec8"></span>Repetida do último concurso</span>
    <span class="leg-item"><span class="dot" style="background:#2e2e2e;border:1px solid #555"></span>Neutra</span>
  </div>

  <div class="card-decisao">
    <div class="dec-top">
      <div>
        <div class="dec-titulo">Aposte nesses 15 números</div>
        <div class="dec-sub">
          Gerados por amostragem ponderada: 60% frequência histórica + 40% atraso.<br>
          Filtros aplicados: soma {av['soma']} · {av['pares']} pares · {av['repetidas']} repetidas do concurso anterior.<br>
          Score de desvio das médias: <strong style="color:var(--accent)">{score:.1f}</strong> — quanto menor, mais alinhado ao padrão histórico.
        </div>
      </div>
      <div class="conf-wrap">
        <div class="conf-label">Confiança heurística</div>
        <div class="conf-track">
          <div class="conf-fill" style="width:{conf}%;background:{conf_cor}"></div>
        </div>
        <div class="conf-valor" style="color:{conf_cor}">{conf}%</div>
        <div class="conf-desc">{conf_txt} — baseada em {resumo['total_concursos']} sorteios</div>
      </div>
    </div>

    <!-- BOLAS -->
    <div class="bolas-grid">
      {bolas_jogo}
    </div>

    <!-- INDICADORES -->
    <div class="inds">
      <div class="ind">
        <div class="ind-l">Soma</div>
        <div class="ind-v" style="color:var(--accent)">{av['soma']}</div>
        <div class="ind-l">ideal 170–220</div>
      </div>
      <div class="ind">
        <div class="ind-l">Pares</div>
        <div class="ind-v" style="color:var(--accent2)">{av['pares']}</div>
        <div class="ind-l">média {resumo['media_pares']:.1f}</div>
      </div>
      <div class="ind">
        <div class="ind-l">Ímpares</div>
        <div class="ind-v" style="color:var(--accent2)">{av['impares']}</div>
        <div class="ind-l">de 15 dezenas</div>
      </div>
      <div class="ind">
        <div class="ind-l">Repetidas</div>
        <div class="ind-v" style="color:var(--verde)">{av['repetidas']}</div>
        <div class="ind-l">média {resumo['media_repetidas']:.1f}</div>
      </div>
      <div class="ind">
        <div class="ind-l">Quentes</div>
        <div class="ind-v" style="color:var(--verde)">{av['quentes']}</div>
        <div class="ind-l">alta freq.</div>
      </div>
      <div class="ind">
        <div class="ind-l">Atrasadas</div>
        <div class="ind-v" style="color:var(--accent)">{av['atrasadas']}</div>
        <div class="ind-l">c/ bônus</div>
      </div>
    </div>
  </div>

  <!-- ══ DETALHES DO JOGO ══ -->
  <div class="sec">Por que cada número foi escolhido</div>
  <div class="card-tab">
    <table>
      <thead>
        <tr>
          <th>Nº</th>
          <th style="text-align:right">Freq.</th>
          <th style="text-align:right">Atraso</th>
          <th style="text-align:right">Peso</th>
          <th>Status</th>
          <th style="text-align:right">Repetida</th>
          <th>Motivo da inclusão</th>
        </tr>
      </thead>
      <tbody>{rows_jogo}</tbody>
    </table>
  </div>

  <!-- ══ GRÁFICOS ══ -->
  <div class="sec">Análise Gráfica</div>
  <div class="grid-g">

    <div class="card-g">
      <h3>Peso heurístico — dezenas selecionadas em destaque</h3>
      <canvas id="cPeso"></canvas>
    </div>

    <div class="card-g">
      <h3>Frequência histórica por dezena</h3>
      <canvas id="cFreq"></canvas>
    </div>

    <div class="card-g">
      <h3>Atraso por dezena (vermelho = ≥ 5 concursos)</h3>
      <canvas id="cAtraso"></canvas>
    </div>

    <div class="card-g">
      <h3>Soma das dezenas — últimos 50 concursos</h3>
      <canvas id="cSoma"></canvas>
    </div>

    <div class="card-g">
      <h3>Pares × Ímpares — últimos 20 concursos</h3>
      <canvas id="cPar"></canvas>
    </div>

  </div>

  <!-- ══ TABELA GERAL ══ -->
  <div class="sec">Todas as Dezenas — Frequência, Atraso e Presença no Jogo</div>
  <div class="card-tab">
    <table>
      <thead>
        <tr>
          <th>Dezena</th>
          <th style="text-align:right">Aparições</th>
          <th style="text-align:right">%</th>
          <th>Proporção</th>
          <th style="text-align:right">Atraso</th>
          <th style="text-align:right">No jogo</th>
        </tr>
      </thead>
      <tbody>{tabela_rows}</tbody>
    </table>
  </div>

</div>

<footer>
  ⚠️ Análise puramente estatística. Não garante acertos. Jogue com responsabilidade.<br>
  Dados: API Caixa Econômica Federal · LotecDark
</footer>

<script>
Chart.defaults.color='#888';
Chart.defaults.borderColor='#3a3a3a';
const dz={json.dumps(dezenas_lst)};
const fv={json.dumps(freq_vals)};
const av={json.dumps(atraso_vals)};
const pv={json.dumps(peso_vals)};
const jg={json.dumps(jogo)};
const ls={json.dumps(labels_soma)};
const vs={json.dumps(vals_soma)};
const lp={json.dumps(labels_par)};
const vpa={json.dumps(vals_pares)};
const vim={json.dumps(vals_impares)};

const inJogo=i=>jg.includes(dz[i]);

new Chart(document.getElementById('cPeso'),{{type:'bar',data:{{labels:dz,datasets:[{{data:pv,backgroundColor:pv.map((_,i)=>inJogo(i)?'#c8a84b':'#2e2e2e'),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#2e2e2e'}}}},y:{{beginAtZero:true,grid:{{color:'#2e2e2e'}}}}}}}}}});

new Chart(document.getElementById('cFreq'),{{type:'bar',data:{{labels:dz,datasets:[{{data:fv,backgroundColor:fv.map((_,i)=>inJogo(i)?'#3dba6e':'#2e2e2e'),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#2e2e2e'}}}},y:{{beginAtZero:true,grid:{{color:'#2e2e2e'}}}}}}}}}});

new Chart(document.getElementById('cAtraso'),{{type:'bar',data:{{labels:dz,datasets:[{{data:av,backgroundColor:av.map((v,i)=>inJogo(i)?'#c8a84b':v>=5?'#e05555':'#2e2e2e'),borderRadius:4}}]}},options:{{plugins:{{legend:{{display:false}}}},scales:{{x:{{grid:{{color:'#2e2e2e'}}}},y:{{beginAtZero:true,grid:{{color:'#2e2e2e'}}}}}}}}}});

new Chart(document.getElementById('cSoma'),{{type:'line',data:{{labels:ls,datasets:[
  {{data:vs,borderColor:'#c8a84b',backgroundColor:'rgba(200,168,75,.08)',fill:true,tension:.3,pointRadius:2,label:'Soma'}},
  {{data:Array(vs.length).fill(170),borderColor:'#3dba6e',borderDash:[4,4],pointRadius:0,label:'Mín 170'}},
  {{data:Array(vs.length).fill(220),borderColor:'#e05555',borderDash:[4,4],pointRadius:0,label:'Máx 220'}},
  {{data:Array(vs.length).fill({av['soma']}),borderColor:'#c8a84b',borderDash:[2,2],pointRadius:0,label:'Este jogo ({av["soma"]})'}}
]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12}}}}}},scales:{{x:{{ticks:{{maxTicksLimit:10}},grid:{{color:'#2e2e2e'}}}},y:{{min:150,max:240,grid:{{color:'#2e2e2e'}}}}}}}}}});

new Chart(document.getElementById('cPar'),{{type:'bar',data:{{labels:lp,datasets:[
  {{label:'Pares',data:vpa,backgroundColor:'#4b8ec8',borderRadius:4}},
  {{label:'Ímpares',data:vim,backgroundColor:'#3dba6e',borderRadius:4}}
]}},options:{{plugins:{{legend:{{position:'bottom',labels:{{boxWidth:12}}}}}},scales:{{x:{{stacked:true,ticks:{{maxTicksLimit:10}},grid:{{color:'#2e2e2e'}}}},y:{{stacked:true,beginAtZero:true,grid:{{color:'#2e2e2e'}}}}}}}}}});
</script>
</body>
</html>"""

# ─────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────

if __name__ == "__main__":
    print("=" * 52)
    print("   LotecDark — Tomada de Decisão Lotofácil")
    print("=" * 52)

    print("\n[1/4] Carregando / atualizando histórico...")
    historico = carregar_ou_atualizar_historico()

    print("[2/4] Analisando...")
    resumo = analisar_historico(historico)
    print(f"      #{resumo['primeiro_concurso']} → #{resumo['ultimo_concurso']} ({resumo['total_concursos']} sorteios)")

    print("[3/4] Gerando jogo recomendado...")
    jogo, score = gerar_jogo_por_peso(resumo, FiltroLotofacil())
    av = avaliar_jogo(jogo, resumo)
    print(f"      {' - '.join(f'{n:02d}' for n in jogo)}")
    print(f"      Soma:{av['soma']} Pares:{av['pares']} Rep:{av['repetidas']} Conf:{av['confianca']}% Score:{score:.1f}")

    print("[4/4] Gerando index.html...")
    html = gerar_html(resumo, jogo, score, av)
    Path("index.html").write_text(html, encoding="utf-8")

    print("\n✅ Pronto! Abra o index.html no navegador.")
