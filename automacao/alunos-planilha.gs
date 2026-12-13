/**
 * Alunos - Acompanhamento: salvamento da pagina alunos.html na planilha Google.
 *
 * Instalacao (uma vez, na conta do professor):
 * 1. Na planilha "Alunos - Acompanhamento": Extensoes > Apps Script.
 * 2. Apague o conteudo inicial e cole este arquivo inteiro. Salve.
 * 3. Recarregue a planilha e use o menu "Alunos" > "Configurar chave do
 *    aplicativo", criando uma chave longa (12+ caracteres).
 * 4. No Apps Script: Implantar > Nova implantacao > Aplicativo da Web,
 *    executar como voce, acesso "Qualquer pessoa", autorizar.
 * 5. Copie o endereco /exec e cole na pagina Alunos, com a mesma chave.
 *
 * A pagina envia o estado completo; este script regrava as abas Alunos e
 * Repertorio sem duplicar. Quem tiver endereco + chave pode ler e gravar:
 * guarde a chave so nos seus aparelhos, como uma senha.
 */

var ALUNOS_CHAVE_PROP = 'ALUNOS_CHAVE';
var ALUNOS_CAB_ALUNOS = ['ID', 'Nome', 'Instrumento / modalidade', 'Turma', 'Ordem'];
var ALUNOS_CAB_REPERTORIO = ['Aluno ID', 'Aluno', 'Instrumento / modalidade', 'Turma',
  'Número', 'Título', 'Situação', 'Data de conclusão', 'Observação', 'Ordem'];
var ALUNOS_SIT_ROTULO = { estudar: 'Para estudar', estudando: 'Estudando', concluida: 'Concluída' };
var ALUNOS_SIT_CODIGO = { 'Para estudar': 'estudar', 'Estudando': 'estudando', 'Concluída': 'concluida',
  estudar: 'estudar', estudando: 'estudando', concluida: 'concluida' };

function onOpen() {
  SpreadsheetApp.getUi().createMenu('Alunos')
    .addItem('Configurar chave do aplicativo', 'configurarChaveAlunos')
    .addToUi();
}

function configurarChaveAlunos() {
  var ui = SpreadsheetApp.getUi();
  var r = ui.prompt('Chave do aplicativo Alunos',
    'Crie uma chave longa (12+ caracteres). Ela sera pedida na pagina Alunos, junto com o endereco do aplicativo da Web. Trocar a chave invalida a antiga.',
    ui.ButtonSet.OK_CANCEL);
  if (r.getSelectedButton() !== ui.Button.OK) return;
  var chave = String(r.getResponseText() || '').trim();
  if (chave.length < 12) {
    ui.alert('Chave muito curta: use pelo menos 12 caracteres.');
    return;
  }
  PropertiesService.getScriptProperties().setProperty(ALUNOS_CHAVE_PROP, chave);
  ui.alert('Chave guardada. Agora implante o aplicativo da Web e cole endereco + chave na pagina Alunos.');
}

function alunosChaveOk_(chave) {
  var esperada = PropertiesService.getScriptProperties().getProperty(ALUNOS_CHAVE_PROP);
  return !!esperada && String(chave || '') === esperada;
}

function alunosJson_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function alunosAba_(nome, cabecalho) {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var aba = ss.getSheetByName(nome) || ss.insertSheet(nome);
  if (aba.getLastRow() === 0) {
    aba.getRange(1, 1, 1, cabecalho.length).setValues([cabecalho]);
    aba.setFrozenRows(1);
  }
  return aba;
}

function alunosTexto_(v, max) {
  return String(v == null ? '' : v).slice(0, max || 300);
}

function alunosLerEstado_() {
  var abaAlunos = alunosAba_('Alunos', ALUNOS_CAB_ALUNOS);
  var abaRep = alunosAba_('Repertorio', ALUNOS_CAB_REPERTORIO);
  var alunos = [];
  var porId = {};
  var linhasA = abaAlunos.getDataRange().getValues();
  for (var i = 1; i < linhasA.length; i++) {
    var id = alunosTexto_(linhasA[i][0], 80).trim();
    var nome = alunosTexto_(linhasA[i][1]).trim();
    if (!id || !nome) continue;
    var aluno = { id: id, nome: nome, instrumento: alunosTexto_(linhasA[i][2]),
      turma: alunosTexto_(linhasA[i][3]), repertorio: [], _ordem: Number(linhasA[i][4]) || i };
    alunos.push(aluno);
    porId[id] = aluno;
  }
  var linhasR = abaRep.getDataRange().getValues();
  for (var j = 1; j < linhasR.length; j++) {
    var dono = porId[alunosTexto_(linhasR[j][0], 80).trim()];
    var numero = Number(linhasR[j][4]);
    if (!dono || !numero) continue;
    var data = linhasR[j][7];
    if (data instanceof Date) data = Utilities.formatDate(data, 'America/Bahia', 'yyyy-MM-dd');
    dono.repertorio.push({
      numero: numero,
      situacao: ALUNOS_SIT_CODIGO[alunosTexto_(linhasR[j][6]).trim()] || 'estudar',
      data: alunosTexto_(data, 10),
      obs: alunosTexto_(linhasR[j][8], 500),
      _ordem: Number(linhasR[j][9]) || j
    });
  }
  alunos.sort(function (a, b) { return a._ordem - b._ordem; });
  alunos.forEach(function (a) {
    a.repertorio.sort(function (x, y) { return x._ordem - y._ordem; });
    a.repertorio.forEach(function (r) { delete r._ordem; });
    delete a._ordem;
  });
  var atualizadoEm = '';
  var abaInst = SpreadsheetApp.getActiveSpreadsheet().getSheetByName('Instrucoes');
  if (abaInst) atualizadoEm = alunosTexto_(abaInst.getRange('B8').getValue(), 40);
  return { alunos: alunos, atualizadoEm: atualizadoEm };
}

function alunosGravarEstado_(estado) {
  var alunos = (estado && Array.isArray(estado.alunos)) ? estado.alunos.slice(0, 2000) : [];
  var linhasA = [ALUNOS_CAB_ALUNOS.slice()];
  var linhasR = [ALUNOS_CAB_REPERTORIO.slice()];
  alunos.forEach(function (a, i) {
    var id = alunosTexto_(a && a.id, 80).trim() || ('a' + (i + 1));
    var nome = alunosTexto_(a && a.nome).trim();
    if (!nome) return;
    var instrumento = alunosTexto_(a.instrumento);
    var turma = alunosTexto_(a.turma);
    linhasA.push([id, nome, instrumento, turma, i + 1]);
    var repertorio = Array.isArray(a.repertorio) ? a.repertorio.slice(0, 5000) : [];
    repertorio.forEach(function (r, j) {
      var numero = Number(r && r.numero);
      if (!numero) return;
      linhasR.push([id, nome, instrumento, turma, numero,
        alunosTexto_(r.titulo, 500),
        ALUNOS_SIT_ROTULO[r.situacao] || 'Para estudar',
        alunosTexto_(r.data, 10),
        alunosTexto_(r.obs, 500),
        j + 1]);
    });
  });
  var abaAlunos = alunosAba_('Alunos', ALUNOS_CAB_ALUNOS);
  var abaRep = alunosAba_('Repertorio', ALUNOS_CAB_REPERTORIO);
  abaAlunos.clearContents();
  abaRep.clearContents();
  abaAlunos.getRange(1, 1, linhasA.length, ALUNOS_CAB_ALUNOS.length).setValues(linhasA);
  abaRep.getRange(1, 1, linhasR.length, ALUNOS_CAB_REPERTORIO.length).setValues(linhasR);
  abaAlunos.setFrozenRows(1);
  abaRep.setFrozenRows(1);
  var agora = new Date().toISOString();
  var abaInst = alunosAba_('Instrucoes', ['Passo', 'O que fazer']);
  abaInst.getRange('A8').setValue('Atualizado em');
  abaInst.getRange('B8').setValue(agora);
  return { alunos: linhasA.length - 1, musicas: linhasR.length - 1, atualizadoEm: agora };
}

function doGet(e) {
  var chave = e && e.parameter ? e.parameter.chave : '';
  if (!alunosChaveOk_(chave)) return alunosJson_({ ok: false, erro: 'chave invalida ou nao configurada' });
  var estado = alunosLerEstado_();
  return alunosJson_({ ok: true, dados: estado, atualizadoEm: estado.atualizadoEm });
}

function doPost(e) {
  var corpo = {};
  try { corpo = JSON.parse((e && e.postData && e.postData.contents) || '{}'); } catch (err) {}
  if (!alunosChaveOk_(corpo.chave)) return alunosJson_({ ok: false, erro: 'chave invalida ou nao configurada' });
  if (!corpo.dados || !Array.isArray(corpo.dados.alunos)) {
    return alunosJson_({ ok: false, erro: 'dados invalidos' });
  }
  var trava = LockService.getScriptLock();
  trava.waitLock(30000);
  try {
    var r = alunosGravarEstado_(corpo.dados);
    return alunosJson_({ ok: true, alunos: r.alunos, musicas: r.musicas, atualizadoEm: r.atualizadoEm });
  } finally {
    trava.releaseLock();
  }
}
