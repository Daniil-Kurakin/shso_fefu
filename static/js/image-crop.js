// Crops uploaded images in the browser before their existing forms submit.
document.addEventListener('change', async (event) => {
  const input = event.target;
  if (!(input instanceof HTMLInputElement) || input.type !== 'file' || !input.files?.[0]) return;
  const field = input.name.split('-').pop();
  if (!['avatar', 'photo', 'logo', 'cover', 'image'].includes(field)) return;
  const file = input.files[0];
  if (!['image/png', 'image/jpeg', 'image/webp', 'image/gif'].includes(file.type)
      && !/\.(jpe?g|png|webp|gif)$/i.test(file.name)) {
    alert('Выберите изображение JPG, PNG или WebP.');
    return;
  }

  const circle = field === 'avatar' || field === 'photo';
  const path = location.pathname;
  const blockType = document.getElementsByName(input.name.replace(/-image$/, '-block_type'))[0]?.value;
  const ratio = circle || field === 'logo' || path.includes('/portfolio/') || path.includes('/userportfolioitem/') ? 1
    : field === 'image' && (path.includes('/news/') || (path.includes('/page') && blockType !== 'hero')) ? 4 / 3
    : 16 / 9;
  const image = new Image();
  const url = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  }).catch(() => null);
  if (!url) {
    alert(`Не удалось прочитать файл ${file.name}. Попробуйте выбрать его ещё раз.`);
    return;
  }
  try {
    await new Promise((resolve, reject) => {
      image.onload = () => image.naturalWidth ? resolve() : reject(new Error('Image has no dimensions'));
      image.onerror = () => reject(new Error(`Browser cannot decode ${file.type || file.name}`));
      image.src = url;
    });
  } catch (error) {
    console.error('Image crop decode failed', { name: file.name, type: file.type, size: file.size, error });
    alert(`Не удалось открыть изображение ${file.name}. Сохраните фото как обычный JPG или PNG и попробуйте снова.`);
    return;
  }

  const dialog = document.createElement('dialog');
  dialog.setAttribute('aria-label', 'Выбор области изображения');
  dialog.style.cssText = 'border:0;border-radius:18px;padding:24px;max-width:min(95vw,680px);max-height:90vh;overflow:auto;width:100%;box-shadow:0 20px 60px #0005';
  dialog.innerHTML = '<h2 style="font:700 20px system-ui;margin:0 0 8px">Выберите видимую область</h2><p style="font:14px system-ui;color:#555;margin:0 0 16px">Перетащите рамку и измените её размер ползунком.</p><div data-stage style="position:relative;max-width:100%;margin:auto;touch-action:none;user-select:none"><img data-image alt="Загружаемое изображение" style="display:block;width:100%;height:100%"><div data-selection style="position:absolute;box-sizing:border-box;border:3px solid white;box-shadow:0 0 0 9999px #0007,0 0 0 1px #222;cursor:move;touch-action:none"></div></div><label style="display:block;font:14px system-ui;margin:18px 0">Размер области <input data-size type="range" min="25" max="100" value="100" style="width:100%"></label><div style="display:flex;justify-content:flex-end;gap:12px"><button data-cancel type="button" style="padding:10px 16px">Отмена</button><button data-save type="button" style="padding:10px 16px;border-radius:8px;background:#1d4ed8;color:white">Применить</button></div>';
  document.body.append(dialog);
  const stage = dialog.querySelector('[data-stage]');
  const displayed = dialog.querySelector('[data-image]');
  const selection = dialog.querySelector('[data-selection]');
  const size = dialog.querySelector('[data-size]');
  displayed.src = url;
  const stageWidth = Math.min(600, image.naturalWidth, window.innerHeight * 0.5 * image.naturalWidth / image.naturalHeight);
  const scale = stageWidth / image.naturalWidth;
  const stageHeight = image.naturalHeight * scale;
  stage.style.width = `${stageWidth}px`;
  stage.style.height = `${stageHeight}px`;
  selection.style.borderRadius = circle ? '50%' : '0';
  const maxWidth = Math.min(stageWidth, stageHeight * ratio);
  let width = maxWidth;
  let x = (stageWidth - width) / 2;
  let y = (stageHeight - width / ratio) / 2;
  const draw = () => {
    selection.style.left = `${x}px`;
    selection.style.top = `${y}px`;
    selection.style.width = `${width}px`;
    selection.style.height = `${width / ratio}px`;
  };
  draw();
  size.addEventListener('input', () => {
    const centerX = x + width / 2;
    const centerY = y + width / ratio / 2;
    width = maxWidth * Number(size.value) / 100;
    x = Math.max(0, Math.min(stageWidth - width, centerX - width / 2));
    y = Math.max(0, Math.min(stageHeight - width / ratio, centerY - width / ratio / 2));
    draw();
  });
  selection.addEventListener('pointerdown', (pointer) => {
    pointer.preventDefault();
    selection.setPointerCapture(pointer.pointerId);
    const startX = pointer.clientX;
    const startY = pointer.clientY;
    const initialX = x;
    const initialY = y;
    const move = (p) => {
      x = Math.max(0, Math.min(stageWidth - width, initialX + p.clientX - startX));
      y = Math.max(0, Math.min(stageHeight - width / ratio, initialY + p.clientY - startY));
      draw();
    };
    selection.addEventListener('pointermove', move);
    selection.addEventListener('pointerup', () => selection.removeEventListener('pointermove', move), { once: true });
  });
  const close = () => { if (dialog.close && dialog.open) dialog.close(); dialog.remove(); };
  dialog.querySelector('[data-cancel]').addEventListener('click', () => { input.value = ''; close(); });
  dialog.addEventListener('cancel', () => { input.value = ''; close(); });
  dialog.querySelector('[data-save]').addEventListener('click', async () => {
    const canvas = document.createElement('canvas');
    canvas.width = Math.min(1600, Math.round(width / scale));
    canvas.height = Math.round(canvas.width / ratio);
    canvas.getContext('2d').drawImage(image, x / scale, y / scale, width / scale, width / ratio / scale, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/webp', 0.9));
    if (!blob) return;
    const transfer = new DataTransfer();
    const extension = blob.type === 'image/webp' ? 'webp' : 'png';
    transfer.items.add(new File([blob], `${file.name.replace(/\.[^.]+$/, '')}-crop.${extension}`, { type: blob.type }));
    input.files = transfer.files;
    const preview = input.dataset.previewTarget && document.querySelector(input.dataset.previewTarget);
    if (preview) {
      const previewUrl = URL.createObjectURL(blob);
      if (preview instanceof HTMLImageElement) preview.src = previewUrl;
      else {
        preview.textContent = '';
        preview.style.backgroundImage = `url("${previewUrl}")`;
        preview.style.backgroundSize = 'cover';
      }
      preview.classList.remove('hidden');
    }
    close();
  });
  if (dialog.showModal) dialog.showModal();
  else {
    dialog.style.cssText += ';position:fixed;z-index:9999;top:50%;left:50%;transform:translate(-50%,-50%)';
    dialog.setAttribute('open', '');
  }
});
