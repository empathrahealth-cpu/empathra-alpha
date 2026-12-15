import { createWorker, type Worker } from 'tesseract.js';

function readIdentifier(text: string, label: RegExp) {
  const value = text.match(label)?.[1] ?? '';
  return /\d/.test(value) ? value : '';
}

export async function scanInsuranceCard(preview: string, signal: AbortSignal) {
  const photo = new Image();
  photo.src = preview;
  await photo.decode();
  signal.throwIfAborted();

  const scale = Math.min(1, 1800 / Math.max(photo.width, photo.height));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(photo.width * scale));
  canvas.height = Math.max(1, Math.round(photo.height * scale));
  const context = canvas.getContext('2d', { alpha: false });
  if (!context) throw new Error('Image processing is unavailable');
  context.fillStyle = 'white';
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(photo, 0, 0, canvas.width, canvas.height);

  const assets = '/figma-caller/ocr';
  let worker: Worker | undefined;
  const stop = () => { void worker?.terminate(); };
  signal.addEventListener('abort', stop, { once: true });
  try {
    worker = await createWorker('eng', 1, {
      workerPath: assets + '/worker.min.js',
      corePath: assets + '/tesseract-core-lstm.wasm.js',
      langPath: assets,
      workerBlobURL: false,
      cacheMethod: 'none',
      errorHandler: () => {},
    });
    signal.throwIfAborted();
    const { data: { text } } = await worker.recognize(canvas);
    const payers = [
      { plan: 'Aetna', pattern: /\bAETNA\b/i },
      { plan: 'Cigna', pattern: /\bCIGNA\b/i },
      { plan: 'Blue Cross', pattern: /\b(?:BLUE\s+CROSS|BLUE\s+SHIELD|BCBS)\b/i },
    ].filter(({ pattern }) => pattern.test(text));
    return {
      payer: payers.length === 1 ? payers[0].plan : '',
      memberId: readIdentifier(text, /\b(?:member|subscriber)\s*(?:id|identification|number|#)(?:\s+number)?[ :#]*\s*([A-Z0-9-]{3,})/i),
      groupNumber: readIdentifier(text, /\b(?:group|grp)\s*(?:number|no\.?|id|#)?[ :#]*\s*([A-Z0-9-]{3,})/i),
    };
  } finally {
    signal.removeEventListener('abort', stop);
    stop();
  }
}
