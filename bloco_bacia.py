"""Bloco da Bacia do Paraná para o Panorama 3D: colunas estratigráficas dos poços ANP de SC, projetadas numa reta e
estendidas perpendicularmente a ela (hipótese: as camadas não mudam na direção perpendicular à reta).

Fonte dos poços: pocos_ANP_isolados.xlsx (2_Banco_de_Dados/dados_base, só leitura). Abaixo do fundo dos poços não há controle:
o preenchimento até o embasamento segue, só como ilustração, o contato do esquema de Milani e Zalán (1998) digitalizado
(dados_regionais/milani_esquema.json), calibrado por uma constante nos poços que atingiram o embasamento.

Nada aqui é medido entre poços: é interpolação linear em função da distância ao longo da reta.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

COR_SERRA_GERAL = "#2E8B57"   # cor da CPRM (SIG SC, camada de litologia) para a Serra Geral

# unidades dos poços, de cima para baixo: (coluna, rótulo, cor). Mesmas cores da seção regional (sec2d).
UNIDADES = [
    ("Gp_SerraGeral", "Serra Geral", COR_SERRA_GERAL),
    ("Fm_Botucatu", "Botucatu", "#E8D27A"),
    ("Fm_Piramboia", "Pirambóia", "#F2E24A"),
    ("Fm_RosarioDoSul", "Rosário do Sul", "#E3C65A"),
    ("Fm_RioDoRasto", "Rio do Rasto", "#D9A88A"),
    ("sbGp_EstradaNova", "Estrada Nova (Teresina + Serra Alta)", "#FB8D74"),
    ("Fm_Irati", "Irati", "#C8625D"),
    ("Fm_Palermo", "Palermo", "#FF7757"),
    ("Fm_RioBonito", "Rio Bonito", "#E3644F"),
    ("Gp_Itarare", "Itararé", "#B5173D"),
    ("Gp_Parana", "Grupo Paraná", "#B7D6C6"),
    ("Gp_RioIvai", "Rio Ivaí", "#DB7C28"),
    ("Embasamento", "Embasamento (poços)", "#B72D22"),
]
COR_EXT = "#5C7690"        # preenchimento esquemático abaixo do fundo dos poços
COR_EMB_ESQ = "#8E2A22"    # embasamento esquemático
COR_NEUTRO = "#2A4663"     # fora do controle dos poços
ROT_EXT = "Sem controle (esquema de Milani e Zalán)"
ROT_EMB_ESQ = "Embasamento (esquema)"
ROT_NEUTRO = "Fora do controle dos poços"
S_MARGEM_LESTE = 10.0      # km além do último poço da reta em que as camadas ainda são desenhadas


class BlocoBacia:
    def __init__(self, xlsx, milani_json):
        xl = pd.read_excel(xlsx, sheet_name=None)
        res, top = xl["Resumo"], xl["Topos_unidades"]
        x = res["E_utm22s"].to_numpy(float)
        y = res["N_utm22s"].to_numpy(float)
        self.cx, self.cy = x.mean(), y.mean()
        _, _, vt = np.linalg.svd(np.c_[x - self.cx, y - self.cy], full_matrices=False)
        d = vt[0] if vt[0][0] > 0 else -vt[0]
        self.d = d                                   # sentido W→L
        self.n = np.array([-d[1], d[0]])             # normal para o norte
        s_abs = ((x - self.cx) * d[0] + (y - self.cy) * d[1]) / 1000.0
        self.s0 = float(s_abs.min())
        s = s_abs - self.s0
        nomes_u = [u[0] for u in UNIDADES]
        ordem = np.argsort(s)
        self.pocos = []
        topos, pisos, emb = [], [], []
        for i in ordem:
            nome, collar, td = res.loc[i, "Poco"], float(res.loc[i, "Cota_boca_m"]), float(res.loc[i, "Profundidade_total_m"])
            t = top[top["Poco"] == nome].set_index("unidade")
            pres = [k for k, u in enumerate(nomes_u) if u in t.index]
            primeira, ultima = pres[0], pres[-1]
            tz = []
            for k, u in enumerate(nomes_u):
                if u in t.index:
                    tz.append(collar - float(t.loc[u, "prof_topo_m"]))
                elif k < primeira:
                    tz.append(collar)                              # erodida ou ausente acima da primeira unidade medida
                elif k < ultima:                                   # ausente entre duas medidas: espessura zero
                    prox = next(j for j in pres if j > k)
                    tz.append(collar - float(t.loc[nomes_u[prox], "prof_topo_m"]))
                else:
                    tz.append(np.nan)                              # abaixo do fundo do poço: sem controle
            topos.append(tz)
            pisos.append(collar - td)
            emb.append(tz[-1] if nomes_u[-1] in t.index else np.nan)
            self.pocos.append(dict(nome=nome, s=float(s[i]), e=float(x[i]), n=float(y[i]), collar=collar, td=td))
        self.s_poco = np.array([p["s"] for p in self.pocos])
        self.topos, self.piso_poco, self.emb_poco = np.array(topos), np.array(pisos), np.array(emb)
        self.s_max = float(self.s_poco.max()) + S_MARGEM_LESTE

        # corpos intrusivos (soleiras de diabásio) atravessados pelos poços: cota do topo e da base, espessura e encaixante
        pos = {p["nome"]: p for p in self.pocos}
        self.corpos = []
        for r in xl["Corpos_intrusivos"].itertuples():
            p = pos.get(r.Poco)
            if p is None:
                continue
            self.corpos.append(dict(poco=r.Poco, e=p["e"], n=p["n"], s=p["s"], off=float(self.proj(p["e"], p["n"])[1]),
                                    ztop=p["collar"] - float(r.prof_topo_m), zbot=p["collar"] - float(r.prof_base_m),
                                    prof=float(r.prof_topo_m), esp=float(r.espessura_m), host=str(r.unidade_encaixante)))

        # contato de base de Milani (digitalizado), mapeado no trecho final do esquema (borda SE): x = x_fim - extensão + s
        m = json.loads(Path(milani_json).read_text(encoding="utf-8"))
        mx, mb = np.array(m["x_km"], float), np.array([np.nan if v is None else v for v in m["contatos"]["bot"]], float)
        x0 = mx.max() - float(self.s_poco.max())
        self._mx, self._mb, self._x0 = mx, mb, x0
        ok = ~np.isnan(self.emb_poco)
        m_poco = np.interp(x0 + self.s_poco[ok], mx, mb)
        self.ajuste = float(np.median(self.emb_poco[ok] - m_poco))      # constante que leva o contato do esquema aos poços
        self.resid = (self.emb_poco[ok] - m_poco - self.ajuste).round(0).tolist()

    # ---- projeção ----
    def proj(self, px, py):
        px, py = np.asarray(px, float), np.asarray(py, float)
        s = ((px - self.cx) * self.d[0] + (py - self.cy) * self.d[1]) / 1000.0 - self.s0
        return s, ((px - self.cx) * self.n[0] + (py - self.cy) * self.n[1]) / 1000.0

    def ponto(self, s):
        s = np.asarray(s, float)
        return self.cx + (s + self.s0) * 1000.0 * self.d[0], self.cy + (s + self.s0) * 1000.0 * self.d[1]

    def norte(self, px, py):
        """>0 ao norte da reta."""
        _, off = self.proj(px, py)
        return off

    # ---- colunas ----
    def contatos(self, s):
        """Cotas de contato em função de s (km): C[0..13] (topo da unidade k = C[k]; base = C[k+1]), piso dos poços,
        base do preenchimento de Milani. Sem o relevo (o recorte pelo terreno é feito por quem desenha)."""
        s = np.clip(np.asarray(s, float), 0.0, self.s_poco.max())
        n = len(UNIDADES)
        piso = np.interp(s, self.s_poco, self.piso_poco)
        C = np.empty((n + 1, s.size))
        for k in range(n):
            ok = ~np.isnan(self.topos[:, k])
            C[k] = np.interp(s, self.s_poco[ok], self.topos[ok, k]) if ok.any() else piso
        C[n] = piso
        for k in range(1, n + 1):                      # ordem estratigráfica
            C[k] = np.minimum(C[k], C[k - 1])
        C = np.maximum(C, piso)                        # nada abaixo do fundo dos poços
        mil = np.interp(self._x0 + s, self._mx, self._mb) + self.ajuste
        base_ext = np.minimum(mil, piso)
        return C, piso, base_ext

    def legenda(self):
        return [(rot, cor) for _, rot, cor in UNIDADES] + [(ROT_EXT, COR_EXT), (ROT_EMB_ESQ, COR_EMB_ESQ), (ROT_NEUTRO, COR_NEUTRO)]


def faixa(xs, ys, ztop, zbot):
    """Faixa vertical (uma quadra entre cada par de pontos consecutivos da poligonal): x,y,z,i,j,k para Mesh3d."""
    xs, ys, ztop, zbot = (np.asarray(a, float) for a in (xs, ys, ztop, zbot))
    n = len(xs)
    X, Y, Z = np.concatenate([xs, xs]), np.concatenate([ys, ys]), np.concatenate([ztop, zbot])
    a = np.arange(n - 1)
    I = np.concatenate([a, a + 1])
    J = np.concatenate([a + 1, a + n + 1])
    K = np.concatenate([a + n, a + n])
    return X, Y, Z, I, J, K


def recortar(X, Y, Z, I, J, K, manter):
    """Mantém só os triângulos em que manter(cx, cy, zmedio) é verdadeiro (centroide)."""
    cx = (X[I] + X[J] + X[K]) / 3.0
    cy = (Y[I] + Y[J] + Y[K]) / 3.0
    cz = (Z[I] + Z[J] + Z[K]) / 3.0
    m = manter(cx, cy, cz)
    I, J, K = I[m], J[m], K[m]
    if not len(I):
        return None
    usados, novo = np.unique(np.concatenate([I, J, K]), return_inverse=True)
    n = len(I)
    return X[usados], Y[usados], Z[usados], novo[:n], novo[n:2 * n], novo[2 * n:]


def cilindro(cx, cy, zt, zb, R, n=40):
    """Disco (cilindro baixo) centrado em (cx, cy) entre as cotas zb e zt: x,y,z,i,j,k para Mesh3d."""
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    x, y = cx + R * np.cos(a), cy + R * np.sin(a)
    X = np.concatenate([[cx, cx], x, x])
    Y = np.concatenate([[cy, cy], y, y])
    Z = np.concatenate([[zt, zb], np.full(n, zt), np.full(n, zb)])
    k = np.arange(n)
    k1 = (k + 1) % n
    I = np.concatenate([np.zeros(n, int), np.ones(n, int), 2 + k, 2 + k])
    J = np.concatenate([2 + k, 2 + n + k1, 2 + k1, 2 + n + k1])
    K = np.concatenate([2 + k1, 2 + n + k, 2 + n + k, 2 + n + k])
    return X, Y, Z, I, J, K
