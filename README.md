# Biblioteca ABC

Catálogo de músicas em notação musical ABC, organizado por grau de
dificuldade.

## Como funciona

- A fonte de trabalho é a planilha Google **BibliotecaGeralMúsica**,
  aba **Biblioteca**, coluna H (Notação ABC).
- Cada música também fica neste repositório, na pasta `musicas/`,
  com o nome igual ao número da linha da planilha:
  a linha 2 vira `musicas/2.abc`, a linha 4723 vira `musicas/4723.abc`.
- A automação em `automacao/planilha-github.gs` roda dentro da própria
  planilha (Apps Script): ao editar a coluna H, ela envia o arquivo
  para este repositório e grava o link na coluna P (Link ABC).
- A dificuldade é calculada por modalidade, usando somente três
  regras: extensão, notas e figuras musicais. A primeira regra é a de
  melodia, ignorando os acordes/cifras: ver `regras/melodia.md`.
- Os dados do catálogo (título, modalidade, pontuação e perfil de
  dificuldade) ficam em JSON na pasta `dados/`, ordenados do mais
  simples ao mais complexo.

## Estado atual

Piloto com as linhas 2 a 10 da planilha (`musicas/2.abc` a
`musicas/10.abc` e `dados/piloto-linhas-2-10.json`), para validar a
estrutura e a automação antes da importação completa.

## Aplicativo (index.html)

O `index.html` na raiz é o aplicativo da Biblioteca ABC: buscar pelo
número do arquivo (caixa entre os botões Abrir e Compartilhar), ler a
partitura, tocar, editar o ABC e atualizar o arquivo em `musicas/` no
GitHub. A leitura é pública e não precisa de token; para salvar pelo
aplicativo, informe no botão GitHub um token fine-grained restrito a
este repositório (Contents: Read and write) — ele fica só no navegador.
Também aceita link direto no formato `index.html?musica=13`.

## Melhorias de 2026-12-12

- Busca por título no aplicativo, com filtros de modalidade e
  dificuldade, anterior/próxima e histórico das últimas abertas.
- Dificuldade calculada para todo o acervo pela regra de melodia
  (acidentes fora da tonalidade contados por tipo): `dados/dificuldade.json`,
  catálogo ordenado em `dados/catalogo-ordenado.json` e piloto de 100
  músicas estratificadas em `dados/piloto-100.json` para conferência.
  Arquivos sem notas ficam com dificuldade nula ("sem notas").
- Auditoria do acervo em `dados/auditoria.md` / `dados/auditoria.json`
  e modalidade inferida em `dados/modalidades.json`.
- Proteção contra conflito: o aplicativo avisa se o arquivo mudou no
  GitHub depois de aberto; a automação da planilha não sobrescreve
  edição feita fora dela e registra nota de conflito na coluna P.
  Menu "Biblioteca ABC" ganhou "Baixar linha atual do GitHub para a planilha".
