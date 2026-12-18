# IndutechPro

Aplicação desktop de gestão de empresa em Python 3.11+, CustomTkinter e SQLite. Usar português de Portugal nos textos visíveis. Usar «empresa» para designar a organização em toda a interface, documentação e exemplos. Usar «componente» e «componentes» para os artigos de stock. O Windows x64 é o alvo de distribuição.

## Antes de editar
- Ler README.md, docs/OPERATIONS.md e as instruções locais aplicáveis. Verificar git status e preservar alterações alheias.
- Trabalhar numa branch. Testar com dados sintéticos e bases temporárias. Nunca abrir, enviar ou modificar a base da empresa para testar.
- Manter a compatibilidade das instalações existentes. Testar migrações em cópia e garantir recuperação antes de alterar o esquema.

## Regras de negócio
- Registar reparação e movimentos de stock na mesma transação. Não permitir quantidades negativas. Respeitar códigos antigos e identificadores atuais.
- Usar database/pricing.py para valores monetários. Preservar os preços da reparação nas reimpressões. Distinguir líquido, IVA e total.
- Não alterar fichas de clientes implicitamente. Uma exportação Excel não substitui uma cópia SQLite.
- Atualizar widgets apenas na thread Tk. Fazer operações demoradas fora do ciclo de eventos.

## Validação e entrega
- Instalar com python -m pip install -r requirements-dev.txt numa venv. Executar python -m unittest discover tests -v, python -m ruff check --select E9,F63,F7,F82 e python -m scripts.smoke_ui (xvfb-run -a em Linux sem ecrã).
- Acrescentar um teste de regressão por correção. Testar os seis ecrãs no tamanho mínimo e normal. Para distribuição, confirmar a CI Windows e o teste do executável.
- Nunca versionar chaves, dados reais, anexos privados, relatórios de clientes ou builds. Incluir apenas o logótipo fixo no pacote.
- Separar a geração de artefactos da publicação. Publicar apenas versões aprovadas e assinadas. Não alterar a chave pública sem um plano de transição.
