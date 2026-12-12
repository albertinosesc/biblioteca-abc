/**
 * BibliotecaGeralMúsica -> GitHub (biblioteca-abc)
 *
 * Ao editar a coluna H (Notação ABC) da aba Biblioteca, envia o ABC
 * para o repositório github.com/albertinosesc/biblioteca-abc, na pasta
 * musicas/, com o nome igual ao número da linha (ex.: linha 2 ->
 * musicas/2.abc). Depois grava o link do arquivo na coluna P (Link ABC).
 *
 * A planilha continua sendo a fonte principal; o GitHub é o espelho
 * organizado e versionado.
 *
 * Configuração (uma única vez):
 * 1. No GitHub, crie um token fine-grained só para o repositório
 *    biblioteca-abc, com permissão Contents: Read and write.
 * 2. Na planilha, use o menu "Biblioteca ABC" > "Configurar token do
 *    GitHub" e cole o token. Ele fica guardado nas propriedades do
 *    script, nunca no código.
 * 3. Use o menu "Biblioteca ABC" > "Instalar gatilho automático".
 */

const GHABC_OWNER = 'albertinosesc';
const GHABC_REPO = 'biblioteca-abc';
const GHABC_BRANCH = 'main';
const GHABC_ABA = 'Biblioteca';
const GHABC_COLUNA_ABC = 8;   // H
const GHABC_COLUNA_LINK = 16; // P (Link ABC)

function onOpen() {
  SpreadsheetApp.getUi()
    .createMenu('Biblioteca ABC')
    .addItem('Sincronizar linha atual com o GitHub', 'sincronizarLinhaAtualGitHub')
    .addItem('Baixar linha atual do GitHub para a planilha', 'baixarLinhaAtualGitHub')
    .addItem('Configurar token do GitHub', 'configurarTokenGitHub')
    .addItem('Instalar gatilho automático', 'instalarGatilhoGitHub')
    .addToUi();
}

/** Gatilho instalável: dispara a cada edição na planilha. */
function aoEditarGitHub(e) {
  if (!e || !e.range) return;
  const aba = e.range.getSheet();
  if (aba.getName() !== GHABC_ABA) return;
  if (e.range.getColumn() > GHABC_COLUNA_ABC || e.range.getLastColumn() < GHABC_COLUNA_ABC) return;

  const primeira = Math.max(e.range.getRow(), 2);
  const ultima = e.range.getLastRow();
  const valorAntigo = (primeira === ultima && e.oldValue !== undefined)
    ? String(e.oldValue) : null;
  for (let linha = primeira; linha <= ultima; linha++) {
    sincronizarLinhaGitHub(linha, valorAntigo);
  }
}

function sincronizarLinhaAtualGitHub() {
  const aba = SpreadsheetApp.getActiveSheet();
  if (aba.getName() !== GHABC_ABA) {
    SpreadsheetApp.getUi().alert('Abra a aba ' + GHABC_ABA + ' e selecione a linha da música.');
    return;
  }
  const linha = aba.getActiveCell().getRow();
  const resultado = sincronizarLinhaGitHub(linha);
  SpreadsheetApp.getUi().alert(resultado);
}

/**
 * Envia o ABC da linha para musicas/<linha>.abc no GitHub.
 * Se a coluna H estiver vazia, não apaga nada no GitHub.
 */
function sincronizarLinhaGitHub(linha, valorAntigo) {
  const planilha = SpreadsheetApp.getActiveSpreadsheet();
  const aba = planilha.getSheetByName(GHABC_ABA);
  const abc = String(aba.getRange(linha, GHABC_COLUNA_ABC).getValue() || '').trim();
  if (!abc) return 'Linha ' + linha + ': coluna H vazia, nada enviado.';

  const titulo = String(aba.getRange(linha, 2).getValue() || '').trim();
  const caminho = 'musicas/' + linha + '.abc';
  const conteudo = abc + '\n';

  const atual = githubAbcGet(caminho);
  // Proteção contra conflito: se o GitHub mudou depois da última
  // sincronização (ex.: edição pelo aplicativo), não sobrescreve.
  if (atual && valorAntigo !== null && valorAntigo !== undefined &&
      atual.conteudo.trim() !== String(valorAntigo).trim() &&
      atual.conteudo !== conteudo) {
    aba.getRange(linha, GHABC_COLUNA_LINK).setValue(urlDoArquivoGitHub(caminho));
    aba.getRange(linha, GHABC_COLUNA_LINK).setNote(
      'CONFLITO em ' + new Date().toLocaleString('pt-BR') +
      ': o arquivo no GitHub foi alterado fora da planilha e NÃO foi ' +
      'sobrescrito. Use o menu "Biblioteca ABC" > "Baixar linha atual ' +
      'do GitHub para a planilha" para trazer a versão do GitHub, ou ' +
      '"Sincronizar linha atual" para forçar a versão da planilha.');
    return 'Linha ' + linha + ': conflito detectado, GitHub preservado.';
  }
  if (atual && atual.conteudo === conteudo) {
    aba.getRange(linha, GHABC_COLUNA_LINK).setValue(urlDoArquivoGitHub(caminho));
    return 'Linha ' + linha + ': já estava igual no GitHub.';
  }

  const payload = {
    message: (atual ? 'Atualiza' : 'Adiciona') + ' música da linha ' + linha +
      (titulo ? ' - ' + titulo : ''),
    content: Utilities.base64Encode(Utilities.newBlob(conteudo).getBytes()),
    branch: GHABC_BRANCH
  };
  if (atual) payload.sha = atual.sha;

  const resposta = githubAbcRequest('PUT', caminho, payload);
  if (resposta.codigo < 200 || resposta.codigo >= 300) {
    throw new Error('GitHub respondeu ' + resposta.codigo + ' ao enviar a linha ' +
      linha + ': ' + resposta.texto);
  }

  aba.getRange(linha, GHABC_COLUNA_LINK).setValue(urlDoArquivoGitHub(caminho));
  aba.getRange(linha, GHABC_COLUNA_LINK).setNote(null);
  return 'Linha ' + linha + ' enviada para ' + caminho + ' no GitHub.';
}

function urlDoArquivoGitHub(caminho) {
  return 'https://github.com/' + GHABC_OWNER + '/' + GHABC_REPO +
    '/blob/' + GHABC_BRANCH + '/' + caminho;
}

/** Lê o arquivo atual no GitHub; devolve null se ainda não existir. */
function githubAbcGet(caminho) {
  const resposta = githubAbcRequest('GET', caminho + '?ref=' + GHABC_BRANCH, null);
  if (resposta.codigo === 404) return null;
  if (resposta.codigo !== 200) {
    throw new Error('GitHub respondeu ' + resposta.codigo + ' ao ler ' +
      caminho + ': ' + resposta.texto);
  }
  const dados = JSON.parse(resposta.texto);
  const bytes = Utilities.base64Decode(dados.content.replace(/\n/g, ''));
  return {
    sha: dados.sha,
    conteudo: Utilities.newBlob(bytes).getDataAsString('UTF-8')
  };
}

function githubAbcRequest(metodo, caminho, payload) {
  const token = PropertiesService.getScriptProperties().getProperty('GITHUB_TOKEN');
  if (!token) {
    throw new Error('Token do GitHub não configurado. Use o menu ' +
      '"Biblioteca ABC" > "Configurar token do GitHub".');
  }
  const opcoes = {
    method: metodo.toLowerCase(),
    headers: {
      Authorization: 'Bearer ' + token,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28'
    },
    muteHttpExceptions: true
  };
  if (payload) {
    opcoes.contentType = 'application/json';
    opcoes.payload = JSON.stringify(payload);
  }
  const url = 'https://api.github.com/repos/' + GHABC_OWNER + '/' +
    GHABC_REPO + '/contents/' + caminho;
  const resposta = UrlFetchApp.fetch(url, opcoes);
  return { codigo: resposta.getResponseCode(), texto: resposta.getContentText() };
}

function configurarTokenGitHub() {
  const ui = SpreadsheetApp.getUi();
  const resposta = ui.prompt(
    'Token do GitHub',
    'Cole o token fine-grained do repositório biblioteca-abc ' +
    '(permissão Contents: Read and write). Ele fica guardado só nas ' +
    'propriedades deste script.',
    ui.ButtonSet.OK_CANCEL
  );
  if (resposta.getSelectedButton() !== ui.Button.OK) return;
  const token = resposta.getResponseText().trim();
  if (!token) {
    ui.alert('Nenhum token informado; nada foi salvo.');
    return;
  }
  PropertiesService.getScriptProperties().setProperty('GITHUB_TOKEN', token);
  ui.alert('Token salvo. Agora instale o gatilho pelo menu "Biblioteca ABC".');
}

function instalarGatilhoGitHub() {
  const planilha = SpreadsheetApp.getActiveSpreadsheet();
  const existentes = ScriptApp.getProjectTriggers()
    .filter(t => t.getHandlerFunction() === 'aoEditarGitHub');
  if (existentes.length) {
    SpreadsheetApp.getUi().alert('O gatilho automático já está instalado.');
    return;
  }
  ScriptApp.newTrigger('aoEditarGitHub')
    .forSpreadsheet(planilha)
    .onEdit()
    .create();
  SpreadsheetApp.getUi().alert(
    'Gatilho instalado: ao editar a coluna H, a música vai para o GitHub.'
  );
}

/** Traz musicas/<linha>.abc do GitHub para a coluna H (sentido inverso). */
function baixarLinhaAtualGitHub() {
  const ui = SpreadsheetApp.getUi();
  const aba = SpreadsheetApp.getActiveSheet();
  if (aba.getName() !== GHABC_ABA) {
    ui.alert('Abra a aba ' + GHABC_ABA + ' e selecione a linha da música.');
    return;
  }
  const linha = aba.getActiveCell().getRow();
  if (linha < 2) { ui.alert('Selecione uma linha de música.'); return; }
  const caminho = 'musicas/' + linha + '.abc';
  const atual = githubAbcGet(caminho);
  if (!atual) { ui.alert('Não existe ' + caminho + ' no GitHub.'); return; }
  const celula = aba.getRange(linha, GHABC_COLUNA_ABC);
  const existente = String(celula.getValue() || '').trim();
  if (existente && existente !== atual.conteudo.trim()) {
    const r = ui.alert('Sobrescrever a coluna H da linha ' + linha +
      ' com a versão do GitHub?', ui.ButtonSet.YES_NO);
    if (r !== ui.Button.YES) return;
  }
  celula.setValue(atual.conteudo.trim());
  aba.getRange(linha, GHABC_COLUNA_LINK).setValue(urlDoArquivoGitHub(caminho));
  aba.getRange(linha, GHABC_COLUNA_LINK).setNote(null);
  ui.alert('Linha ' + linha + ' atualizada a partir de ' + caminho + '.');
}
