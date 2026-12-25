// Staging only: sign in as each fictional person on the staging server and screenshot the Learn pages on a laptop and a
// phone. Reports any page error, console error, or page wider than the screen (sideways scrolling).
//   NODE_PATH=... node shots.js http://127.0.0.1:8116 ../staging/.logins ../review/shots
const { chromium } = require('playwright');
const fs = require('fs');
const [base, logins, out] = process.argv.slice(2);
const people = Object.fromEntries(fs.readFileSync(logins, 'utf8').trim().split('\n').map(line => {
  const [email, password] = line.split(' ');
  return [email.split('.')[0], { email, password }];
}));
const pages = {
  review: [['learning-requests', '/dashboard/learning/?show=requests'], ['learning-mentorships', '/dashboard/learning/?show=mentorships'],
           ['learning-mentors', '/dashboard/learning/?show=mentors'], ['learning-paths', '/dashboard/learning/?show=paths'],
           ['learning-questions', '/dashboard/learning/?show=questions'], ['learning-space-staff', '/dashboard/learn/mentorship/1/']],
  zara: [['home-learner', '/dashboard/'], ['learn-learner', '/dashboard/learn/'], ['step', '/dashboard/learn/step/2/'],
         ['space-learner', '/dashboard/learn/mentorship/1/'], ['help', '/dashboard/learn/help/'], ['plan-learner', '/dashboard/learn/plan/']],
  tobi: [['learn-mentor', '/dashboard/learn/'], ['space-mentor', '/dashboard/learn/mentorship/1/'], ['mentor-settings', '/dashboard/learn/mentoring/']],
  ngozi: [['home-invited', '/dashboard/'], ['mentor-invite', '/dashboard/learn/mentoring/']],
  emeka: [['home-new', '/dashboard/'], ['learn-new', '/dashboard/learn/'], ['plan-new', '/dashboard/learn/plan/'], ['ask', '/dashboard/learn/mentor/']],
};
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.HOME + '/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome' });
  let problems = 0;
  for (const [who, list] of Object.entries(pages)) {
    for (const [width, height, size] of [[1366, 900, 'wide'], [390, 844, 'phone']]) {
      const context = await browser.newContext({ viewport: { width, height } });
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', e => errors.push(e.message));
      page.on('console', m => m.type() === 'error' && errors.push(m.text()));
      await page.goto(base + '/login/');
      await page.fill('#id_email', people[who].email);
      await page.fill('#id_password', people[who].password);
      await page.click('button[type=submit]');
      await page.waitForURL(url => !url.pathname.startsWith('/login'), { timeout: 30000 });
      // The first-visit pop-ups would hide the page; close them as a person would.
      for (const [name, path] of list) {
        errors.length = 0;
        const response = await page.goto(base + path);
        await page.waitForTimeout(500);
        for (const close of await page.$$('dialog[open] [data-close], dialog[open] button[value="close"], dialog[open] .guide-close')) {
          try { await close.click({ timeout: 500 }); } catch (e) { }
        }
        await page.evaluate(() => document.querySelectorAll('dialog[open]').forEach(d => d.close()));
        const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        await page.screenshot({ path: `${out}/${name}-${size}.png`, fullPage: true });
        const status = response.status();
        const bad = status !== 200 || wide > 1 || errors.length;
        if (bad) problems++;
        console.log(`${bad ? 'PROBLEM' : 'ok     '} ${who.padEnd(6)} ${size.padEnd(5)} ${status} ${name}${wide > 1 ? ' sideways-scroll ' + wide + 'px' : ''}${errors.length ? ' ' + JSON.stringify(errors) : ''}`);
      }
      await context.close();
    }
  }
  await browser.close();
  console.log(problems ? `${problems} problem(s)` : 'no problems');
})();
