# 3D regional (panorama) — norte de Santa Catarina

**Versão 1.0** · Projeto *Taió Plumbing System* (Mestrado em Geologia, UFSC)

🔗 **Acesso:** <https://thubaraleii.github.io/PANORAMA/panorama_3d_taio.html>

Panorama 3D (Plotly, HTML autônomo) de 350 × 180 km do norte de Santa Catarina (Alto Vale, Serra, Itajaí e plataforma
continental), para análise regional de lineamentos, poços e geologia, como base para a reconstrução cinemática.

## Funcionalidades

**Barra superior**
- **Textura:** satélite (Esri), geologia SC (CPRM, 1:500.000) ou hipsometria com batimetria.
- **Camadas:** lineamentos locais, estruturas CPRM (falhas, fraturas e diques), corpos/Taió (soleiras, diques, área de estudo e buffer de 5 km) e poços.
- **Vista:** oblíqua, planta, perfil O→L e perfil S→N; **exagero vertical** de 1× a 20× (padrão 8×).

**Painel de rosetas** (botão *Rosetas*; inicia fechado)
- **Duas rosetas independentes** (comparação lado a lado), em classes de 10°, por comprimento (km), simétricas (0–180°), com escala radial comum opcional.
- Cada roseta tem seus **conjuntos** (falhas CPRM, fraturas CPRM, diques CPRM, lineamentos locais + e −), sua **área** (panorama inteiro ou **área de estudo + buffer de 5 km**) e sua **seleção de direção**: *preferencial* (classe de maior comprimento, ±10°) e *subordinada* (maior classe a pelo menos 30° da preferencial).
- Estatísticas por roseta: comprimento, número de lineamentos, direção média (e concentração R) e classe dominante.
- No 3D, a seleção da roseta 1 aparece em branco e a da roseta 2 em amarelo; o restante dos conjuntos marcados fica em cinza.

**Poços:** poços (ANP e SAG) dentro do recorte, como marcadores com haste proporcional à profundidade total; intervalos de soleiras e topos de unidade nos poços da compilação ANP/CPRM.

**Bloco** (botões na barra): *Camadas da bacia* troca as paredes lisas do bloco pelas camadas da Bacia do Paraná; *Abrir seção dos poços* tira a metade sul do terreno e mostra a cortina da seção. **Regional**: [Seção regional](https://tplumbingsystem.github.io/TPS_SEC2D/secao_regional.html) (2D). O [Paleomapa](https://thubaraleii.github.io/geoword/) fica no GeoWorld.

## Dados e métodos

- Relevo e batimetria: AWS Terrain Tiles (Terrarium); textura de satélite: Esri World Imagery (mosaicos baixados uma vez e guardados em cache).
- Lineamentos locais (positivos e negativos) do mapeamento do autor; falhas, fraturas e diques regionais do SIG SC (CPRM).
- Roseta: azimute de cada segmento (~0,7–1 km) ponderado pelo comprimento; direção média pelo método do ângulo duplicado.

## Idioma e navegação

- **Idioma:** o botão **EN / PT**, ao lado do logotipo, alterna a interface entre português e inglês em tempo real (menus, legendas, dicas, popups, rótulos e textos 3D). O padrão é **sempre o português**; o inglês vale na página aberta com `?lang=en`, parâmetro que o botão e os links entre as páginas repassam.
- **Hub:** o botão **← Hub** volta à página inicial do projeto, mantendo o idioma.
- **Tradução:** feita no navegador por dicionário (`tps_i18n_dict.py`, embutido na página por `tps_i18n.py` ao gerar o HTML). Dados de origem em português (por exemplo, descrições de campo e nomes próprios de unidades) permanecem no idioma original.

## Uso

Abra `panorama_3d_taio.html` no navegador ou acesse a versão publicada. Clique em **Rosetas** para abrir o painel de direções.

## Regenerar os produtos

O repositório contém o HTML publicado e o script gerador. Para regenerar é necessário o conjunto de dados do projeto
(modelo digital de elevação, litologia, pontos de campo, lineamentos, poços), que **não é distribuído** neste repositório.

```bash
python gerar_panorama_3d.py
```

Dependências Python: `geopandas`, `numpy`, `pandas`, `plotly`, `pyproj`, `rasterio`, `scipy`, `shapely`, `contextily`, `openpyxl`.

## Estrutura

```
panorama_3d_taio.html     produto gerado
gerar_panorama_3d.py      gerador
assets/                   logotipo e ícones
```

## Referências

1. Milani, E. J.; Melo, J. H. G.; Souza, P. A.; Fernandes, L. A.; França, A. B. (2007). Bacia do Paraná. *Boletim de Geociências da Petrobras*, 15(2), 265–287.
2. Schneider, R. L.; Mühlmann, H.; Tommasi, E.; Medeiros, R. A.; Daemon, R. F.; Nogueira, A. A. (1974). Revisão estratigráfica da Bacia do Paraná. In: *Anais do 28º Congresso Brasileiro de Geologia*, Porto Alegre, SBG, 1, 41–65.
3. Frank, H. T.; Gomes, M. E. B.; Formoso, M. L. L. (2009). Review of the areal extent and the volume of the Serra Geral Formation, Paraná Basin, South America. *Pesquisas em Geociências*, 36(1), 49–57.
4. Peate, D. W. (1997). The Paraná–Etendeka Province. In: Mahoney, J. J.; Coffin, M. F. (eds.), *Large Igneous Provinces*. AGU Geophysical Monograph 100, 217–245.
5. Mardia, K. V.; Jupp, P. E. (2000). *Directional Statistics*. Chichester: John Wiley & Sons.
6. Fisher, N. I. (1993). *Statistical Analysis of Circular Data*. Cambridge: Cambridge University Press.
7. Plotly Technologies Inc. (2015). **Collaborative data science** (Plotly.js). Montréal. <https://plot.ly>
8. Mapzen / Amazon Web Services. **Terrain Tiles** (formato Terrarium). <https://registry.opendata.aws/terrain-tiles/>
9. CPRM/SGB — Serviço Geológico do Brasil. **Geologia e Recursos Minerais do Estado de Santa Catarina — Mapa Geológico 1:500.000 (SIG SC)**. <https://geosgb.sgb.gov.br>
10. ANP — Agência Nacional do Petróleo, Gás Natural e Biocombustíveis. **Dados abertos — poços**. <https://www.gov.br/anp>
11. Harris, C. R. et al. (2020). Array programming with NumPy. *Nature*, 585, 357–362.
12. Virtanen, P. et al. (2020). SciPy 1.0: fundamental algorithms for scientific computing in Python. *Nature Methods*, 17, 261–272.
13. Jordahl, K. et al. **GeoPandas**. Zenodo. <https://geopandas.org>; Gillies, S. et al. **Shapely** e **Rasterio**. <https://github.com/shapely/shapely>, <https://github.com/rasterio/rasterio>.

## Licença e uso

- **Código** (scripts de geração e JavaScript das páginas): licença **MIT** — ver [`LICENSE`](LICENSE).
- **Produtos gerados** (HTML, figuras, tabelas derivadas): **CC BY 4.0** — uso, adaptação e redistribuição permitidos com atribuição ao autor.
- **Dados de terceiros** incorporados mantêm as licenças e os termos das fontes originais (tabela em *Créditos e fontes de dados*).
- Os modelos são **interpretativos** e dependem da qualidade e da densidade dos dados de entrada; **não substituem** estudo geológico, hidrogeológico ou geotécnico de detalhe, nem devem ser usados como base única para decisões de engenharia, perfuração ou licenciamento.
- Fornecido “como está”, sem garantias de qualquer tipo.

Bibliotecas e ferramentas de terceiros, com suas licenças: [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Créditos e fontes de dados

| Fonte | Uso | Termos |
|---|---|---|
| Levantamento de campo do autor | Pontos, estruturas, lineamentos e MDE de drone | CC BY 4.0 (autor) |
| CPRM/SGB — Mapa Geológico de Santa Catarina 1:500.000 (SIG SC) | Geologia, falhas, fraturas e diques | Dados abertos CPRM/SGB — citar a fonte |
| ANP — tabela de poços (dados abertos) | Posição e profundidade total dos poços | Dados abertos ANP — citar a fonte |
| CPRM (2013) — Mapa Hidrogeológico de Santa Catarina | Poços do Sistema Aquífero Guarani | Citar a fonte |
| Compilação de poços ANP/CPRM do projeto PMP | Topos de unidade e intervalos intrusivos | Citar a ANP e a CPRM |
| AWS Terrain Tiles (Terrarium) | Relevo e batimetria regionais | SRTM e GMTED2010: cortesia do U.S. Geological Survey. ETOPO1: NOAA (não usar para navegação) |
| Esri World Imagery | Imagem de satélite | Termos da Esri. Tiles © Esri — Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EGP, and the GIS User Community |

## Como citar

> JESUS, A. H. de. **3D regional (panorama) — norte de Santa Catarina**, versão 1.0. 2026. Projeto *Taió Plumbing System* — Mestrado em Geologia, UFSC. Disponível em: <https://thubaraleii.github.io/PANORAMA/panorama_3d_taio.html>.

## Autoria

**Afonso Henrique de Jesus** — Mestrado em Geologia, Universidade Federal de Santa Catarina (UFSC).
Projeto: *Architecture and Geochemical Evolution of the Taió Intrusive Plumbing System* (Taió, SC — Bacia do Paraná).

## Bloco da Bacia do Paraná (`bloco_bacia.py`)

As camadas das paredes do bloco e a cortina vêm das colunas dos **11 poços ANP de SC** (`2_Banco_de_Dados/dados_base/pocos_ANP_isolados.xlsx`, só leitura):

- Os poços são projetados numa reta de mínimos quadrados (azimute ≈ 106°) e cada camada é **interpolada linearmente** em função da distância ao longo dela, depois **estendida perpendicularmente à reta** (hipótese: sem variação nessa direção). Poços chegam a 64 km da reta.
- O topo de tudo é o relevo do próprio panorama (as unidades acima dele estão erodidas).
- **Abaixo do fundo dos poços não há controle.** O preenchimento até o embasamento segue, só como ilustração, o contato do esquema de Milani e Zalán (1998) digitalizado (`dados_regionais/milani_esquema.json`), deslocado por uma constante (mediana nos poços que atingiram o embasamento; resíduos de até ~800 m).
- A leste do último poço (até 10 km além dele) as paredes ficam em cor neutra: **sem controle**.
- Com a seção aberta, as linhas (lineamentos, falhas, fraturas, diques) da metade removida deixam de ser desenhadas.

### Discos das soleiras dos poços

O botão **Soleiras dos poços** liga discos esquemáticos (raio de 15 km, `R_DISCO_KM` em `gerar_panorama_3d.py`) nas cotas de cada soleira de diabásio vista nos poços ANP (aba `Corpos_intrusivos`). **O raio é uma escolha de desenho, não uma medida**; soleiras mais finas que 40 m são desenhadas com 40 m. Os discos deixam o terreno translúcido. Com a seção dos poços aberta, onde o disco cruza a cortina aparece uma faixa violeta (a corda do disco na reta). A Serra Geral usa a cor da CPRM (`#2E8B57`, camada de litologia do SIG SC).

## Barra de ferramentas: cor por função (piloto, 28/12/2026)

Os grupos da barra têm uma cor pelo tipo de função (`ux_cores.css`, matriz em `../_ux`): ciano = camadas que liga e desliga; violeta = fundo e aparência; azul-aço = câmera; rosa = corte; branco-gelo = análise (rosetas); cinza tracejado = link para outra página. Preenchido = ligado; só contorno = desligado ou ação de um clique. São cores só da interface, diferentes das cores das unidades geológicas. "Abrir seção dos poços" foi para o grupo Corte e "Camadas da bacia" e "Soleiras dos poços" para Camadas.

## Geofísica regional (Tilt)

Botão **Geofísica regional (Tilt)** em Camadas: `Regional_Tilt_AGG_mag_4012.tif` (de `0_ORGANIZADO\02_Dados_GIS_Base\Geofisica_Organizada\Regional`, só leitura) desenhado como superfície sobre o relevo, passo de 350 m, só onde há dado (≈ 112 × 126 km). É uma **imagem de cores**: sem barra de cores e sem valores; origem e processamento a confirmar. A superfície some com a seção dos poços aberta. Os detalhes locais (Central, Norte e Sul) estão nos cubinhos do repositório `zooms3d`.
