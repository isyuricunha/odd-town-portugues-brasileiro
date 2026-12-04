# Briefing de Odd Town

Este documento registra o contexto do jogo para consulta durante a localização. As descrições de personagens e missões abaixo contêm alguns spoilers.

## Saint Sectaire

Odd Town é uma aventura narrativa em primeira pessoa do estúdio The Flying Baguette, publicada pela Hyperstrange. O carro do protagonista quebra em Saint Sectaire. Sem poder seguir viagem, ele aceita serviços para conseguir dinheiro e acaba envolvido em uma investigação que passa por desaparecimentos, corrupção e homicídio. O contraste entre as fachadas pitorescas e a conduta dos moradores sustenta o humor sombrio. [Página oficial no Steam](https://store.steampowered.com/app/2688780/Odd_Town/) · [Trailer da editora](https://www.youtube.com/watch?v=hq1pfgdV_xA)

A cidade pode ser explorada a pé. Trabalhos ocasionais, ferramentas, compras, comida e bebida convivem com a investigação. A cidade reage a ações do jogador. A polícia persegue o protagonista, que pode trocar de camiseta para despistar a perseguição. O contexto de cada instrução importa para distinguir ação disponível, condição, pista e consequência. [Anúncio da editora no Steam](https://store.steampowered.com/news/posts/?enddate=1780506678&feed=steam_community_announcements)

## Personagens e cenas identificáveis nos originais

- **Justine** aparece colocando cartazes de pessoas desaparecidas. Em outra cena, chama o protagonista para procurar pistas no banco de *Lover's Cliff* e cita Claude. Há também encontros no cemitério, no necrotério e nas imediações do bistrô de Pierre. Esses vínculos ajudam a separar os nomes mencionados da pessoa que fala. Evidência local: assets com a raiz `NPC-AI_Justine_` e os sufixos `Mission_Intro` e `Bench`.
- **Eliot** pede ajuda logo em sua apresentação. Entre os pontos de encontro indicados pelos objetivos estão Pavillon Street, as ruínas da igreja antiga e a região da cabine telefônica. Os cumprimentos *dude* e *bro* aparecem nas suas cenas. Evidência local: `NPC_AI_Story_Eliot_Intro`, `_Church`, `_Follow` e `_Cult`.
- **Huguette** tem encontros nas docas, na Place Bellevue e junto ao tribunal. Algumas falas se dirigem ao protagonista como *young man*; isso é evidência sobre o interlocutor naquele trecho. Evidência local: `NPC_AI_Story_Huguette_Intro`, `_Appart`, `_Follow` e `_River-Body`.
- **Pierre** se apresenta pelo nome e descreve o estabelecimento como seu *bistrot*. Ele usa expressões francesas nas saudações. Evidência local: `NPC-AI_Pierre`.
- **Michel e Lenny Fizzlebang** são citados em relatos sobre um culto ligado à elite local. Trate a fala de uma testemunha como a versão daquela personagem. Evidência local: `NPC-AI_Dead_Girl`. Os assets de fim de jogo separam cenas de desfechos diferentes, inclusive falas de Justine, Eliot e Huguette.

## Termos recorrentes e contexto de interface

As fontes combinam inglês com nomes e expressões francesas. Há nomes de ruas e praças, como Baguette Street, Morgue Street, Place Bellevue e Parking du Haut, além de referências a *boulangerie*, *bistrot* e *saucisson*. As pistas usam esses lugares como pontos de navegação. Compare a forma em objetivos, falas e mapa antes de definir a terminologia.

Consulte também as sequências de perseguição, rendição de NPCs e compras. Falas breves de combate podem se repetir em personagens diferentes. A ordem nativa dos registros ajuda a encontrar linhas próximas, mas pode misturar falas, respostas e objetivos do mesmo asset. Em um trecho com referência a terceiro, confirme separadamente quem fala, com quem fala e de quem fala.

O menu e os controles têm rótulos curtos, opções de teclado AZERTY e QWERTY e valores que podem ser substituídos em execução. Algumas placas e elementos de mapa podem usar imagens. A presença de um nome num arquivo dá contexto de cena, sem confirmar voz, gênero ou papel gramatical de cada linha.

## Limites das fontes

O briefing cruza a descrição pública do jogo com textos extraídos da versão Windows 1.0.2. Os nomes dos assets são indícios de contexto. A atribuição de cada fala e de rotas alternativas pede conferência na cena correspondente. Dúvidas de concordância, grafias inconsistentes e nomes de lugares devem ser registradas para revisão.
