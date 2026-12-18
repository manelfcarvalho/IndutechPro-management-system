# Operacao e Manutencao

## Regra principal

Antes de atualizar a aplicacao numa empresa que ja esta a usar o sistema, faz sempre uma copia de:

- `database/indutechpro.db`
- `database/indutechpro.db-wal`, se existir
- `database/indutechpro.db-shm`, se existir
- `assets/components/`, se existir
- `assets/datasheets/`, se existir

## Instalar dependencias

```powershell
python -m pip install -r requirements-app.txt
```

## Executar em desenvolvimento

```powershell
python main.py
```

## Testar

```powershell
python -m unittest discover tests
```

## Gerar executavel

```powershell
python -m pip install -r requirements-dev.txt
```

```powershell
python build_exe.py
```

O executavel fica em `dist/Indutechpro.exe`.

## Atualizar uma instalacao existente

1. Fecha a aplicacao em todos os computadores.
2. Faz backup da pasta `database/` e dos assets carregados pelos utilizadores.
3. Substitui apenas o executavel/codigo.
4. Mantem a pasta `database/` existente.
5. Abre a aplicacao e confirma se clientes, stock e reparacoes aparecem.

## O que e seguro limpar

- `__pycache__/`
- `.DS_Store`
- `build/`, se nao precisares dos relatorios do ultimo build

## O que nao deve ser apagado sem backup

- `database/`
- `backups/`
- `assets/components/`
- `assets/datasheets/`
- `dist/Indutechpro.exe`, se for o executavel usado pela empresa

## Versão 1.1 · Demonstração e instalação Windows

Para experimentar no Windows, executar na pasta do programa em PowerShell

```powershell
.\Indutechpro.exe --demo
```

Em desenvolvimento usar `python main.py --demo`. A demonstração cria 32 clientes, 32 reparações e 6 componentes numa pasta temporária. Os dados e anexos da sessão desaparecem ao fechar normalmente. PDFs e Excel exportados explicitamente para outros locais permanecem nesses locais. A demonstração desativa atualizações e restauro.

### Primeira mudança de uma instalação antiga

1. Confirmar a pasta que contém o executável em uso e a subpasta `database` com `indutechpro.db`. Fechar todos os postos e guardar uma cópia integral da instalação, incluindo executável, anexos e backups, noutro disco.
2. Ensaiar primeiro numa cópia da pasta. Substituir apenas `Indutechpro.exe`. Se a aplicação perguntar se deve criar uma base vazia, cancelar e verificar a localização.
3. No primeiro arranque de uma base do esquema anterior, a aplicação guarda uma cópia SQLite antes de acrescentar os campos novos. Confirmar clientes, quantidades, reparações, PDF antigo e anexos. Só depois repetir na pasta de trabalho.
4. Abrir **Cópias de segurança → Cópia com anexos**. A cópia manual inclui uma base consistente e os diretórios de anexos existentes. Guardar a pasta completa noutro disco. As cópias automáticas só incluem a base. O restauro da aplicação repõe o ficheiro SQLite. Repor as pastas de anexos correspondentes com a aplicação fechada. O Excel serve para consulta e intercâmbio.
5. Se o arranque falhar, preservar a pasta atual e regressar à cópia anterior completa. Em caso de trabalhos novos, reconciliá-los antes de reverter a base.

### Definições e cópias

- Em **Definições → Empresa**, preencher nome, NIF, morada e contactos para o cabeçalho das folhas de reparação. Os campos opcionais vazios são omitidos. As reimpressões usam os contactos atuais.
- Em **Tarifas**, verificar preços sem IVA e taxa de IVA antes de criar reparações. O valor inicial é 23%. Cada orçamento novo ou recalculado guarda a taxa em vigor. Reparações antigas sem taxa guardada usam os 23% originais.
- Em **Transporte**, ordenar os limites de peso em kg do menor para o maior. Acima do último limite aplica-se o último preço. Remover todos os escalões torna o transporte gratuito.
- Em **Cópias de segurança**, consultar a última cópia automática e o espaço ocupado. A aplicação cria uma cópia local da base em `backups/automaticas` a cada 4 horas enquanto está aberta e ao fechar. Os limites iniciais são 30 cópias e 512 MiB. Aplicam-se após verificar a nova cópia. A mais recente é sempre preservada, mesmo que exceda o limite. As cópias antigas fora dessa pasta e as cópias manuais ficam excluídas da rotação.
- Em **Segunda localização → Escolher pasta**, selecionar uma pasta privada de outro disco ou uma pasta sincronizada, por exemplo no OneDrive. Confirmar para criar já uma cópia e repetir a cada cópia automática. A base contém dados de clientes sem encriptação. Verificar no fornecedor se a sincronização terminou. A aplicação confirma apenas a escrita e a integridade SQLite na pasta escolhida. Na demonstração, **Simular pasta** usa apenas uma pasta temporária.
- A escolha fica em `backups/destino.txt`, fora da base. Cada escolha cria uma subpasta exclusiva. A rotação aplica os mesmos limites separadamente em cada pasta ativa. Alterar ou desativar preserva as pastas anteriores, que deixam de ser geridas. Se o disco estiver ausente, a cópia local continua disponível. Voltar a ligar e usar **Criar automática agora** para copiar o estado atual.
- O histórico mostra o tamanho das bases sem contar anexos. Usar **Restaurar** ou **Restaurar ficheiro…** para selecionar uma base de outra pasta. A aplicação verifica o ficheiro, pede confirmação e cria uma cópia completa antes da substituição. As alterações posteriores à cópia selecionada deixam de aparecer.
- As cópias locais partilham o disco do PC. Para proteger os anexos e recuperar de uma avaria do disco, guardar também cópias completas noutro suporte.

### Fluxos da empresa

- Nova reparação guarda um rascunho local a cada dez segundos. O botão Registar reparação cria uma reparação em análise. Os preços e o IVA da reparação ficam guardados. Uma edição com recálculo pede confirmação. Reparações anteriores usam o líquido histórico e indicam preços unitários apenas como referência.
- Em **Componentes**, ao criar ou editar uma reparação, pesquise pelo código. Se não houver resultados, escolha **Criar componente** ou prima Enter e confirme. Indique a quantidade recebida. Guardar cria o componente em stock e seleciona uma unidade na reparação. O stock só é descontado ao guardar a reparação. Cancelar a reparação mantém o componente criado no stock.
- Em **Editar reparação**, corrigir a identificação ou descrição conserva o orçamento registado. Mudar componentes, horas ou transporte apresenta o orçamento com preços atuais e pede confirmação. A aplicação só desconta ou devolve a diferença nas quantidades.
- Em **Editar componente e PDF**, o preço de venda mantém-se até ser editado ou se escolher **Aplicar margem ao preço**. O campo de margem simula uma venda para esse componente. Para registar novas unidades, usar **Entrada**. Se a ficha mudar durante a edição, reabri-la antes de guardar.
- Em Reparações, abrir a reparação e escolher **Guardar PDF** para gerar a folha de reparação. Imprimir no leitor de PDF. Depois de alterar o pagamento, gerar novamente a folha para imprimir o estado atualizado. Os ficheiros anteriores em `assets/repairs/` e `assets/components/` continuam preservados nas cópias completas. Usar datas AAAA-MM-DD. Marcar Entregue quando o equipamento sair. Em Clientes, abrir a ficha, filtrar por pagamento e clicar no estado para confirmar ou anular o pagamento integral. Clicar no resto da linha para consultar os prazos.
- Em **Stock → Margem**, guardar a percentagem altera a sugestão para novos componentes. Para recalcular também os preços existentes, ativar a opção e confirmar. Componentes sem custo de compra positivo mantêm o preço.
- Em Stock, pesquisar por código, nome, fornecedor, referência ou localização. Um leitor que funcione como teclado pode preencher a pesquisa e enviar Enter. Inventário permite definir mínimos e consultar movimentos desde a migração. Selecionar A encomendar antes de abrir o inventário para filtrar faltas.
- Os recebimentos são líquidos de IVA. A data de pagamento é registada a partir da migração. Registos antigos sem essa data usam a data de criação. A margem estimada deduz apenas o custo dos componentes. A comparação abrange o período até hoje e o intervalo correspondente anterior, limitado ao último dia disponível. O gráfico permite alternar entre valores por intervalo e acumulados. O cálculo da margem exclui outros custos da empresa.

## Publicar atualizações assinadas

A CI corre em pushes e pull requests. O artefacto Windows contém apenas o executável. O código de atualização verifica uma assinatura Ed25519 própria, independente de Authenticode. O Windows pode apresentar um aviso de editor desconhecido.

1. Atualizar a versão em `version.py` e `pyproject.toml`. A versão deve ser superior à instalada. Aguardar testes e build do commit escolhido. Validar o pacote numa instalação descartável. Testar também com uma cópia do esquema anterior.
2. Descarregar o artefacto da execução aprovada para uma pasta dist vazia no checkout da mesma versão. Confirmar o SHA do commit. No computador de assinatura executar `python -m scripts.sign_release`. A chave privada está apenas no checkout original em `.signing/release.key`. Guardar uma cópia cifrada separada. Nunca incluir a chave num zip ou no Git. Sem ela, os clientes atuais não aceitam novos pacotes.
3. Após aprovação, publicar uma release estável marcada como Latest com tag `vX.Y.Z`, associada ao commit compilado. Anexar exclusivamente `Indutechpro.exe` e `Indutechpro.exe.sig`. O repositório é público. Não enviar dados nem anexos da empresa.
4. O programa consulta o GitHub ao arrancar ou por Procurar atualizações. O utilizador pode adiar. A instalação precisa de escrita na pasta original e do nome exato `Indutechpro.exe`. A versão anterior fica em `.update/previous.exe`. O instalador tenta repor o executável se o novo processo sair antes de confirmar o arranque. Um arranque demorado exige verificação manual. A recuperação da base continua a exigir uma cópia compatível.

### Fichas e histórico do equipamento

- Abrir uma linha em Reparações, Clientes ou Stock mostra a ficha na área central. Se houver espaço, a lista fica visível ao lado. Fechar ou Esc regressa à lista. Os editores de reparações e componentes continuam em janelas próprias.
- Em **Nova reparação → Identificação**, escrever a série ou o IMEI. Se houver correspondências, selecionar **Ver histórico**. Na demonstração, usar `EXEMPLO-000`. Também é possível abrir **Histórico do equipamento** na ficha de reparação. A pesquisa compara o identificador completo, ignora espaços exteriores e diferenças de maiúsculas ASCII e mantém zeros iniciais. Confirmar sempre equipamento e cliente. Séries repetidas aparecem juntas e não alteram a propriedade dos registos.
- Em **Prazos e notas**, indicar datas no formato DD/MM/AAAA. Em **Associar fatura**, escrever a referência tal como aparece na fatura ou deixar em branco. Guardar as alterações e gerar novamente o PDF. A referência aparece junto ao pagamento e não altera o seu estado. As notas técnicas são internas, acompanham as cópias da base SQLite e ficam fora do PDF. A garantia apresentada baseia-se na data registada. Os componentes usam os nomes guardados no orçamento ou as referências disponíveis em reparações antigas.
- **Colunas** permite ocultar campos opcionais ou repor a tabela. Os cabeçalhos ordenam os resultados e a seta assinala a direção. Filtros, ordenação e colunas das listas ficam guardados na base desta instalação. O texto livre da pesquisa não é guardado. O botão × limpa a pesquisa, os filtros e a ordenação.
- A primeira abertura de uma base sem notas ou sem o campo da fatura cria uma cópia antes da alteração e adiciona o índice por equipamento. Validar numa cópia antes de instalar. Para medir tempos de consultas numa base temporária com 10 000 reparações, executar `python -m scripts.benchmark`.
