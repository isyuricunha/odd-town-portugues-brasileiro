# Fluxo de tradução

1. Execute o preflight indicado no [guia técnico](../README.md).
2. Leia o [briefing](briefing-do-jogo.md) e registre decisões aprovadas de estilo e terminologia nas diretrizes e no glossário.
3. Use `status` para identificar o lote atual. Consulte linhas próximas quando o sentido depender da cena.
4. Edite apenas `PTBR` nos lotes ou envie um payload ao comando `apply`. Registre dúvidas de contexto para revisão.
5. Rode `check` regularmente. Use `resume` após voltar ao trabalho. Faça commits de progresso conforme a revisão.
6. Em atualizações do jogo, leia `diff`. Revise novamente as entradas com fonte ou contexto alterado.
7. Ao concluir e revisar todos os lotes, execute `build` e `verify-output`. As instruções de instalação ficam no README público.

O payload de `apply` é um objeto JSON com `catalog_sha256` copiado da saída de `status` e uma lista `entries`. Cada item tem somente `id` e `PTBR`. Um campo vazio no lote significa pendência. Para manter intencionalmente o original, copie-o para o campo de destino após a revisão.
