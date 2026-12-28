"""Gera o panorama 3D regional (HTML autonomo, Plotly) do norte de Santa Catarina:
relevo + batimetria (AWS Terrain Tiles / Terrarium, derivado de SRTM e GEBCO), textura de
satelite (Esri World Imagery), lineamentos regionais, pocos (ANP + SAG), a area de estudo de
Taio e os corpos intrusivos -- base simplificada pra reconstrucao da cinematica do Gondwana.

Uso:  python gerar_panorama_3d.py   ->  panorama_3d_taio.html
Os mosaicos de elevacao e satelite sao baixados uma vez e guardados em cache/ (apagar pra rebaixar).
"""
import base64
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs
from pyproj import Transformer
from scipy.ndimage import map_coordinates
from shapely.geometry import box

AQUI = Path(__file__).parent
MESTRADO = AQUI.parent.parent
sys.path.insert(0, str(MESTRADO / "4_GIT_TPS" / "mod3d"))
import gerar_visualizador_3d as v  # noqa: E402  (paleta e constantes da marca)
sys.path.insert(0, str(AQUI))
import bloco_bacia as BB  # noqa: E402  (bloco da Bacia do Parana: colunas dos pocos ANP + esquema de Milani)

BANCO = MESTRADO / "2_Banco_de_Dados"
LINEAMENTOS_GPKG = BANCO / "Unificação" / "lineamentos_direcoes.gpkg"
GEOLOGIA_REGIONAL_GPKG = BANCO / "dados_base" / "geologia_regional_sc.gpkg"
POCOS_GPKG = BANCO / "Unificação" / "pocos_regionais.gpkg"
LOGO_PATH = AQUI / "assets" / "logo_taio.png"
CACHE = AQUI / "cache"
OUT_HTML = AQUI / "panorama_3d_taio.html"

CRS_UTM = "EPSG:31982"
# panorama: retangulo desenhado (Alto Vale, Serra, Itajai, plataforma) ampliado pra oeste pra incluir
# os pocos ANP/SAG (a maioria fica no interior). UTM 22S.
PANORAMA = (440000.0, 6930000.0, 790000.0, 7110000.0)
TAIO_AREA = (582500.0, 6995000.0, 604500.0, 7029000.0)
ZOOM_ELEV, ZOOM_SAT = 9, 10
# geofisica regional: mapa de cores (Tilt da magnetometria aerea, AGG) -- imagem RGBA, SO LEITURA; sem barra de cores nem valores
GEOF_REGIONAL = MESTRADO / "0_ORGANIZADO" / "02_Dados_GIS_Base" / "Geofisica_Organizada" / "Regional" / "Regional_Tilt_AGG_mag_4012.tif"
GEOF_PASSO = 350.0             # m entre vertices da superficie do Tilt (o mapa original tem ~78 m)
GEOF_ELEV = 25.0               # m acima do relevo, so para nao z-fight
N_X = 330                      # vertices em X (Y proporcional)
EXAGERO_PADRAO = 8
ELEV_LINHA = 40.0
COR_LINEAMENTO = {"Positivo": "#2E7D5B", "Negativo": "#E8A33D"}
URL_TERRARIUM = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"


PLANILHA_POCOS = BANCO / "dados_base" / "pocos_ANP_isolados.xlsx"
MILANI_JSON = AQUI / "dados_regionais" / "milani_esquema.json"
COR_DISCO = "#2E8B57"   # soleiras = Serra Geral: mesma cor da CPRM
R_DISCO_KM = 15.0              # raio ESQUEMATICO dos discos das soleiras dos pocos (nao medido)


def camadas_planilha_pocos(f_relevo, nomes_permitidos):
    """Soleiras (intervalos topo-base) e topos de unidade dos pocos da planilha PMP/ANP, referidos ao relevo do DEM.
    f_relevo(xs, ys) -> z do terreno; so os pocos em nomes_permitidos entram. Retorna None se a planilha nao existe."""
    import pandas as _pd
    if not PLANILHA_POCOS.exists():
        return None
    xl = _pd.read_excel(PLANILHA_POCOS, sheet_name=None)
    res = xl["Resumo"].set_index("Poco")[["E_utm22s", "N_utm22s"]]
    res = res[res.index.isin(list(nomes_permitidos))]
    if not len(res):
        return None
    zt = dict(zip(res.index, np.asarray(f_relevo(res["E_utm22s"].values, res["N_utm22s"].values), float)))
    ex, ey = res["E_utm22s"].to_dict(), res["N_utm22s"].to_dict()
    sx, sy, sz = [], [], []
    sol = xl["Corpos_intrusivos"]
    for r in sol[sol["Poco"].isin(res.index)].itertuples():
        x, y, z0 = ex[r.Poco], ey[r.Poco], zt[r.Poco]
        sx += [x, x, None]; sy += [y, y, None]; sz += [z0 - r.prof_topo_m, z0 - r.prof_base_m, None]
    tx, ty, tz, tt = [], [], [], []
    top = xl["Topos_unidades"]
    for r in top[top["Poco"].isin(res.index) & top["prof_topo_m"].notna()].itertuples():
        x, y, z0 = ex[r.Poco], ey[r.Poco], zt[r.Poco]
        zc = z0 - r.prof_topo_m
        tx.append(x); ty.append(y); tz.append(zc)
        tt.append(f"<b>{r.Poco}</b><br>{r.nome_unidade}<br>topo a {r.prof_topo_m:.0f} m (cota {zc:.0f} m)")
    return sx, sy, sz, tx, ty, tz, tt


def mosaico(nome, fonte, zoom):
    """Baixa (ou le do cache) o mosaico de tiles cobrindo o panorama. Devolve (array RGB, extent EPSG:3857)."""
    import contextily as ctx
    arq, arq_ext = CACHE / f"{nome}_z{zoom}.npy", CACHE / f"{nome}_z{zoom}_ext.npy"
    if arq.exists():
        return np.load(arq), np.load(arq_ext)
    print(f"Baixando {nome} (zoom {zoom})...")
    w, s, e, n = gpd.GeoSeries([box(*PANORAMA)], crs=CRS_UTM).to_crs(4326).total_bounds
    img, ext = ctx.bounds2img(w - 0.05, s - 0.05, e + 0.05, n + 0.05, ll=True, zoom=zoom, source=fonte, n_connections=8)
    CACHE.mkdir(exist_ok=True)
    np.save(arq, img[:, :, :3]); np.save(arq_ext, np.array(ext))
    return img[:, :, :3], np.array(ext)


def amostrar(img, ext, gx, gy, ordem=1):
    """Amostra o mosaico (EPSG:3857) nos pontos (gx, gy) em UTM; devolve array (h, w, canais)."""
    lon, lat = Transformer.from_crs(CRS_UTM, 4326, always_xy=True).transform(gx, gy)
    mx, my = Transformer.from_crs(4326, 3857, always_xy=True).transform(lon, lat)
    h, w = img.shape[:2]
    col = (mx - ext[0]) / (ext[1] - ext[0]) * w - 0.5
    row = (ext[3] - my) / (ext[3] - ext[2]) * h - 0.5
    return np.stack([map_coordinates(img[:, :, c].astype(float), [row, col], order=ordem, mode="nearest") for c in range(img.shape[2])], axis=-1)


def hex_rgb(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=float)


def cores_hipsometricas(z):
    """Terra: rampa hipsometrica da marca; mar: azuis por profundidade."""
    terra = np.array([hex_rgb(c) for c in v.CORES_HIPSOMETRICAS])
    zt = np.clip(z / 1100.0, 0, 1) * (len(terra) - 1)
    lo = np.floor(zt).astype(int).clip(0, len(terra) - 2)
    fr = (zt - lo)[..., None]
    c_terra = terra[lo] * (1 - fr) + terra[lo + 1] * fr
    mar_raso, mar_fundo = hex_rgb("#5BA3D9"), hex_rgb("#0A2A4A")
    ft = np.clip(-z / 2500.0, 0, 1)[..., None]
    c_mar = mar_raso * (1 - ft) + mar_fundo * ft
    return np.where((z >= 0)[..., None], c_terra, c_mar).astype(np.uint8)


def triangulos_grade(ny, nx):
    idx = np.arange(ny * nx).reshape(ny, nx)
    a, b, c, d = idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, :-1].ravel(), idx[1:, 1:].ravel()
    return np.concatenate([a, b]), np.concatenate([b, d]), np.concatenate([c, c])


def superficie_tilt(gx, gy, gz):
    """Superficie do Tilt regional: grade UTM de GEOF_PASSO m sobre o relevo (interpolado), so onde ha dado no mapa.
    Devolve um go.Mesh3d (cores do proprio mapa) ou None se o arquivo nao existir."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin
    from rasterio.warp import reproject, transform_bounds
    from scipy.interpolate import RegularGridInterpolator
    if not GEOF_REGIONAL.exists():
        return None
    with rasterio.open(GEOF_REGIONAL) as r:
        a = r.read().astype("float32")
        alfa = (a[3] > 127) if r.count >= 4 else np.ones(a.shape[1:], bool)
        bx0, by0, bx1, by1 = transform_bounds(r.crs, CRS_UTM, *r.bounds)
        bx0, by0 = np.floor(bx0 / GEOF_PASSO) * GEOF_PASSO, np.floor(by0 / GEOF_PASSO) * GEOF_PASSO
        w, h = int(np.ceil((bx1 - bx0) / GEOF_PASSO)), int(np.ceil((by1 - by0) / GEOF_PASSO))
        tr = from_origin(bx0, by0 + h * GEOF_PASSO, GEOF_PASSO, GEOF_PASSO)
        pm = np.stack([a[0] * alfa, a[1] * alfa, a[2] * alfa, alfa * 255.0]).astype("float32")     # cor pre-multiplicada
        out = np.zeros((4, h, w), "float32")
        for b in range(4):
            reproject(pm[b], out[b], src_transform=r.transform, src_crs=r.crs, dst_transform=tr, dst_crs=CRS_UTM, resampling=Resampling.average)
    al = out[3] / 255.0
    rgb = np.where(al > 0.02, out[:3] / np.maximum(al, 1e-6), 0).clip(0, 255).transpose(1, 2, 0)
    xs = bx0 + (np.arange(w) + 0.5) * GEOF_PASSO
    ys = by0 + h * GEOF_PASSO - (np.arange(h) + 0.5) * GEOF_PASSO          # linhas de cima para baixo
    X, Y = np.meshgrid(xs, ys)
    interp = RegularGridInterpolator((gy[:, 0], gx[0, :]), gz, bounds_error=False, fill_value=None)
    Z = interp(np.c_[Y.ravel(), X.ravel()]).reshape(h, w) + GEOF_ELEV
    ok = al > 0.5
    ti, tj, tk = triangulos_grade(h, w)
    manter = ok.ravel()[ti] & ok.ravel()[tj] & ok.ravel()[tk]
    ti, tj, tk = ti[manter], tj[manter], tk[manter]
    usados = np.unique(np.concatenate([ti, tj, tk]))
    novo = np.full(h * w, -1, int); novo[usados] = np.arange(len(usados))
    print(f"  geofisica regional (Tilt): {w}x{h} celulas de {GEOF_PASSO:.0f} m, {len(usados)} vertices, {len(ti)} triangulos")
    return go.Mesh3d(x=np.round(X.ravel()[usados], 0), y=np.round(Y.ravel()[usados], 0), z=np.round(Z.ravel()[usados], 0),
                     i=novo[ti], j=novo[tj], k=novo[tk], vertexcolor=rgb.reshape(-1, 3)[usados].astype(np.uint8),
                     name="Tilt magnético regional (AGG)", showlegend=False, hoverinfo="skip", visible=False, meta="geof",
                     flatshading=True, lighting=dict(ambient=1.0, diffuse=0.0, specular=0.0))


def main():
    x0, y0, x1, y1 = PANORAMA
    dx, dy = x1 - x0, y1 - y0
    nx, ny = N_X, int(N_X * dy / dx)
    gx, gy = np.meshgrid(np.linspace(x0, x1, nx), np.linspace(y0, y1, ny))

    elev_img, elev_ext = mosaico("terrarium", URL_TERRARIUM, ZOOM_ELEV)
    import contextily as ctx
    sat_img, sat_ext = mosaico("esri", ctx.providers.Esri.WorldImagery, ZOOM_SAT)
    rgb = amostrar(elev_img, elev_ext, gx, gy)
    gz = rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - 32768
    gz = np.round(gz, 0)
    print(f"Relevo: {gz.min():.0f} a {gz.max():.0f} m")
    cor_sat = amostrar(sat_img, sat_ext, gx, gy).reshape(-1, 3).astype(np.uint8)
    cor_hip = cores_hipsometricas(gz).reshape(-1, 3)
    # satelite so na terra; no mar usa as cores da batimetria (a imagem Esri no mar e uniforme)
    cor_sat = np.where((gz.ravel() >= 0)[:, None], cor_sat, cores_hipsometricas(gz).reshape(-1, 3))

    # textura geologica regional (CPRM SC 1:500.000): poligonos rasterizados em 400 m e amostrados nos vertices
    from rasterio import features
    from rasterio.transform import from_bounds
    geo = gpd.read_file(GEOLOGIA_REGIONAL_GPKG, layer="litologia")
    res = 400.0
    w_r, h_r = int((x1 - x0) / res), int((y1 - y0) / res)
    shapes = [(g, k + 1) for k, g in enumerate(geo.geometry)]
    raster = features.rasterize(shapes, out_shape=(h_r, w_r), transform=from_bounds(x0, y0, x1, y1, w_r, h_r), fill=0, dtype="uint16")
    col = np.clip(((gx - x0) / (x1 - x0) * (w_r - 1)).astype(int), 0, w_r - 1)
    row = np.clip(((y1 - gy) / (y1 - y0) * (h_r - 1)).astype(int), 0, h_r - 1)
    idx_geo = raster[row, col]
    paleta_geo = np.array([[0, 0, 0]] + [hex_rgb(c) for c in geo["cor"]], dtype=float)
    cor_geo = paleta_geo[idx_geo].reshape(-1, 3)
    sem_poligono = (idx_geo == 0).ravel()
    cor_geo[sem_poligono] = cor_hip[sem_poligono]
    # no mar mantem as cores da batimetria
    mar = (gz.ravel() < 0)
    cor_geo[mar] = cor_hip[mar]
    cor_geo = cor_geo.astype(np.uint8)

    ti, tj, tk = triangulos_grade(ny, nx)
    base = dict(x=np.round(gx.ravel(), 0), y=np.round(gy.ravel(), 0), z=gz.ravel(), i=ti, j=tj, k=tk)
    fig = go.Figure()
    for nome, cores, vis in (("tex_satelite", cor_sat, True), ("tex_geologia", cor_geo, False), ("tex_hipsometria", cor_hip, False)):
        fig.add_trace(go.Mesh3d(**base, vertexcolor=cores, name=nome, visible=vis, showlegend=False, hoverinfo="skip", meta=nome,
                                lighting=dict(ambient=0.85, diffuse=0.45, specular=0.02)))

    tilt = superficie_tilt(gx, gy, gz)
    if tilt is not None:
        fig.add_trace(tilt)

    # ---- bloco da bacia: colunas dos pocos ANP (projetadas na reta dos pocos e estendidas perpendicularmente a ela) ----
    B = BB.BlocoBacia(PLANILHA_POCOS, MILANI_JSON)
    print(f"  bloco da bacia: {len(B.pocos)} pocos, ajuste do esquema de Milani {B.ajuste:+.0f} m, residuos nos pocos com embasamento {B.resid} m")
    # perimetro da janela (poligonal fechada) com o relevo nos vertices
    per = np.concatenate([np.c_[gx[0, :], gy[0, :], gz[0, :]], np.c_[gx[1:, -1], gy[1:, -1], gz[1:, -1]],
                          np.c_[gx[-1, -2::-1], gy[-1, -2::-1], gz[-1, -2::-1]], np.c_[gx[-2::-1, 0], gy[-2::-1, 0], gz[-2::-1, 0]]])
    s_per, _ = B.proj(per[:, 0], per[:, 1])
    C_per, piso_per, ext_per = B.contatos(s_per)
    zmin = min(float(gz.min()) - 300, float(ext_per[ext_per > -1e5].min()) - 500)
    # saia lisa (usada quando o bloco da bacia esta desligado)
    px_, py_, pz_, pi_, pj_, pk_ = v.paredes_caixa(gx, gy, gz, np.full_like(gz, zmin))
    fig.add_trace(go.Mesh3d(x=np.round(px_, 0), y=np.round(py_, 0), z=pz_, i=pi_, j=pj_, k=pk_, color="#2A4663", meta="bl_lisa",
                            flatshading=False, hoverinfo="skip", showlegend=False, lighting=dict(ambient=0.9, diffuse=0.1)))

    def z_em(xs, ys, extra):
        r = amostrar(elev_img, elev_ext, np.asarray(xs, float), np.asarray(ys, float))
        return r[..., 0] * 256 + r[..., 1] + r[..., 2] / 256 - 32768 + extra

    # ---- bloco da bacia: paredes estratificadas (saia inteira e so a metade norte) e a cortina ao longo da reta dos pocos ----
    def pilha(xs, ys, terra, s_km):
        """Cotas de topo/base de cada faixa (unidades, fundo dos pocos, esquema de Milani) recortadas no relevo."""
        C, piso, ext = B.contatos(s_km)
        Ct = np.minimum(C, terra)
        Ct[0] = terra
        for k in range(1, Ct.shape[0]):
            Ct[k] = np.minimum(Ct[k], Ct[k - 1])
        f = np.minimum(piso, terra)
        e = np.minimum(ext, f)
        faixas = [(rot, cor, Ct[k], Ct[k + 1] if k + 1 < len(BB.UNIDADES) else f) for k, (_, rot, cor) in enumerate(BB.UNIDADES)]
        faixas += [(BB.ROT_EXT, BB.COR_EXT, f, e), (BB.ROT_EMB_ESQ, BB.COR_EMB_ESQ, e, np.full_like(e, zmin))]
        return faixas

    def adicionar_bloco(xs, ys, terra, modo, manter_extra):
        s_km, _ = B.proj(xs, ys)
        for rot, cor, zt, zb in pilha(xs, ys, terra, s_km) + [(BB.ROT_NEUTRO, BB.COR_NEUTRO, terra, np.full_like(terra, zmin))]:
            neutro = rot == BB.ROT_NEUTRO
            X, Y, Z, I, J, K = BB.faixa(xs, ys, zt, zb)

            def manter(cx_, cy_, cz_):
                sc, _ = B.proj(cx_, cy_)
                return (sc > B.s_max if neutro else sc <= B.s_max) & manter_extra(cx_, cy_)
            r = BB.recortar(X, Y, Z, I, J, K, manter)
            if r is None:
                continue
            X, Y, Z, I, J, K = r
            fig.add_trace(go.Mesh3d(x=np.round(X, 0), y=np.round(Y, 0), z=np.round(Z, 0), i=I, j=J, k=K, color=cor, flatshading=False, name=rot,
                                    legendgroup="bl_" + rot, showlegend=(modo == "bl_full"), meta=modo, hoverinfo="name",
                                    lighting=dict(ambient=0.95, diffuse=0.1)))

    adicionar_bloco(per[:, 0], per[:, 1], per[:, 2], "bl_full", lambda cx_, cy_: np.ones_like(cx_, bool))
    adicionar_bloco(per[:, 0], per[:, 1], per[:, 2], "bl_cut", lambda cx_, cy_: B.norte(cx_, cy_) >= 0)
    # cortina ao longo da reta dos pocos, de uma borda da janela a outra
    s_amostra = np.arange(-400.0, 800.0, 0.5)
    qx, qy = B.ponto(s_amostra)
    dentro = (qx >= PANORAMA[0]) & (qx <= PANORAMA[2]) & (qy >= PANORAMA[1]) & (qy <= PANORAMA[3])
    s_in, s_out = float(s_amostra[dentro].min()), float(s_amostra[dentro].max())
    s_cort = np.linspace(s_in, s_out, int(s_out - s_in) + 1)
    cxs, cys = B.ponto(s_cort)
    czs = z_em(cxs, cys, 0.0)
    adicionar_bloco(cxs, cys, czs, "bl_cut", lambda cx_, cy_: np.ones_like(cx_, bool))
    # poços da reta marcados na cortina (boca -> fundo)
    hx, hy, hz = [], [], []
    for p in B.pocos:
        sp_ = p["s"]
        if not (s_in <= sp_ <= s_out):
            continue
        px0, py0 = B.ponto(sp_)
        zt0 = float(z_em([px0], [py0], 0.0)[0])
        hx += [float(px0)] * 2 + [np.nan]; hy += [float(py0)] * 2 + [np.nan]; hz += [zt0, p["collar"] - p["td"], np.nan]
    fig.add_trace(go.Scatter3d(x=hx, y=hy, z=hz, mode="lines", line=dict(color="#FFFFFF", width=3), name="Poços projetados na cortina", showlegend=False,
                               hoverinfo="skip", meta="bl_cut"))
    # ---- discos das soleiras vistas nos poços: extensão ESQUEMÁTICA (raio fixo, não medido) ----
    R_DISCO = R_DISCO_KM * 1000.0
    MIN_ESP = 40.0                                   # espessura mínima desenhada (as soleiras de poço têm de 1 a ~100 m)
    DX, DY, DZ, DI, DJ, DK = [], [], [], [], [], []
    tx_, ty_, tz_, tt_ = [], [], [], []
    for c in B.corpos:
        if not (PANORAMA[0] <= c["e"] <= PANORAMA[2] and PANORAMA[1] <= c["n"] <= PANORAMA[3]):
            continue
        zt, zb = c["ztop"], min(c["zbot"], c["ztop"] - MIN_ESP)
        X, Y, Z, I, J, K = BB.cilindro(c["e"], c["n"], zt, zb, R_DISCO)
        off_ = sum(len(a_) for a_ in DX)
        DX.append(X); DY.append(Y); DZ.append(Z); DI.append(I + off_); DJ.append(J + off_); DK.append(K + off_)
        tx_.append(c["e"]); ty_.append(c["n"]); tz_.append((zt + zb) / 2)
        tt_.append(f"<b>{c['poco']}</b><br>soleira de {c['esp']:.0f} m a {c['prof']:.0f} m de profundidade<br>encaixante: {c['host']}<br>disco esquemático de {R_DISCO_KM:.0f} km de raio (extensão não medida)")
    if DX:
        fig.add_trace(go.Mesh3d(x=np.round(np.concatenate(DX), 0), y=np.round(np.concatenate(DY), 0), z=np.round(np.concatenate(DZ), 0),
                                i=np.concatenate(DI), j=np.concatenate(DJ), k=np.concatenate(DK), color=COR_DISCO, opacity=0.6, flatshading=True,
                                name="Soleiras dos poços (discos esquemáticos)", legendgroup="bl_discos", showlegend=True, meta="bl_disc", hoverinfo="skip",
                                lighting=dict(ambient=0.9, diffuse=0.2)))
        fig.add_trace(go.Scatter3d(x=tx_, y=ty_, z=tz_, mode="markers", marker=dict(size=3, color="#FFFFFF"), text=tt_, hoverinfo="text",
                                   name="Soleiras dos poços (centros)", legendgroup="bl_discos", showlegend=False, meta="bl_disc"))
    # onde o disco cruza o plano da cortina (distância do poço à reta menor que o raio) aparece uma faixa na seção
    primeira_faixa = True
    for c in B.corpos:
        if abs(c["off"]) >= R_DISCO_KM or not (s_in <= c["s"] <= s_out):
            continue
        h = float(np.sqrt(R_DISCO_KM ** 2 - c["off"] ** 2))
        sc_ = np.linspace(max(c["s"] - h, s_in), min(c["s"] + h, s_out), 12)
        qx_, qy_ = B.ponto(sc_)
        qx_, qy_ = qx_ - B.n[0] * 120.0, qy_ - B.n[1] * 120.0      # 120 m para o lado da câmera, para não ficar dentro da cortina
        zt, zb = c["ztop"], min(c["zbot"], c["ztop"] - MIN_ESP)
        X, Y, Z, I, J, K = BB.faixa(qx_, qy_, np.full(len(qx_), zt), np.full(len(qx_), zb))
        primeira_faixa_ = primeira_faixa; primeira_faixa = False
        fig.add_trace(go.Mesh3d(x=np.round(X, 0), y=np.round(Y, 0), z=np.round(Z, 0), i=I, j=J, k=K, color=COR_DISCO, flatshading=True,
                                name="Soleiras na seção (discos esquemáticos)", legendgroup="bl_discos_cut", showlegend=primeira_faixa_, meta="bl_disc_cut",
                                hoverinfo="name", lighting=dict(ambient=1.0, diffuse=0.0)))
    # intervalos de soleira medidos nos poços, sobre a cortina (a seção aberta mostra as soleiras sem precisar ligar os discos)
    bx, by, bz = [], [], []
    for c in B.corpos:
        if not (s_in <= c["s"] <= s_out):
            continue
        qx_, qy_ = B.ponto(c["s"])
        qx_, qy_ = float(qx_) - B.n[0] * 90.0, float(qy_) - B.n[1] * 90.0
        bx += [qx_, qx_, None]; by += [qy_, qy_, None]; bz += [c["ztop"], min(c["zbot"], c["ztop"] - 25.0), None]
    if bx:
        fig.add_trace(go.Scatter3d(x=bx, y=by, z=bz, mode="lines", line=dict(color=COR_DISCO, width=9), name="Soleiras medidas nos poços (Serra Geral)",
                                   legendgroup="bl_soleiras_poco", showlegend=True, hoverinfo="name", meta="bl_cut"))
    # corte do terreno: so o lado norte da reta (JS troca os indices dos triangulos)
    cxt, cyt = base["x"][ti].astype(float) + base["x"][tj] + base["x"][tk], base["y"][ti].astype(float) + base["y"][tj] + base["y"][tk]
    norte_t = B.norte(cxt / 3.0, cyt / 3.0) >= 0
    CORTE = dict(F=[base64.b64encode(a.astype("<i4").tobytes()).decode() for a in (ti, tj, tk)],
                 N=[base64.b64encode(a[norte_t].astype("<i4").tobytes()).decode() for a in (ti, tj, tk)])
    BLOCO_INFO = dict(raio_disco=R_DISCO_KM, azimute=round(float(np.degrees(np.arctan2(B.d[0], B.d[1])) % 360), 0), s_max=round(B.s_max, 0), ajuste=round(B.ajuste, 0),
                      pocos=len(B.pocos), s_in=round(s_in, 0), s_out=round(s_out, 0))

    janela = box(*PANORAMA)
    # lineamentos regionais
    lineas = gpd.read_file(LINEAMENTOS_GPKG).to_crs(CRS_UTM)
    for tipo, cor in COR_LINEAMENTO.items():
        xs, ys = [], []
        for g in lineas.loc[lineas["tipo"] == tipo, "geometry"]:
            inter = g.intersection(janela)
            for seg in ([inter] if inter.geom_type == "LineString" else list(getattr(inter, "geoms", []))):
                if seg.geom_type != "LineString" or seg.length < 100:
                    continue
                pts = [(seg.interpolate(d).x, seg.interpolate(d).y) for d in np.linspace(0, seg.length, max(int(seg.length // 700), 2))]
                xs += [p[0] for p in pts] + [np.nan]; ys += [p[1] for p in pts] + [np.nan]
        if xs:
            fig.add_trace(go.Scatter3d(x=xs, y=ys, z=z_em(np.nan_to_num(xs), np.nan_to_num(ys), ELEV_LINHA), mode="lines",
                                       line=dict(color=cor, width=4), name=f"Lineamento {tipo.lower()}", legendgroup="lin",
                                       meta="lineamentos", hoverinfo="name"))
    # estruturas (falhas/fraturas) e diques da CPRM (SIG SC)
    est = gpd.read_file(GEOLOGIA_REGIONAL_GPKG, layer="estrutura")
    for categoria, cor, larg in (("Falha", "#2563EB", 4), ("Fratura", "#D81B73", 2)):
        xs, ys = [], []
        for g in est.loc[est["categoria"] == categoria, "geometry"]:
            for seg in ([g] if g.geom_type == "LineString" else list(getattr(g, "geoms", []))):
                if seg.geom_type != "LineString" or seg.length < 1500:
                    continue
                pts = [(seg.interpolate(d).x, seg.interpolate(d).y) for d in np.linspace(0, seg.length, max(int(seg.length // 1500), 2))]
                xs += [q[0] for q in pts] + [np.nan]; ys += [q[1] for q in pts] + [np.nan]
        if xs:
            fig.add_trace(go.Scatter3d(x=xs, y=ys, z=z_em(np.nan_to_num(xs), np.nan_to_num(ys), ELEV_LINHA + 20), mode="lines",
                                       line=dict(color=cor, width=larg), name=f"{categoria} (CPRM)", legendgroup="cprm",
                                       meta="cprm", hoverinfo="name"))
    dq = gpd.read_file(GEOLOGIA_REGIONAL_GPKG, layer="dique")
    xs, ys = [], []
    for g in dq.geometry:
        for seg in ([g] if g.geom_type == "LineString" else list(getattr(g, "geoms", []))):
            if seg.geom_type != "LineString":
                continue
            pts = [(seg.interpolate(d).x, seg.interpolate(d).y) for d in np.linspace(0, seg.length, max(int(seg.length // 1500), 2))]
            xs += [q[0] for q in pts] + [np.nan]; ys += [q[1] for q in pts] + [np.nan]
    fig.add_trace(go.Scatter3d(x=xs, y=ys, z=z_em(np.nan_to_num(xs), np.nan_to_num(ys), ELEV_LINHA + 40), mode="lines",
                               line=dict(color=v.COR_DIQUE, width=6), name="Diques (CPRM)", legendgroup="cprm", meta="cprm", hoverinfo="name"))
    # corpos intrusivos (contornos) e area de estudo
    lito = v.itx.rotular(gpd.read_file(v.LITOLOGIA_ATUALIZADA).to_crs(CRS_UTM))
    lito["formacao"] = lito["unidade"]
    for nome, cor in zip(v.itx.ROTULOS, v.itx.CORES):
        xs, ys = [], []
        for g in lito.loc[lito["formacao"] == nome, "geometry"]:
            for p in ([g] if g.geom_type == "Polygon" else list(g.geoms)):
                c = np.array(p.exterior.coords)[::3]
                xs += list(c[:, 0]) + [np.nan]; ys += list(c[:, 1]) + [np.nan]
        fig.add_trace(go.Scatter3d(x=xs, y=ys, z=z_em(np.nan_to_num(xs), np.nan_to_num(ys), 70), mode="lines", line=dict(color=cor, width=3),
                                   name=nome, legendgroup="corpos", meta="corpos", hoverinfo="name"))
    tx0, ty0, tx1, ty1 = TAIO_AREA
    bx, by = [tx0, tx1, tx1, tx0, tx0], [ty0, ty0, ty1, ty1, ty0]
    fig.add_trace(go.Scatter3d(x=bx, y=by, z=z_em(bx, by, 120), mode="lines", line=dict(color="#FFFFFF", width=5), name="Área de estudo (Taió)",
                               meta="corpos", hoverinfo="name"))
    fig.add_trace(go.Scatter3d(x=[(tx0 + tx1) / 2], y=[ty1], z=[float(z_em([(tx0 + tx1) / 2], [ty1], 400)[0])], mode="text", text=["Taió"],
                               textfont=dict(size=14, color="#FFFFFF"), showlegend=False, hoverinfo="skip", meta="corpos"))
    # pocos
    pocos = gpd.read_file(POCOS_GPKG).to_crs(CRS_UTM)
    pocos = pocos[pocos.geometry.within(janela)]
    if len(pocos):
        px, py = pocos.geometry.x.values, pocos.geometry.y.values
        txt = [f"{n}<br>{p:.0f} m" if p == p else str(n) for n, p in zip(pocos["nome"], pocos["profundidade_m"])]
        fig.add_trace(go.Scatter3d(x=px, y=py, z=z_em(px, py, 60), mode="markers", marker=dict(size=5, symbol="diamond", color="#FFFFFF",
                                   line=dict(width=1, color="#13BBE6")), text=txt, hoverinfo="text", name="Poços (ANP/SAG)", meta="pocos"))
        # hastes verticais mostrando a profundidade (exagero igual ao do relevo)
        hx, hy, hz = [], [], []
        for x, y, p in zip(px, py, pocos["profundidade_m"].fillna(0)):
            zt = float(z_em([x], [y], 0)[0])
            hx += [x, x, np.nan]; hy += [y, y, np.nan]; hz += [zt, zt - float(p), np.nan]
        fig.add_trace(go.Scatter3d(x=hx, y=hy, z=hz, mode="lines", line=dict(color="#13BBE6", width=4), showlegend=False,
                                   hoverinfo="skip", meta="pocos"))
    print(f"  {len(pocos)} poços dentro do panorama")
    # ---- soleiras (intervalos) e topos de unidade dos pocos da planilha PMP/ANP ----
    plan = camadas_planilha_pocos(lambda xs, ys: z_em(xs, ys, 0), set(pocos['nome']))
    if plan is not None:
        sx, sy, sz, tx, ty, tz, tt = plan
        fig.add_trace(go.Scatter3d(x=sx, y=sy, z=sz, mode="lines", line=dict(color="#FF493D", width=9), name="Soleiras (poços PMP/ANP)",
                                   meta="pocos", hoverinfo="skip"))
        fig.add_trace(go.Scatter3d(x=tx, y=ty, z=tz, mode="markers", marker=dict(size=4, symbol="diamond", color="#F1F5F9"), text=tt,
                                   hoverinfo="text", name="Topos de unidade (poços PMP/ANP)", meta="pocos"))

    # ---- direcoes dos lineamentos: segmentos (x1,y1,z1,x2,y2,z2,azimute) pra roseta e filtro por direcao (JS) ----
    from shapely.geometry import Point as _Pt
    poly_buf = box(*TAIO_AREA).buffer(5000.0)  # area de estudo + 5 km
    cont_fid = [0]

    def segmentos(geoms, passo, extra_z):
        out = []
        for g in geoms:
            inter = g.intersection(janela)
            for seg in ([inter] if inter.geom_type == "LineString" else list(getattr(inter, "geoms", []))):
                if seg.geom_type != "LineString" or seg.length < 100:
                    continue
                n = max(int(seg.length // passo), 2)
                cont_fid[0] += 1
                pts = [(seg.interpolate(d).x, seg.interpolate(d).y) for d in np.linspace(0, seg.length, n)]
                zs = z_em([q[0] for q in pts], [q[1] for q in pts], extra_z)
                for k in range(len(pts) - 1):
                    az = float(np.degrees(np.arctan2(pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1])) % 180)
                    dentro_buf = int(poly_buf.contains(_Pt((pts[k][0] + pts[k + 1][0]) / 2, (pts[k][1] + pts[k + 1][1]) / 2)))
                    lado_norte = int(float(B.norte((pts[k][0] + pts[k + 1][0]) / 2, (pts[k][1] + pts[k + 1][1]) / 2)) >= 0)   # 0 = metade removida no corte
                    out.append([round(pts[k][0]), round(pts[k][1]), round(float(zs[k])), round(pts[k + 1][0]),
                                round(pts[k + 1][1]), round(float(zs[k + 1])), round(az, 1), cont_fid[0], dentro_buf, lado_norte])
        return out

    ds = {
        "falha": dict(nome="Falhas (CPRM)", cor="#2563EB", traco="Falha (CPRM)",
                      seg=segmentos(est.loc[est["categoria"] == "Falha", "geometry"], 1000, ELEV_LINHA + 20)),
        "fratura": dict(nome="Fraturas (CPRM)", cor="#D81B73", traco="Fratura (CPRM)",
                        seg=segmentos(est.loc[est["categoria"] == "Fratura", "geometry"], 1000, ELEV_LINHA + 20)),
        "dique": dict(nome="Diques (CPRM)", cor=v.COR_DIQUE, traco="Diques (CPRM)", seg=segmentos(dq.geometry, 1000, ELEV_LINHA + 40)),
        "loc_pos": dict(nome="Lineamentos locais (+)", cor=COR_LINEAMENTO["Positivo"], traco="Lineamento positivo",
                        seg=segmentos(lineas.loc[lineas["tipo"] == "Positivo", "geometry"], 700, ELEV_LINHA)),
        "loc_neg": dict(nome="Lineamentos locais (−)", cor=COR_LINEAMENTO["Negativo"], traco="Lineamento negativo",
                        seg=segmentos(lineas.loc[lineas["tipo"] == "Negativo", "geometry"], 700, ELEV_LINHA)),
    }
    print("  segmentos p/ rosetas:", {k: len(d["seg"]) for k, d in ds.items()})
    import json
    ds_json = json.dumps(ds, ensure_ascii=False)
    # trace de contexto (o que fica fora da direcao selecionada)
    fig.add_trace(go.Scatter3d(x=[], y=[], z=[], mode="lines", line=dict(color="#8A94A6", width=1.5), opacity=0.3,
                               name="Fora da seleção", showlegend=False, hoverinfo="skip", meta="ctx"))
    fig.add_trace(go.Scatter3d(x=[], y=[], z=[], mode="lines", line=dict(color="#FFFFFF", width=9),
                               name="Direção selecionada (roseta 1)", showlegend=False, hoverinfo="skip", meta="selA"))
    bx_, by_ = zip(*poly_buf.exterior.coords)
    fig.add_trace(go.Scatter3d(x=list(bx_), y=list(by_), z=z_em(list(bx_), list(by_), 150), mode="lines",
                               line=dict(color="#13BBE6", width=4, dash="dash"), name="Buffer de 5 km (Taió)", meta="corpos",
                               hoverinfo="name"))
    fig.add_trace(go.Scatter3d(x=[], y=[], z=[], mode="lines", line=dict(color="#FFD54A", width=9),
                               name="Direção selecionada (roseta 2)", showlegend=False, hoverinfo="skip", meta="selB"))

    zmax = float(gz.max()) + 80
    fig.update_layout(
        paper_bgcolor=v.MARCA_NAVY, font=dict(family=v.MARCA_FONTE, color=v.MARCA_CINZA_CLARO), margin=dict(l=0, r=0, t=0, b=0),
        legend=dict(bgcolor="rgba(12,41,69,0.8)", bordercolor=v.MARCA_ROXO, borderwidth=1, x=0.01, y=0.99),
        scene=dict(
            xaxis=dict(title="X (UTM)", range=[x0 - 0.03 * dx, x1 + 0.03 * dx], backgroundcolor="#0C2945", gridcolor="#2A4663", color=v.MARCA_CINZA_CLARO),
            yaxis=dict(title="Y (UTM)", range=[y0 - 0.03 * dy, y1 + 0.03 * dy], backgroundcolor="#0C2945", gridcolor="#2A4663", color=v.MARCA_CINZA_CLARO),
            zaxis=dict(title="Z (m)", range=[zmin - 60, zmax], backgroundcolor="#0C2945", gridcolor="#2A4663", color=v.MARCA_CINZA_CLARO),
            aspectmode="manual", aspectratio=dict(x=1.06, y=1.06 * dy / dx, z=(zmax - zmin + 60) * EXAGERO_PADRAO / dx),
            camera=dict(eye=dict(x=-0.5, y=-0.85, z=0.55), center=dict(x=0, y=0, z=-0.15)),
        ),
    )
    fig_json = fig.to_json()
    corte_json = json.dumps(CORTE)
    ar = dict(x=1.06, y=round(1.06 * dy / dx, 4), z=round((zmax - zmin + 60) / dx, 6))

    logo = base64.b64encode(LOGO_PATH.read_bytes()).decode() if LOGO_PATH.exists() else ""
    # UX: logica pura (lote de redesenho, legenda lembrada) testada no Node; embutida inteira para a pagina ficar autonoma
    ux_js = (Path(__file__).parent / "ux_logica.js").read_text(encoding="utf-8")
    ux_cores = (Path(__file__).parent / "ux_cores.css").read_text(encoding="utf-8")
    ux_js += "\n" + (Path(__file__).parent / "ux_legenda.js").read_text(encoding="utf-8")
    html = f"""<!DOCTYPE html>
<html lang="pt-br"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Panorama 3D — Taió Plumbing System</title>
<link rel="icon" type="image/png" href="assets/favicon.png?v=2"><link rel="shortcut icon" href="assets/favicon.ico?v=2">
<link rel="apple-touch-icon" href="assets/apple-touch-icon.png?v=2">
<style>
 :root {{ --bg:{v.MARCA_NAVY}; --painel:{v.MARCA_ROXO_ESCURO}; --txt:{v.MARCA_CINZA_CLARO}; --ac:{v.MARCA_ROXO}; }}
 body.claro {{ --bg:#F4F6FA; --painel:#FFFFFF; --txt:{v.MARCA_NAVY}; }}
 body.claro #lateral details.sec {{ background:rgba(7,23,41,.04); border-color:rgba(7,23,41,.18); }}
 * {{ box-sizing:border-box; }}
 body {{ margin:0; background:var(--bg); color:var(--txt); font-family:{v.MARCA_FONTE}; overflow:hidden; }}
 #barra {{ padding:6px 14px; background:var(--painel); border-bottom:2px solid var(--ac); }}
 /* UX (Fitts): so as 2 primeiras linhas reservam o espaco dos botoes fixos de idioma/Hub/"?" e do logo; as demais usam a largura toda */
 #barra .fila {{ display:flex; flex-wrap:wrap; gap:4px 12px; align-items:center; margin-bottom:4px; }}
 #barra .fila.reserva {{ padding-right:232px; }}
 #barra h1 {{ font-size:15px; margin:0 8px 0 0; }} #barra h1 b {{ color:var(--ac); }}
 .grupo {{ display:flex; gap:5px; align-items:center; font-size:12px; }}
 .grupo label {{ opacity:.7; text-transform:uppercase; font-size:10px; letter-spacing:.06em; }}
 button, select {{ background:var(--bg); color:var(--txt); border:1px solid var(--ac); border-radius:5px; padding:4px 10px; min-height:28px; min-width:28px; font:inherit; font-size:12px; cursor:pointer; }}
 /* UX (Fitts): alvo de pelo menos 28 px tambem na barra de ferramentas do Plotly (modebar) */
 .js-plotly-plot .plotly .modebar-btn {{ font-size:20px !important; height:28px !important; width:28px !important; padding:4px !important; box-sizing:border-box !important; }}
 button.ativo {{ background:var(--ac); color:var(--bg); }}
 #info {{ font-size:11px; opacity:.75; text-align:center; }}
 {ux_cores}
 #logo {{ position:fixed; top:8px; right:12px; width:46px; height:46px; border-radius:50%; border:2px solid var(--ac); z-index:5; }}
 #corpo {{ display:flex; }}
 #plot {{ flex:1; min-width:0; }}
 #lateral {{ width:660px; flex-shrink:0; background:var(--painel); border-left:2px solid var(--ac); padding:10px 12px; overflow-y:auto; font-size:12px; }}
 #roses {{ display:flex; gap:8px; }}
 .rosa-bloco {{ flex:1; min-width:0; }}
 @media (max-width:1150px) {{ #lateral {{ width:340px; }} #roses {{ flex-direction:column; }} }}
 #lateral h2 {{ font-size:13px; margin:0; text-transform:uppercase; letter-spacing:.05em; color:var(--ac); }}
 /* UX (Miller): cada roseta e os conjuntos sao secoes recolhiveis; a ajuda longa fica atras do "?" */
 #lateral .cab {{ display:flex; align-items:center; justify-content:space-between; gap:8px; min-height:28px; margin-bottom:6px; }}
 #lateral summary {{ display:flex; align-items:center; gap:6px; min-height:28px; cursor:pointer; list-style:none; user-select:none; }}
 #lateral summary::-webkit-details-marker {{ display:none; }}
 #lateral summary::before {{ content:'▸'; color:var(--ac); width:10px; flex-shrink:0; }}
 #lateral details[open] > summary::before {{ content:'▾'; }}
 #lateral details.sec {{ background:rgba(7,23,41,.35); border:1px solid rgba(19,187,230,.3); border-radius:6px; padding:0 8px 6px; }}
 #lateral details.sec > summary {{ font-weight:600; font-size:12px; }}
 #lateral details.sec > summary .resumo {{ margin-left:auto; font-weight:400; opacity:.7; font-size:11px; }}
 #lateral details.sub > summary {{ font-weight:400; }}
 #lateral details.sub > summary .cont {{ margin-left:auto; opacity:.7; }}
 #lateral .cab {{ flex-wrap:wrap; }}
 #lateral details.ajuda[open] {{ flex-basis:100%; }}
 #lateral details.ajuda[open] > summary {{ margin-left:auto; }}
 #lateral details.ajuda > summary {{ width:28px; height:28px; justify-content:center; border:1px solid var(--ac); border-radius:50%; font-weight:600; }}
 #lateral details.ajuda > summary::before {{ content:none; }}
 #lateral details.ajuda[open] > summary {{ background:var(--ac); color:var(--bg); }}
 #lateral label.ds {{ display:flex; align-items:center; gap:6px; margin:0; min-height:28px; cursor:pointer; }}
 #lateral .linha label {{ display:inline-flex; align-items:center; gap:6px; min-height:28px; }}
 #lateral label.ds i {{ width:12px; height:4px; border-radius:2px; flex-shrink:0; }}
 #lateral label.ds span {{ margin-left:auto; opacity:.65; }}
 #lateral .linha {{ display:flex; gap:6px; align-items:center; margin:6px 0; flex-wrap:wrap; }}
 #lateral input[type=number] {{ width:56px; background:var(--bg); color:var(--txt); border:1px solid var(--ac); border-radius:4px; padding:3px; }}
 .stats {{ background:var(--bg); border-radius:6px; padding:8px; line-height:1.6; margin-top:4px; min-height:70px; }}
 .stats b {{ color:var(--ac); }}
 .chip {{ display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:4px; }}
 .ds-lista {{ margin-bottom:2px; }}
 #lateral .dica {{ opacity:.65; font-size:11px; line-height:1.45; }}
</style></head><body>
<div id="tps-carregando" role="status" style="position:fixed;inset:0;z-index:99999;display:flex;align-items:center;justify-content:center;background:#071729;color:#E8EAF0;font:14px system-ui,sans-serif;text-align:center"><div><div style="font-size:18px;font-weight:600;margin-bottom:6px">Carregando o panorama 3D…</div><div style="opacity:.7">Arquivo grande (≈18 MB): pode levar alguns segundos.</div></div></div>
<script>(function(){{try{{if(/[?&]lang=en/.test(location.search)||localStorage.getItem('tps_lang')==='en'){{var d=document.getElementById('tps-carregando').firstChild;d.firstChild.textContent='Loading the 3D panorama…';d.lastChild.textContent='Large file (≈18 MB): it may take a few seconds.';}}}}catch(e){{}}}})();</script>
<img id="logo" src="data:image/png;base64,{logo}">
<div id="barra"><div class="fila reserva"><h1><b>Panorama 3D</b> — norte de SC</h1>
 <div class="grupo c-fundo"><label>Fundo</label><button class="tex ativo" data-t="tex_satelite">Satélite</button><button class="tex" data-t="tex_geologia">Geologia SC (CPRM)</button><button class="tex" data-t="tex_hipsometria">Hipsometria + batimetria</button></div>
 <div class="grupo c-fundo"><label>Exagero vertical</label><select id="exag" title="Exagero vertical (1x = escala real)" aria-label="Exagero vertical"><option value="1">1×</option><option value="3">3×</option><option value="5">5×</option><option value="8" selected>8× (padrão)</option><option value="12">12×</option><option value="20">20×</option></select></div>
 <div class="grupo c-fundo"><label>Tema</label><button id="t-esc" class="ativo">Escuro</button><button id="t-cla">Claro</button></div>
 </div><div class="fila reserva">
 <div class="grupo c-camadas"><label>Camadas</label><button class="cam ativo" data-m="lineamentos">Lineamentos</button><button class="cam ativo" data-m="cprm">Estruturas CPRM</button><button class="cam ativo" data-m="corpos">Corpos / Taió</button><button class="cam ativo" data-m="pocos">Poços</button><button class="cam" data-m="geof" title="Tilt da magnetometria aérea (AGG) sobre o relevo: só imagem de cores, sem barra nem valores; cobre parte da área">Geofísica regional (Tilt)</button><button id="b-bl" class="ativo" title="Mostra as camadas da Bacia do Paraná nas paredes do bloco (poços ANP; abaixo do fundo dos poços, só esquema)">Camadas da bacia</button><button id="b-disc" title="Discos esquemáticos (raio de {R_DISCO_KM:.0f} km, extensão não medida) nas cotas das soleiras vistas nos poços; deixa o terreno translúcido. Com a seção aberta, onde os discos cruzam a cortina aparecem faixas verdes">Soleiras dos poços</button></div>
 </div><div class="fila">
 <div class="grupo c-camera"><label>Câmera</label><button class="cm" data-c="-0.5,-0.85,0.55">Oblíqua</button><button class="cm" data-c="0,-0.01,1.5">Planta</button><button class="cm" data-c="0,-1.3,0.2">Perfil O→L</button><button class="cm" data-c="-1.3,0,0.2">Perfil S→N</button></div>
 <div class="grupo c-corte"><label>Corte</label><button id="b-corte" title="Tira a metade sul do terreno e mostra a seção dos poços ANP de SC (cortina)">Abrir seção dos poços</button></div>
 <div class="grupo c-analise"><label>Análise</label><button id="btn-lateral">Rosetas</button></div>
 <div class="grupo c-link"><label>Outras páginas</label><a href="https://tplumbingsystem.github.io/TPS_SEC2D/secao_regional.html"><button type="button" title="Seção regional: esquema da Bacia do Paraná e poços ANP de Santa Catarina">Seção regional ↗</button></a></div>
 <div class="grupo" id="grp-cfg" style="display:none"><button id="restaurar" title="Volta textura, exagero, camadas e rosetas ao padrão">Restaurar padrão (0)</button></div>
 </div>
 <div id="nota-geof" hidden style="padding:4px 14px;font-size:11px;opacity:.85">Geofísica regional: Tilt da magnetometria aérea (AGG) em cores do próprio mapa, sem barra de cores nem valores; cobre só parte da área (≈ 112 × 126 km); a superfície tem passo de 350 m e o mapa original ~78 m. Dados do Laboratório de Geoquímica da UFSC; processamento a confirmar. Some quando a seção dos poços está aberta.</div>
 <div id="info">Relevo/batimetria: AWS Terrain Tiles · satélite: Esri · {len(pocos)} poços · área ≈ {dx / 1000:.0f} × {dy / 1000:.0f} km
  <br>Bloco da bacia: camadas dos {BLOCO_INFO['pocos']} poços ANP de SC projetadas numa reta (azimute {BLOCO_INFO['azimute']:.0f}°) e estendidas na perpendicular a ela; entre poços é interpolação linear; abaixo do fundo dos poços, só esquema (Milani e Zalán, 1998); a leste dos poços, sem controle. Discos das soleiras: raio esquemático de {BLOCO_INFO['raio_disco']:.0f} km, não medido; espessuras menores que {MIN_ESP:.0f} m são desenhadas com {MIN_ESP:.0f} m.</div></div>
<div id="corpo"><div id="plot"></div>
<aside id="lateral" style="display:none">
 <div class="cab"><h2>Direções dos lineamentos</h2>
  <details class="ajuda"><summary title="Ajuda" aria-label="Ajuda">?</summary>
   <p class="dica">Cada roseta tem seus próprios conjuntos (marque o que quer comparar) e sua própria seleção. Roseta por comprimento (km) em classes de 10°, simétrica (0–180°). <b>Preferencial</b> = classe de maior comprimento (±10°); <b>subordinada</b> = a maior classe a pelo menos 30° da preferencial. A seleção da roseta 1 aparece em <b>branco</b> no 3D e a da roseta 2 em <b>amarelo</b>; o restante dos conjuntos marcados fica em cinza.</p>
  </details></div>
 <div id="roses">
  <details class="sec rosa-bloco" id="sec-A" open>
   <summary><i class="chip" style="background:#FFFFFF"></i> Roseta 1<span class="resumo" id="res-A"></span></summary>
   <div class="linha"><label>Área</label><select id="area-A"><option value="pan">Panorama inteiro</option><option value="taio">Taió + buffer de 5 km</option></select></div>
   <details class="sub"><summary>Conjuntos<span class="cont" id="cont-A"></span></summary><div class="ds-lista" id="ds-A"></div></details>
   <div id="roseta" style="width:100%;height:280px"></div>
   <div class="stats" id="stats"></div>
   <div class="linha"><button id="pref-A">Direção preferencial</button><button id="sub-A">Direção subordinada</button><button id="lim-A">Limpar seleção</button></div>
  </details>
  <details class="sec rosa-bloco" id="sec-B" open>
   <summary><i class="chip" style="background:#FFD54A"></i> Roseta 2<span class="resumo" id="res-B"></span></summary>
   <div class="linha"><label>Área</label><select id="area-B"><option value="pan">Panorama inteiro</option><option value="taio">Taió + buffer de 5 km</option></select></div>
   <details class="sub"><summary>Conjuntos<span class="cont" id="cont-B"></span></summary><div class="ds-lista" id="ds-B"></div></details>
   <div id="roseta2" style="width:100%;height:280px"></div>
   <div class="stats" id="stats2"></div>
   <div class="linha"><button id="pref-B">Direção preferencial</button><button id="sub-B">Direção subordinada</button><button id="lim-B">Limpar seleção</button></div>
  </details>
 </div>
 <div class="linha"><label><input type="checkbox" id="escala-comum" checked> mesma escala radial nas duas</label></div>
</aside></div>
<script>{get_plotlyjs()}</script>
<script>{ux_js}</script>
<script>
var FIG = {fig_json}, AR = {{x: {ar['x']}, y: {ar['y']}, z: {ar['z']}}};
var textura = 'tex_satelite', EXAG = {EXAGERO_PADRAO}, camadasOn = {{lineamentos: true, cprm: true, corpos: true, pocos: true, geof: false}};
var gd = document.getElementById('plot');
var BL = {{camadas: true, corte: false, discos: false}}, CORTE = {corte_json};
var DS = {ds_json};
var dsOn = {{falha: true, fratura: true, dique: true, loc_pos: true, loc_neg: true}}, bins = {{}};
var NOME_DS = {{}}; Object.keys(DS).forEach(function(k) {{ NOME_DS[DS[k].traco] = k; }});
function altura() {{ return window.innerHeight - document.getElementById('barra').offsetHeight; }}
// UX (Doherty, Tesler): cada acao vira UM redesenho do 3D (UX.novoLote + Plotly.update) e a escolha do usuario na
// legenda (curva em 'legendonly') e lembrada: os controles nao a desfazem em silencio.
var ocultas = [], EXAG_APLICADO = null;
function visivelFinal() {{
  var permitido = FIG.data.map(function(t) {{ var m = t.meta;
    if (m === 'bl_lisa') return !BL.camadas && !BL.corte;
    if (m === 'bl_full') return BL.camadas && !BL.corte;
    if (m === 'bl_cut') return BL.corte;
    if (m === 'bl_disc') return BL.discos && !BL.corte;
    if (m === 'bl_disc_cut') return BL.corte;
    if (m && m.indexOf('tex_') === 0) return m === textura;
    if (m === 'geof') return camadasOn.geof && !BL.corte;   // com a secao aberta a superficie some (ela cobriria o corte)
    if (m && camadasOn.hasOwnProperty(m)) return camadasOn[m] && (!NOME_DS[t.name] || dsOn[NOME_DS[t.name]]);
    return true; }});
  var atual = gd.data ? gd.data.map(function(t) {{ return t.visible; }}) : permitido;
  var r = UX.visibilidadeFinal({{atual: atual, permitido: permitido, ocultas: ocultas}});
  ocultas = r.ocultas; return r.visible;
}}
var LEG = null;
function alternarLegenda(e) {{
  var oculta = e.indices.every(function(i) {{ return ocultas.indexOf(i) >= 0; }});
  ocultas = ocultas.filter(function(i) {{ return e.indices.indexOf(i) < 0; }});
  if (!oculta) ocultas = ocultas.concat(e.indices);
  var l = UX.novoLote();
  l.restyle({{visible: e.indices.map(function(i) {{ return gd.data[i].visible === false ? false : (ocultas.indexOf(i) >= 0 ? 'legendonly' : true); }})}}, e.indices);
  UX.aplicarLote(Plotly, gd, l);
}}
function montarLegenda() {{
  // UX (Fitts, Miller): legenda propria com linhas de 28 px e recolhivel, no lugar da legenda do Plotly (19 px por item)
  try {{
    LEG = UXLegenda.montar({{
      entradas: UX.entradasLegenda(gd.data), pai: document.body, observar: document.getElementById('barra'), aberta: window.innerHeight >= 720,
      topo: function() {{ return document.getElementById('barra').offsetHeight; }},
      existe: function(e) {{ return e.indices.some(function(i) {{ return gd.data[i].visible !== false; }}); }},
      oculta: function(e) {{ return e.indices.every(function(i) {{ return ocultas.indexOf(i) >= 0; }}); }},
      alternar: alternarLegenda,
    }});
    Plotly.relayout(gd, {{showlegend: false}});   // so esconde a do Plotly depois que a nossa existe
  }} catch (erro) {{ if (window.console) console.warn('legenda propria indisponivel, mantida a do Plotly:', erro); }}
}}
function redesenhar(o) {{
  var l = UX.novoLote();
  if (o.vis) l.restyle({{visible: visivelFinal()}});
  if (o.exag && EXAG !== EXAG_APLICADO) {{ l.relayout({{'scene.aspectratio': {{x: AR.x, y: AR.y, z: AR.z * EXAG}}}}); EXAG_APLICADO = EXAG; }}
  if (o.dir) atualizarRosetas();
  if (o.dir || o.d3) atualizar3d(l);
  lembrar();
  var p = UX.aplicarLote(Plotly, gd, l);
  if (LEG) p.then(function() {{ LEG.renderizar(); }});
  return p;
}}
function aplicar() {{ return redesenhar({{vis: true, exag: true}}); }}
gd.style.height = altura() + 'px'; document.getElementById('lateral').style.height = altura() + 'px';
Plotly.newPlot(gd, FIG.data, FIG.layout, {{responsive: true, displaylogo: false}}).then(function() {{
  redesenhar({{vis: true, exag: true, d3: true}}).then(function() {{
    montarLegenda();
    var c = document.getElementById('tps-carregando'); if (c) c.remove();   // aviso de carregamento
  }});
}});
document.querySelectorAll('.tex').forEach(function(b) {{ b.onclick = function() {{ textura = b.dataset.t;
  document.querySelectorAll('.tex').forEach(function(x) {{ x.classList.toggle('ativo', x === b); }}); redesenhar({{vis: true}}); }}; }});
document.querySelectorAll('.cam').forEach(function(b) {{ b.onclick = function() {{ camadasOn[b.dataset.m] = !camadasOn[b.dataset.m];
  b.classList.toggle('ativo', camadasOn[b.dataset.m]); document.getElementById('nota-geof').hidden = !camadasOn.geof; redesenhar({{vis: true}}); }}; }});
document.querySelectorAll('.cm').forEach(function(b) {{ b.onclick = function() {{ var c = b.dataset.c.split(',').map(parseFloat);
  Plotly.relayout(gd, {{'scene.camera.eye': {{x: c[0], y: c[1], z: c[2]}}, 'scene.camera.up': {{x: 0, y: 0, z: 1}}}}); }}; }});
// bloco da bacia: camadas nas paredes e corte (a metade sul do terreno sai trocando os indices dos triangulos)
function i32(b) {{ var t = atob(b), a = new Uint8Array(t.length); for (var q = 0; q < t.length; q++) a[q] = t.charCodeAt(q); return new Int32Array(a.buffer); }}
var IDX_TEX = []; FIG.data.forEach(function(t, i) {{ if (t.meta && t.meta.indexOf('tex_') === 0) IDX_TEX.push(i); }});
var TRI = {{F: CORTE.F.map(i32), N: CORTE.N.map(i32)}};
function aplicarBloco() {{
  document.getElementById('b-bl').classList.toggle('ativo', BL.camadas);
  document.getElementById('b-corte').classList.toggle('ativo', BL.corte);
  document.getElementById('b-disc').classList.toggle('ativo', BL.discos);
  var T = BL.corte ? TRI.N : TRI.F;
  Plotly.restyle(gd, {{opacity: IDX_TEX.map(function() {{ return (BL.discos && !BL.corte) ? 0.3 : 1; }})}}, IDX_TEX);
  Plotly.restyle(gd, {{i: IDX_TEX.map(function() {{ return T[0]; }}), j: IDX_TEX.map(function() {{ return T[1]; }}), k: IDX_TEX.map(function() {{ return T[2]; }})}}, IDX_TEX);
  return redesenhar({{vis: true, d3: true}});
}}
document.getElementById('b-bl').onclick = function() {{ BL.camadas = !BL.camadas; if (!BL.camadas) BL.corte = false; aplicarBloco(); }};
document.getElementById('b-disc').onclick = function() {{ BL.discos = !BL.discos; aplicarBloco(); }};
document.getElementById('b-corte').onclick = function() {{ BL.corte = !BL.corte; if (BL.corte) BL.camadas = true; aplicarBloco(); }};
document.getElementById('exag').onchange = function() {{ EXAG = parseFloat(this.value); redesenhar({{exag: true}}); }};
window.addEventListener('resize', function() {{ gd.style.height = altura() + 'px'; document.getElementById('lateral').style.height = altura() + 'px'; Plotly.Plots.resize(gd); Plotly.Plots.resize(document.getElementById('roseta')); Plotly.Plots.resize(document.getElementById('roseta2')); }});

// ---------------- rosetas de direcao dos lineamentos (2 rosetas iguais, cada uma com seus conjuntos e sua selecao) ----------------
var NB = 18;
var ROSAS = [
  {{id: 'A', div: document.getElementById('roseta'), stats: 'stats', lista: 'ds-A', on: {{falha: true, fratura: true, dique: true, loc_pos: true, loc_neg: true}}, bins: {{}}, area: 'pan', trace: 'selA'}},
  {{id: 'B', div: document.getElementById('roseta2'), stats: 'stats2', lista: 'ds-B', on: {{falha: true, fratura: true, dique: true, loc_pos: true, loc_neg: true}}, bins: {{}}, area: 'pan', trace: 'selB'}},
];
function binDe(az) {{ return Math.floor(az / 10) % NB; }}
function nSel(r) {{ return Object.keys(r.bins).length; }}
Object.keys(DS).forEach(function(k) {{
  var d = DS[k]; d.km = d.seg.map(function(s) {{ var dx = s[3] - s[0], dy = s[4] - s[1]; return Math.sqrt(dx * dx + dy * dy) / 1000; }});
  d.bins = new Array(NB).fill(0); d.binsT = new Array(NB).fill(0);
  d.seg.forEach(function(s, i) {{ d.bins[binDe(s[6])] += d.km[i]; if (s[8]) d.binsT[binDe(s[6])] += d.km[i]; }});
  d.totalT = d.binsT.reduce(function(a, b) {{ return a + b; }}, 0);
  d.total = d.km.reduce(function(a, b) {{ return a + b; }}, 0);
}});
function rotuloAz(az) {{ az = ((az % 180) + 180) % 180; return az <= 90 ? 'N' + az.toFixed(0) + '°E' : 'N' + (180 - az).toFixed(0) + '°O'; }}
function uniao() {{ Object.keys(DS).forEach(function(k) {{ dsOn[k] = ROSAS[0].on[k] || ROSAS[1].on[k]; }}); }}
function atualizarContagem(r) {{
  var ks = Object.keys(DS), n = ks.filter(function(k) {{ return r.on[k]; }}).length;
  document.getElementById('cont-' + r.id).textContent = n + ' de ' + ks.length;
}}
ROSAS.forEach(function(r) {{
  var el = document.getElementById(r.lista);
  el.innerHTML = Object.keys(DS).map(function(k) {{
    return '<label class="ds"><input type="checkbox" data-k="' + k + '" checked><i style="background:' + DS[k].cor + '"></i>' + DS[k].nome +
           '<span>' + DS[k].total.toFixed(0) + ' km</span></label>';
  }}).join('');
  atualizarContagem(r);
  el.querySelectorAll('input').forEach(function(c) {{ c.onchange = function() {{ r.on[c.dataset.k] = c.checked; r.bins = {{}}; atualizarContagem(r); uniao(); redesenhar({{vis: true, dir: true}}); }}; }});
}});
function somaBins(r) {{
  var soma = new Array(NB).fill(0);
  Object.keys(DS).forEach(function(k) {{ if (r.on[k]) (r.area === 'taio' ? DS[k].binsT : DS[k].bins).forEach(function(km, b) {{ soma[b] += km; }}); }});
  return soma;
}}
function distBin(a, b) {{ var d = Math.abs(a - b) % NB; return Math.min(d, NB - d); }}
function janela(ip) {{ var o = {{}}; [ip - 1, ip, ip + 1].forEach(function(b) {{ o[(b + NB) % NB] = true; }}); return o; }}
function selecionarPref(r) {{
  var s = somaBins(r), ip = s.indexOf(Math.max.apply(null, s)); if (s[ip] > 0) r.bins = janela(ip);
}}
function selecionarSub(r) {{
  var s = somaBins(r), ip = s.indexOf(Math.max.apply(null, s)), melhor = -1, mv = 0;
  for (var b = 0; b < NB; b++) if (distBin(b, ip) >= 3 && s[b] > mv) {{ mv = s[b]; melhor = b; }}
  if (melhor >= 0) r.bins = janela(melhor);
}}
function binsPorConjunto(r) {{
  var out = {{}};
  Object.keys(DS).forEach(function(k) {{ out[k] = DS[k].bins; }});
  return out;
}}
function rmaxDe(r) {{
  var s = somaBins(r); return Math.max.apply(null, s.concat([0]));
}}
function desenhar(r, rmax) {{
  var cor = window.CLARO ? '{v.MARCA_NAVY}' : '{v.MARCA_CINZA_CLARO}', grade = window.CLARO ? '#C8D0DC' : '#2A4663', sel = nSel(r) > 0;
  var tr = Object.keys(DS).filter(function(k) {{ return r.on[k]; }}).map(function(k) {{
    var th = [], rr = [], op = [];
    for (var b = 0; b < NB; b++) {{ [b * 10 + 5, b * 10 + 185].forEach(function(a) {{ th.push(a); rr.push((r.area === 'taio' ? DS[k].binsT : DS[k].bins)[b]); op.push(!sel || r.bins[b] ? 1 : 0.3); }}); }}
    return {{type: 'barpolar', theta: th, r: rr, width: 10, name: DS[k].nome, marker: {{color: DS[k].cor, opacity: op, line: {{color: '#071729', width: 0.5}}}},
            hovertemplate: '%{{theta}}°: %{{r:.1f}} km<extra>' + DS[k].nome + '</extra>'}};
  }});
  var rad = {{color: cor, gridcolor: grade, ticksuffix: ' km', angle: 45, tickangle: 45}};
  if (rmax) rad.range = [0, rmax * 1.05];
  Plotly.react(r.div, tr, {{
    paper_bgcolor: 'rgba(0,0,0,0)', font: {{color: cor, size: 11}}, margin: {{l: 32, r: 32, t: 8, b: 16}}, showlegend: false,
    polar: {{bgcolor: 'rgba(0,0,0,0)', barmode: 'stack',
      angularaxis: {{rotation: 90, direction: 'clockwise', tickmode: 'array', tickvals: [0, 45, 90, 135, 180, 225, 270, 315],
                    ticktext: ['N', 'NE', 'L', 'SE', 'S', 'SO', 'O', 'NO'], color: cor, gridcolor: grade}},
      radialaxis: rad}},
  }}, {{displayModeBar: false, responsive: true}});
}}
function resumo(r) {{
  var sx = 0, sy = 0, tot = 0, sel = nSel(r) > 0, soma = somaBins(r);
  soma.forEach(function(km, b) {{ if (sel && !r.bins[b]) return; var a = (b * 10 + 5) * Math.PI / 90; sx += km * Math.cos(a); sy += km * Math.sin(a); tot += km; }});
  var ip = soma.indexOf(Math.max.apply(null, soma));
  if (!tot) return 'Nenhum lineamento nesta seleção/área.';
  var med = ((Math.atan2(sy, sx) * 90 / Math.PI) + 180) % 180, R = Math.sqrt(sx * sx + sy * sy) / tot;
  var total = soma.reduce(function(a, b) {{ return a + b; }}, 0);
  var feats = {{}}, nf = 0;
  Object.keys(DS).forEach(function(k) {{ if (!r.on[k]) return; DS[k].seg.forEach(function(s) {{
    if (r.area === 'taio' && !s[8]) return; if (sel && !r.bins[binDe(s[6])]) return; if (!feats[s[7]]) {{ feats[s[7]] = 1; nf++; }} }}); }});
  return '<b>' + (r.area === 'taio' ? 'Taió + 5 km · ' : 'Panorama · ') + (sel ? 'Seleção' : 'Conjuntos marcados') + '</b>: ' + tot.toFixed(0) + ' km · ' + nf + ' lineamentos' + (sel ? ' (' + (100 * tot / total).toFixed(0) + '% do total)' : '') +
    '<br>Direção média: <b>' + rotuloAz(med) + '</b> (' + med.toFixed(0) + '°) · R = ' + R.toFixed(2) +
    '<br>Classe dominante: <b>' + ip * 10 + '–' + (ip * 10 + 10) + '°</b> (' + rotuloAz(ip * 10 + 5) + ')';
}}
function atualizarRosetas() {{
  var comum = document.getElementById('escala-comum').checked, rmax = comum ? Math.max(rmaxDe(ROSAS[0]), rmaxDe(ROSAS[1])) : 0;
  ROSAS.forEach(function(r) {{ desenhar(r, rmax); document.getElementById(r.stats).innerHTML = resumo(r);
    document.getElementById('res-' + r.id).textContent = r.area === 'taio' ? 'Taió + buffer de 5 km' : 'Panorama inteiro'; }});
}}
function atualizar3d(l) {{
  var idx = [], X = [], Y = [], Z = [], cx = [], cy = [], cz = [];
  var alg = ROSAS.some(function(r) {{ return nSel(r) > 0 || r.area === 'taio'; }});
  var hl = ROSAS.map(function() {{ return {{x: [], y: [], z: []}}; }});
  Object.keys(DS).forEach(function(k) {{
    var ti = FIG.data.findIndex(function(t) {{ return t.name === DS[k].traco; }});
    if (ti < 0) return;
    var x = [], y = [], z = [];
    if (dsOn[k]) DS[k].seg.forEach(function(s) {{
      if (BL.corte && !s[9]) return;   // com a seção aberta, as linhas da metade removida não ficam no ar
      var b = binDe(s[6]), dest = false;
      ROSAS.forEach(function(r, q) {{
        if (r.on[k] && (r.area === 'pan' || s[8]) && (nSel(r) > 0 ? r.bins[b] : r.area === 'taio')) {{ dest = true; var h = hl[q]; h.x.push(s[0], s[3], null); h.y.push(s[1], s[4], null); h.z.push(s[2] + 8 + q * 4, s[5] + 8 + q * 4, null); }}
      }});
      if (dest) return;
      var A = alg ? [cx, cy, cz] : [x, y, z];
      A[0].push(s[0], s[3], null); A[1].push(s[1], s[4], null); A[2].push(s[2], s[5], null);
    }});
    idx.push(ti); X.push(x); Y.push(y); Z.push(z);
  }});
  idx.push(FIG.data.findIndex(function(t) {{ return t.meta === 'ctx'; }})); X.push(cx); Y.push(cy); Z.push(cz);
  ROSAS.forEach(function(r, q) {{ idx.push(FIG.data.findIndex(function(t) {{ return t.meta === r.trace; }})); X.push(hl[q].x); Y.push(hl[q].y); Z.push(hl[q].z); }});
  l.restyle({{x: X, y: Y, z: Z}}, idx);
}}
function atualizarDirecoes() {{ return redesenhar({{dir: true}}); }}

// ---------------- UX (Tesler): lembra a configuracao entre visitas e conta o que difere do padrao ----------------
// Fica so neste navegador (localStorage); nao guarda cortes de dados nem selecao de direcao. Bloqueado = segue sem lembrar.
var CHAVE_CFG = 'tps_cfg_panorama_v1', ARM = null;
try {{ ARM = window.localStorage; }} catch (e) {{ ARM = null; }}
var DS_KS = Object.keys(DS);
function estadoAtual() {{
  var e = {{textura: textura, exag: EXAG, camadas: {{}}, ros: {{}}}};
  Object.keys(camadasOn).forEach(function(k) {{ e.camadas[k] = camadasOn[k]; }});
  ROSAS.forEach(function(r) {{ var o = {{area: r.area}}; DS_KS.forEach(function(k) {{ o[k] = !!r.on[k]; }}); e.ros[r.id] = o; }});
  return e;
}}
// Tema (Escuro/Claro): so aparencia; nao entra na configuracao lembrada.
window.CLARO = false;
function aplicarTema(claro) {{
  window.CLARO = claro;
  document.body.classList.toggle('claro', claro);
  document.getElementById('t-esc').classList.toggle('ativo', !claro); document.getElementById('t-cla').classList.toggle('ativo', claro);
  var t = claro ? {{paper: '{v.MARCA_CINZA_CLARO}', cena: '#FFFFFF', txt: '{v.MARCA_NAVY}', grade: '#D0D0D8', leg: 'rgba(255,255,255,0.85)'}}
                : {{paper: '{v.MARCA_NAVY}', cena: '#0C2945', txt: '{v.MARCA_CINZA_CLARO}', grade: '#2A4663', leg: 'rgba(12,41,69,0.8)'}};
  var patch = {{paper_bgcolor: t.paper, 'font.color': t.txt, 'legend.bgcolor': t.leg, 'legend.font.color': t.txt}};
  ['xaxis', 'yaxis', 'zaxis'].forEach(function(e) {{ patch['scene.' + e + '.backgroundcolor'] = t.cena; patch['scene.' + e + '.gridcolor'] = t.grade; patch['scene.' + e + '.zerolinecolor'] = t.grade; patch['scene.' + e + '.color'] = t.txt; }});
  Plotly.relayout(gd, patch);
  atualizarRosetas();
}}
document.getElementById('t-esc').onclick = function() {{ aplicarTema(false); }};
document.getElementById('t-cla').onclick = function() {{ aplicarTema(true); }};
var PADRAO_CFG = estadoAtual();
var VALIDOS_CFG = {{'textura': ['tex_satelite', 'tex_geologia', 'tex_hipsometria'], 'exag': [1, 3, 5, 8, 12, 20], 'ros.A.area': ['pan', 'taio'], 'ros.B.area': ['pan', 'taio']}};
function aplicarEstado(e) {{
  textura = e.textura; EXAG = e.exag;
  Object.keys(camadasOn).forEach(function(k) {{ camadasOn[k] = e.camadas[k]; }});
  ROSAS.forEach(function(r) {{ r.area = e.ros[r.id].area; r.bins = {{}}; DS_KS.forEach(function(k) {{ r.on[k] = e.ros[r.id][k]; }}); }});
  uniao();
  document.querySelectorAll('.tex').forEach(function(b) {{ b.classList.toggle('ativo', b.dataset.t === textura); }});
  document.querySelectorAll('.cam').forEach(function(b) {{ b.classList.toggle('ativo', !!camadasOn[b.dataset.m]); }});
  document.getElementById('exag').value = String(EXAG);
  ROSAS.forEach(function(r) {{
    document.getElementById('area-' + r.id).value = r.area;
    document.getElementById(r.lista).querySelectorAll('input').forEach(function(c) {{ c.checked = !!r.on[c.dataset.k]; }});
    atualizarContagem(r);
  }});
}}
function lembrar() {{
  var n = UX.contarAlterados(estadoAtual(), PADRAO_CFG);
  document.getElementById('grp-cfg').style.display = n ? '' : 'none';
  document.getElementById('restaurar').textContent = 'Restaurar padrão (' + n + ')';
  if (!ARM) return;
  if (n) UX.gravarConfig(ARM, CHAVE_CFG, estadoAtual()); else try {{ ARM.removeItem(CHAVE_CFG); }} catch (e) {{ /* sem acesso */ }}
}}
document.getElementById('restaurar').onclick = function() {{
  aplicarEstado(JSON.parse(JSON.stringify(PADRAO_CFG)));
  BL.camadas = true; BL.corte = false; BL.discos = false; aplicarBloco();
  atualizarRosetas(); redesenhar({{vis: true, exag: true, dir: true}});
}};
aplicarEstado(UX.lerConfig(ARM, CHAVE_CFG, PADRAO_CFG, VALIDOS_CFG));
atualizarRosetas();
ROSAS.forEach(function(r) {{
  document.getElementById('area-' + r.id).onchange = function() {{ r.area = this.value; r.bins = {{}}; atualizarDirecoes(); }};
  document.getElementById('pref-' + r.id).onclick = function() {{ selecionarPref(r); atualizarDirecoes(); }};
  document.getElementById('sub-' + r.id).onclick = function() {{ selecionarSub(r); atualizarDirecoes(); }};
  document.getElementById('lim-' + r.id).onclick = function() {{ r.bins = {{}}; atualizarDirecoes(); }};
}});
document.getElementById('escala-comum').onchange = atualizarRosetas;
// UX (Miller): painel estreito abre so a roseta 1; ao abrir/fechar uma secao, o grafico dela e redimensionado
if (window.innerWidth <= 1150) document.getElementById('sec-B').open = false;
ROSAS.forEach(function(r) {{ document.getElementById('sec-' + r.id).addEventListener('toggle', function() {{ if (this.open) Plotly.Plots.resize(r.div); }}); }});
document.getElementById('btn-lateral').onclick = function() {{
  var l = document.getElementById('lateral'), vis = l.style.display !== 'none';
  l.style.display = vis ? 'none' : 'block'; this.classList.toggle('ativo', !vis);
  Plotly.Plots.resize(gd); if (!vis) ROSAS.forEach(function(r) {{ Plotly.Plots.resize(r.div); }});
}};
</script></body></html>"""
    OUT_HTML.write_text(html, encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).parent)) if 'sys' in globals() else __import__('sys').path.insert(0, str(Path(__file__).parent))
    import tps_i18n  # botao de idioma (PT/EN) e volta ao hub
    # UX (Fitts): a barra reserva o espaco dos botoes fixos (idioma/Hub/"?" + logo) e esses botoes tem 28 px
    tps_i18n.injetar(OUT_HTML, css="#tps-i18n-box button{min-height:28px;min-width:28px}")
    print(f"Salvo em: {OUT_HTML} ({OUT_HTML.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
