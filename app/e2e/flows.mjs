import { cpSync, readFileSync, renameSync } from 'node:fs';
import { win32 } from 'node:path';

/** One object per story. Each starts its own service and page, and stops them. */

const ONE = 'input[type=file]:not(.folder)';
const FOLDER = 'input.folder';

const settled = (page) => page.waitForTimeout(80);

const load = async (page, file) => {
  await page.setInputFiles(ONE, file);
  await page.waitForSelector('.frame img');
};

/** Chooses a folder on the home screen, and opens all of its pictures. */
const openFolder = async (page, folder) => {
  await page.setInputFiles(FOLDER, folder);
  await page.getByRole('button', { name: /^Tinjau \d/ }).click();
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

// ---- the list of pictures ----

// Read with textContent: rows out of sight are not rendered, so innerText leaves them out.
const list = (page) => page.locator('.cases');
const listed = (page) => page.locator('[data-case]').evaluateAll((rows) => rows.map((r) => Number(r.dataset.case)));
const caseRow = (page, number) => page.locator(`[data-case="${number}"]`);
const openNumber = async (page) => Number(await page.locator('[aria-current=true]').getAttribute('data-case'));
const screened = async (page, timeout = 60000) => {
  await list(page).waitFor();
  await page.waitForSelector('.cases progress', { state: 'detached', timeout });
};
const sameList = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** Opened: the header, the row and the picture agree. */
const caseOpen = (page, number) =>
  page.waitForFunction(
    (n) => document.querySelector('header p')?.innerText.startsWith(`Foto ${n} dari`) && document.querySelector('.frame img')?.complete,
    number,
  );

/**
 * What the order must be, worked out here again from the invented findings: file 7 is broken and
 * 23 is a side view, then by level and the score of the findings with that level, and at the end
 * those without a finding.
 */
function expected(found, levels = {}) {
  const rank = { high: 3, medium: 2, low: 0 };
  const cases = found
    .filter(({ name }) => name.startsWith('rahasia'))
    .map(({ name, findings }) => {
      const level = Math.max(-1, ...findings.map(([label]) => rank[levels[label]] ?? 1));
      const urgent = findings.filter(([label]) => (rank[levels[label]] ?? 1) === level);
      return { number: Number(name.match(/\d+/)[0]), level, score: Math.max(0, ...urgent.map(([, score]) => score)) };
    })
    .filter(({ number }) => number !== 23);
  cases.sort((a, b) => b.level - a.level || b.score - a.score || a.number - b.number);
  return [7, 23, ...cases.map((c) => c.number)];
}

export const flows = {
  async 'manual review without a model'({ open, inApp, answerDialog, file, check, shot, reviews }) {
    const { page, app, stop } = await open();
    const errors = [];
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    page.on('pageerror', (e) => errors.push(String(e)));
    await page.waitForSelector('text=Buka foto rontgen dada');
    await shot(page, '01-empty');

    await page.setInputFiles(ONE, file('rusak.png'));
    await page.waitForSelector('.over .problem');
    check('a broken file is explained', (await page.innerText('.over')).includes('bukan'));
    await load(page, file('rahasia_uji.dcm'));
    await page.waitForSelector('text=Temuan otomatis belum tersedia');
    // The two other ways to open a file.
    if (inApp) {
      await page.keyboard.press('Control+o');
      answerDialog(app, win32.normalize(file('kecil.jpg')));
    } else {
      const picker = page.waitForEvent('filechooser');
      await page.keyboard.press('Control+o');
      await (await picker).setFiles(file('kecil.jpg'));
    }
    await page.waitForSelector('text=JPEG, 900 x 1080');
    check('Ctrl+O opens a file', true);
    const bytes = readFileSync(file('rahasia_uji.dcm')).toString('base64');
    const dropped = await page.evaluateHandle((text) => {
      const data = new DataTransfer();
      data.items.add(new File([Uint8Array.from(atob(text), (c) => c.charCodeAt(0))], 'jatuh.dcm'));
      return data;
    }, bytes);
    await page.dispatchEvent('main', 'drop', { dataTransfer: dropped });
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
    await page.setInputFiles(ONE, file('sintetis.png'));
    await page.waitForSelector('text=PNG, 2000 x 2400');
    check('another file starts empty', (await page.locator('.row').count()) === 0);
    await page.setInputFiles(ONE, file('rahasia_uji.dcm'));
    await page.waitForSelector('text=DICOM, 2000 x 2400');
    check('the review is there again', (await page.locator('.row').count()) === 2);
    check('with its note', (await row(page, 'Nodule/Mass').innerText()).includes('Batas tegas.'));

    await row(page, 'Nodule/Mass').click();
    await page.keyboard.press('Delete');
    check('Delete removes', (await page.locator('.row').count()) === 1);
    await page.setInputFiles(ONE, file('sintetis.png'));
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
    await page.waitForSelector('.answer');
    check('the verdict is in sight', await page.locator('.answer .status').isVisible());
    check('and MedGemma, which says the other side, is not', !(await page.innerText('.answer')).includes('sisi kiri'), await page.innerText('.answer'));
    await shot(page, '15-answer');
    await stop();
  },

  async 'the second opinion'({ open, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' }, { width: 1920, height: 1000 });
    await load(page, file('rahasia_uji.dcm'));
    await page.waitForSelector('div.possible');
    check('the boxes are untouched', (await page.locator('.row').count()) === 3 && !(await status(page)).includes('belum disimpan'));
    const said = await page.locator('div.possible').innerText();
    check('said above the list, with what it is worth', said.includes('Kemungkinan Atelectasis') && said.includes('32 dari 100'), said);
    await shot(page, '19-classes');
    const chances = page.locator('details', { hasText: 'Peluang jenis temuan lain' });
    check('the numbers are out of the way', !(await chances.locator('li').first().isVisible()));
    await chances.locator('summary').click();
    check('all kinds without a box, the suspicion first', (await chances.locator('li').count()) === 11 && (await chances.locator('li').first().innerText()).startsWith('Atelectasis'));
    check('nothing sticks out', await chances.evaluate((e) => e.scrollWidth <= e.clientWidth));
    await shot(page, '19-classes-all');
    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    await page.getByLabel('Pertanyaan tentang foto ini').fill('Apakah ada atelektasis?');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.answer');
    check('"Mungkin ada"', (await page.innerText('.answer .status')).trim() === 'Mungkin ada' && (await page.locator('.status.warn').count()) === 1);
    await shot(page, '19-classes-answer');
    await stop();
  },

  async 'the photo in words'({ open, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' }, { width: 1920, height: 1000 });
    await load(page, file('rahasia_uji.dcm'));
    const section = page.getByRole('region', { name: 'Deskripsi foto' });
    await section.getByText('AI sedang membaca foto').waitFor();
    check('the boxes do not wait for it', (await page.locator('.row').count()) === 3);
    await shot(page, '23-describing');
    // A question comes first: the description stops, and starts again after the answer.
    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    await page.getByLabel('Pertanyaan tentang foto ini').fill('Apakah ada pneumonia?');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.answer');
    const answer = await page.innerText('.answer');
    check('its own look is the answer, to be confirmed', answer.includes('terdapat jantung') && answer.includes('Mohon dikonfirmasi pada foto dan data klinis') && !answer.includes('belum diuji'), answer);
    await page.getByRole('tab', { name: 'Temuan' }).click();
    await section.locator('dd').first().waitFor();
    const said = await section.innerText();
    check('all four parts', (await section.locator('dt').allInnerTexts()).join('') === 'Paru:Pleura dan diafragma:Jantung dan mediastinum:Tulang dan jaringan lunak:', said);
    check('it names the box, and does not deny it', said.includes('Tampak Pleural effusion (sisi kanan, zona bawah)') && !said.includes('Tidak ada efusi'), said);
    check('and it has to be confirmed', said.includes('Mohon dikonfirmasi pada foto'), said);
    check('nothing sticks out', await section.evaluate((e) => e.scrollWidth <= e.clientWidth));
    check('it is no change of the review', !(await status(page)).includes('belum disimpan'));
    await shot(page, '23-described');
    await section.locator('summary').click();
    check('folded away, the suspicion stays', !(await section.locator('dd').first().isVisible()) && (await section.locator('div.possible').isVisible()));
    await shot(page, '23-folded');
    await stop();
  },

  /** The owner's three examples: the boxes answer only the one about findings. */
  async 'any question'({ open, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' });
    await load(page, file('rahasia_uji.dcm'));
    await page.waitForSelector('.row');
    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    await shot(page, '20-ask');
    const ask = async (question) => {
      await page.getByLabel('Pertanyaan tentang foto ini').fill(question);
      await page.keyboard.press('Enter');
      await page.locator('.answer', { hasText: question }).waitFor();
      return [(await page.innerText('.answer .status')).trim(), await page.innerText('.answer'), await page.locator('.status.warn').count()];
    };
    for (const question of ['Organ apa yang ada di bagian tengah dada?', 'Apakah kelainan kadar lemak dalam darah dapat diketahui dari foto ini?']) {
      const [heading, text, flags] = await ask(question);
      check(question, heading === 'Jawaban AI' && text.includes('Di bagian tengah dada terdapat jantung.') && !text.includes('json') && text.includes('bisa salah') && !flags, text);
    }
    await shot(page, '20-ask-free');
    const [heading, text] = await ask('Apakah ada kelainan pada kedua parenchym?');
    check('only the finding in the lung counts', heading === 'Ditemukan' && text.includes('Tampak 1 temuan: Nodule/Mass'), text);
    check('and the others are named', text.includes('Temuan lain pada foto: Pleural effusion'), text);
    await shot(page, '20-ask-region');
    const [, , warned] = await ask('Apakah ada patah tulang rusuk?');
    check('a claim about the patient carries a warning', warned === 1);
    await shot(page, '20-ask-claim');
    await stop();
  },

  async 'suggested questions'({ open, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' });
    await load(page, file('rahasia_uji.dcm'));
    await page.waitForSelector('div.possible');
    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    const labels = page.getByRole('list', { name: 'Saran pertanyaan' }).getByRole('button');
    const texts = async () => (await labels.allInnerTexts()).map((text) => text.trim());
    const first = await texts();
    check('about what is on this photo', first.length === 5 && first[1] === 'Apakah ada atelektasis?' && first.includes('Apa saja penyebab efusi pleura?'), first.join(' | '));
    check('with the colour of the box', (await labels.nth(2).locator('i').evaluate((e) => getComputedStyle(e).backgroundColor)) === 'rgb(132, 159, 255)');
    check('nothing sticks out', await page.locator('.suggestions').evaluate((e) => e.scrollWidth <= e.clientWidth));
    await shot(page, '22-suggestions');

    await labels.nth(1).click();
    await page.locator('.answer', { hasText: 'Apakah ada atelektasis?' }).waitFor();
    const next = await texts();
    check('one click asks', (await page.innerText('.answer .status')).trim() === 'Mungkin ada');
    check('then three others, one of them a follow-up', next.length === 3 && !next.includes('Apakah ada atelektasis?') && next.some((text) => text.includes('atelektasis')), next.join(' | '));
    check('the answer is in sight', await page.locator('.answer .status').evaluate((e) => e.getBoundingClientRect().bottom < innerHeight));
    check('the keyboard goes on in the field', (await page.evaluate(() => document.activeElement.id)) === 'question');
    await shot(page, '22-suggestions-after');

    await page.locator('.boxes button').first().click();
    check('about the box once one is chosen', (await texts()).join() === 'Jelaskan temuan ini.,Apa arti temuan ini?,Apa saja kemungkinan penyebabnya?', (await texts()).join());
    await labels.first().click();
    await page.locator('.answer', { hasText: 'Jelaskan temuan ini.' }).waitFor();
    check('and only what was not asked about it', !(await texts()).includes('Jelaskan temuan ini.'));
    await shot(page, '22-suggestions-box');
    await stop();
  },

  async 'pointing to a box'({ open, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' });
    await load(page, file('rahasia_uji.dcm'));
    await page.waitForSelector('.row');
    const colors = () => page.$$eval('.overlay .box[data-key]', (all) => all.map((g) => getComputedStyle(g.querySelector('.line')).stroke));
    check('every kind has its own colour', new Set(await colors()).size === 3, (await colors()).join());
    const marks = await page.$$eval('.row .mark', (all) => all.map((m) => getComputedStyle(m).backgroundColor));
    check('the same in the list as on the film', marks.sort().join() === (await colors()).sort().join(), marks.join());

    // From the list of findings.
    await row(page, 'Nodule/Mass').click();
    await page.locator('li.open').getByRole('button', { name: 'Tanyakan' }).click();
    const chosen = page.locator('.boxes [aria-pressed=true]');
    check('it is chosen, and the question field is ready', (await chosen.innerText()).includes('Nodule/Mass') && (await page.evaluate(() => document.activeElement.id)) === 'question');
    await page.getByRole('button', { name: 'Jelaskan temuan ini.' }).click();
    await page.waitForSelector('.answer');
    let answer = await page.innerText('.answer');
    check('the answer is about this box', answer.includes('Tentang kotak 3') && answer.includes('Kotak 3: Nodule/Mass (sisi kiri, zona atas). Batasnya tampak tegas.'), answer);
    check('and says what the box is worth', answer.includes('46 dari 100 kasus'), answer);
    await shot(page, '21-point');

    // On the film: a click points, a drag moves the picture, and no box is changed by either.
    const before = await drawn(page);
    const middle = async (key) => {
      const b = await page.locator(`.box[data-key=${key}] .line`).boundingBox();
      return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
    };
    const nodule = await middle('D3');
    await page.mouse.click(nodule.x, nodule.y);
    check('a click takes it back', (await chosen.count()) === 0);
    const effusion = await middle('D1');
    await page.mouse.click(effusion.x, effusion.y);
    check('and points to another', (await chosen.innerText()).includes('Pleural effusion'));
    await dragTo(page, effusion, { x: effusion.x + 40, y: effusion.y + 20 });
    check('a drag does not', (await chosen.count()) === 1);
    check('no box is changed', Object.entries(before).every(([key, box]) => near(box, before[key], 0.5)) && !(await status(page)).includes('belum disimpan'));

    // By its number, and a number that is not there.
    await page.getByLabel('Pertanyaan tentang foto ini').fill('Apa beda kotak 2 dengan kotak ini?');
    await page.keyboard.press('Enter');
    await page.locator('.answer', { hasText: 'kotak 2 dengan' }).waitFor();
    answer = await page.innerText('.answer');
    check('a number in the question points too', answer.includes('Tentang kotak 1 dan 2'), answer);
    await shot(page, '21-point-two');
    await page.getByLabel('Pertanyaan tentang foto ini').fill('Apa arti kotak 8?');
    await page.keyboard.press('Enter');
    await page.waitForSelector('text=Tidak ada kotak 8 pada foto ini.');
    await stop();
  },

  /** The same models for someone who takes their time: everything is loaded before it is needed. */
  async 'the real models, loaded early'({ open, repo, file, check }) {
    const start = Date.now();
    const { page, stop } = await open({ CXR_HOME: repo });
    const since = (from) => ((Date.now() - from) / 1000).toFixed(1);
    console.log('       the app is open after', since(start), 's');
    const prepared = await page.waitForResponse((r) => r.url().endsWith('/prepare') && r.request().method() === 'POST', { timeout: 120000 });
    console.log('       all models are ready after', since(start), 's');
    const { ready } = await prepared.json();
    check('boxes, classification and MedGemma are loaded', ready.detector && ready.classifier && ready.vlm, JSON.stringify(ready));
    let from = Date.now();
    await load(page, file('rahasia_uji.dcm'));
    await page.locator('.panel', { hasText: /Skor AI|Tidak ada temuan yang dapat ditandai|Kemungkinan/ }).waitFor({ timeout: 90000 });
    console.log('       boxes after', since(from), 's, the first time');
    await page.locator('details', { hasText: 'Peluang jenis temuan lain' }).waitFor({ timeout: 90000 });
    console.log('       with the classification after', since(from), 's');
    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    for (const question of ['Apakah ada efusi pleura?', 'Apakah jantung membesar?']) {
      await page.getByLabel('Pertanyaan tentang foto ini').fill(question);
      from = Date.now();
      await page.keyboard.press('Enter');
      await page.locator('.answer', { hasText: question }).or(page.locator('.content [role=alert]')).first().waitFor({ timeout: 90000 });
      console.log('       answer after', since(from), 's');
      check(question, await page.locator('.answer .status').isVisible(), await page.innerText('.content'));
    }
    await stop();
  },

  /** The models that the app really uses, on a synthetic picture. Nothing is saved here: that would
   * go to the reviews of the real doctors. */
  async 'the real models'({ open, repo, file, check, shot }) {
    const { page, stop } = await open({ CXR_HOME: repo });
    const seconds = async (what) => {
      const start = Date.now();
      await what();
      return ((Date.now() - start) / 1000).toFixed(1);
    };
    const found = page.locator('.panel', { hasText: /Skor AI|Tidak ada temuan yang dapat ditandai|Kemungkinan/ });
    await load(page, file('rahasia_uji.dcm'));
    console.log('       boxes after', await seconds(() => found.waitFor({ timeout: 90000 })), 's, the first time');
    const classes = page.locator('details', { hasText: 'Peluang jenis temuan lain' });
    console.log('       classification', await seconds(() => classes.waitFor({ timeout: 90000 })), 's later, the first time');
    check('the other kinds', (await classes.locator('li').count()) >= 5);
    const words = page.getByRole('region', { name: 'Deskripsi foto' }).locator('dd');
    console.log('       description', await seconds(() => words.first().waitFor({ timeout: 90000 })), 's later, the first time');
    check('the photo in words', (await words.count()) >= 2, (await words.allInnerTexts()).join(' | '));
    await shot(page, '70-real-findings');
    const warned = await page.getByText('AI belum dilatih').count();

    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    const questions = [
      'Apakah ada efusi pleura?',
      'Apakah jantung membesar?',
      'Apa saja kelainan pada foto ini?',
      'Organ apa yang ada di bagian tengah dada?',
      'Apakah kelainan kadar lemak dalam darah dapat diketahui dari foto ini?',
      'Apakah ada kelainan pada kedua parenchym?',
    ];
    for (const [number, question] of questions.entries()) {
      await page.getByLabel('Pertanyaan tentang foto ini').fill(question);
      await page.keyboard.press('Enter');
      const answered = page.locator('.answer', { hasText: question }).or(page.locator('.content [role=alert]'));
      console.log('       answer after', await seconds(() => answered.first().waitFor({ timeout: 90000 })), 's');
      check(question, await page.locator('.answer .status').isVisible(), await page.innerText('.content'));
      await shot(page, `7${number + 1}-real-answer`);
    }
    // The AI may find nothing on a drawing, so the doctor's own box is asked about.
    await page.getByRole('tab', { name: 'Temuan' }).click();
    const had = await page.locator('.row').count();
    await page.keyboard.press('n');
    await dragTo(page, await place(page, [0.67, 0.23]), await place(page, [0.77, 0.32]));
    await page.keyboard.type('nodul');
    await page.keyboard.press('Enter');
    await page.waitForFunction((n) => document.querySelectorAll('.row').length === n + 1, had);
    const mine = Number(await row(page, 'Nodule/Mass').last().locator('.mark').innerText());
    await page.keyboard.press('Escape');
    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    for (const [number, question] of [`Jelaskan kotak ${mine}.`, `Apakah kotak ${mine} benar nodul?`].entries()) {
      await page.getByLabel('Pertanyaan tentang foto ini').fill(question);
      await page.keyboard.press('Enter');
      const answer = page.locator('.answer', { hasText: question });
      console.log('       answer about a box after', await seconds(() => answer.waitFor({ timeout: 90000 })), 's');
      const text = await answer.innerText();
      console.log('       ', text.replace(/\s+/g, ' '));
      check(question, text.includes(`Tentang kotak ${mine}`) && text.includes(`Kotak ${mine} (ditandai dokter): Nodule/Mass`), text);
      check(number ? 'the AI does not confirm it' : 'it is explained', number ? text.includes('tidak bisa memastikan') : text.includes('Penjelasan AI bisa salah'), text);
      await shot(page, `7${number + 7}-real-box`);
    }
    await load(page, file('sintetis.png'));
    await page.getByRole('button', { name: 'Buang perubahan' }).click();
    await page.getByRole('tab', { name: 'Temuan' }).click();
    await page.waitForFunction(() => document.querySelector('header p')?.innerText.startsWith('Foto PNG'));
    console.log('       boxes after', await seconds(() => found.waitFor({ timeout: 90000 })), 's, while MedGemma has the graphics card');
    console.log('       classification', await seconds(() => classes.waitFor({ timeout: 90000 })), 's later');
    await page.getByRole('button', { name: 'Pengaturan' }).click();
    await shot(page, '74-real-settings');
    await page.locator('dialog summary', { hasText: 'Untuk pengembang' }).click();
    const [boxes] = await page.locator('dialog .versions dd').allInnerTexts();
    check('a warning about the boxes only when they need one', warned === (boxes.includes('untrained') ? 1 : 0), boxes);
    await stop();
  },

  /** A real X-ray that everybody may use: PHIL #5800, CDC/ Dr. Thomas Hooten, early pneumonia of the
   * left lower lobe. The README shows these screens. */
  async 'the real models on a photo of the CDC'({ open, repo, check, shot }) {
    const { page, stop } = await open({ CXR_HOME: repo });
    await load(page, `${repo}/docs/images/phil-5800.jpg`);
    const words = page.getByRole('region', { name: 'Deskripsi foto' }).locator('dd');
    await words.first().waitFor({ timeout: 120000 });
    const lungs = await words.first().innerText();
    check('the description names the shadow on the left', /infiltrat|konsolidasi|opasitas/i.test(lungs) && /kiri/.test(lungs) && !/kanan/.test(lungs), lungs);
    await shot(page, '80-cdc-description');
    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    for (const [number, question] of ['Apakah ada pneumonia?', 'Penyakit apa yang diderita pasien ini?'].entries()) {
      await page.getByLabel('Pertanyaan tentang foto ini').fill(question);
      await page.keyboard.press('Enter');
      const answer = page.locator('.answer', { hasText: question });
      await answer.waitFor({ timeout: 90000 });
      const text = await answer.innerText();
      check(question, /pneumonia[.,]/i.test(text) && /kiri/.test(text) && text.includes('Mohon dikonfirmasi pada foto'), text);
      check('without the old warning', !text.includes('belum diuji'), text);
      await shot(page, `8${number + 1}-cdc-answer`);
    }
    // The owner's questions about a hint without a box.
    for (const [number, question] of ['mengapa ada kemungkinan Pulmonary fibrosis', 'dimana adanya kemungkinan Pulmonary fibrosis'].entries()) {
      await page.getByLabel('Pertanyaan tentang foto ini').fill(question);
      await page.keyboard.press('Enter');
      const answer = page.locator('.answer', { hasText: question });
      await answer.waitFor({ timeout: 90000 });
      const text = await answer.innerText();
      console.log('       ', text.replace(/\s+/g, ' '));
      check(question, text.includes('Mungkin ada') && text.includes('Pada foto ini') && text.includes('adalah kesan AI'), text);
      await shot(page, `8${number + 3}-cdc-hint`);
    }
    await stop();
  },

  async 'demo'({ open, file, check, shot }) {
    const { page, stop } = await open();
    await page.getByRole('button', { name: 'Pengaturan' }).click();
    await shot(page, '16-settings');
    await page.getByRole('button', { name: 'Buka demo' }).click();
    await page.waitForSelector('.row');
    check('labelled', (await page.innerText('header')).includes('Demo: gambar dan temuan buatan'));
    await page.locator('div.possible', { hasText: 'Kemungkinan Atelectasis' }).waitFor();
    await page.getByRole('region', { name: 'Deskripsi foto' }).locator('dd').first().waitFor();
    await shot(page, '17-demo');
    await page.getByRole('tab', { name: 'Tanya jawab' }).click();
    const answers = [
      ['Apakah ada efusi pleura?', 'Ditemukan'],
      ['Apakah ada pembesaran jantung?', 'Ditemukan'],
      ['Apakah ada atelektasis?', 'Mungkin ada', 'lokasinya belum dapat ditandai dengan kotak'],
      ['Apakah ada pneumotoraks?', 'Tidak bisa dinilai', 'Mohon dikonfirmasi pada foto'],
      ['Apakah ada fibrosis paru?', 'Tidak ditemukan'],
      ['Organ apa yang ada di bagian tengah dada?', 'Jawaban AI'],
      ['Apakah ada patah tulang rusuk?', 'Jawaban AI', 'Mohon dikonfirmasi pada foto dan data klinis'],
    ];
    for (const [number, [question, heading, warning]] of answers.entries()) {
      await page.locator('.suggestions').getByRole('button', { name: question }).click();
      await page.locator('.answer', { hasText: question }).waitFor();
      const warns = (await page.locator('.status.warn').count()) === 1;
      const text = await page.innerText('.answer');
      check(question, (await page.innerText('.answer .status')).trim() === heading && warns === Boolean(warning) && text.includes(warning ?? ''), text);
      await shot(page, `18-demo-answer-${number + 1}`);
    }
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
    check('the window is there before the service', await slow.page.locator('.home', { hasText: 'Menyiapkan layanan' }).isVisible());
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
    for (const [i, name] of ['Temuan asli AI', 'Tambah', 'Simpan draf', 'Pengaturan', 'Hapus', 'Buka'].entries()) {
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

  async 'the home screen'({ open, inApp, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' });
    const errors = [];
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    page.on('pageerror', (e) => errors.push(String(e)));
    const [recent, folder] = [page.locator('.lists section').first(), page.locator('.lists section').last()];
    const names = (section) => section.locator('.name').allTextContents();
    const search = page.getByLabel('Cari berkas');
    check('it starts empty and says what to do', /Belum ada/.test(await recent.innerText()) && /Pilih folder untuk/.test(await folder.innerText()));

    await page.setInputFiles(FOLDER, file('pasien'));
    await folder.getByText('40 foto', { exact: true }).waitFor();
    const text = await folder.innerText();
    check('the folder is listed, not opened', /pasien/.test(text) && /2 berkas lain/.test(text) && (await list(page).count()) === 0, text.slice(0, 200));
    check('in reading order', (await names(folder)).slice(0, 2).join() === 'rahasia_01.png,rahasia_02.png', String((await names(folder)).slice(0, 2)));
    await shot(page, '60-home-folder');

    await page.keyboard.press('Control+f');
    await page.keyboard.type('sub 34');
    check('the search looks at name and folder', (await names(folder)).join() === 'rahasia_34.png', String(await names(folder)));
    await search.fill('RAHASIA 12');
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('Enter');
    await page.waitForSelector('text=DICOM, 1000 x 1200, >> visible=true').catch(() => {});
    await page.waitForSelector('.panel .row, .panel .empty, .panel p');
    check('Enter opens the row, and no list', (await page.innerText('header')).includes('DICOM') && (await list(page).count()) === 0, await page.innerText('header'));
    check('the name is not on the review screen', !(await page.evaluate(() => document.body.innerText)).includes('rahasia'));

    // Back home: what is open stays open and cannot be changed from here.
    await page.getByLabel('Catatan umum').fill('masih di sini');
    await page.getByRole('button', { name: 'Beranda' }).click();
    check('it is the first recent file', (await names(recent)).join() === 'rahasia_12', String(await names(recent)));
    check('the folder is still there', (await folder.innerText()).includes('40 foto'));
    await folder.locator('[data-row]').first().focus();
    for (const key of ['Delete', 'n', 'Control+z', 'Control+s']) await page.keyboard.press(key);
    await page.keyboard.press('Escape');
    check('Esc goes back, and the keys did nothing', (await page.getByLabel('Catatan umum').inputValue()) === 'masih di sini' && !(await status(page)).includes('tersimpan'), await status(page));

    // Another file asks about the unsaved note first.
    await page.keyboard.press('Control+f');
    await search.fill('sub');
    await page.getByRole('button', { name: 'Tinjau 10 foto' }).click();
    await page.waitForSelector('text=Simpan perubahan dulu?');
    await page.getByRole('button', { name: 'Batal', exact: true }).click();
    check('Batal stays on the home screen', await search.isVisible());
    await page.getByRole('button', { name: 'Tinjau 10 foto' }).click();
    await page.getByRole('button', { name: 'Simpan draf' }).last().click();
    await screened(page);
    check('only what was found is reviewed', (await listed(page)).length === 10);
    await caseRow(page, 3).click();
    await caseOpen(page, 3);
    await page.getByRole('button', { name: 'Beranda' }).click();
    check('a case of the list is a recent file too', (await names(recent)).join() === 'rahasia_33.png,rahasia_12', String(await names(recent)));
    await shot(page, '61-home-recent');
    await page.getByRole('button', { name: 'Hapus rahasia_33.png dari daftar' }).click();
    check('one can be removed', (await names(recent)).join() === 'rahasia_12');
    await page.getByRole('button', { name: 'Kosongkan daftar' }).click();
    check('and all of them', (await names(recent)).length === 0);
    await page.getByRole('button', { name: 'Kembali ke foto' }).click();
    await caseOpen(page, 3);
    check('no errors in the console', errors.length === 0, errors.join('\n'));
    await stop();

    if (inApp) return;
    for (const [size, scale] of [[{ width: 1920, height: 1010 }, 1], [{ width: 1280, height: 650 }, 1.5], [{ width: 960, height: 520 }, 1.25]]) {
      const other = await open({}, size, scale);
      await other.page.setInputFiles(FOLDER, file('banyak'));
      await other.page.getByText('300 dari 500 ditampilkan').waitFor({ state: 'attached' });
      const cut = await other.page.evaluate(() =>
        [...document.querySelectorAll('.home button, .home h1, .home h2, .home header p, .home input')]
          .filter((n) => n.checkVisibility() && (n.getBoundingClientRect().right > innerWidth + 0.5 || n.scrollWidth > n.clientWidth + 1))
          .map((n) => n.textContent.trim() || n.ariaLabel),
      );
      const rows = await other.page.locator('.lists ul').last().evaluate((ul) => ul.clientHeight / 41);
      check(`${size.width}x${size.height}: nothing is cut off, and rows are visible`, cut.length === 0 && rows >= 4, `${cut.slice(0, 5)} ${rows}`);
      await shot(other.page, `62-home-${size.width}x${size.height}`);
      await other.stop();
    }
  },

  async 'files from the disk'({ open, inApp, answerDialog, file, check, shot }) {
    if (!inApp) return;
    const windows = (name) => win32.normalize(file(name));
    const recent = (page) => page.locator('.lists section').first();
    const folder = (page) => page.locator('.lists section').last();
    cpSync(file('kecil.jpg'), file('sementara.jpg'));
    const { page, app, stop } = await open({ E2E_MODELS: '1' });
    const errors = [];
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    await page.getByRole('button', { name: 'Pilih berkas' }).waitFor();

    // The page itself may not read what nobody chose.
    const refused = await page.evaluate((path) => window.__TAURI_INTERNALS__.invoke('read_file', { path }).then(() => 'read', String), windows('sintetis.png'));
    check('the page cannot read a file that was not chosen', refused === 'unknown', refused);

    await page.getByRole('button', { name: 'Pilih berkas' }).click();
    answerDialog(app); // cancelled
    await settled(page);
    check('cancelling changes nothing', await page.locator('.home').isVisible());
    await page.getByRole('button', { name: 'Pilih berkas' }).click();
    answerDialog(app, windows('sementara.jpg'));
    await page.waitForSelector('text=JPEG, 900 x 1080');
    check('a file from the Windows dialog opens', true);

    await page.keyboard.press('Control+Shift+O');
    answerDialog(app, windows('pasien'));
    await folder(page).getByText('40 foto', { exact: true }).waitFor();
    check('a folder from the Windows dialog is listed', (await folder(page).innerText()).includes('2 berkas lain'));
    await shot(page, '63-home-disk');
    await folder(page).locator('[data-row]', { hasText: 'rahasia_12' }).click();
    await page.waitForFunction(() => document.querySelector('header p')?.innerText.includes('DICOM'));
    check('a file of the folder opens', true);
    await stop();
    renameSync(file('sementara.jpg'), file('sementara-pindah.jpg'));

    // The next start.
    const next = await open({ E2E_MODELS: '1', E2E_FAIL: 'slow' });
    const top = () => next.page.locator('.lists').evaluate((lists) => lists.getBoundingClientRect().top);
    check('the files are there before the service', await next.page.getByText('Menyiapkan layanan').isVisible());
    const before = await top();
    await next.page.waitForSelector('text=Atau letakkan berkas');
    check('and nothing moves when it is ready', before === (await top()), `${before} ${await top()}`);
    await recent(next.page).locator('.name').first().waitFor();
    const kept = await recent(next.page).innerText();
    check('recent files are still there after a restart', /rahasia_12[^]*sementara\.jpg/.test(kept), kept);
    check('with the end of the path', kept.includes('…\\files\\pasien'), kept);
    check('one that is gone says so and cannot be opened', kept.includes('Sudah tidak ada') && (await recent(next.page).locator('[data-row]:disabled').count()) === 1, kept);
    await folder(next.page).getByText('40 foto', { exact: true }).waitFor();
    check('and so is the folder', true);
    await shot(next.page, '64-home-restart');
    await recent(next.page).locator('[data-row]').first().click();
    await next.page.waitForFunction(() => document.querySelector('header p')?.innerText.includes('DICOM'));
    check('a recent file opens with one click', true);

    await next.page.getByRole('button', { name: 'Beranda' }).click();
    await next.page.getByRole('button', { name: /^Tinjau 40/ }).click();
    await screened(next.page);
    check('the whole folder is screened from the disk', sameList((await listed(next.page)).toSorted((a, b) => a - b), Array.from({ length: 40 }, (_, i) => i + 1)));
    // The refusal above is the only one.
    check('no other errors in the console', errors.length === 1 && errors[0].includes('500'), errors.join('\n'));
    await next.stop();
  },

  async 'a folder of patients'({ open, inApp, clickClose, file, found, check, shot, reviews }) {
    const { page, app, ended } = await open({ E2E_MODELS: '1' });
    const errors = [];
    page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    page.on('pageerror', (e) => errors.push(String(e)));
    await openFolder(page, file('pasien'));
    await list(page).waitFor();
    const panel = () => list(page).textContent();
    check('40 pictures, two other files skipped', /40 foto/.test(await panel()) && /2 berkas lain/.test(await panel()), await panel());
    check('in file order', sameList(await listed(page), Array.from({ length: 40 }, (_, i) => i + 1)));

    // The doctor's picture goes first, and nothing moves meanwhile.
    await page.getByRole('button', { name: 'Buka foto teratas' }).waitFor();
    await caseRow(page, 34).click();
    await caseOpen(page, 34);
    await page.waitForFunction(() => document.querySelector('.panel .row'));
    check('a case opens before its turn', (await caseRow(page, 25).textContent()).includes('Menunggu'), await caseRow(page, 25).textContent());
    await shot(page, '40-screening');
    await page.getByRole('button', { name: 'Jeda pemeriksaan' }).click();
    await page.waitForTimeout(700);
    const paused = await list(page).locator('[role=status]').innerText();
    await page.waitForTimeout(700);
    check('paused', paused.startsWith('Dijeda') && paused === (await list(page).locator('[role=status]').innerText()), paused);
    await page.getByRole('button', { name: 'Lanjutkan pemeriksaan' }).click();
    await screened(page);
    check('the order waits for the doctor', (await listed(page))[0] === 1);
    check('and says so', (await panel()).includes('Masih urutan berkas'));
    check('no patient on the screen', !/rahasia|uji-/i.test((await page.title()) + (await page.evaluate(() => document.body.textContent))));

    // Order. The open case stays where it is.
    const update = page.getByRole('button', { name: 'Perbarui urutan' });
    await update.click();
    const pinned = expected(found()).filter((n) => n !== 34);
    pinned.splice(33, 0, 34);
    check('ordered by score, the open case stays', sameList(await listed(page), pinned), JSON.stringify(await listed(page)));
    check('nothing left to update', await update.isDisabled());
    await caseRow(page, 7).click();
    await page.waitForSelector('text=Foto 7 perlu dicek manual');
    check('a broken file is explained', (await page.innerText('.film')).includes('bukan'));
    check('and its number is the open one', (await openNumber(page)) === 7);
    await update.click();
    check('ordered by score', sameList(await listed(page), expected(found())), JSON.stringify(await listed(page)));
    await shot(page, '41-broken');
    const side = await caseRow(page, 23).textContent();
    check('a side view stands on top with its AI findings', /AI 0,/.test(side) && side.includes('bukan tampak depan'), side);
    check('a suspicion without a box is in the list', (await caseRow(page, 6).textContent()).includes('Mungkin Pneumothorax'), await caseRow(page, 6).textContent());
    check('nothing found is not called normal', /AI tidak menemukan kelainan/.test(await panel()) && !/normal/i.test(await panel()));

    // Keyboard, and the unsaved-work guard.
    await page.keyboard.press('PageDown');
    await caseOpen(page, 23);
    await page.keyboard.press('PageDown');
    await page.keyboard.press('PageDown');
    const second = expected(found())[3];
    await caseOpen(page, second);
    check('Page Down twice goes two further', true);
    await page.keyboard.press('PageUp');
    const first = expected(found())[2];
    await caseOpen(page, first);
    await page.keyboard.press('l');
    check('L hides the list', (await list(page).count()) === 0);
    await page.keyboard.press('PageDown');
    await caseOpen(page, second);
    await page.keyboard.press('PageUp');
    await caseOpen(page, first);
    await page.keyboard.press('l');
    await page.locator('.panel .row').first().click();
    await page.keyboard.press('Delete');
    await page.locator('.film').click({ position: { x: 5, y: 5 } });
    await page.keyboard.press('PageDown');
    await page.waitForSelector('text=Simpan perubahan dulu?');
    await page.getByRole('button', { name: 'Batal', exact: true }).click();
    check('unsaved work keeps the case', (await openNumber(page)) === first);

    // Finish it and go on.
    const order = await listed(page);
    await page.getByRole('button', { name: 'Selesai ditinjau' }).click();
    await page.getByLabel('Nama peninjau').fill('dr. Contoh');
    await page.locator('dialog .primary').click();
    const next = page.getByRole('button', { name: `Lanjut ke foto ${second}` });
    await next.waitFor();
    check('the doctor replaces the AI in the row', /Selesai, oleh dokter/.test(await caseRow(page, first).textContent()), await caseRow(page, first).textContent());
    check('the case does not move', sameList(order, await listed(page)) && (await update.isDisabled()));
    await shot(page, '42-finished');
    await next.click();
    await caseOpen(page, second);
    check('one review', reviews().length === 1, String(reviews()));
    const filter = (name) => list(page).getByRole('button', { name: new RegExp(`^${name}`) });
    await filter('Selesai').click();
    check('filter: finished, and the open one', sameList(await listed(page), [first, second]), JSON.stringify(await listed(page)));
    await filter('Perlu dicek').click();
    check('filter: needs a check', sameList(await listed(page), [7, 23, second]));
    await filter('Belum ditinjau').click();
    check('filter: not reviewed', !(await listed(page)).includes(first) && (await listed(page)).length === 39);
    await filter('Semua').click();

    // Names only when asked.
    await page.getByRole('button', { name: 'Tampilkan nama berkas' }).click();
    check('file names can be shown', (await caseRow(page, 34).textContent()).includes('rahasia_34.png'));
    await shot(page, '43-names');
    await page.getByRole('button', { name: 'Tampilkan nama berkas' }).click();

    // The same folder again: the list is new, the review is not.
    await openFolder(page, file('pasien'));
    await page.waitForSelector('text=40 foto siap ditinjau');
    await page.waitForFunction((n) => document.querySelector(`[data-case="${n}"]`).textContent.includes('Selesai'), first);
    check('a finished case is still finished', true);
    check('no errors in the console', errors.filter((e) => !/415/.test(e)).length === 0, errors.join('\n'));

    if (inApp) {
      check('still screening', (await page.locator('.cases progress').count()) === 1);
      clickClose(app);
      await ended;
      check('closing while it screens asks nothing', app.exitCode === 0, String(app.exitCode));
    }
  },

  async 'priorities of the doctor'({ open, file, found, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' });
    await openFolder(page, file('pasien'));
    await screened(page);
    check('the first order comes by itself', sameList(await listed(page), expected(found())), JSON.stringify(await listed(page)));
    check('the list says that nothing is set', (await list(page).textContent()).includes('Prioritas belum diatur dokter'));
    await page.getByRole('button', { name: 'Atur prioritas' }).click();
    const dialog = page.locator('dialog');
    const choose = (label, level) => dialog.getByRole('group', { name: label, exact: true }).getByText(level, { exact: true }).click();
    await dialog.getByRole('group').first().waitFor();
    const chosen = () => dialog.locator('label.on').allInnerTexts();
    check('nothing is preset', sameList(await chosen(), Array(14).fill('Belum diatur')), String(await chosen()));
    await choose('Pneumothorax', 'Tinggi');
    await choose('Calcification', 'Rendah');
    await choose('ILD', 'Sedang');
    check('a name is needed', await dialog.locator('.primary').isDisabled());
    await dialog.getByLabel('Nama dokter yang menentukan').fill('dr. Contoh');
    await shot(page, '44-priorities');

    // Another window is faster.
    const other = await open({ E2E_MODELS: '1' });
    await other.page.getByRole('button', { name: 'Pengaturan' }).click();
    await other.page.getByRole('button', { name: 'Atur prioritas' }).click();
    await other.page.getByRole('group', { name: 'ILD', exact: true }).getByText('Tinggi', { exact: true }).click();
    await other.page.getByLabel('Nama dokter yang menentukan').fill('dr. Lain');
    await other.page.getByRole('button', { name: 'Simpan prioritas' }).click();
    await other.page.locator('dialog').waitFor({ state: 'detached' });
    await other.stop();

    await dialog.locator('.primary').click();
    await page.waitForSelector('text=dr. Lain baru saja menyimpan prioritas lain');
    await shot(page, '45-priorities-conflict');
    await page.getByRole('button', { name: 'Pakai pilihan saya' }).click();
    await dialog.waitFor({ state: 'detached' });
    const levels = { Pneumothorax: 'high', Calcification: 'low', ILD: 'medium' };
    check('ordered by level, then score', sameList(await listed(page), expected(found(), levels)), JSON.stringify(await listed(page)));
    check('the list says who set them', (await list(page).textContent()).includes('dr. Contoh'));
    await page.keyboard.press('PageDown');
    await page.waitForSelector('text=Foto 7 perlu dicek manual');
    await page.keyboard.press('PageDown');
    await page.keyboard.press('PageDown');
    await caseOpen(page, expected(found(), levels)[2]);
    await page.locator('.panel .row').first().waitFor();
    await shot(page, '46-ordered');
    await stop();
  },

  async 'a list without a detector'({ open, file, check, shot }) {
    const { page, stop } = await open();
    await page.setInputFiles(ONE, [3, 2, 1].map((n) => file(`pasien/rahasia_0${n}.png`)));
    await screened(page);
    check('file order', sameList(await listed(page), [1, 2, 3]));
    const text = await list(page).textContent();
    check('says once why', text.split('Deteksi otomatis belum tersedia').length === 2, text);
    check('nothing to update', await page.getByRole('button', { name: 'Perbarui urutan' }).isDisabled());
    await page.getByRole('button', { name: 'Buka foto teratas' }).click();
    await caseOpen(page, 1);
    await shot(page, '47-no-detector');
    await stop();
  },

  async 'several files dropped, and one that moves away'({ open, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' });
    const pictures = [1, 2].map((n) => readFileSync(file(`pasien/rahasia_0${n}.png`)).toString('base64'));
    const dropped = await page.evaluateHandle((texts) => {
      const data = new DataTransfer();
      const add = (part, name) => data.items.add(new File([part], name));
      texts.forEach((text, i) => add(Uint8Array.from(atob(text), (c) => c.charCodeAt(0)), `jatuh-${i}.png`));
      add('catatan', 'catatan.txt');
      return data;
    }, pictures);
    await page.dispatchEvent('main', 'drop', { dataTransfer: dropped });
    await screened(page);
    const text = () => list(page).textContent();
    check('two pictures, one other file', sameList(await listed(page), [1, 2]) && (await text()).includes('1 berkas lain'), await text());

    cpSync(file('pasien/sub'), file('pindah'), { recursive: true });
    await openFolder(page, file('pindah'));
    await page.waitForSelector('.cases >> text=10 foto');
    renameSync(file('pindah/rahasia_40.png'), file('disembunyikan.png'));
    await screened(page);
    const last = await caseRow(page, 10).textContent();
    check('a file that is gone is explained, and the service is not blamed', last.includes('dipindahkan'), last);
    await shot(page, '51-moved');
    renameSync(file('disembunyikan.png'), file('pindah/rahasia_40.png'));
    await page.getByRole('button', { name: 'Coba lagi 1 yang gagal' }).click();
    await page.waitForFunction(() => document.querySelector('[data-case="10"]').textContent.match(/AI 0,|AI tidak/));
    check('and can be tried again', true);
    await stop();
  },

  async 'the service dies while it screens'({ open, inApp, servicesLeft, file, check, shot, killServices }) {
    if (!inApp) return;
    const { page, stop } = await open({ E2E_MODELS: '1' });
    await openFolder(page, file('pasien'));
    await caseRow(page, 5).getByText(/AI 0,|Diperiksa AI/).waitFor();
    killServices();
    await page.waitForSelector('text=Menunggu layanan');
    await shot(page, '48-service-died');
    await screened(page);
    check('it was started again', servicesLeft().length > 0);
    const text = await list(page).textContent();
    check('and the list was finished', !/Menunggu/.test(text) && !/yang gagal/.test(text), text);
    await stop();
  },

  async '500 pictures'({ open, file, check, shot }) {
    const { page, stop } = await open({ E2E_MODELS: '1' });
    await page.evaluate(() => {
      window.gaps = [];
      let last = performance.now();
      const frame = (now) => (window.gaps.push(now - last), (last = now), requestAnimationFrame(frame));
      requestAnimationFrame(frame);
    });
    const gaps = async () => {
      const all = await page.evaluate(() => window.gaps.splice(0));
      all.sort((a, b) => a - b);
      return { worst: Math.round(all.at(-1)), typical: Math.round(all[all.length >> 1]), slow: all.filter((g) => g > 100).length, frames: all.length };
    };
    await openFolder(page, file('banyak'));
    await caseRow(page, 500).waitFor({ state: 'attached' });
    console.log('      the list appears', await gaps());
    const time = async (name, work) => {
      const start = Date.now();
      await work();
      console.log(`      ${name}: ${Date.now() - start} ms`, await gaps());
      return Date.now() - start;
    };
    await page.waitForTimeout(3000);
    const calm = await gaps();
    check('smooth while it screens', calm.worst < 150, JSON.stringify(calm));
    console.log('      3 s of screening', calm);
    const opening = await time('open case 400', async () => {
      await caseRow(page, 400).click();
      await caseOpen(page, 400);
      await page.waitForFunction(() => document.querySelector('[data-case="400"]').textContent.match(/AI 0,|Diperiksa AI/));
    });
    check('a case opens quickly', opening < 2000, `${opening} ms`);
    await time('ten times Page Down', async () => {
      for (let i = 401; i <= 410; i++) {
        await page.keyboard.press('PageDown');
        await caseOpen(page, i);
      }
    });
    await page.locator('.cases ul').evaluate((ul) => (ul.scrollTop = 0));
    await time('scroll', async () => {
      await page.locator('.cases ul').hover();
      for (let i = 0; i < 30; i++) await page.mouse.wheel(0, 700);
    });
    const start = Date.now();
    await screened(page, 180000);
    console.log(`      the rest: ${Math.round((Date.now() - start) / 1000)} s`, await gaps());
    await time('update the order', async () => page.getByRole('button', { name: 'Perbarui urutan' }).click());
    check('all 500 done', (await list(page).textContent()).includes('Menunggu') === false);
    const heap = await page.evaluate(() => performance.memory.usedJSHeapSize);
    console.log(`      heap ${Math.round(heap / 2 ** 20)} MB`);
    await shot(page, '49-many');
    await stop();
  },

  async 'the list at other sizes'({ open, inApp, file, check, shot }) {
    if (inApp) return;
    for (const [name, size, scale] of [
      ['1920x1080 at 100%', { width: 1920, height: 1010 }, 1],
      ['1920x1080 at 150%', { width: 1280, height: 650 }, 1.5],
      ['1280x720 at 125%', { width: 1024, height: 560 }, 1.25],
    ]) {
      const { page, stop } = await open({ E2E_MODELS: '1' }, size, scale);
      await openFolder(page, file('pasien'));
      await screened(page);
      await caseRow(page, 23).click();
      await caseOpen(page, 23);
      await page.locator('.panel .row').first().click();
      await settled(page);
      const cut = await page.evaluate(() =>
        [...document.querySelectorAll('header button, header p, .cases header *, .screening *, .filters button, .order button, .bar button')]
          .filter((n) => {
            const r = n.getBoundingClientRect();
            return r.right > innerWidth + 0.5 || r.bottom > innerHeight + 0.5 || n.scrollWidth > n.clientWidth + 1;
          })
          .map((n) => n.textContent.trim() || n.ariaLabel),
      );
      check(`${name}: every control is on screen`, cut.length === 0, cut.join(', '));
      const rows = await page.locator('.cases ul').evaluate((ul) => ul.clientHeight / 52);
      check(`${name}: some rows are visible`, rows >= 3, String(rows));
      await shot(page, `50-list-${size.width}x${size.height}`);
      await stop();
    }
  },
};
