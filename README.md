# Indutechpro

Aplicacao desktop para gestao de reparacoes, clientes, stock, folha de reparação/PDF, importacao/exportacao Excel e cópias de segurança locais com segunda pasta opcional.

O projeto foi organizado para uso real em empresa: o codigo pode evoluir sem obrigar a recriar a base de dados ja existente.


## Experimentar sem usar dados reais

No macOS, abre o Terminal na pasta do projeto e executa `./demo.command`. O lançador procura um Python com Tk e as dependências da aplicação. Também pode usar `uv` se estiver instalado.

Na aplicação, usa **⌘K** para procurar em toda a empresa, **⌘F** para filtrar a lista atual e **⌘N** para iniciar uma reparação. No Windows, usa **Ctrl** em vez de **⌘**. A visão geral permite abrir diretamente as reparações em atraso, os pagamentos pendentes (valores sem IVA) e os componentes a encomendar.

Com as dependências instaladas, executar `python main.py --demo` no Mac ou `.\Indutechpro.exe --demo` em PowerShell no Windows. A sessão descartável usa 32 reparações fictícias. Na instalação existente, manter o executável ao lado da pasta `database`.

Ver [instalação, cópias, funcionalidades e atualizações assinadas](docs/OPERATIONS.md) e [instruções para desenvolvimento](AGENTS.md). A [CI](.github/workflows/ci.yml) testa Python 3.11 e 3.12 em Linux e valida também o executável Windows x64.

## Estrutura

```text
.
|-- main.py                  # Entrada da aplicacao
|-- database/                # Base de dados e camada SQLite
|-- ui/                      # Interface CustomTkinter
|-- assets/                  # Logo e ficheiros da aplicacao
|-- tests/                   # Testes automatizados
|-- docs/                    # Documentacao operacional
|-- scripts/                 # Scripts de manutencao
|-- build_exe.py             # Gera o executavel Windows
|-- requirements-app.txt     # Dependencias reais da app
`-- requirements-dev.txt     # Dependencias para testes/build/qualidade
```

Mais detalhe em [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md).

## Ambiente Virtual e Dependencias

Recomendado usar Python 3.11 ou superior.

Criar a venv local:

```powershell
python -m venv .venv
```

Ativar a venv no PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Se o PowerShell bloquear a ativacao nesta sessao:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Instalar as dependencias da app:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements-app.txt
```

Para desenvolvimento, testes e build, instala as dependencias completas:

```powershell
python -m pip install -r requirements-dev.txt
```

## Executar em Desenvolvimento

```powershell
python main.py
```

## Testar

```powershell
python -m unittest discover tests
```

Ou:

```powershell
.\scripts\run_tests.ps1
```

## Gerar Executavel

Para gerar builds, instala tambem as dependencias de desenvolvimento:

```powershell
python -m pip install -r requirements-dev.txt
```

```powershell
python build_exe.py
```

O executavel fica em:

```text
dist/Indutechpro.exe
```

Nota: o build nao embute a base de dados real dentro do executavel. A app usa/cria a pasta `database/` junto ao executavel, preservando os dados existentes.

## Atualizar Uma Empresa Que Ja Usa a App

1. Fecha a aplicacao.
2. Faz backup da pasta `database/`.
3. Faz backup de `assets/components/` e `assets/datasheets/`, se existirem.
4. Substitui o codigo/executavel.
5. Mantem a base de dados existente.
6. Abre a app e confirma clientes, stock e reparacoes.

Mais detalhe em [docs/OPERATIONS.md](docs/OPERATIONS.md).

## Limpeza Segura

Para limpar caches Python geradas localmente:

```powershell
.\scripts\clean_generated.ps1
```

Isto nao apaga a base de dados, backups, assets nem executaveis.

## Funcionalidades

- Gestao de clientes
- Gestao de stock e componentes
- Registo de reparacoes
- Estados de reparacao e pagamento
- Cálculo de mão de obra, eletricidade, transporte e testes
- Geracao de PDF
- Importacao/exportacao Excel
- Backups automaticos da base de dados

## Direitos

Copyright (c) 2026 Manel. All rights reserved.

Este projeto e publicado para portfolio e avaliacao tecnica. Nao e concedida permissao para copiar, modificar, distribuir, sublicenciar ou usar este software sem autorizacao previa por escrito.
