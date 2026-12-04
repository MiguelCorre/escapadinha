# Ligar a ligação de hotel ("Onde ficar")

Guia passo a passo para o Miguel (decisão D73). O site já tem o lugar da ligação: a página de
cada destino e as páginas das promoções ativas. A ligação só aparece depois de haver um programa
de hotéis ligado ao Projeto do site na Travelpayouts e de o `config.yaml` o nomear. Até lá,
`affiliate.programmes.hotels` é `null` e nada aparece.

A ligação não mostra preços. Abre a pesquisa de hotéis da marca para a cidade, com o aviso de
afiliado por baixo.

## 1. Aderir a um programa de hotéis na Travelpayouts

- [ ] Entra em https://app.travelpayouts.com e abre **Programs**.
- [ ] Procura um programa de hotéis que aceite o Projeto do site (pontonomada.pt) e tráfego de
      Portugal. Lê as regras do programa: tipos de tráfego permitidos e onde podes pôr os links.
- [ ] Pede a adesão **com o Projeto do site** (o mesmo dos voos, `affiliate.projects.website`).
      Espera pela aprovação, se o programa a exigir.

## 2. Encontrar a página de pesquisa da marca

- [ ] No site da marca, pesquisa hotéis numa cidade (por exemplo "Paris").
- [ ] Copia o endereço da página de resultados. Tem de ter o nome da cidade num parâmetro, por
      exemplo `https://marca.example/search?city=Paris`.
- [ ] Confirma que o endereço abre os mesmos resultados noutro separador e que funciona com
      outra cidade em inglês (por exemplo "New York", escrito `New+York`).

Se a marca só aceitar um código próprio por cidade (e não o nome), a pesquisa por nome não
serve: nesse caso só as cidades escritas à mão em `destinations` têm ligação.

## 3. Dizer ao Claude a marca e o endereço

- [ ] Envia: o nome da marca, o endereço do site e o endereço de pesquisa do passo 2.

O Claude muda três coisas num só PR:

```yaml
# config.yaml, em affiliate.programmes
hotels:
  brand: <nome da marca>
  url: https://<site da marca>
  search: https://<página de pesquisa>?<parâmetro>={city}
```

- `{city}` é substituído pelo nome da cidade em inglês (o que a descoberta de rotas guarda).
- `destinations: {PAR: https://…}` dá a uma cidade uma página própria da marca.
- O ficheiro `contract/site/v1/fixtures/affiliates.json` passa a ter a marca em
  `programmes.hotels` (um teste compara-o com o `config.yaml`).

## 4. Depois do merge

- [ ] A corrida completa seguinte cria as ligações pela API de links da Travelpayouts (nunca à
      mão), uma por destino, com o sub_id `destino-<slug>`. Gasta o orçamento de links da corrida
      (`site.max_new_links_per_build`), depois dos preços baixos: os cerca de 160 destinos podem
      precisar de mais de uma corrida.
- [ ] Abre a página de um destino (por exemplo `/destinos/paris/`) e uma promoção ativa:
      "Onde ficar" aparece com o botão "Ver hotéis em Paris na <marca>" e o aviso de afiliado.
- [ ] Clica uma vez e confirma, na Travelpayouts, que o clique aparece nas estatísticas do
      programa com o sub_id `destino-paris`.

## Desligar

Põe `hotels: null` no `config.yaml` (e no ficheiro de fixtures). A exportação seguinte esquece
as ligações guardadas e o bloco deixa de aparecer.
