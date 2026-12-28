# Ilustrações da costa para o Ponto Nómada

A capa da pesquisa é uma ilustração original de uma costa portuguesa imaginada. Não identifica uma praia ou um destino. As fotografias das rotas e dos roteiros mantêm a identificação dos fotógrafos e a origem.

As duas composições foram geradas com a ferramenta integrada `image_gen`. O Sharp exportou as variantes AVIF e WebP para o site. O navegador escolhe o formato e o tamanho adequados ao ecrã. Não é necessário carregar uma imagem de fora do site.

| Ficheiro no repositório | Utilização | Bytes |
| --- | --- | ---: |
| `web/public/costa-2172.avif` | Capa panorâmica | 101 331 |
| `web/public/costa-1280.avif` | Capa em ecrãs médios | 43 089 |
| `web/public/costa-movel-800.avif` | Capa no telemóvel | 50 386 |
| `web/public/costa-2172.webp` | Capa panorâmica | 233 566 |
| `web/public/costa-1280.webp` | Capa em ecrãs médios | 87 684 |
| `web/public/costa-movel-800.webp` | Capa no telemóvel e ilustração de recurso no Instagram | 96 190 |

O AVIF usa qualidade 55, esforço 6 e amostragem de cor 4:4:4. Parte dos PNG originais com
2172 × 724 e 1254 × 1254. As fotografias nos cartões de descidas usam uma variante WebP
de 360 × 450 em colunas estreitas. O original de 720 × 900 continua disponível nas páginas
dos destinos e para os leitores com versões anteriores do contrato de dados.

## Itálico da capa

A frase em itálico do título usa apenas os caracteres necessários do
[Fraunces original](../../assets/fonts/Fraunces-Italic.woff2), com o peso 450 usado
no título, o eixo de tamanho ótico e a [licença OFL](../../assets/fonts/OFL-Fraunces.txt).
O itálico completo continua disponível no site. Se a frase mudar, gera
o ficheiro novamente na raiz do projeto e confirma o título em ecrã estreito.

```bash
uvx --from "fonttools[woff]==4.69.1" pyftsubset assets/fonts/Fraunces-Italic.woff2 "--text=desde Portugal" "--name-IDs=*" "--layout-features=*" --flavor=woff2 --output-file=output/Fraunces-Italico.woff2
uvx --from "fonttools[woff]==4.69.1" fonttools varLib.instancer output/Fraunces-Italico.woff2 wght=450 -o assets/fonts/Fraunces-Capa.woff2
```

## Títulos

Os títulos do site usam [Fraunces Titulos](../../assets/fonts/Fraunces-Titulos.woff2).
O tamanho ótico fica em 32, mantendo os 412 caracteres e todos os pesos. O ficheiro
passa de 87 180 para 47 828 bytes. Os materiais gráficos continuam a usar o original.

```bash
uvx --from "fonttools[woff]==4.69.1" fonttools varLib.instancer assets/fonts/Fraunces-Roman.woff2 opsz=32 -o assets/fonts/Fraunces-Titulos.woff2
```

## Texto dos roteiros e das dicas

A versão de leitura do Source Serif 4 fixa o eixo ótico em 18, o tamanho habitual do
texto dos artigos. Conserva os 398 caracteres e os pesos de 200 a 900. A versão original
e a [licença OFL](../../assets/fonts/OFL-SourceSerif4.txt) ficam junto à versão web.
A fonte normal de leitura ocupa 99 780 bytes, face aos 224 204 bytes da original.

```bash
uvx --from "fonttools[woff]==4.69.1" fonttools varLib.instancer assets/fonts/SourceSerif4-Roman.woff2 opsz=18 -o assets/fonts/SourceSerif4-Leitura.woff2
```

## Instrução da composição panorâmica

```text
Use case: illustration-story. Asset: original full-bleed panoramic landscape for the masthead of a Portuguese independent flight deals and travel guide publication. No text at all. Ultra wide landscape ratio 3:1. Beautiful sunlit southern European Atlantic coast in a bold, beautifully crafted 1950s modernist screen-printed travel poster, crisp large areas of flat color, very fine lithograph paper grain, playful brush and dry gouache details along the edges. This must feel designed by a highly skilled editorial illustrator. Composition is crucial: left 44% of the entire frame remains totally clear uniform deep ultramarine cobalt (#1B3AAE) sky/ocean, no objects, no clouds or decorations inside that empty space. Rich cobalt backdrop bleeds to all edges of the canvas. All the action clustered on the RIGHT half. In the mid distance, a large flat warm yellow sun against the deep cobalt blue sky, a few long ivory slivers of cumulus. One small elegant unbranded white passenger airplane seen from below in profile banking up to the right in the blue sky, a single thin curved graceful white vapor trail behind it, above a glittering turquoise crescent bay with small ivory sailboats, a golden warm sand beach tucked beneath ochre sea cliffs, and a picturesque hillside of white Portuguese seaside houses with tomato red terracotta roofs, a little church bell tower, long blue shadows. In the extreme right foreground a majestic coastal umbrella pine framing the scene, deep petrol silhouette. The coastline sweeps diagonally down from the right toward the center. Radiant, optimistic and sophisticated. Calm visual hierarchy and clear silhouettes at small sizes, tactile matte paper, masterful composition. Emphasise vivid Mediterranean turquoise water, broad white shapes, rich sunny marigold, terracotta and the deep ultramarine sky. Keep plane and main landscape features in the middle 75% vertically so top and bottom can be cropped. No lettering, no typography, no labels, no border, no UI elements, no watermark, no frame, no collage.
```

## Instrução da composição móvel

```text
Adapt this original panoramic travel poster to a SQUARE 1:1 composition for a phone screen. Preserve the existing style, objects, vibrant inks and very fine print texture, cobalt ultramarine blue sky, sunlight and handmade screen-printed shapes. Recompose only: keep the UPPER LEFT 67 percent width by 50 percent height plain deep cobalt blue sky completely free of any objects or clouds, this space is reserved for live HTML text. Position the small white passenger airplane banking up on the UPPER RIGHT at 82% width 14% height with the sun below it to right at about 84% width 32% height. Short fine white trail. The coastal village, umbrella pine, golden cliffs and turquoise sea with little sailboats fill the LOWER half like a beautiful panoramic strip. Allow those ochre cliffs and sea to extend to the left edge from halfway down. One contiguous scene. No text, letters, marks, frames or UI.
```
