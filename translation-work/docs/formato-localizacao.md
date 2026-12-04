# Formato de localização

O pacote original `PixelCity-Windows.pak` é Unreal PAK V11 com compressão Oodle. A build não oferece um arquivo de tradução `.locres` próprio. Os pares cozidos `.uasset` ou `.umap` e `.uexp` contêm textos serializados. O inventário abrange os grupos reconhecidos de diálogos, interface e jogo.

A forma reconhecida é histórico base de FText com namespace vazio e chave hexadecimal de 32 caracteres. O adaptador valida limites de export e mantém a chave. Textos ASCII usam FString de um byte por caractere; caracteres não ASCII usam UTF-16LE. Quando o tamanho em bytes muda, o build ajusta tamanhos e offsets na tabela de exports e confere o inventário reconstruído. A transformação sem alterações preserva os bytes da origem.

Os assets de origem ficam sob o caminho virtual original em `EN/`. Para instalação, assets modificados viajam dentro de um PAK adicional, com ponto de montagem `../../../`. O destino físico é `PixelCity/Content/Paks/OddTown_PTBR_P.pak`, ao lado do pacote original. O formato do pacote gerado foi confrontado com [Repak 0.2.3](https://github.com/trumank/repak/releases/tag/v0.2.3).

A mesma chave com a mesma fonte dentro de um asset é um único registro com várias ocorrências. A mesma chave com fontes divergentes interrompe o processamento. Chaves iguais em assets diferentes continuam independentes. Mudança de caminho aparece como remoção e adição porque o vínculo em uma renomeação não é comprovável. Nomes de assets podem identificar a cena e seus personagens prováveis. Atribuição de falas, destinatários e referentes exige evidência adicional.

O catálogo exclui os valores do enum de estados de lixeira e do enum do sistema de folhas. A extração identifica as estruturas suportadas no material analisado. Texturas com letreiros, áudio, históricos de FText diferentes e textos montados em execução exigem análise à parte.
