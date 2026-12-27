(() => {
  const mosaics = document.querySelectorAll('.people-mosaic');
  if (!mosaics.length) return;

  mosaics.forEach((mosaic) => {
    const items = [...mosaic.querySelectorAll('.people-mosaic__item')];
    items.forEach((item) => {
      item.addEventListener('pointerenter', () => mosaic.dataset.activePortrait = item.querySelector('b')?.textContent || '');
      item.addEventListener('pointerleave', () => delete mosaic.dataset.activePortrait);
    });
  });
})();
