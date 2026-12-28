// Clique no ícone: volta para a página de consulta, ou abre uma se não houver.
chrome.action.onClicked.addListener(async () => {
  const { aba_pagina: id } = await chrome.storage.session.get('aba_pagina');
  if (id !== undefined) {
    try { const t = await chrome.tabs.update(id, { active: true }); await chrome.windows.update(t.windowId, { focused: true }); return; } catch (e) {}
  }
  const nova = await chrome.tabs.create({ url: 'pagina.html' });
  await chrome.storage.session.set({ aba_pagina: nova.id });
});
