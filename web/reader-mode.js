/* Shared safeguards for book mode and documents identified as scans. */
function readingByRegion() {
  return BookMode.active() || BookMode.scan();
}

function localReadingStatus() {
  if (!BookMode.scan()) return '技术书籍 · 已关闭自动分析';
  return BookMode.active() ? '本地 OCR · 已关闭自动分析' : '扫描件保护 · 仍按需解读';
}

function syncReaderMode() {
  const localOnly = readingByRegion();
  $('#forget').hidden = localOnly;
  $('#sum').hidden = localOnly;
  catalogueDrawer.hidden = localOnly;
  $('#zh-drawer').hidden = localOnly;
  if (localOnly) $('#zh-drawer').open = false;
}

document.addEventListener('bookmodechange', () => {
  syncReaderMode();
  if (!state.doc) return;
  const restoreCenter = preserveReaderCenter();
  clearFigure();
  resetFigureCatalogue();
  if (!BookMode.active()) renderRoute();
  if (state.sel >= 0) select(state.sel, true);
  state.statsBase = readingByRegion() ? localReadingStatus() : '标准阅读';
  refreshStats();
  void paintPages();
  restoreCenter();
});

document.addEventListener('DOMContentLoaded', () => BookMode.init());
