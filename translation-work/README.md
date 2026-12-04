# Ambiente de localização de Odd Town

O repositório reúne as fontes, o trabalho de tradução e a distribuição. O catálogo inicial é da build Windows **1.0.2 / 26159474**. As fontes de reconstrução estão em `EN/PixelCity/Content/`. A saída completa fica em `PTBR/PixelCity/Content/Paks/OddTown_PTBR_P.pak`.

## Primeira utilização no Ubuntu ARM64

Após o clone ou pull normal, na raiz do repositório:

```sh
python3 -B translation-work/toolkit.py doctor
```

Requer Python 3.10 ou superior. A CLI usa a biblioteca padrão. O comando confirma Ubuntu 24.04 LTS, arquitetura ARM64, recibos com LF canônico, integridade das fontes e reconstrução Unicode de um pacote sintético. Não precisa de acesso ao jogo, rede, instalação de pacotes ou compilação. Se falhar, registre a mensagem exata e aguarde a correção antes de começar os lotes.

Validação de desenvolvimento feita no Windows x64, incluindo a comparação da saída empacotada com o leitor Repak. A execução no Ubuntu ARM64 ainda está pendente. O teste equivalente no Windows é `python -B translation-work/toolkit.py doctor --windows-development`.

## Fluxo de tradução

Leia o [briefing](docs/briefing-do-jogo.md) e o [fluxo de trabalho](docs/fluxo-de-traducao.md). Use `status` ou `resume` para encontrar as próximas entradas, e `check` para conferir lotes e arquivos de origem. Mantenha o glossário e as diretrizes em `docs/glossario-ptbr.md` e `docs/diretrizes-de-traducao.md` quando houver decisões linguísticas documentadas.

Aplique lotes manuais com `apply caminho.json`. Use `--replace` para uma revisão explícita. O relatório identifica os IDs aplicados e rejeitados. Um lote com rejeições retorna erro mesmo quando algumas entradas válidas foram aceitas.

## Atualizar as fontes

No Windows, obtenha [Repak 0.2.3](https://github.com/trumank/repak/releases/tag/v0.2.3). A importação do pacote original requer um executável compatível com Oodle e sua dependência de descompressão. Mantenha os arquivos da distribuição junto ao executável. A construção do pacote traduzido usa Python e não precisa desse leitor. Passar `--repak` no build executa uma conferência cruzada opcional.

```powershell
python translation-work/toolkit.py update-sources --game-root 'C:/Games/Odd Town' --repak 'C:/Tools/repak/repak.exe' --dry-run
```

Sem `--game-root`, a CLI consulta `ODD_TOWN_GAME_ROOT`, a pasta atual e os caminhos padrão da Steam e as bibliotecas declaradas em `libraryfolders.vdf`. Se achar zero ou mais de uma instalação, informe o caminho explicitamente. Para aceitar uma nova versão, repita sem `--dry-run` e informe `--version` e `--game-build` em conjunto. A instalação é usada como origem de leitura.

Se os pares de assets já estiverem extraídos, use `sync --source-root <pasta>`. Para comparar sem gravar, use `diff --source-root <pasta>`. O comando `diff` sem argumentos exibe o último relatório, com entradas novas, alteradas, reordenadas e removidas. A identidade é formada pelo caminho virtual do asset e pela chave nativa. Quando o texto ou o contexto muda, a tradução anterior vai para o relatório e a entrada atual fica pendente. Uma mudança apenas na posição preserva o texto traduzido.

## Recuperação local

Operações de escrita são serializadas e guardam os bytes anteriores apenas dos arquivos modificados. `.translation-state/` fica fora do Git. Em caso de interrupção, execute `recover` para restaurar os arquivos da transação pendente. Se houver edição externa num destino durante a interrupção, conserve os arquivos e verifique o erro antes de repetir. Use `rollback` para desfazer a última transação concluída de fontes ou lotes, desde que seus arquivos ainda correspondam ao recibo. O rollback gera seu próprio snapshot. Para voltar a um pacote completo anterior, consulte o histórico Git.

O histórico local retém até 10 snapshots concluídos e 512 MiB, com uma reserva de 16 MiB para staging. Uma transação que por si só ultrapasse o limite falha antes de alterar os arquivos. `gc --dry-run` lista snapshots elegíveis sem alterar o repositório. `gc` aplica a política sob o mesmo lock. Preserve commits regulares para manter histórico durável. Snapshots locais destinam-se a recuperação de curto prazo.

## Build e publicação

```sh
python3 -B translation-work/toolkit.py check
python3 -B translation-work/toolkit.py build
python3 -B translation-work/toolkit.py verify-output
```

O build exige todos os registros preenchidos e validados. Gere o pacote apenas após revisar os textos. O manifesto de build fica em `translation-work/build-manifest.json`; inclua-o no mesmo commit que o resultado em `PTBR/`. Recursos proprietários continuam sujeitos à autorização de seus titulares. A localização deste repositório não concede essa autorização.

Envios à branch padrão que mudam `PTBR/` executam a validação de integridade, geram `PTBR.zip` com o caminho nativo na raiz e publicam uma GitHub Release. O primeiro pacote completo recebe `v1.0.0`; mudanças posteriores no arquivo nativo incrementam a versão de correção. Progresso nos lotes, desacompanhado de um novo pacote, não dispara publicação. O disparo manual serve para inicializar a primeira Release de um build completo já presente na branch padrão ou retomar uma tentativa interrompida. O cliente foi exercitado contra respostas HTTP simuladas. A execução no GitHub ainda não foi verificada.

A [licença pública](../LICENSE), a [permissão de integração oficial](../GAME-DEVELOPER-PERMISSION.md) e o [procedimento de contribuição](../CONTRIBUTING.md) ficam na raiz, fora do pacote do jogo.
