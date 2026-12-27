import { readFileSync } from 'node:fs';

/** One object per story. Each starts its own service and page, and stops them. */

const settled = (page) => page.waitForTimeout(80);

const load = async (page, file) => {
  await page.setInputFiles('input[type=file]', file);
  await page.waitForSelector('.frame img');
};

/** Boxes in original pixels, read back from what is drawn on screen. */
const drawn = (page) =>
  page.evaluate(() => {
    const image = document.querySelector('.frame img');
    const picture = image.getBoundingClientRect();
    const scale = image.naturalWidth / picture.width;
    return Object.fromEntries(
      [...document.querySelectorAll('.overlay .box[data-key]')].map((g) => {
        const r = g.querySelector('.line').getBoundingClientRect();
        // getBoundingClientRect of an SVG rect includes no stroke in Chromium.
        const at = [r.left - picture.left, r.top - picture.top, r.right - picture.left, r.bottom - picture.top];
        return [g.dataset.key, at.map((v) => v * scale)];
      }),
    );
  });

const near = (a, b, slack) => a && a.every((value, i) => Math.abs(value - b[i]) <= slack);

const fields = async (page) => Promise.all((await page.locator('fieldset input').all()).map(async (f) => Number(await f.inputValue())));

async function dragTo(page, from, to, steps = 6) {
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(to.x, to.y, { steps });
  await page.mouse.up();
  await settled(page);
}

/** Middle of a handle on screen. */
const handle = async (page, name) => {
  const box = await page.locator(`.handle.${name} .knob`).boundingBox();
  return { x: box.x + box.width / 2, y: box.y + box.height / 2, size: box.width };
};

const place = async (page, share) => {
  const box = await page.locator('.frame img').boundingBox();
  return { x: box.x + box.width * share[0], y: box.y + box.height * share[1] };
};

const row = (page, name) => page.locator('.row', { hasText: name });
const status = (page) => page.locator('.bar [role=status]').innerText();

export const flows = {
  async 'manual review without a model'({ open, file, check, shot, reviews }) {
    const { page, stop } = await open();
    const errors = [];
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    page.on('pageerror', (e) => errors.push(String(e)));
    await page.waitForSelector('text=Buka foto rontgen dada');
    await shot(page, '01-empty');

    await page.setInputFiles('input[type=file]', file('rusak.png'));
    await page.waitForSelector('.over .problem');
    check('a broken file is explained', (await page.innerText('.over')).includes('bukan'));
    await load(page, file('rahasia_uji.dcm'));
    await page.waitForSelector('text=Temuan otomatis belum tersedia');
    // The two other ways to open a file.
    const picker = page.waitForEvent('filechooser');
    await page.keyboard.press('Control+o');
    await (await picker).setFiles(file('kecil.jpg'));
    await page.waitForSelector('text=JPEG, 900 x 1080');
    check('Ctrl+O opens a file', true);
    const bytes = readFileSync(file('rahasia_uji.dcm')).toString('base64');
    const dropped = await page.evaluateHandle((text) => {
      const data = new DataTransfer();
      data.items.add(new File([Uint8Array.from(atob(text), (c) => c.charCodeAt(0))], 'jatuh.dcm'));
      return data;
    }, bytes);
    await page.dispatchEvent('.film', 'drop', { dataTransfer: dropped });
    await page.waitForSelector('text=DICOM, 2000 x 2400');
    check('a dropped DICOM opens', (await page.innerText('header')).includes('DICOM, 2000 x 2400'));
    const visible = async () => (await page.title()) + (await page.evaluate(() => document.body.innerText));
    check('no patient on the main screen', !/rahasia|uji-12345/i.test(await visible()), await visible());
    await shot(page, '02-opened');

    // Details
    await page.keyboard.press('i');
    await page.waitForSelector('.drawer');
    check('details show the tags', (await page.innerText('.drawer')).includes('RAHASIA UJI'));
    await shot(page, '03-details');
    await page.getByRole('button', { name: 'Lihat semua tag' }).click();
    await page.getByLabel('Cari tag').fill('kvp');
    check('all tags can be searched', (await page.locator('.drawer dl > div').count()) === 1);
    await shot(page, '04-all-tags');
    await page.keyboard.press('Escape'); // leaves the field
    await page.keyboard.press('Escape');
    check('Esc closes the details', (await page.locator('.drawer').count()) === 0);

    // Draw, name, move, resize
    await page.keyboard.press('n');
    await dragTo(page, await place(page, [0.15, 0.7]), await place(page, [0.4, 0.85]));
    check('a new box asks for its name', await page.getByLabel('Cari jenis temuan').evaluate((n) => n === document.activeElement));
    await shot(page, '05-new-box');
    await page.keyboard.type('efusi');
    await page.keyboard.press('Enter');
    await row(page, 'Pleural effusion').waitFor();
    check('side and zone follow the box', (await row(page, 'Pleural effusion').innerText()).includes('kanan pasien, zona bawah'));
    check('drawn where the pointer was', near((await drawn(page)).D1, [300, 1680, 800, 2040], 6), JSON.stringify(await drawn(page)));

    const before = (await drawn(page)).D1;
    const east = await handle(page, 'e');
    await dragTo(page, east, { x: east.x + 60, y: east.y });
    const wider = (await drawn(page)).D1;
    check('a handle moves one edge', wider[2] > before[2] + 50 && near([wider[0], wider[1], wider[3]], [before[0], before[1], before[3]], 1.5));
    const west = await place(page, [0.9, 0.5]);
    await dragTo(page, await handle(page, 'w'), west);
    const turned = await fields(page);
    check('dragged across the other edge, the box turns over', turned[0] > before[2] && turned[2] > 0, String(turned));
    check('the side follows', (await row(page, 'Pleural effusion').innerText()).includes('kiri pasien'));
    await page.keyboard.press('Control+z');
    await page.keyboard.press('Control+z');
    check('undo twice brings the first box back', near((await drawn(page)).D1, before, 1.5));
    await page.keyboard.press('Control+y');
    check('redo', near((await drawn(page)).D1, wider, 1.5));
    await page.keyboard.press('Control+z');

    const size = (await handle(page, 'se')).size;
    const [left] = await fields(page);
    const film = await place(page, [0.3, 0.75]);
    await page.mouse.move(film.x, film.y);
    await page.mouse.wheel(0, -900);
    await settled(page);
    check('handles keep their size when zoomed', Math.abs((await handle(page, 'se')).size - size) < 0.6);
    check('zooming changes no box', (await fields(page))[0] === left);
    check('aligned when zoomed', near((await drawn(page)).D1, before, 1.5), JSON.stringify(await drawn(page)));
    await shot(page, '06-zoomed');
    await page.keyboard.press('ArrowRight');
    check('an arrow key moves by what one screen pixel is', (await fields(page))[0] === left + 1, String(await fields(page)));
    await page.keyboard.press('f');
    await page.keyboard.press('Shift+ArrowRight');
    await settled(page);
    check('Shift moves further', (await fields(page))[0] >= left + 20, String(await fields(page)));

    await page.keyboard.press('1');
    await settled(page);
    check('100%', (await page.innerText('footer')).includes('Zum 100%'), await page.innerText('footer'));
    await page.keyboard.press('f');

    // Esc during a drag
    const spot = await handle(page, 'n');
    const height = (await fields(page))[3];
    await page.mouse.move(spot.x, spot.y);
    await page.mouse.down();
    await page.mouse.move(spot.x, spot.y - 50, { steps: 4 });
    await page.keyboard.press('Escape');
    await page.mouse.up();
    check('Esc takes a drag back', (await fields(page))[3] === height);

    // Without a mouse
    await page.getByRole('button', { name: 'Tambah', exact: true }).click();
    await page.getByRole('button', { name: 'Letakkan kotak di tengah foto' }).click();
    await page.keyboard.type('nodul');
    await page.keyboard.press('Enter');
    await page.getByLabel('Kiri').fill('1360');
    await page.getByLabel('Atas').fill('580');
    await page.getByLabel('Lebar').fill('160');
    await page.getByLabel('Tinggi').fill('160');
    await page.keyboard.press('Enter');
    await page.getByLabel('Catatan temuan').fill('Batas tegas.');
    check('typed position', near((await drawn(page)).D2, [1360, 580, 1520, 740], 1.5), JSON.stringify(await drawn(page)));
    await page.keyboard.press('Escape');
    await settled(page);
    await shot(page, '07-edited');

    // Brightness and contrast change the film only
    const boxes = JSON.stringify(await drawn(page));
    await page.keyboard.press('w');
    const a = await place(page, [0.5, 0.5]);
    await dragTo(page, a, { x: a.x + 90, y: a.y - 40 });
    await page.keyboard.press('x');
    check('brightness, contrast and invert are on', await page.locator('img.windowed').count());
    check('and leave the boxes alone', JSON.stringify(await drawn(page)) === boxes);
    await shot(page, '08-window');
    await page.getByRole('button', { name: 'Kembalikan' }).click();
    check('one click resets them', (await page.locator('img.windowed').count()) === 0);
    await page.keyboard.press('v');

    // Save, conflict, final, reopen
    check('unsaved is said', (await status(page)).includes('belum disimpan'));
    await page.keyboard.press('Control+s');
    await page.waitForSelector('text=Draf tersimpan');
    check('one file', reviews().length === 1, String(reviews()));
    await page.setInputFiles('input[type=file]', file('sintetis.png'));
    await page.waitForSelector('text=PNG, 2000 x 2400');
    check('another file starts empty', (await page.locator('.row').count()) === 0);
    await page.setInputFiles('input[type=file]', file('rahasia_uji.dcm'));
    await page.waitForSelector('text=DICOM, 2000 x 2400');
    check('the review is there again', (await page.locator('.row').count()) === 2);
    check('with its note', (await row(page, 'Nodule/Mass').innerText()).includes('Batas tegas.'));

    await row(page, 'Nodule/Mass').click();
    await page.keyboard.press('Delete');
    check('Delete removes', (await page.locator('.row').count()) === 1);
    await page.setInputFiles('input[type=file]', file('sintetis.png'));
    await page.waitForSelector('text=Simpan perubahan dulu?');
    await shot(page, '09-unsaved');
    await page.getByRole('button', { name: 'Batal', exact: true }).click();
    check('staying keeps the picture', (await page.innerText('header')).includes('DICOM'));

    await page.getByRole('button', { name: 'Selesai ditinjau' }).click();
    check('final needs a name', await page.locator('dialog .primary').isDisabled());
    await page.getByLabel('Nama peninjau').fill('dr. Contoh');
    await shot(page, '10-final');
    await page.keyboard.press('Enter');
    await page.waitForSelector('text=Selesai ditinjau, dr. Contoh');
    check('three revisions at most', reviews().length === 2, String(reviews()));
    check('no errors in the console', errors.filter((e) => !/415|409/.test(e)).length === 0, errors.join('\n'));
    await stop();
  },

  async 'normal X-ray, conflict and warning'({ open, file, check, shot }) {
    const first = await open();
    const { page } = first;
    await load(page, file('samping.dcm'));
    check('a warning is visible', (await page.innerText('.panel')).includes('bukan tampak depan'));
    await shot(page, '11-warning');
    // A second window on the same picture saves first.
    const second = await open();
    await load(second.page, file('samping.dcm'));
    await second.page.getByLabel('Catatan umum').fill('Dari jendela lain');
    await second.page.keyboard.press('Control+s');
    await second.page.waitForSelector('text=Draf tersimpan');
    await second.stop();

    await page.getByRole('button', { name: 'Selesai ditinjau' }).click();
    await page.waitForSelector('text=Simpan sebagai foto normal?');
    await page.getByLabel('Nama peninjau').fill('dr. Contoh');
    await page.getByRole('button', { name: 'Simpan sebagai normal' }).click();
    await page.waitForSelector('text=Ada tinjauan yang lebih baru');
    await shot(page, '12-conflict');
    await page.getByRole('button', { name: /Simpan versi saya/ }).click();
    await page.waitForSelector('text=Selesai ditinjau, dr. Contoh');
    check('saved on top', (await status(page)).includes('revisi 2'), await status(page));
    await first.stop();
  },

  async 'with a detector and questions'({ open, inApp, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' }, { width: 1920, height: 1000 });
    await load(page, file('rahasia_uji.dcm'));
    await page.waitForSelector('text=AI sedang memeriksa foto');
    await page.waitForSelector('.row');
    check('three AI findings', (await page.locator('.row').count()) === 3);
    check('nothing to save yet', !(await status(page)).includes('belum disimpan'));
    await shot(page, '13-ai');

    if (!inApp) await page.setViewportSize({ width: 1280, height: 420 });
    await settled(page);
    await page.locator('.tag[data-key=D3]').click();
    await settled(page);
    check('picking a box shows its row', await page.evaluate(() => {
      const [row, panel] = ['li.open', '.content'].map((s) => document.querySelector(s).getBoundingClientRect());
      return row.top >= panel.top - 1 && row.top < panel.bottom - 40;
    }));
    await page.keyboard.press('Escape');
    if (!inApp) await page.setViewportSize({ width: 1920, height: 1000 });
    await settled(page);

    await row(page, 'Cardiomegaly').click();
    const corner = await handle(page, 'nw');
    await dragTo(page, corner, { x: corner.x - 40, y: corner.y - 30 });
    const text = await row(page, 'Cardiomegaly').innerText();
    check('an edited box loses the score', text.includes('diubah dokter') && !text.includes('Skor AI'), text);
    await row(page, 'Nodule/Mass').click();
    await page.keyboard.press('Delete');
    check('a removed AI finding is listed', (await page.innerText('.panel')).includes('Temuan AI yang Anda hapus'));
    await page.keyboard.press('n');
    await dragTo(page, await place(page, [0.62, 0.62]), await place(page, [0.8, 0.8]));
    await page.keyboard.type('opasitas');
    await page.keyboard.press('Enter');
    await page.keyboard.press('Escape');
    await page.keyboard.press('a');
    check("the AI's own boxes can be shown", (await page.locator('.box.original').count()) === 3);
    await shot(page, '14-ai-and-doctor');
    await page.getByRole('button', { name: 'Pulihkan Nodule/Mass' }).click();
    check('and restored', (await page.locator('.row').count()) === 4);
    await row(page, 'Cardiomegaly').click();
    await page.getByRole('button', { name: 'Kembalikan ke versi AI' }).click();
    check('reverting brings the score back', (await row(page, 'Cardiomegaly').innerText()).includes('Skor AI 0,74'));

    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    await page.getByLabel('Pertanyaan tentang foto ini').fill('Di mana efusi pleura?');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.flag');
    check('the flag is in sight', await page.locator('.flag').isVisible());
    await shot(page, '15-answer');
    await stop();
  },

  async 'demo'({ open, file, check, shot }) {
    const { page, stop } = await open();
    await page.getByRole('button', { name: 'Pengaturan' }).click();
    await shot(page, '16-settings');
    await page.getByRole('button', { name: 'Buka demo' }).click();
    await page.waitForSelector('.row');
    check('labelled', (await page.innerText('header')).includes('Demo: gambar dan temuan buatan'));
    await shot(page, '17-demo');
    await load(page, file('kecil.jpg'));
    await page.waitForSelector('text=JPEG, 900 x 1080');
    check('a real file ends the demo', !(await page.innerText('header')).includes('Demo') && (await page.locator('.row').count()) === 0);
    await stop();
  },

  async 'window and service'({ open, inApp, clickClose, servicesLeft, file, check, shot }) {
    if (!inApp) return;
    // A start that fails, and works when tried again. A slow start shows the calm state.
    const failing = await open({ E2E_FAIL: 'once' });
    await failing.page.waitForSelector('text=Layanan tidak berjalan');
    await shot(failing.page, '20-failed');
    await failing.page.getByRole('button', { name: 'Coba lagi' }).click();
    await failing.page.waitForSelector('text=Buka foto rontgen dada');
    check('trying again works', true);

    // Closing with unsaved work asks first.
    const { page, app, ended } = failing;
    await load(page, file('rahasia_uji.dcm'));
    await page.getByLabel('Catatan umum').fill('belum disimpan');
    clickClose(app);
    await page.waitForSelector('text=Simpan perubahan dulu?');
    await page.getByRole('button', { name: 'Batal', exact: true }).click();
    check('Batal keeps the window', app.exitCode === null);
    clickClose(app);
    await page.getByRole('button', { name: 'Simpan draf' }).last().click();
    await ended;
    check('the window closes after saving', app.exitCode === 0, String(app.exitCode));
    check('and takes the service with it', servicesLeft().length === 0, String(servicesLeft()));

    const slow = await open({ E2E_FAIL: 'slow' });
    check('the window is there before the service', await slow.page.locator('h1', { hasText: 'Menyiapkan layanan' }).isVisible());
    await shot(slow.page, '21-starting');
    await load(slow.page, file('rahasia_uji.dcm')); // waits for the service
    check('the saved note is back', (await slow.page.getByLabel('Catatan umum').inputValue()) === 'belum disimpan');
    slow.app.kill(); // like a crash
    await slow.ended;
    await new Promise((done) => setTimeout(done, 1500));
    check('a crash of the app also ends the service', servicesLeft().length === 0, String(servicesLeft()));
  },

  async 'the service dies'({ open, inApp, servicesLeft, file, check, shot, killServices }) {
    if (!inApp) return;
    const { page, stop } = await open();
    await load(page, file('sintetis.png'));
    await page.getByLabel('Catatan umum').fill('jangan hilang');
    killServices();
    await page.keyboard.press('Escape');
    await page.keyboard.press('Control+s');
    await page.waitForSelector('.panel .problem');
    await shot(page, '22-service-died');
    await page.locator('.panel .problem button', { hasText: /ulang|lagi/i }).first().click();
    await page.waitForFunction(() => !document.querySelector('header [role=status]'));
    check('one service again', servicesLeft().length > 0);
    check('the work is still there', (await page.getByLabel('Catatan umum').inputValue()) === 'jangan hilang');
    await page.keyboard.press('Control+s');
    await page.waitForSelector('text=Draf tersimpan');
    check('and can be saved', true);
    await stop();
  },

  async 'tooltips'({ open, file, shot }) {
    const { page, stop } = await open({}, { width: 1280, height: 720 });
    await load(page, file('sintetis.png'));
    await page.getByRole('button', { name: 'Tambah', exact: true }).click();
    await page.getByRole('button', { name: 'Letakkan kotak di tengah foto' }).click();
    await page.keyboard.type('efusi');
    await page.keyboard.press('Enter');
    for (const [i, name] of ['Kotak asli AI', 'Tambah', 'Simpan draf', 'Pengaturan', 'Hapus', 'Buka'].entries()) {
      await page.getByRole('button', { name, exact: true }).hover({ force: true });
      await settled(page);
      await shot(page, `30-tip-${i}`);
    }
    await stop();
  },

  async 'sizes and scaling'({ open, inApp, file, check, shot }) {
    if (inApp) return;
    for (const [name, size, scale] of [
      ['1920x1080 at 100%', { width: 1920, height: 1010 }, 1],
      ['1920x1080 at 150%', { width: 1280, height: 650 }, 1.5],
      ['1280x720 at 125%', { width: 1024, height: 560 }, 1.25],
    ]) {
      const { page, stop } = await open({ E2E_MODELS: '1' }, size, scale);
      await load(page, file('sintetis.png'));
      await row(page, 'Pleural effusion').click();
      await settled(page);
      check(`${name}: aligned`, near((await drawn(page)).D1, [300, 1699, 890, 2100], 2), JSON.stringify(await drawn(page)));
      const cut = await page.evaluate(() =>
        [...document.querySelectorAll('header button, .rail button, .bar button, .tabs button, footer span')]
          .filter((n) => {
            const r = n.getBoundingClientRect();
            return r.right > innerWidth + 0.5 || r.bottom > innerHeight + 0.5 || n.scrollWidth > n.clientWidth + 1;
          })
          .map((n) => n.textContent.trim() || n.ariaLabel),
      );
      check(`${name}: every control is on screen`, cut.length === 0, cut.join(', '));
      await shot(page, `18-${size.width}x${size.height}`);
      await stop();
    }
  },
};
