# Rever roteiros e dicas antes de publicar

Guia passo a passo para o Miguel (issue #19, decisões D33 e D37). Os roteiros e as dicas são
ficheiros MDX em `web/src/content/itineraries/` e `web/src/content/tips/`. Os rascunhos
chegam sempre com `reviewed: false` e só aparecem no servidor de desenvolvimento, com o aviso
"Rascunho". Ficam de fora da pesquisa pública, das partilhas e
dos PDF. Só tu mudas um ficheiro para `reviewed: true`.

## Rascunhos à espera de revisão em 28 de dezembro de 2026

| Artigo | Página local | Ponto a confirmar nas fontes do artigo |
|---|---|---|
| [Escala com bilhetes separados](../../web/src/content/tips/escala-com-bilhetes-separados.mdx) | `/dicas/escala-com-bilhetes-separados/` | Distinguir a proteção de uma reserva única e as condições de dois bilhetes |
| [Terminal 2 de Lisboa](../../web/src/content/tips/terminal-2-lisboa.mdx) | `/dicas/terminal-2-lisboa/` | Percurso e horário do transporte entre terminais |
| [Dubai](../../web/src/content/itineraries/dubai-em-3-dias.mdx) | `/roteiros/dubai-em-3-dias/` | Mantém a decisão D77. Relê os avisos do Portal das Comunidades antes de decidir |

As duas dicas esperam por uma leitura à mão. Das 12 afirmações, 11 dependem de páginas da ANA e
do Metro de Lisboa que recusaram a leitura automática. Abre as páginas listadas em cada ficheiro,
compara com o texto e diz-me o que não bate certo.

### Sétima leva: quatro roteiros, publicados a 28 de dezembro de 2026 (D114)

`alicante-em-2-dias`, `breslavia-em-2-dias`, `catania-em-2-dias` e `memmingen-em-2-dias`. A
verificação independente comparou 75 afirmações com as páginas oficiais: 69 confirmadas, nenhuma
errada e 6 não confirmadas, que saíram do texto ou foram reescritas. Depois de veres os números,
escolheste "Os 4 roteiros". A instrução vale só para estes quatro. No topo de cada ficheiro, as
linhas `# Re-check:` dizem o que ver na próxima revisão.

As notas de dezembro abaixo são o registo histórico de cada revisão. Para uma nova
revisão, começa pelos [passos para abrir os rascunhos](#1-abrir-os-rascunhos-no-browser).
A data de verificação de um artigo publicado deve corresponder à revisão dos factos.
Uma nova capa, uma alteração de texto ou a geração de um PDF não muda essa data.

## Rascunhos de 4 de dezembro de 2026 (D68)

Nove rascunhos novos, todos com `reviewed: false` e sem `last_checked`. Cada um foi escrito a
partir de páginas oficiais lidas nesse dia; as linhas `# TODO Miguel` no topo de cada ficheiro
dizem o que não foi possível confirmar na página oficial (vários sites recusam leitura
automática) e o que perde validade.

| Ficheiro | Página no servidor local |
|---|---|
| `itineraries/londres-em-3-dias.mdx` | `/roteiros/londres-em-3-dias/` |
| `itineraries/madrid-em-3-dias.mdx` | `/roteiros/madrid-em-3-dias/` |
| `itineraries/amesterdao-em-3-dias.mdx` | `/roteiros/amesterdao-em-3-dias/` |
| `itineraries/milao-em-2-dias.mdx` | `/roteiros/milao-em-2-dias/` |
| `itineraries/lisboa-em-3-dias.mdx` | `/roteiros/lisboa-em-3-dias/` |
| `itineraries/porto-em-2-dias.mdx` | `/roteiros/porto-em-2-dias/` |
| `tips/documentos-para-viajar.mdx` | `/dicas/documentos-para-viajar/` |
| `tips/aeroportos-secundarios.mdx` | `/dicas/aeroportos-secundarios/` |
| `tips/check-in-online.mdx` | `/dicas/check-in-online/` |

### Segunda leva (4 de dezembro de 2026)

Seis roteiros novos, com as mesmas regras: `reviewed: false`, sem `last_checked`, as linhas
`# TODO Miguel` no topo de cada ficheiro. Todos pedem o bloco de atividades
(`affiliates: [activities]`).

| Ficheiro | Página no servidor local |
|---|---|
| `itineraries/bruxelas-em-2-dias.mdx` | `/roteiros/bruxelas-em-2-dias/` |
| `itineraries/dublin-em-3-dias.mdx` | `/roteiros/dublin-em-3-dias/` |
| `itineraries/berlim-em-3-dias.mdx` | `/roteiros/berlim-em-3-dias/` |
| `itineraries/genebra-em-2-dias.mdx` | `/roteiros/genebra-em-2-dias/` |
| `itineraries/viena-em-3-dias.mdx` | `/roteiros/viena-em-3-dias/` |
| `itineraries/terceira-em-3-dias.mdx` | `/roteiros/terceira-em-3-dias/` |

### Verificação independente (4 de dezembro de 2026)

Um segundo leitor releu as fontes dos quinze rascunhos e comparou cada afirmação com o texto
da fonte: 722 confirmadas, 19 corrigidas, 7 removidas (a fonte não as dizia) e 3 que ficam
para confirmar à mão. As correções estão nos ficheiros. O relatório, com as palavras da fonte
ao lado de cada afirmação, é `output/review/verificacao-2026-12-04.html` (fora do git).

**Publicados a 4 de dezembro de 2026 (D74).** Depois de veres estes números, decidiste
publicar os quinze. Antes disso saíram do texto as afirmações por confirmar e as frases que
dependiam de uma decisão tua (por exemplo, a que aeroportos chegam os voos de Portugal). Os
quinze ficheiros têm agora `reviewed: true` e `last_checked: 2026-12-04`.

O que fica para ti, sem pressa: as linhas `# Re-check:` no topo de cada ficheiro dizem o que
ver na próxima revisão (factos com data de validade, páginas oficiais que não concordam,
páginas que a leitura automática não abriu). As citações do relatório vieram de uma leitura
automática: confirma por amostra. Se encontrares um erro, corrige o ficheiro ou põe
`reviewed: false` para tirar o artigo do site na corrida seguinte.

Para publicar um rascunho novo: segue os passos 1 a 3 abaixo, põe `reviewed: true` e
`last_checked` com o dia em que confirmaste os factos, e faz commit. A corrida seguinte do
pipeline publica-o.

### Sexta leva: doze roteiros, publicados a 4 de dezembro de 2026 (D78)

Doze roteiros novos, para destinos com preços no site e sem roteiro. Depois de veres os
números da verificação e os avisos, decidiste publicá-los ("Publica os 12 agora"): os
doze ficheiros têm `reviewed: true` e `last_checked: 2026-12-04`. A instrução vale para
estes doze; um rascunho novo precisa de uma decisão nova.

Passaram pelo mesmo processo, já completo: escrita a partir de páginas oficiais, verificação
independente (1367 afirmações: 1338 confirmadas, 14 corrigidas, 6 removidas, 9 que a
verificação não conseguiu ler; 392 de 394 fontes lidas, 2 recusadas) e uma edição final que
só remove (inferências, páginas oficiais que se contradizem, avisos temporários, horários
sem data ou que acabam este mês). As 9 afirmações que ficaram por ler saíram do texto: 7
eram do museu Isabella Stewart Gardner, em Boston, e 2 eram códigos de aeroporto. O
relatório é `output/review/verificacao-2026-12-04-sexta-leva.html` (fora do git). No topo de
cada ficheiro, as linhas `# Re-check:` dizem o que ver na próxima revisão.

Quatro pontos que viste antes de decidir:

- **Rio de Janeiro:** a página do Portal das Comunidades para o Brasil tem um alerta de
  segurança e desaconselha as trilhas nos morros da cidade. O roteiro manda ler essa página
  antes de comprar o voo, não repete os avisos e não propõe nenhuma trilha. O site do
  aeroporto não foi lido: a secção do aeroporto tem só o conselho do Portal sobre os táxis e
  o nome do autocarro executivo.
- **Boston:** o site do museu Isabella Stewart Gardner recusou a leitura automática. O
  museu saiu do roteiro, com as suas duas fontes.
- **Birmingham:** os sites do aeroporto, da câmara e das operadoras de comboio e de elétrico
  recusaram a leitura. A secção do aeroporto usa só o turismo de Birmingham e a Network
  Rail, com os tempos atribuídos a cada um.
- **Toronto:** o site do aeroporto e os sites da Art Gallery of Ontario e da Casa Loma
  recusaram a leitura. Os dois museus estão descritos pelo turismo de Toronto, sem horários.

| Ficheiro | Página no servidor local |
|---|---|
| `itineraries/sao-paulo-em-3-dias.mdx` | `/roteiros/sao-paulo-em-3-dias/` |
| `itineraries/toronto-em-3-dias.mdx` | `/roteiros/toronto-em-3-dias/` |
| `itineraries/boston-em-3-dias.mdx` | `/roteiros/boston-em-3-dias/` |
| `itineraries/rio-de-janeiro-em-3-dias.mdx` | `/roteiros/rio-de-janeiro-em-3-dias/` |
| `itineraries/washington-em-3-dias.mdx` | `/roteiros/washington-em-3-dias/` |
| `itineraries/birmingham-em-2-dias.mdx` | `/roteiros/birmingham-em-2-dias/` |
| `itineraries/eindhoven-em-2-dias.mdx` | `/roteiros/eindhoven-em-2-dias/` |
| `itineraries/miami-em-3-dias.mdx` | `/roteiros/miami-em-3-dias/` |
| `itineraries/dusseldorf-em-2-dias.mdx` | `/roteiros/dusseldorf-em-2-dias/` |
| `itineraries/nantes-em-2-dias.mdx` | `/roteiros/nantes-em-2-dias/` |
| `itineraries/oslo-em-3-dias.mdx` | `/roteiros/oslo-em-3-dias/` |
| `itineraries/helsinquia-em-3-dias.mdx` | `/roteiros/helsinquia-em-3-dias/` |

### Quinta leva: onze roteiros publicados a 4 de dezembro de 2026 (D77); o Dubai espera

Doze roteiros novos, para destinos com preços no site e sem roteiro. Depois de veres os
números da verificação, decidiste publicar onze e deixar o Dubai à espera ("Publica 11,
Dubai espera"): os onze ficheiros têm `reviewed: true` e `last_checked: 2026-12-04`. O
ficheiro `itineraries/dubai-em-3-dias.mdx` fica em rascunho (`reviewed: false`) enquanto
a página do Portal das Comunidades tiver avisos de segurança: quando quiseres publicá-lo,
lê essa página e diz-me. A instrução vale para estes onze; um rascunho novo precisa de
uma decisão nova.

Passaram pelo mesmo processo, já completo: escrita a partir de páginas oficiais, verificação
independente (1359 afirmações: 1313 confirmadas, 44 corrigidas, 2 removidas, nenhuma por
confirmar; 404 fontes lidas) e uma edição final que só remove (inferências, páginas oficiais
que se contradizem, avisos temporários, horários sem data ou que acabam este mês). O
relatório é `output/review/verificacao-2026-12-04-quinta-leva.html` (fora do git). No topo de
cada ficheiro, as linhas `# Re-check:` dizem o que ver na próxima revisão.

Três pontos que viste antes de decidir:

- **Dubai:** a página do Portal das Comunidades para os Emirados Árabes Unidos tinha avisos
  de segurança a 4 de novembro de 2026. O roteiro manda ler essa página antes de comprar o
  voo e não repete os avisos.
- **Faro:** as páginas oficiais lidas não descrevem os transportes atuais do aeroporto. O
  roteiro manda confirmar os autocarros e os táxis nos sites do aeroporto e da câmara.
- **Bilbau:** o site da Puente de Vizcaya tinha um bloco escondido de ligações de spam e
  saiu das fontes. O horário do passadiço e o bilhete online não estão no roteiro.

| Ficheiro | Página no servidor local |
|---|---|
| `itineraries/nova-iorque-em-3-dias.mdx` | `/roteiros/nova-iorque-em-3-dias/` |
| `itineraries/luxemburgo-em-2-dias.mdx` | `/roteiros/luxemburgo-em-2-dias/` |
| `itineraries/manchester-em-2-dias.mdx` | `/roteiros/manchester-em-2-dias/` |
| `itineraries/bristol-em-2-dias.mdx` | `/roteiros/bristol-em-2-dias/` |
| `itineraries/faro-em-2-dias.mdx` | `/roteiros/faro-em-2-dias/` |
| `itineraries/hamburgo-em-2-dias.mdx` | `/roteiros/hamburgo-em-2-dias/` |
| `itineraries/varsovia-em-3-dias.mdx` | `/roteiros/varsovia-em-3-dias/` |
| `itineraries/bilbau-em-2-dias.mdx` | `/roteiros/bilbau-em-2-dias/` |
| `itineraries/toulouse-em-2-dias.mdx` | `/roteiros/toulouse-em-2-dias/` |
| `itineraries/colonia-em-2-dias.mdx` | `/roteiros/colonia-em-2-dias/` |
| `itineraries/basileia-em-2-dias.mdx` | `/roteiros/basileia-em-2-dias/` |
| `itineraries/dubai-em-3-dias.mdx` | `/roteiros/dubai-em-3-dias/` |

### Quarta leva: doze roteiros, publicados a 4 de dezembro de 2026 (D76)

Doze roteiros novos, para destinos com preços no site e sem roteiro. Depois de veres os
números da verificação, decidiste publicá-los ("Publica os 12 agora"): os doze ficheiros
têm `reviewed: true` e `last_checked: 2026-12-04`. A instrução vale para estes doze; um
rascunho novo precisa de uma decisão nova.

Passaram pelo mesmo processo, já completo: escrita a partir de páginas oficiais, verificação
independente (1348 afirmações: 1292 confirmadas, 49 corrigidas, 7 removidas, nenhuma por
confirmar; 380 fontes lidas) e uma edição final que só remove (inferências, páginas oficiais
que se contradizem, avisos temporários, horários sem data ou que acabam este mês). O
relatório é `output/review/verificacao-2026-12-04-quarta-leva.html` (fora do git). No topo de
cada ficheiro, as linhas `# Re-check:` dizem o que ver na próxima revisão.

| Ficheiro | Página no servidor local |
|---|---|
| `itineraries/copenhaga-em-3-dias.mdx` | `/roteiros/copenhaga-em-3-dias/` |
| `itineraries/malta-em-3-dias.mdx` | `/roteiros/malta-em-3-dias/` |
| `itineraries/atenas-em-3-dias.mdx` | `/roteiros/atenas-em-3-dias/` |
| `itineraries/florenca-em-2-dias.mdx` | `/roteiros/florenca-em-2-dias/` |
| `itineraries/munique-em-3-dias.mdx` | `/roteiros/munique-em-3-dias/` |
| `itineraries/zurique-em-2-dias.mdx` | `/roteiros/zurique-em-2-dias/` |
| `itineraries/nice-em-2-dias.mdx` | `/roteiros/nice-em-2-dias/` |
| `itineraries/lyon-em-2-dias.mdx` | `/roteiros/lyon-em-2-dias/` |
| `itineraries/bordeus-em-2-dias.mdx` | `/roteiros/bordeus-em-2-dias/` |
| `itineraries/istambul-em-3-dias.mdx` | `/roteiros/istambul-em-3-dias/` |
| `itineraries/estocolmo-em-3-dias.mdx` | `/roteiros/estocolmo-em-3-dias/` |
| `itineraries/frankfurt-em-2-dias.mdx` | `/roteiros/frankfurt-em-2-dias/` |

### Terceira leva: doze roteiros, publicados a 4 de dezembro de 2026 (D75)

Doze roteiros novos, para destinos com preços no site e sem roteiro. Depois de veres os
números da verificação, decidiste publicá-los ("Publica os 12 agora"): os doze ficheiros
têm `reviewed: true` e `last_checked: 2026-12-04`. A instrução vale para estes doze; um
rascunho novo precisa de uma decisão nova.

Passaram pelo mesmo processo, já completo: escrita a partir de páginas oficiais, verificação
independente (1401 afirmações: 1353 confirmadas, 39 corrigidas, 9 removidas, nenhuma por
confirmar; 384 fontes lidas) e uma edição final que só remove (inferências, páginas oficiais
que se contradizem, avisos temporários, horários sem data). Uma fonte saiu por não provar que
é oficial (o horário da sinagoga de Budapeste). O relatório é
`output/review/verificacao-2026-12-04-terceira-leva.html` (fora do git). No topo de cada
ficheiro, as linhas `# Re-check:` dizem o que ver na próxima revisão.

| Ficheiro | Página no servidor local |
|---|---|
| `itineraries/sevilha-em-2-dias.mdx` | `/roteiros/sevilha-em-2-dias/` |
| `itineraries/valencia-em-2-dias.mdx` | `/roteiros/valencia-em-2-dias/` |
| `itineraries/malaga-em-2-dias.mdx` | `/roteiros/malaga-em-2-dias/` |
| `itineraries/marraquexe-em-3-dias.mdx` | `/roteiros/marraquexe-em-3-dias/` |
| `itineraries/veneza-em-2-dias.mdx` | `/roteiros/veneza-em-2-dias/` |
| `itineraries/napoles-em-3-dias.mdx` | `/roteiros/napoles-em-3-dias/` |
| `itineraries/bolonha-em-2-dias.mdx` | `/roteiros/bolonha-em-2-dias/` |
| `itineraries/marselha-em-2-dias.mdx` | `/roteiros/marselha-em-2-dias/` |
| `itineraries/edimburgo-em-3-dias.mdx` | `/roteiros/edimburgo-em-3-dias/` |
| `itineraries/cracovia-em-3-dias.mdx` | `/roteiros/cracovia-em-3-dias/` |
| `itineraries/budapeste-em-3-dias.mdx` | `/roteiros/budapeste-em-3-dias/` |
| `itineraries/praga-em-3-dias.mdx` | `/roteiros/praga-em-3-dias/` |

## 1. Abrir os rascunhos no browser

- [ ] Na pasta do projeto: `cd web`.
- [ ] Na primeira vez (ou depois de um `git pull` que mude o `package-lock.json`): `npm ci`.
- [ ] `npm run dev:fixtures` e abre http://localhost:4321/roteiros/ e http://localhost:4321/dicas/
      (as listagens mostram os rascunhos). O servidor usa os dados de teste do contrato, por isso
      a ligação ao hub do destino só aparece para cidades que existem nesses dados (Paris,
      Barcelona, Madeira); o texto do artigo é o verdadeiro.
- [ ] Também podes usar os dados reais: `uv run escapadinha store pull` e
      `uv run escapadinha export site-data --no-new-links` na raiz do projeto (escreve
      `web/src/data` sem criar ligações novas) e depois `npm run dev` em `web/`.
- [ ] Os blocos de afiliados (eSIM, atividades, seguro) **não aparecem** nos rascunhos: um
      rascunho ainda não tem ligação de afiliado (só é criada depois de aprovado) e o seguro ainda
      não tem programa. O terminal mostra uma linha `[affiliates] … block not shown` por bloco.
      Vê onde estão no ficheiro (`<EsimBlock />`, `<ActivitiesBlock />`, `<InsuranceBlock />`).
- [ ] O servidor atualiza a página sempre que gravas o ficheiro. Para parar: `Ctrl+C`.

## 2. O que verificar em cada rascunho (cerca de 15 minutos cada)

- [ ] **Notas para ti:** no topo do ficheiro, entre os `---`, as linhas que começam por
      `# TODO Miguel` dizem o que não consegui confirmar ou o que precisa de decisão tua. Resolve
      cada uma e apaga a linha.
- [ ] **Factos:** abre cada fonte da lista `sources` e confirma cada frase do texto (horários,
      linhas de transporte, regras, distâncias, dias de fecho). Se uma frase não estiver na
      fonte, corta-a ou acrescenta uma fonte oficial que a confirme (`title` + `url` em https).
      Cada artigo tem pelo menos três fontes oficiais.
- [ ] **Preços:** não pode haver nenhum (nem "€", nem "EUR", nem "euros"). Os preços vêm só dos
      dados do site, com a sua observação. O teste `npm test` falha se aparecer algum.
- [ ] **Tom e português:** português de Portugal, a tratar o leitor por "tu", frases curtas. O
      teste de pt-PT apanha "você", palavras do Brasil, datas em inglês ou com números ao
      contrário e "3.5" em vez de "3,5", mas não apanha tudo: lê em voz alta.
- [ ] **Blocos de afiliados:** fazem sentido onde estão? O bloco tem de estar também na lista
      `affiliates:` do topo (senão a construção do site para). Se não quiseres um bloco, apaga a
      linha do bloco **e** o nome na lista.
- [ ] **Meses (só roteiros):** `best_months` ficou vazio de propósito (não encontrei uma fonte
      oficial que diga quais são os melhores meses). Podes preenchê-lo tu, se quiseres (é
      opcional), com os números dos meses: por exemplo `best_months: [4, 5, 9]` aparece na página
      como "abril, maio e setembro".

## 3. Aprovar

- [ ] No topo do ficheiro, muda `reviewed: false` para `reviewed: true` (mesmo assim, em
      minúsculas; `yes` não serve).
- [ ] Muda `last_checked:` para o dia em que confirmaste os factos, no formato `2026-10-20`.
- [ ] Em `web/`, corre `npm test` (inclui o teste de pt-PT e a construção do site).
- [ ] Faz commit e push para o `master` (ou um PR). A próxima execução do pipeline vê a mudança,
      publica a página (`/roteiros/...` ou `/dicas/...`), põe-na nas listagens e no início do
      site, e cria as ligações de afiliado dos blocos listados.

## Devolver com notas

Se um rascunho não estiver pronto, deixa `reviewed: false` e escreve as notas num comentário da
issue #19 (ou diretamente no ficheiro, em linhas `# ...` no topo). Um rascunho nunca chega ao site.
