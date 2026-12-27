// Staging only: screenshot the Easy start pages on a laptop and a phone, as made-up people on the fictional staging data:
// Amara (an applicant on the short registration), Zara (a new member: hello card, About you, the post box), Tobi (who
// started a project waiting for a look) and the review manager (New projects to look at). Reports page errors, console
// errors and pages wider than the screen.
//   NODE_PATH=... node shots.js http://127.0.0.1:8123 ../staging/.logins ../review/shots
const { chromium } = require('playwright');
const fs = require('fs');
const [base, logins, out] = process.argv.slice(2);
const login = Object.fromEntries(fs.readFileSync(logins, 'utf8').trim().split('\n').map(l => l.split(' ')));
const who = name => Object.keys(login).find(e => e.startsWith(name));
const people = [
  [who('amara.'), [['01-join-interests', '/join/apply/interests/'], ['02-join-check-and-submit', '/join/apply/review/', page => page.goto(base + '/join/apply/interests/')
    .then(() => page.check('input[name=interests][value="Practical projects"]')).then(() => page.click('button.button.next'))
    .then(() => page.waitForURL(/\/join\/apply\/review\//))]]],
  [who('zara.'), [['03-home-hello-and-about-you', '/dashboard/'], ['04-post-box-starters', '/dashboard/community/?start=question'],
                  ['05-week1-lighter', '/dashboard/work/draft/' + process.env.WEEK1 + '/'], ['06-start-a-project', '/dashboard/projects/new/']]],
  [who('tobi.'), [['07-project-team-space', '/dashboard/projects/1/']]],
  [who('emeka.'), [['08-project-invitation', '/dashboard/projects/1/']]],
  [who('review.'), [['09-new-projects-to-look-at', '/dashboard/engagement/new-projects/']]],
];
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.HOME + '/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome' });
  let problems = 0;
  fs.mkdirSync(out, { recursive: true });
  for (const [width, height, size] of [[1366, 900, 'wide'], [390, 844, 'phone']]) {
    for (const [email, list] of people) {
      const context = await browser.newContext({ viewport: { width, height } });
      const page = await context.newPage();
      page.setDefaultTimeout(120000);
      page.setDefaultNavigationTimeout(120000);
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('console', m => m.type() === 'error' && errors.push(m.text()));
      await page.goto(base + '/login/', { waitUntil: 'networkidle' });
      await page.fill('#id_email', email);
      await page.fill('#id_password', login[email]);
      await page.click('button[type=submit]');
      await page.waitForURL(url => !url.pathname.startsWith('/login'), { timeout: 120000 });
      for (const [name, path, before] of list) {
        errors.length = 0;
        if (before && size === 'wide') await before(page);
        const response = await page.goto(base + path);
        await page.waitForTimeout(1200);
        const guide = page.locator('dialog[open] [data-page-guide-close][aria-label="Close"]');
        if (await guide.count()) await guide.first().click().catch(() => {});
        for (const close of await page.locator('dialog[open] [data-close], dialog[open] button:has-text("Not now")').all()) {
          await close.click().catch(() => {});
        }
        await page.waitForTimeout(300);
        const wide = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
        await page.screenshot({ path: `${out}/${name}-${size}.png`, fullPage: true });
        const status = response ? response.status() : 0;
        const landed = new URL(page.url()).pathname;
        const moved = landed !== new URL(base + path).pathname;
        const bad = status !== 200 || errors.length || wide || moved;
        problems += bad ? 1 : 0;
        console.log(`${bad ? 'PROBLEM' : 'ok'} ${size} ${name} ${status}${moved ? ' landed on ' + landed : ''}${wide ? ' sideways-scroll' : ''}${errors.length ? ' ' + errors.join(' | ') : ''}`);
      }
      await context.close();
    }
  }
  await browser.close();
  console.log(problems ? `${problems} problem(s)` : 'no problems');
  process.exit(problems ? 1 : 0);
})();
