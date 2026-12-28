# Auditoria do Ponto Nómada · 27 e 28 de dezembro de 2026

**Conclusão central.** O site pode ser útil mesmo num dia em que não há uma promoção
aprovada. Na primeira amostra havia 3 895 combinações de ida e volta no calendário, 31 preços
baixos, cinco descidas observadas e nenhuma promoção ativa. Cada número responde a uma
pergunta diferente. A página inicial passou a dar acesso a estas escolhas sem precisar
de anunciar uma promoção inexistente.

Também havia rotas com voos à venda que já não eram consultadas. Em sete consultas
separadas à companhia encontrámos **373 combinações em 23 rotas em pausa**, incluindo
Faro–Manchester e Porto–Carcassonne. A nova versão sabe onde voltar a procurar.
As 373 combinações ficam fora dos totais acima e das ofertas apresentadas na visita.

## O produto e a referência

Escapadinha é o nome do código e do comando de gestão. **Ponto Nómada** é a publicação
em português de Portugal em [pontonomada.pt](https://pontonomada.pt/). Acompanha viagens
de ida e volta a partir de Lisboa, Porto, Faro, Madeira, Ponta Delgada e Terceira. O leitor
escolhe um voo e termina a compra na companhia ou no parceiro. As viagens dão contexto
aos roteiros, às dicas e ao cálculo das despesas.

A recolha em Python guarda as observações em SQLite e as respostas por execução em
armazenamento de objetos. O detetor propõe oportunidades. A revisão pode ser humana ou
automática segundo regras. O Astro lê apenas os contratos de dados e produz páginas
estáticas. O serviço de revisão volta a consultar a fonte no momento da decisão.
A publicação em Instagram e Telegram permanece em pausa.

A comparação com [De Férias](https://www.deferias.pt/) e a sua
[apresentação pública](https://www.deferias.pt/sobre-nos/) incidiu na descoberta de
oportunidades, na visibilidade do preço por pessoa e das datas, nos conteúdos de apoio e
na passagem do site para as redes sociais. O critério para o Ponto Nómada foi conseguir
responder, na mesma visita, a «quando posso ir?», «quanto vou gastar?» e «como aproveito o
tempo que tenho?». A identidade visual, as ilustrações e os textos são próprios.
Esta análise não teve acesso a métricas privadas, conversões ou alcance do Instagram
de qualquer das marcas.

## Base da análise

- Cópia de leitura da geração 3146, guardada em 27 de dezembro às 00h21m57s UTC.
  A última recolha geral foi a execução 10271. A pesquisa da companhia 10272 terminou
  às 00h19m27s UTC. As métricas da recolha referem-se a esse instante. A simulação do
  site usa a hora da cópia. Ambas usam os dias civis de Lisboa para decidir se uma
  partida já chegou.
- A cópia tinha 382 rotas, 227 ativas, 155 em pausa e 161 destinos. O calendário escolhe
  uma combinação por data de partida e por rota. Contar essas combinações não mede
  lugares disponíveis, reservas, procura ou o conjunto de todos os voos operados.
- A comparação de código partiu da revisão visual e das mudanças já existentes para
  fotografias e consultas agrupadas, integradas localmente em `88e98aa`. As decisões
  [D84 a D112](../../DECISIONS.md#d84-response-coverage-expiry-and-the-collection-budget-2026-12-27)
  registam as alterações. A experiência separada de mudar o critério de expiração
  com base apenas no Kayak ficou fora deste trabalho.
- A base de trabalho antiga, o conteúdo da conta, as definições de publicação, a base
  remota e o site em produção ficaram intactos. As exportações de teste usaram uma
  cópia em memória e `new_links=False`. Não foram criadas ligações de afiliado.

### Cobertura por partida

| Partida | Rotas ativas | Com datas recentes | Combinações no calendário |
|---|---:|---:|---:|
| Lisboa | 92 | 70 | 1 523 |
| Porto | 90 | 61 | 1 800 |
| Faro | 23 | 19 | 417 |
| Madeira | 17 | 8 | 154 |
| Ponta Delgada | 3 | 1 | 1 |
| Terceira | 2 | 0 | 0 |
| **Total** | **227** | **159** | **3 895** |

Só uma das 3 895 combinações partia dos Açores. É a lacuna mais importante de cobertura.
A [saída da Ryanair dos Açores](https://corporate.ryanair.com/novidades/ryanair-vai-encerrar-todos-os-voos-para-os-acores-a-partir-de-marco-de-2026-devido-a-taxas-aeroportuarias-elevadas-e-a-inacao-do-governo/)
ajuda a explicar por que motivo melhorar a rotação desta companhia não resolve o
problema. Quando faltam dados, a página explica a limitação e oferece uma pesquisa nas
companhias. Uma ausência de observações não significa que não existam voos.

### O que mudou ao longo do mesmo dia

Repetimos a exportação com a cópia de segurança diária de 28 de dezembro. A última
execução concluída no ficheiro era a 10414, **27 de dezembro às 23h49m51s UTC**.
A base continha 402 127 observações. As duas horas são referências das cópias.
A contagem por partida usa os dados disponíveis em cada uma, com o mesmo código
de análise e as mesmas regras de calendário.

| Partida | Rotas com datas às 00h21 | Rotas com datas às 23h49 | Viagens às 00h21 | Viagens às 23h49 |
|---|---:|---:|---:|---:|
| Lisboa | 70 | 74 | 1 523 | 1 589 |
| Porto | 61 | 63 | 1 800 | 1 786 |
| Faro | 19 | 19 | 417 | 421 |
| Madeira | 8 | 9 | 154 | 155 |
| Ponta Delgada | 1 | 1 | 1 | 1 |
| Terceira | 0 | 0 | 0 | 0 |
| **Total** | **159** | **166** | **3 895** | **3 952** |

Na segunda amostra havia 29 preços baixos e continuava a não haver promoções
ativas. Só Porto–Valência se manteve entre as cinco descidas. Entraram Faro–Cracóvia,
Faro–Memmingen, Porto–Budapeste e Porto–Toulouse. Das 3 952 combinações, 3 447
tinham ligação direta à companhia, 13 uma pesquisa do parceiro já existente e 492
nenhuma ligação individual. O aumento entre cópias resulta da mudança dos dados
observados durante o dia. **Não mede o efeito de pôr esta versão em produção.**

Em ambos os casos, a cópia é aberta em memória. Os sinais de resposta por pedido
que a nova versão começa a guardar ainda não existiam nas recolhas antigas.
Essas respostas foram ensaiadas à parte. As simulações com dados novos e as
consultas diretas ficam fora das contagens da tabela.

## Fontes e cobertura

| Origem dos dados | Registos distintos retidos | Uso |
|---|---:|---|
| Ryanair | 337 964 | Calendário, preços baixos, descidas e candidatas com ligação direta |
| Travelpayouts / Aviasales | 41 892 | Pesquisas anteriores de viajantes, candidatas e ligações de parceiro |
| Google Flights | 4 660 | Comparação de viagens específicas |
| Kayak | 4 679 | Comparação de viagens específicas |

Os totais refletem os registos guardados após eliminar repetições. As políticas de
retenção e a frequência de consulta diferem. Não representam quotas de mercado.
Nos 30 dias da análise houve 1 439 recolhas da Ryanair com sucesso e 1 439 recolhas
gerais, das quais cinco parciais. Das 53 ofertas aprovadas detetadas nesse período,
50 vieram da companhia e três do parceiro. Várias ofertas podem pertencer à mesma
promoção. Esta concentração torna a diversificação importante.

### O que mudou na recolha

1. **Travelpayouts.** A [API de dados da Aviasales](https://support.travelpayouts.com/hc/en-us/articles/203956163-Aviasales-Data-API)
   disponibiliza uma [cache de pesquisas](https://support.travelpayouts.com/hc/en-us/articles/41495676976146-How-fresh-is-Aviasales-Data-API-data-and-how-long-can-I-cache-it).
   Só 567 das 41 892 observações da fonte tinham a hora exata guardada. Quando só há
   um dia, a aprovação automática usa o início do dia UTC para calcular a idade máxima.
   O enriquecimento por GraphQL confere o bilhete, os aeroportos, as datas, o tipo de
   viagem e o preço antes de associar bagagem, agência ou hora. Uma divergência deixa o
   campo por confirmar. A lista de ofertas especiais exige também a mesma companhia.
2. **Mais meses.** A passagem diária mantém as 80 rotas prioritárias por procura e
   acrescenta até 60 com preços encontrados em pelo menos sete dos 30 dias anteriores
   nos primeiros três meses. Uma rota não ganha prioridade por já ter sido pesquisada nos
   meses distantes. Na cópia entram mais 58 rotas nos meses 4 a 6. A passagem alargada
   passa de 921 a 1 095 pedidos. A normal mantém 669. Com 47 normais e uma alargada,
   o aumento teórico diário é de cerca de 0,54%, sem contar repetições por falha.
   O cliente mantém o limite de 550 pedidos por minuto, abaixo do
   [limite do fornecedor](https://support.travelpayouts.com/hc/en-us/articles/4402565416594-API-rate-limits).
3. **Ryanair.** Retirar do plano pares vistos apenas com escala em pelo menos um
   sentido reduz os grupos mensais de 30 para 18. Com o mesmo orçamento de 90 tarefas
   cabem cinco meses em vez de três nesta cópia. O limite de 20 pedidos por execução
   inclui a paginação. As promoções há mais tempo sem confirmação têm prioridade.
   Uma resposta incompleta não retira preços como se fosse uma resposta vazia.
   O cliente identifica o projeto, faz um pedido de cada vez e interrompe a fonte
   à primeira barreira, resposta 403 ou 429. É um ponto de acesso da companhia sem
   garantia de continuidade. Dois pedidos de controlo do mesmo grupo com saída de Lisboa
   devolveram 89 combinações elegíveis em março e 81 em abril de 2027, em seis dos sete
   aeroportos pedidos. Estes resultados não entraram no histórico nem na publicação.
4. **Comparadores.** Nos 28 lotes importados na janela de 14 dias, o Kayak devolveu
   opções em 283 de 283 pesquisas e o Google Flights em 3 de 283. O registo passou a
   mostrar os totais por motor e a assinalar séries sem qualquer opção utilizável.
   Um resultado do comparador nunca substitui o preço da fonte. Para retirar uma
   promoção por contradição continua a aplicar-se a regra dos dois motores, com os
   mesmos aeroportos e os limites de D65. A proteção por essa via é fraca enquanto
   faltar o segundo motor. O prazo de confirmação da própria fonte continua a aplicar-se.
5. **Ilhas.** Foram verificadas 53 ligações oficiais para 45 pares domésticos, contando
   também rotas em pausa. São 30 da [Azores Airlines](https://flights.azoresairlines.pt/pt/voos-de-terceira-para-ponta-delgada),
   22 da [TAP](https://www.flytap.com/pt_pt/voos-de-terceira-para-lisboa) e uma da
   [Binter](https://www.bintercanarias.com/pt/voos-baratos/fnc/pxo). São atalhos para
   uma pesquisa sem comissão. Os preços «desde» dessas páginas ficam fora da base de
   preços. O passo seguinte para os Açores é obter acesso a tarifas com datas,
   aeroportos, escalas, bagagem, atualização e autorização de reutilização. Ver as
   condições da [SATA](https://www.azoresairlines.pt/pt-pt/termos) e da
   [TAP](https://www.flytap.com/pt-gb/info-legal/termos-e-condicoes).

Não foi contratado um fornecedor pago. A API de pesquisa em tempo real da Aviasales
tem [requisitos de acesso](https://support.travelpayouts.com/hc/en-us/articles/210995808-How-to-get-access-to-the-Aviasales-Search-API)
e [regras para pesquisas iniciadas pelo utilizador](https://support.travelpayouts.com/hc/en-us/articles/41496170026258-Aviasales-Flights-Search-API-usage-rules-user-action-displaying-results-and-mixing-results).
Também convém distinguir [preços indicativos](https://developers.skyscanner.net/docs/flights-indicative-prices/overview)
de [pesquisas de voos com datas](https://developers.skyscanner.net/docs/flights-live-prices/overview)
ao avaliar outro fornecedor.

**Verificação da seleção de rotas.** Ao aplicar o critério adicional aos 30 dias
anteriores a 13 de dezembro, 47 das 58 rotas selecionadas devolveram preços nos meses 2
ou 3 durante a quinzena seguinte, face a 40 das outras 89. Entre as 80 rotas que já
tinham pesquisa distante, as 63 que passavam o mesmo teste explicaram 375 dos 406
pares de rota e dia com preços nos meses 4 a 6. Este ensaio ajuda a escolher onde
procurar. Só as próximas recolhas poderão medir o acréscimo real nos meses distantes.

### Quando a ausência de pesquisas esconde voos

Uma rota fica em pausa após 30 dias sem preços. A rotação da Ryanair partia da lista
de rotas ativas. Se os utilizadores do parceiro não procurassem a viagem, a recolha
podia deixar de perguntar à companhia. Foi o que motivou a verificação de ligações
como [Faro–Manchester](https://www.ryanair.com/pt/pt/flights/voos-de-faro-para-manchester)
e [Faro–Liverpool](https://www.ryanair.com/pt/pt/flights/voos-de-faro-para-liverpool).
O catálogo e as páginas de destino serviram para escolher o que consultar.
Só contámos idas e voltas devolvidas pela própria companhia, em euros, dentro das
regras da rota, com o mesmo aeroporto na chegada e na partida de regresso.

Entre as 07h08 e as 07h11 UTC de 27 de dezembro, sete consultas em grupo para
março e abril de 2027 revelaram as seguintes oportunidades adicionais.

| Partida | Rotas em pausa com resposta | Combinações distintas | Exemplos por aeroporto de chegada |
|---|---:|---:|---|
| Faro | 20 | 329 | Manchester 49, Madrid 30, East Midlands 30, Leeds Bradford 22 |
| Porto | 3 | 44 | Birmingham 17, Tours 17, Carcassonne 10 |
| **Total** | **23** | **373** | Uma data de partida por combinação nestas respostas |

A [configuração](../../config.yaml) guarda os códigos verificados e a data do
controlo. Durante 90 dias uma rota pode ocupar uma vaga num grupo que já consulta
a mesma partida e a mesma duração de estadia. Respeitam-se as exclusões e a
correspondência da cidade com o aeroporto. Por exemplo, a referência para
Nottingham é East Midlands (EMA) e para Düsseldorf é Weeze (NRN). A rotação
passa de 115 para 138 pares em **18 grupos**, com os mesmos cinco meses. O limite
de 20 pedidos mantém-se. Uma resposta maior pode exigir paginação.

A rota só regressa quando chega uma nova tarifa elegível e recente. Reproduzir as
respostas de controlo numa cópia em memória confirmou as 373 combinações até à
exportação, todas com ligação direta, aeroporto identificado e indicação de
transporte. Isto valida o percurso dos dados. A disponibilidade pode mudar antes da
próxima recolha. O ensaio foi separado da cópia da meia-noite e da publicação.

Se as 23 rotas voltassem em simultâneo, a consulta normal da Aviasales subiria
inicialmente de 669 para 738 pedidos e a alargada de 1 095 para 1 170, antes
da verificação nacional descrita abaixo. Quando a
companhia tem tarifas há pouco tempo e a cache não devolveu nenhuma em 30 dias,
há uma pausa máxima de seis horas entre verificações completas da cache. Na
simulação em que as consultas em falta responderam sem preços, ficaram 621 pedidos
na passagem seguinte. Abrir uma promoção, receber um preço, falhar uma consulta
ou entrar num mês novo interrompe a pausa. A passagem diária inclui todas as rotas
ativas. Esta regra não atrasa as verificações da companhia.

### Ligar as ilhas à pesquisa diária

No dia 28 de dezembro, às 09h09 UTC, consultámos em separado as **20 rotas
do catálogo com partida de Ponta Delgada ou da Terceira**, incluindo 15 em pausa.
Foram 60 consultas à cache da Aviasales para janeiro, fevereiro e março de 2027,
com mercado português e preços em euros. Chegaram dez registos. Sete respeitavam
as durações pedidas, cinco em rotas já ativas e dois em rotas em pausa.

Uma segunda consulta a cada uma das duas rotas permitiu verificar os aeroportos,
as escalas e a data da pesquisa. O voo Ponta Delgada–Flores, de 10 a 14 de janeiro,
tinha sido visto a 22 de dezembro, há demasiado tempo. A ida e volta entre Ponta
Delgada e Terceira, de 3 a 5 de janeiro, tinha uma pesquisa de dia 25, no limite
de idade admitido no instante do teste. Nenhuma das duas respostas foi publicada
ou gravada no histórico. Uma pesquisa na cache não confirma disponibilidade na
companhia.

A passagem diária passa a incluir as rotas nacionais em pausa, depois das rotas
ativas, dentro de um limite de 20 e com rotação se houver mais. Usa os três meses
normais do plano. No dia do ensaio seriam dezembro a fevereiro. As consultas de
março serviram apenas para a análise. A recuperação exige uma resposta nova, com
aeroportos, datas, moeda, escalas e atualidade compatíveis. Cada opção é verificada
individualmente. Uma resposta com uma viagem para a ilha certa e outra para a ilha
errada não pode introduzir as duas.

Em ambas as cópias eram 18 rotas nacionais elegíveis, nove de Ponta Delgada, seis
da Terceira, duas de Lisboa e uma do Porto. Acrescentam 54 pedidos à passagem
diária. Com os meses distantes e a recuperação nacional, a passagem alargada
passa de 921 para **1 149 pedidos**. As outras 47 mantêm-se em 669 cada, cerca
de 0,7% mais pedidos por dia no conjunto. O cenário das 23 reativações simultâneas
acima chegaria a 1 224 pedidos na passagem alargada. O volume futuro depende das
respostas, das novas rotas ativas, das promoções e das falhas.

### Do preço da Aviasales à pesquisa

Das 379 datas da Aviasales na primeira amostra, sete já tinham uma ligação de parceiro guardada e 371
tinham uma pesquisa compatível por converter. Para Porto–Nantes, com partida a 13 de
fevereiro, o registo 475847 indicava 55 € e a pesquisa dizia 54 €. O calendário
conserva o valor da observação, sem botão associado à pesquisa divergente.

O conversor verifica cidade, datas, um passageiro, mercado, moeda, dia de pesquisa
e montante. O site reutiliza os endereços emitidos pela
[API de ligações da Travelpayouts](https://support.travelpayouts.com/hc/en-us/articles/25289759198226-API-for-Travelpayouts-partner-links).
Depois dos descontos e dos destinos, pode pedir até 50 ligações novas por recolha
dentro do limite comum de 300. A auditoria não pediu conversões comerciais.
Uma pesquisa pode apresentar outro aeroporto ou preço. O aviso de comissão muda
com o vendedor. Sem ligação válida, o formulário pede ao leitor que escolha as
datas e só carrega o serviço externo após um clique. Na segunda amostra eram 505
viagens do parceiro. Treze já tinham ligação, 491 eram elegíveis para conversão e
uma continuava sem correspondência exata.

## Em que condições baixou o preço?

Um voo pode ficar mais barato do que estava ontem e continuar caro para esse destino.
Por isso o site responde a quatro perguntas, com critérios diferentes.

| Pergunta | Como é apurada |
|---|---|
| Quanto custa sair nesse dia? | O calendário conserva a opção elegível mais barata por dia de partida, com a data de regresso que corresponde ao preço. |
| O voo exato baixou? | A mesma tarifa de ida e volta reapareceu pelo menos 10% e 5 € abaixo do menor valor dos sete dias completos de referência. |
| É barato para este destino? | Um preço baixo fica pelo menos 15% abaixo da mediana dos mínimos diários da rota, ano e mês da partida. Requer sete dias válidos para a amostra, cada um com pelo menos duas datas de partida diferentes. |
| É uma promoção a divulgar? | A candidatura exige uma poupança de pelo menos 30% e 15 €, dez dias de amostra com nove dias entre extremos e novo mínimo pelo menos 5% abaixo do mínimo anterior. Continua sujeita a revisão. |

Neste quadro, os dias de amostra incluem fins de semana. Contam-se dias distintos em
que houve dados suficientes, segundo as [regras do detetor](../../config.yaml).
O histórico abrange até 90 dias. O cálculo do habitual afasta preços de última hora
encontrados a menos de sete dias da partida. A data a que o viajante ou a companhia
viram o preço é diferente da data em que o nosso sistema o leu.

### As descidas que passam o teste

O [comparador](../../src/escapadinha/price_drops.py) exige uma opção direta da companhia,
os mesmos aeroportos, datas, horas, identificador de voo, moeda e bagagem. Só a tarifa
básica da Ryanair reúne neste momento os elementos necessários. Compara o período de
hoje e ontem, em UTC, com os sete dias completos imediatamente anteriores. São precisos
três dias distintos de referência. Várias consultas no mesmo dia contam uma vez.
Para formar a amostra, as observações independentes têm de cobrir três dias de
descoberta e três dias de recolha dentro do intervalo. Uma cotação antiga que volta
a ser confirmada pode baixar o mínimo, mas não basta para criar histórico.
O gráfico no site usa as datas efetivamente comprovadas e deixa os restantes dias
em branco. Nas cinco descidas, 32 dos 35 dias têm um registo verificável.

A última observação tem de ter menos de seis horas ou estar no limite. O valor tem de
ser, no máximo, o habitual calculado com histórico suficiente. Se o mesmo voo já tiver
aparecido ainda mais barato hoje ou ontem, a subida seguinte não é destacada como
descida. Este filtro retirou, por exemplo, um resultado de Lisboa para Barcelona.
Calculamos em cêntimos e arredondamos a percentagem para baixo.

**Registos históricos da amostra das 00h21 UTC.** São valores por passageiro para
ida e volta, com partida em 2027, sem bagagem adicional. Não asseguram disponibilidade
no momento da leitura.

| Aeroportos | Ida e volta | Mínimo anterior | Preço observado | Descida | Dias anteriores | Observações na base, anterior → atual |
|---|---|---:|---:|---:|---:|---|
| Porto → Valência (VLC) | 23–26 fev | 44,24 € | 34,98 € | 20% | 7 | 455544 → 467389 |
| Porto → Londres Stansted (STN) | 11–13 jan | 54,98 € | 44,98 € | 18% | 4 | 453896 → 477602 |
| Lisboa → Alicante (ALC) | 15–23 jan | 38,98 € | 32,98 € | 15% | 7 | 456266 → 475113 |
| Porto → Málaga (AGP) | 22–28 jan | 42,98 € | 36,98 € | 13% | 7 | 459658 → 475753 |
| Lisboa → Edimburgo (EDI) | 31 jan–2 fev | 83,98 € | 73,98 € | 11% | 7 | 459625 → 474743 |

Uma primeira experiência aceitava dois dias anteriores e dispensava o limite do
habitual. Deu 73 combinações em 43 rotas, mas só oito estavam no habitual ou abaixo.
Ao pedir três dias, 12% e 8 €, apenas uma das 27 passava esse último teste.
Subir a percentagem por si só não resolveu a seleção. A regra aplicada conserva as duas
comparações e volta a verificar a atualidade de cada resultado.

### Quanto tempo durou o valor observado?

Reproduzi a primeira deteção de cada descida por combinação de voo entre 13 e 26 de
dezembro. O filtro das subidas retirou três casos em 343. Confirmei os **340 sinais
restantes em 91 rotas** nas respostas originais da companhia. Os 673 ficheiros
comprimidos permitem distinguir um voo em falta numa resposta válida de um aeroporto
que ainda não foi consultado. Os números medem sinais da reconstrução, sem estimar
visualizações por leitores ou lugares disponíveis.

A tabela usa a primeira resposta para o mesmo aeroporto e mês em cada intervalo.
O mesmo sinal pode constar de várias linhas. Cada linha soma 340.

| Horas após a deteção | Igual ou inferior | Mais alto | Voo ausente na resposta | Sem resposta nesse âmbito | Janela incompleta | Partida demasiado próxima |
|---|---:|---:|---:|---:|---:|---:|
| 2 a 5 | 34 | 5 | 1 | 299 | 1 | 0 |
| 6 a 9 | 30 | 9 | 1 | 298 | 2 | 0 |
| 24 a 27 | 12 | 11 | 6 | 289 | 22 | 0 |
| Até 18 | 167 | 104 | 34 | 20 | 15 | 0 |
| 24 a 42 | 103 | 150 | 53 | 0 | 33 | 1 |

A rotação era mais lenta durante grande parte da quinzena. Não há evidência suficiente
para atribuir uma taxa de sobrevivência às 24 horas exatas. No intervalo mais largo
de 24 a 42 horas, 150 respostas já traziam um preço superior e 53 omitiram o voo.
Uma omissão pode refletir a seleção de resultados do fornecedor. Não demonstra que o
voo esgotou. É por isso que a data e hora, o acesso à companhia e a confirmação antes
de divulgar importam tanto como a percentagem.

### Quanto tempo até voltar a perguntar?

Depois das promoções abertas, a rotação pode antecipar grupos que contenham uma
descida apresentada no último site concluído. A observação tem de ter entre
90 minutos e seis horas e não pode ter sido substituída, retirada ou alvo de
uma verificação falhada. Há um limite de um quinto das vagas restantes. Um grupo
recém-consultado só pode ser saltado se todos os seus aeroportos tiverem resposta.
Um pedido incompleto por falta de páginas é retomado na passagem seguinte, salvo se
um único grupo esgotar o orçamento.

| Primeira nova consulta da rota | Rotação simples | Com prioridade |
|---|---:|---:|
| Lisboa–Edimburgo | 60 min | 30 min |
| Lisboa–Alicante | 90 min | 30 min |
| Porto–Valência | 90 min | 60 min |
| Porto–Londres | 120 min | 60 min |
| Porto–Málaga | 120 min | 60 min |

A mediana desceu de **90 para 60 minutos na simulação**. Em duas horas, ambos os
planos cobriram 80 grupos mensais diferentes com 80 pedidos. Completaram os 90 em
150 minutos. Usámos o ponto de partida guardado, sem promoções abertas, com o
mesmo conjunto de rotas e sem novas publicações. Assumimos uma recolha de meia em
meia hora e uma página por pedido, sempre com sucesso. Estes tempos medem quando
se tenta verificar a tarifa. Só uma nova resposta pode dizer se o preço se manteve.

Repetimos a simulação às 23h49 UTC. Porto–Toulouse e Porto–Valência mantiveram
a primeira consulta aos 30 minutos. Porto–Budapeste passou de 60 para 30,
Faro–Memmingen de 90 para 30 e Faro–Cracóvia de 90 para 60 minutos. A mediana
passou de 60 para 30 minutos. Os 80 pedidos em duas horas e os 150 minutos até
completar a rotação mantiveram-se. O benefício é maior quando a rotação normal
ainda está longe de chegar à viagem em causa.

### Promoções, expiração e qualidade dos dados

- A deteção usa a resposta mais recente por origem, destino ou aeroporto e mês. Uma
  resposta válida vazia substitui a anterior. Um erro de rede, uma tarifa ilegível
  ou um bloqueio não constituem prova de retirada. Há um limite de seis horas sem
  confirmação para manter uma promoção ativa, inclusive numa exportação isolada.
  Fica registada a hora da última verificação real. Se a promoção terminou por
  falta de confirmação, uma resposta nova para o mesmo produto com preço igual
  ou inferior pode voltar a ser candidata. Passa por todos os critérios de novo.
  Uma subida real continua sujeita à regra que impede repetir a mesma promoção.
- Uma nova verificação compara a mesma fonte, companhia, aeroporto, escalas conhecidas
  e condições de bagagem. A tolerância de 5% para pequenas variações só se aplica se
  os critérios de promoção continuarem satisfeitos. A verificação inclui promoções
  já publicadas. Uma publicação antiga não garante disponibilidade atual.
- Foram excluídas partidas no próprio dia em Lisboa e datas anteriores. Na amostra
  de seis horas havia 13 registos com partida passada e 71 no próprio dia entre
  6 300 observações. Estes eram registos recebidos, sem prova de exposição ao público.
- A validação rejeita montantes não positivos, infinitos ou booleanos, moedas
  diferentes do euro, aeroportos, trajetos ou meses trocados e ligações com datas
  incompatíveis. A deduplicação conserva separadas as tarifas com condições
  diferentes. Em 978 tarifas da cache admitidas no último lote, 978 encontraram o
  registo certo. A correspondência entre recolha e revisão online tem testes comuns.
- A aprovação automática da companhia exige também sete dias independentes de
  histórico no mesmo par de aeroportos e mês, com variedade de datas e antecedência.
  Das 53 aprovações em 30 dias, 50 eram da companhia. Cinco destas teriam precisado
  de revisão humana por esta regra, quatro Lisboa–Funchal e uma Porto–Milão.
  As viagens continuam elegíveis para o calendário.
- O simulador de promoções perdia as observações da companhia que só apareciam na
  segunda fase do ciclo. A simulação revista inclui ambas as fases e separa as
  comparações externas. Acompanha também cada viagem depois de sair e deixa-a voltar
  pelas regras do sistema real. Em 672 ciclos de 14 dias surgiram 29 candidaturas em
  19 rotas, das quais 22 continuavam abaixo dos limites de preço face ao histórico
  posterior. Em 23 casos a verificação teria expirado nas primeiras 24 horas,
  incluindo tempos de espera esgotados. Os dois resultados podem coincidir. Sete
  candidaturas repetem as datas de outra dos sete dias anteriores.
  Uma versão intermédia contava 30. A revisão independente mostrou que a viagem a mais,
  Porto–Gdansk, nunca tinha deixado de ser confirmada, e o simulador foi corrigido.
  Esta reconstrução por primeira e última observação é aproximada. A série anterior
  perdeu dados e não serve de controlo para alegar ganhos em produção. O simulador
  não reproduz rejeições humanas, publicações, a consulta da bagagem, a reavaliação da
  fila nem as retiradas pela sonda.

### A prova por trás de cada valor

A mesma combinação de datas e preço podia corresponder a ofertas com horas ou
bagagem diferentes. A versão 23 da base de dados guarda o identificador da
observação usada na verificação. Site, imagem e legenda usam a mesma oferta, mesmo
quando a bagagem é desconhecida. As verificações antigas ficam sem identificador
quando já não é possível determinar qual foi a observação. Não há atribuição retroativa.

Das 60 datas expiradas, 20 tinham um preço no motivo de expiração sem prova
compatível, distribuídas por 15 páginas. No registo 508, um bilhete da Transavia
com chegada a Bruxelas (BRU) tinha sido associado a 232 € da Ryanair para Charleroi
(CRL). A exportação passa a dizer que não conseguimos confirmar a tarifa. O preço
original, os dados internos da decisão e as outras datas permanecem disponíveis
para auditoria.

Nos arquivos do Porto para Colónia e Cracóvia, o preço que causara a expiração
fazia destacar outra data mais cara. Em Barcelona alterava um desempate. A capa
passa a respeitar o preço apresentado e a data mais antiga em caso de igualdade.
Uma tarifa ativa que tenha mudado sem prova compatível perde a ligação de reserva
até ser novamente confirmada.

Na confrontação com os valores de origem havia ainda 17 diferenças de um cêntimo
em médias e medianas que caíam entre dois cêntimos. A apresentação em português e
o ficheiro de dados passam a arredondar uma vez, em cêntimos. As tarifas recebidas
e as regras de decisão não mudaram. A exportação repetida passou a validação de
todos os esquemas e o teste de rastreabilidade sem divergências.

A exportação conserva a versão 1 do contrato com campos opcionais. Cada lado de uma
descida aponta para a observação que o suporta. O aviso de página antiga usa a hora
da última recolha geral concluída e o limite da configuração. A hora entra no cálculo
que decide se é preciso reconstruir o site, mesmo quando os preços se mantêm.
Continua a aplicar-se o intervalo mínimo de duas horas entre reconstruções motivadas
apenas pelos dados do site. Alterar o valor, as condições ou a disponibilidade de uma
promoção ativa desencadeia uma atualização imediata. O aviso de antiguidade e as
horas relativas atualizam-se no navegador, mesmo com o separador aberto.

Os dados brutos e os preços utilizáveis passaram a ter regras explícitas de
separação. Para aceitar uma primeira observação ou uma nova confirmação, a
execução tem de ter terminado com sucesso ou com êxito parcial. Uma execução
interrompida ou falhada não cria histórico, não baixa o mínimo, não prolonga
a validade de um preço e não invalida a promoção. Numa execução parcial conta
a resposta do mês e do par de aeroportos ou cidades em causa. O mesmo critério
aplica-se às revalidações, à comparação de fontes e à análise histórica.

Uma verificação adicional leu os preços no HTML real, incluindo os atributos e o
JSON-LD. Encontrou 31 linhas em que o texto da data se podia juntar ao do preço
do gráfico e quatro avisos em que a referência habitual ficava associada à
observação da subida. As linhas passam a identificar o preço e a hora em voz
alta. Cada observação justifica apenas a subida. A referência habitual aponta
para a promoção. Se os valores de uma justificação antiga não correspondem aos
dois registos, o site apresenta a razão geral e conserva o original para revisão.
O segundo ensaio associou as **20 199 menções a preços** em 524 páginas aos
respetivos dados, sem divergências.

### Quando a fonte falha

Uma fonte em silêncio não diz nada sobre os preços. A recolha tem agora um limite
comum de 12 minutos e para ao fim de 16 pedidos seguidos sem resposta, ou à primeira
recusa (403 ou 429). O que ficou por perguntar conta como falta de informação. As
promoções abertas são verificadas primeiro e as restantes combinações rodam, a
começar pelas que esperam há mais tempo. Num ensaio com 30 combinações e três
passagens interrompidas, as combinações com resposta passaram de 12 para 30.

Se faltar mais de um décimo das respostas, ou se a fonte recusar um pedido, a
execução fica marcada como degradada. Continua a retirar preços fora de prazo e a
mostrar os que têm prova da companhia. Adia aprovações, ligações novas e publicações.
Uma recusa suspende a fonte também para as verificações de preço ao vivo.

A consulta da bagagem tinha regras próprias. Perante uma recusa esperava e repetia
até três vezes, sem limite de tempo. Usa agora as mesmas regras da recolha de preços,
com três minutos no máximo. Nas 3 189 execuções guardadas destes passos não houve
qualquer recusa, e a mais longa demorou 61 segundos. A mensagem ao revisor passou a
indicar a hora a partir da qual vale a pena tentar de novo, igual na página de revisão
e na linha de comandos. Um tempo de espera superior a uma semana é tratado como erro da
fonte, para um valor absurdo não deixar o site dias sem preços. A verificação antes de
aprovar faz um só pedido, sem gastar o tempo reservado à construção do site.

**E se outra companhia aparecer nas mesmas datas depois do silêncio?** Fica à espera
dos sete dias normais. Medimos a alternativa antes de decidir. Em 60 dias houve 15
candidaturas vindas da cache em 2 868 ciclos. Simulámos silêncios de 7, 12 e 24 horas
logo a seguir a cada uma, 45 ensaios ao todo.

| Silêncio simulado | Voltou a mesma tarifa | Entrou outra companhia |
|---|---:|---:|
| 7 horas | 13 de 15 | 0 |
| 12 horas | 11 de 15 | 0 |
| 24 horas | 9 de 15 | 0 |

Autorizar a troca não mudou nenhum resultado, por isso a regra ficou de fora. Quando
a fonte responde e o primeiro voo já não consta, a troca por outra companhia continua
a ser possível. São cenários simulados sobre dados reais. No histórico guardado,
entre 12 de outubro e 27 de dezembro, nenhuma recolha geral falhou por completo.

## Site, conteúdos e Instagram

### Chegar à viagem certa

A página inicial dá prioridade à pesquisa, às descidas que têm histórico e a viagens de
fim de semana. Na ausência de sinais desse tipo, identifica as opções do calendário
pelo que são. Cada destaque pode levar à combinação de datas que gerou o preço.
No telemóvel, os campos de partida, destino e mês ficam à mão. No seletor de destino
pode escrever-se, por exemplo, «Alicante» ou «ALC». A lista só mostra meses com dados.

- **Explorar** mantém uma vista para os preços baixos e acrescenta outra para todas as
  combinações do calendário. Aceita limites de preço e noites, primeira ida e último
  regresso, voos diretos, pontes, férias escolares e fim de semana. Os filtros ficam
  na ligação partilhável. Se não existir um preço baixo nas datas escolhidas, a outra
  vista permite ver o que resta. Se uma combinação desaparecer, a página avisa.
- **Sair à sexta** pede partida à sexta a partir das 17h e partida de regresso ao
  domingo a partir das 16h, com duas noites. Só usa as duas horas locais da companhia.
  Não se calculam horas de chegada nem se promete que será possível ir sem tirar
  férias. Havia horários nas duas direções para 3 516 combinações. Dezasseis viagens,
  em oito rotas, cumpriam os horários. Porto–Bristol de 26 a 28 de fevereiro de 2027
  era um exemplo, com saídas às 18h50 e às 21h45.
- **Reservar** mostra quando o acesso é direto à companhia ou passa pelo parceiro.
  A ligação da companhia inclui aeroportos e as duas datas. O formulário de pesquisa
  externo só carrega quando o leitor o pede. Há recuperação se o carregamento falhar.
- **Alertas** permite acompanhar cada aeroporto ou o país inteiro. Na segunda
  amostra, os sete canais de promoções estavam vazios. As cinco descidas observadas
  surgiam no canal nacional e no da respetiva origem. São dez entradas ao todo.
  Nada foi enviado por correio eletrónico nem publicado nas redes sociais.

Uma ligação antiga para uma ida e volta que já desapareceram avisa o leitor e
retira os botões de reserva até à escolha de novas datas. Filtros inválidos ou
incompatíveis pedem correção antes de mostrar resultados. Nas pontes e férias sem
descontos há alternativas datadas retiradas do calendário. Em 109 páginas de rotas
sem cotação recente, havia pelo menos um outro aeroporto de partida para o mesmo
destino. É o leitor quem decide se compensa mudar a origem.

### Vale a pena mudar a semana?

Uma viagem pode continuar cara mesmo depois de uma descida. Também pode haver uma
boa alternativa sem qualquer descida histórica. O calendário procura ambas as
datas de uma ida e volta **exatamente sete dias antes ou depois**. Exige voos
diretos na mesma companhia, os mesmos aeroportos, as mesmas horas locais
de partida e a mesma bagagem conhecida. Mantém a duração e os dias da semana.
Só apresenta uma alternativa quando a diferença é de pelo menos 10% e cinco
euros por pessoa. Em caso de empate, dá preferência à partida mais distante no
futuro. O leitor escolhe se quer mudar de datas. Não se cria um alerta.

| Medida no calendário | 00h21 UTC | 23h49 UTC |
|---|---:|---:|
| Datas de partida com uma comparação válida | 947 | 884 |
| Rotas abrangidas | 107 | 107 |
| Alternativas distintas | 822 | 756 |
| Comparações entre meses diferentes | 126 | 106 |
| Diferença mediana no voo, por pessoa | 32,59 € | 31,73 € |

Os valores são comparações entre datas nos dois ficheiros. Uma mesma alternativa
pode ser proposta para duas semanas diferentes. Na segunda amostra, as diferenças
ficaram concentradas no Porto (426), Lisboa (308), Faro (117) e Madeira (33).
Sem horários confirmados nos dois sentidos, a ferramenta fica em silêncio.

**Exemplo da segunda amostra.** De Faro para Cracóvia, de 11 a 16 de janeiro de
2027, a ida e volta estava a 180,26 € (observação 491363). De 18 a 23 de janeiro
estava a 91,98 € (491359). Ambas tinham partidas locais às 14h00 e às 20h05,
cinco noites e as mesmas condições. O voo da semana seguinte custava menos
88,28 €. É preciso voltar a confirmar ambos os preços antes de reservar.

No ensaio do orçamento usámos, apenas como exemplo, **65 € e 85 € por noite**
para um quarto. Uma pessoa pagaria mais 100 € de alojamento na segunda semana.
O total da primeira ficaria 11,72 € abaixo do da segunda. Os valores do hotel
são dados de teste introduzidos no formulário. Não foram recolhidos num hotel.

O comparador usa cêntimos e distingue despesas por pessoa de despesas do grupo.
Se só uma opção incluir um transporte ou outro custo, pede o valor correspondente
antes de afirmar que há uma vantagem. Um zero explícito indica uma despesa
inexistente. Alterar manualmente a tarifa ou as noites retira a identificação
do voo. O navegador não grava estas contas nem as coloca no endereço.

### Alertas e pesquisas guardadas

Há dois tipos de alerta em formato Atom.
Um segue as promoções aprovadas e o outro as descidas observadas. É possível
subscrever todos os aeroportos ou só um dos seis. A página `/alertas/` explica
como usar os 14 endereços num leitor de notícias. Não pede correio eletrónico.
O artigo de cada descida identifica as duas observações comparadas. Se o
preço já passou ou mudou a referência, a ligação explica a mudança e permite
ver as datas atuais. Sem JavaScript, o aviso pede ao leitor que confira os
valores da mensagem com os da página.

No telemóvel, os filtros adicionais indicam quantas escolhas estão ativas.
É possível passar diretamente aos resultados e voltar aos filtros com o
teclado. Quando os dados do aeroporto pertencem a outra atualização do site,
a pesquisa mantém as opções e propõe atualizar. Um erro de rede permite
repetir a consulta. Em 15 ensaios com dados alterados, incompletos ou em
falta, foi possível recuperar os 57 destinos com partidas do Porto em
janeiro. Um endereço com filtros repetidos ou contraditórios continua a
pedir uma correção explícita.

### Do aeroporto ao alojamento

Havia 2 623 chegadas identificadas apenas por código. As 3 895 têm agora nome e
uma indicação de transporte ligada ao aeroporto concreto. São 104 aeroportos de
chegada e 767 combinações em que é assinalada a distância ao centro. Em 17 rotas
a escolha da data podia alterar o aeroporto. Por exemplo, para Paris, a ligação
muda entre [Beauvais](https://www.aerobus.fr/), Orly e Charles de Gaulle.
A nota de transporte também surge na página de destino.

O [catálogo de acessos](../../web/src/lib/airport-transport.json) tem 188 entradas
com uma fonte por aeroporto e abrange 159 dos 161 destinos. A consulta do histórico
revelou 43 aeroportos de chegada que faltavam na primeira versão. A revisão acrescentou
70 acessos, incluindo os nove aeroportos dos Açores. Na segunda amostra, as 3 952
combinações tinham nome e transporte para os 109 aeroportos observados. Em 765 delas
há um aviso sobre a distância ao centro. Seis códigos sem confirmação suficiente
(BLK, DSA, KIV, RYG, SXF e TXL) continuam sem indicação de transporte.

O catálogo inclui os dez acessos adicionais necessários para as
23 rotas verificadas à parte. Evita prometer frequências ou custos fixos.
Para quem aterra em Kerry, por exemplo, a [estação de Farranfore](https://kerryairport.ie/transport/)
fica a 1,4 km e o autocarro sai do terminal. Uma ligação local só aparece quando
coincidem o código e a cidade. A página não carrega horários de terceiros.

### Guias e dicas de viagem

Os índices permitem filtrar por destino, código do aeroporto, palavra, duração, tema
ou partida com voos, consoante a secção. Os artigos ligam a datas compatíveis com o
número de dias e a leituras relacionadas. O orçamento permite comparar duas opções
com despesas individuais e de grupo. O cálculo é local e não envia os valores a
ninguém. O leitor pode partilhar o endereço canónico ou imprimir uma versão sem
tarifas voláteis. Cada um dos 73 artigos públicos tem imagem própria para partilha.

Na primeira amostra, em 44 dos 64 roteiros há pelo menos uma partida com dois meses futuros completos
e histórico suficiente para comparar. A tabela distingue o mínimo habitual do mês
do preço de uma viagem concreta. O mês em curso, os meses passados e as amostras
insuficientes não entram nesta recomendação.

Foram desenvolvidos os cinco roteiros publicados mais curtos, de Roma, Paris,
Barcelona, Madeira e São Miguel. Têm agora decisões de chegada, percursos realistas,
alternativas e fontes. Exemplos de pormenores que alteram o plano de viagem incluem
o [calendário dos Museus Vaticanos](https://www.museivaticani.va/content/museivaticani/en/info/orari-musei-vaticani.html),
a [antecedência do autocarro de Beauvais](https://www.aerobus.fr/how-early-catch-bus-beauvais-airport)
e os percursos oficiais da [Lagoa do Fogo](https://trails.visitazores.com/pt-pt/trilhos-dos-acores/sao-miguel/lagoa-do-fogo)
e da [Lagoa das Furnas](https://trails.visitazores.com/pt-pt/trilhos-dos-acores/sao-miguel/lagoa-das-furnas).
A dica sobre como encontrar voos baratos inclui as ferramentas e as limitações do
próprio site. As datas de revisão humana dos textos existentes foram preservadas.

O comparador da mala pessoal distingue as três dimensões e o peso indicado.
As referências são a [Ryanair](https://help.ryanair.com/hc/pt/articles/12888036565521-Pol%C3%ADtica-de-bagagem-da-Ryanair),
a [easyJet](https://www.easyjet.com/pt/ajuda/bagagem/malas-de-cabine) e a
[TAP](https://www.flytap.com/pt-pt/informacoes/bagagem/bagagem-mao). O resultado
refere-se à peça que cabe debaixo do assento. Não altera a informação da tarifa.
O artigo explica ainda como preparar líquidos para o
[controlo de segurança em Lisboa](https://www.aeroportolisboa.pt/pt/lis/guia-do-passageiro/preparar-a-viagem/controlo-de-seguranca?language=pt-pt).
As dicas de transporte à partida cobrem Lisboa, Porto e Faro.

Há seis novos rascunhos com fontes. Os roteiros cobrem lacunas observadas no
calendário, com 74 partidas para Memmingen, 61 para Alicante, 36 para Catânia e 28
para Breslávia. As duas dicas ajudam a decidir se compensa uma escala com bilhetes
separados e a preparar uma partida do Terminal 2 de Lisboa. Os textos ficam fora do
site público, dos resultados de pesquisa, dos PDFs e dos carrosséis até passarem pela
[revisão editorial](../runbooks/rever-conteudo.md). O rascunho anterior sobre o Dubai
continua pendente.

O conjunto de leitura em A5 tem **64 roteiros e nove dicas**, com índice do PDF,
ligações, fontes, data da revisão e créditos. Inclui os artigos que já estavam
aprovados no repositório. A contagem não equivale a uma nova verificação factual de
todas as informações históricas. Antes de viajar convém consultar o operador, o
aeroporto e as páginas oficiais indicadas, em especial para condições de entrada,
tarifas e horários.

### Identidade e acessibilidade

Foi mantida a identidade Calçada. A [ilustração da capa](../design/costa.md) adapta-se
à largura e as [nove ilustrações das dicas](../design/ilustracoes-dicas.md) são
originais. A amostra de trabalho aplica as escolhas de fotografia já feitas para a
marca e inclui créditos para 156 destinos. Onde falta uma imagem segura, o cartão
mantém o nome e as informações. O recorte depende do identificador da fotografia.
Há uma variante de 360 × 450 para ecrãs pequenos, além da imagem de 720 × 900.

A capa só descarrega os caracteres em itálico usados no título. O texto longo usa
a fonte com o tamanho ótico ajustado à leitura, mantendo os pesos e os 398 caracteres.
Os elementos principais conservam alternativas sem JavaScript, como ligações para
todas as partidas, listagens de artigos e datas do calendário. Filtros interativos,
cálculos locais e o aviso que reaparece numa página antiga dependem de JavaScript.

A fotografia de destaque passou a ter uma variante horizontal de 720 × 360 para
ecrãs estreitos, com enquadramento escolhido em 49 fotografias. As 156 imagens
horizontais ocupam 6,96 MB, face a 15,37 MB nas versões verticais, menos 55% no
conjunto. O navegador escolhe uma só variante. Em três simulações móveis por
página, a mediana do tempo até mostrar o maior elemento visível passou de
2,55 s para 2,26 s no roteiro de Roma, de 2,25 s para 1,81 s em Lisboa–Paris e
de 1,95 s para 1,66 s no destino Londres. São medições locais com as mesmas
páginas e imagens. O tempo real depende do equipamento e da rede.

### Canais em pausa

O Instagram e o Telegram ficam de fora desta entrega. Os rascunhos, o estúdio local e a
página para a ligação do perfil estão guardados à parte, até haver decisão de publicar.
A entrega inclui só o que protege um envio futuro.

Uma promoção exige confirmação atual da tarifa. Nas legendas e nas imagens de promoções,
as condições da companhia distinguem-se das condições do parceiro. Foram retiradas
afirmações de urgência ou disponibilidade que as fontes não permitem fundamentar.
A conta, os agendamentos e a pausa de publicação mantêm-se inalterados.

Para as promoções com várias datas, a confirmação diz respeito à viagem em destaque.
Uma imagem com o preço anterior não autoriza um envio. A nova versão tem um endereço
próprio para se poder confirmar que chegou ao site. A fila guarda as referências das
tarifas da primeira tentativa. Se uma data desaparecer ou o preço mudar, a integração
do Instagram procura primeiro uma publicação anterior e recusa reutilizar a legenda
desatualizada. A história conserva a capa do carrossel ou fica por publicar quando a
tarifa muda. Estes ensaios usaram respostas simuladas dos canais.

Para avaliar utilidade no site, separar a entrada numa rota, a seleção de datas e a saída
para a reserva. Estes indicadores são propostas de avaliação. A auditoria não ativou
novos sistemas de rastreio nem produziu resultados de audiência.

## Verificação e decisões em aberto

Tudo o que se segue correu neste computador, em 28 de dezembro, sobre a segunda
amostra. Nada foi publicado, aprovado ou enviado.

| Verificação | Resultado |
|---|---|
| Testes do sistema em Python | 1 270 passaram |
| Testes do site e da revisão online | 739 passaram |
| Reconstrução do site com a amostra | 844 páginas |
| Preços apresentados face aos dados | 20 199 menções em 524 páginas, sem divergências |
| Ligações e referências face à base de dados | 3 485 externas, 42 131 internas e 4 280 referências, sem falhas |
| Navegação simulada, face à exportação | 14 191 comparações, sem divergências |

A navegação simulada percorreu todas as datas de 47 rotas, 60 pesquisas aleatórias
do explorador, ligações antigas, a mudança de dia com a página aberta e a página do
perfil. Comparou cada resultado com um cálculo feito à parte. As ligações externas
não foram abertas. Os preços podem ter mudado desde a recolha.

As quatro últimas linhas são de antes de a página do perfil ficar guardada à parte.
Os testes são da versão a integrar, já sem essa página.

Fica por fazer, e depende de uma decisão humana:

- **Acompanhar a primeira execução em produção.** Migra a base de dados para a versão 23.
  A cópia diária, feita antes da primeira execução de cada dia, permite voltar atrás.
- **Rever os seis rascunhos** antes de os publicar. O do Dubai continua à parte.
- **Biblioteca de imagens.** O Pillow 13.0.0 tem um alerta sem correção disponível, numa
  função de cálculo (`ImageMath`) que este projeto não usa. Rever quando sair uma versão.
- **Pausas entre clientes.** Uma recusa suspende a fonte só na base de dados que a
  registou. A página de revisão faz um pedido por toque e não conhece essa pausa.
