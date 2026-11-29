const { chromium } = require('playwright-core');
const path = require('path');
const OUT = path.join(__dirname, 'shots');

(async () => {
  const key = process.env.LLM_API_KEY;
  if (!key) { console.error('需要 LLM_API_KEY 环境变量'); process.exit(1); }
  const browser = await chromium.launch({ channel: 'msedge', headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });

  // 设置 API key
  await page.goto('http://127.0.0.1:5001/settings', { waitUntil: 'networkidle' });
  await page.fill('[name=llm_key]', key);
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle' }),
    page.click('button.btn'),
  ]);
  await page.screenshot({ path: path.join(OUT, '08_智能查询_提问.png'), fullPage: true });
  console.log('截图 提问页');

  // 提问
  await page.fill('[name=question]', '查一下珠海和凡中标的药和价格');
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle' }),
    page.click('button.btn'),
  ]);
  await page.waitForTimeout(1000);

  // 执行查询
  await Promise.all([
    page.waitForNavigation({ waitUntil: 'networkidle' }),
    page.click('button.teal'),
  ]);
  await page.waitForTimeout(800);
  await page.screenshot({ path: path.join(OUT, '09_智能查询_结果.png'), fullPage: true });
  console.log('截图 结果页');

  await browser.close();
  console.log('完成');
})().catch(e => { console.error('ERROR', e.message); process.exit(1); });
