const $ = id => document.getElementById(id), campo = $('isbn'), CHAVE = 'monarquia-consultas';
let lista = [], espera;
try { lista = JSON.parse(localStorage.getItem(CHAVE)) || []; } catch (e) {}

const dv13 = d => (10 - [...d].reduce((s, n, i) => s + n * (i % 2 ? 3 : 1), 0) % 10) % 10;
const dv10 = d => { const r = (11 - [...d].reduce((s, n, i) => s + n * (10 - i), 0) % 11) % 11; return r === 10 ? 'X' : String(r); };

function lerIsbn(texto) {
  let c = texto.toUpperCase().replace(/[^0-9X]/g, '');
  if (/^97[89]\d{10}(\d{2}|\d{5})$/.test(c)) c = c.slice(0, 13);
  if (/^\d{9}[\dX]$/.test(c) && dv10(c.slice(0, 9)) === c[9]) { const b = '978' + c.slice(0, 9); return b + dv13(b); }
  if (/^97[89]\d{10}$/.test(c) && dv13(c.slice(0, 12)) === +c[12]) return c;
  return null;
}
const buscaAmazon = i => 'https://www.amazon.com.br/s?k=' + i + '&i=stripbooks';
function links(i) {
  const b = i.slice(3, 12);
  return {
    ev: 'https://www.estantevirtual.com.br/busca?nsCat=Natural&q=' + i + '&searchField=titulo-autor&sort=lowest-first',
    amazon: i.startsWith('978') ? 'https://www.amazon.com.br/dp/' + b + dv10(b) : buscaAmazon(i)
  };
}
function avisar(texto, tipo) { $('msg').textContent = texto; $('msg').className = tipo || ''; }

// Cada site tem uma aba fixa: se ela ainda existe, recebe o novo livro; se foi fechada, abre outra.
async function irPara(site, url, mostrar) {
  const chave = 'aba_' + site, id = (await chrome.storage.session.get(chave))[chave];
  if (id !== undefined) {
    try { const t = await chrome.tabs.update(id, { url, active: mostrar }); if (mostrar) await chrome.windows.update(t.windowId, { focused: true }); return; } catch (e) {}
  }
  const nova = await chrome.tabs.create({ url, active: mostrar });
  await chrome.storage.session.set({ [chave]: nova.id });
}
let fila = Promise.resolve();
function abrir(destinos, texto) {
  avisar(texto, 'ok');
  const sites = Object.entries(destinos);
  fila = fila.then(async () => {
    for (const [n, [site, url]] of sites.entries()) await irPara(site, url, n === sites.length - 1);
  }).catch(() => avisar('Não consegui abrir as abas. Bipe de novo.', 'erro'));
}

// O programa Câmera do Sebo, neste PC, digita o ISBN no cadastro do SGI. Vai depois das abas, para o SGI ficar na frente.
async function pedirSgi(i) {
  try {
    const r = await fetch('http://localhost:8790/sgi?isbn=' + i, { method: 'POST', headers: { 'X-Painel': '1' }, signal: AbortSignal.timeout(40000) });
    if (r.status === 404 || r.status === 400) return { texto: 'O programa Câmera do Sebo precisa ser atualizado para falar com o SGI.' };
    if (!r.ok) throw 0;
    return await r.json();
  } catch (e) { return { texto: 'Não consegui falar com o programa Câmera do Sebo. Confira se ele está aberto neste PC.' }; }
}
function noSgi(i) {
  fila = fila.then(async () => {
    const r = await pedirSgi(i);
    avisar('SGI, ' + i + ': ' + r.texto, r.ok ? 'ok' : 'erro');
    if (!r.ok) chrome.notifications.create('sgi', { type: 'basic', iconUrl: 'icone.png', title: 'O livro não foi para o SGI', message: r.texto });
  });
}

function consultar(texto) {
  clearTimeout(espera);
  if (!texto.trim()) return;
  const i = lerIsbn(texto);
  if (!i) { avisar('Esse código não é um ISBN válido. Confira os números ou bipe de novo.', 'erro'); campo.select(); return; }
  const l = links(i);
  abrir({ ev: l.ev, amazon: l.amazon }, 'Abrindo ' + i + ' na Estante Virtual' + ($('sgi').checked ? ', na Amazon e no SGI.' : ' e na Amazon.'));
  if ($('sgi').checked) noSgi(i);
  campo.value = '';
  lista = [{ i, t: Date.now() }, ...lista.filter(x => x.i !== i)].slice(0, 50);
  salvar();
}
function salvar() { try { localStorage.setItem(CHAVE, JSON.stringify(lista)); } catch (e) {} desenhar(); }

function link(texto, site, url) { const b = document.createElement('button'); b.type = 'button'; b.className = 'link'; b.textContent = texto; b.onclick = () => abrir({ [site]: url }, 'Abrindo: ' + texto + '.'); return b; }
function desenhar() {
  $('vazio').hidden = lista.length > 0; $('limpar').hidden = !lista.length;
  $('lista').replaceChildren(...lista.map(({ i, t }) => {
    const li = document.createElement('li'), n = document.createElement('b'), h = document.createElement('time'), ac = document.createElement('div'), cp = document.createElement('button'), bs = document.createElement('button');
    n.textContent = i;
    h.textContent = new Date(t).toLocaleString('pt-BR', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
    cp.type = 'button'; cp.textContent = 'Copiar ISBN';
    cp.onclick = async () => { try { await navigator.clipboard.writeText(i); avisar('ISBN ' + i + ' copiado.', 'ok'); } catch (e) { avisar('Não consegui copiar. Selecione o número e use Ctrl+C.', 'erro'); } campo.focus(); };
    bs.type = 'button'; bs.className = 'link'; bs.textContent = 'SGI'; bs.onclick = () => { avisar('Levando ' + i + ' para o SGI.', 'ok'); noSgi(i); };
    ac.className = 'acoes';
    ac.append(link('Estante Virtual', 'ev', links(i).ev), link('Amazon', 'amazon', links(i).amazon), link('Buscar na Amazon', 'amazon', buscaAmazon(i)), bs, cp);
    li.append(n, h, ac); return li;
  }));
}
$('f').addEventListener('submit', e => { e.preventDefault(); consultar(campo.value); });
campo.addEventListener('input', () => {
  clearTimeout(espera); avisar('');
  const c = campo.value.replace(/\D/g, '');
  if (c.length >= 13 && lerIsbn(c)) espera = setTimeout(() => consultar(campo.value), 300);
});
$('limpar').onclick = () => { lista = []; salvar(); campo.focus(); };
window.addEventListener('focus', () => { campo.focus(); campo.select(); });
$('sgi').checked = localStorage.getItem('monarquia-sgi') !== 'nao';
$('sgi').onchange = () => { localStorage.setItem('monarquia-sgi', $('sgi').checked ? 'sim' : 'nao'); campo.focus(); };
desenhar(); campo.focus();
