// Called by the isolated governance harness; no extra service or credentials.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

module.exports = async function checks({ page, context, current, mutation, screenshot, record, output, base }) {
  let session = await current();
  const root = path.resolve(__dirname, '..');
  const python = path.join(root, '.venv/Scripts/python.exe');
  await page.setViewportSize({ width: 1600, height: 1100 });
  await page.getByTestId('edit-mode-toggle').click();
  await page.getByRole('tab').filter({ hasText: '第三天' }).click();
  await page.getByRole('button', { name: '选择第三天', exact: true }).click();
  await page.locator('#editor-value').waitFor();
  await page.locator('#editor-value').fill('尚未提交的保真草稿');
  await mutation('/editor/locks', () => page.getByRole('button', { name: '解锁第一天', exact: true }).click());
  await page.waitForFunction(() => document.querySelector('#editor-value')?.value === '尚未提交的保真草稿' && !document.querySelector('#editor-value')?.disabled);
  assert.equal(await page.locator('#editor-value').inputValue(), '尚未提交的保真草稿');
  await mutation('/editor/locks', () => page.getByRole('button', { name: '锁定第一天', exact: true }).click());
  assert.equal(await page.locator('#editor-value').inputValue(), '尚未提交的保真草稿');
  record('Unrelated versioned lock updates retain unsent local-editor draft');

  const captures = [], browserEpisodes = [];
  async function geometry() {
    const state = await page.evaluate(() => {
      const pane = document.querySelector('[data-testid="itinerary-scroll"]');
      return { viewport: { width: innerWidth, height: innerHeight },
        scroll: { pageX: scrollX, pageY: scrollY, top: pane.scrollTop, left: pane.scrollLeft },
        rects: Object.fromEntries([...document.querySelectorAll('.stops-list .stop-card[data-component-id]')].map(node => {
          const r = node.getBoundingClientRect();
          return [node.dataset.componentId, { x: r.x, y: r.y, width: r.width, height: r.height }];
        })) };
    });
    return { ...state, browser: page.context().browser().version() };
  }
  async function settle() {
    const saved = await current();
    await page.waitForFunction(v => document.querySelector('[data-testid="scope-change-map"]')?.textContent.includes('基于 v' + v), saved.version);
    await page.waitForFunction(() => !document.querySelector('#editor-value')?.disabled);
    await page.evaluate(async () => { await document.fonts.ready; await new Promise(requestAnimationFrame); await new Promise(requestAnimationFrame); });
    await page.evaluate(() => { const p = document.querySelector('[data-testid="itinerary-scroll"]'); p.scrollTop = 0; scrollTo(0, 0); });
  }
  for (const viewport of [{ width: 1600, height: 1100 }, { width: 390, height: 844 }]) {
    await page.setViewportSize(viewport);
    session = await current();
    const cards = Object.values(session.componentRegistry).filter(b => b.dayKey === 'day3' && b.kind === 'ActivityCard');
    const card = cards.at(-1);
    await page.getByRole('button', { name: '选择第三天', exact: true }).click();
    await page.locator('#editor-activity').selectOption(card.entityId);
    await page.locator('#editor-value').fill(`同视口保真验证 ${viewport.width}`);
    await settle();
    const before = await current();
    const layoutBefore = await geometry();
    await screenshot(`phase6-${viewport.width}-before.png`);
    const previewResponse = page.waitForResponse(r => r.url().endsWith('/editor/preview') && r.request().method() === 'POST');
    await page.getByTestId('validate-local-patch').click();
    assert.equal((await previewResponse).status(), 200);
    await page.getByTestId('local-patch-preview').waitFor();
    assert.deepEqual(await current(), before, 'Preview must preserve all saved data');
    await page.getByRole('button', { name: '放弃', exact: true }).click();
    assert.deepEqual(await current(), before, 'Discard must preserve all saved data');
    await page.getByTestId('validate-local-patch').click();
    await page.getByTestId('local-patch-preview').waitFor();
    await page.evaluate(() => {
      window.__fidelityFrames = [];
      window.__fidelityCapture = true;
      const sample = () => {
        if (!window.__fidelityCapture) return;
        const pane = document.querySelector('[data-testid="itinerary-scroll"]');
        window.__fidelityFrames.push({ timeMs: performance.now(),
          scroll: { pageX: scrollX, pageY: scrollY, top: pane.scrollTop, left: pane.scrollLeft },
          rects: Object.fromEntries([...document.querySelectorAll('.stops-list .stop-card[data-component-id]')].map(n => {
            const r = n.getBoundingClientRect(); return [n.dataset.componentId, { x: r.x, y: r.y, width: r.width, height: r.height }];
          })) });
        if (window.__fidelityFrames.length < 240) requestAnimationFrame(sample);
      };
      requestAnimationFrame(sample);
    });
    await mutation('/editor/apply', () => page.getByTestId('apply-local-patch').click());
    await settle();
    const frames = await page.evaluate(() => { window.__fidelityCapture = false; return window.__fidelityFrames; });
    const matchingFrames = frames.filter(f => JSON.stringify(f.scroll) === JSON.stringify(layoutBefore.scroll));
    const transientPeakPx = Math.max(0, ...matchingFrames.flatMap(f => Object.keys(layoutBefore.rects).filter(id => id !== card.componentId && f.rects[id])
      .flatMap(id => ['x', 'y', 'width', 'height'].map(k => Math.abs(layoutBefore.rects[id][k] - f.rects[id][k])))));
    fs.writeFileSync(path.join(output, `layout-transition-${viewport.width}.json`), JSON.stringify({
      formalExperiment: false, phase: 'transition_frames_not_settled_layout_metric', viewport,
      targetId: card.componentId, sameScrollFrames: matchingFrames.length, transientPeakPx, frames }, null, 2));
    const layoutAfter = await geometry();
    const after = await current();
    assert.equal(after.tripState.days.day3.stops.find(s => s.id === card.stopId).description, `同视口保真验证 ${viewport.width}`);
    await screenshot(`phase6-${viewport.width}-after.png`);
    // Full DOM and condition records are sent to the independent Python scorer.
    const pair = { before: layoutBefore, after: layoutAfter, targetIds: [card.componentId], evidenceId: `browser:${viewport.width}/geometry` };
    const layoutFile = path.join(output, `layout-${viewport.width}.json`);
    fs.writeFileSync(layoutFile, JSON.stringify(pair, null, 2));
    const metric = JSON.parse(execFileSync(python, ['-c',
      'import json,sys; from backend.layout_evidence import measure_layout; x=json.load(open(sys.argv[1],encoding="utf-8")); print(json.dumps(measure_layout(x["before"],x["after"],target_ids=x["targetIds"],evidence_id=x["evidenceId"])))', layoutFile], { cwd: root, encoding: 'utf8' }));
    assert.equal(metric.status, 'passed', JSON.stringify(metric));
    // Measure a deliberate DOM fault in the test page and restore it immediately.
    const nonTarget = cards.find(c => c.componentId !== card.componentId).componentId;
    const oldStyle = await page.locator(`[data-component-id="${nonTarget}"].stop-card`).evaluate(n => {
      const previous = { transform: n.style.transform, transition: n.style.transition };
      n.style.transition = 'none'; n.style.transform = 'translateY(24px)'; return previous;
    });
    await page.evaluate(() => new Promise(requestAnimationFrame));
    const injected = await geometry();
    await page.locator(`[data-component-id="${nonTarget}"].stop-card`).evaluate((n, previous) => {
      n.style.transform = previous.transform; n.style.transition = previous.transition;
    }, oldStyle);
    const injectedFile = path.join(output, `layout-injected-${viewport.width}.json`);
    fs.writeFileSync(injectedFile, JSON.stringify({ before: layoutAfter, after: injected, targetIds: [card.componentId] }, null, 2));
    const detected = JSON.parse(execFileSync(python, ['-c',
      'import json,sys; from backend.layout_evidence import measure_layout; x=json.load(open(sys.argv[1],encoding="utf-8")); print(json.dumps(measure_layout(x["before"],x["after"],target_ids=x["targetIds"])))', injectedFile], { cwd: root, encoding: 'utf8' }));
    assert.equal(detected.status, 'failed'); assert.ok(detected.maxShiftPx >= 23.5 && detected.maxShiftPx <= 24.5);
    const latest = (await (await context.request.get(base + '/api/sessions/' + after.id + '/fidelity')).json()).rows.at(-1);
    const ref = `browser:${viewport.width}/version:${after.version}`;
    const evidence = { ...latest.verified, metrics: { ...latest.verified.metrics, layoutNonTargetShift: metric },
      functionalChecks: ['preview-no-write', 'discard-no-write', 'apply-save', 'hotel-retained', 'other-day-retained'].map(id => ({ id, passed: true, source: 'executed_Chrome_UI', evidenceId: ref + '/' + id })) };
    assert.equal(after.tripState.hotelId, before.tripState.hotelId);
    assert.deepEqual(after.tripState.days.day1, before.tripState.days.day1);
    evidence.metrics.functionalRegressionRate = { value: 1, status: 'passed', source: 'executed_Chrome_UI', evidenceId: ref, passedCount: 5, total: 5, reason: '五个实际执行的浏览器断言，不代表全部交互覆盖' };
    browserEpisodes.push({ episodeId: 'browser-' + viewport.width, method: 'real_browser_fixture', formalExperiment: false,
      rounds: [{ round: 1, action: '最后一张卡片描述修改', beforeVersion: before.version, afterVersion: after.version, before, after, evidence }] });
    captures.push({ viewport, beforeVersion: before.version, afterVersion: after.version, metric, transientPeakPx, injectedDetection: detected });
  }
  fs.writeFileSync(path.join(output, 'browser-experiment.json'), JSON.stringify({ formalExperiment: false, fixture: true, episodes: browserEpisodes }, null, 2));
  fs.writeFileSync(path.join(output, 'layout-summary.json'), JSON.stringify({ formalExperiment: false, captures }, null, 2));
  record('Same-viewport desktop/mobile non-target geometry measured and injected 24px shift detected');

  // Read-only API preview while an input owns focus: value, focus and scroll.
  await page.setViewportSize({ width: 1600, height: 1100 });
  await page.locator('#editor-value').fill('输入与焦点保留验证');
  await page.locator('#editor-value').focus();
  const beforeState = await page.evaluate(() => ({ value: document.querySelector('#editor-value').value, focus: document.activeElement.id,
    scroll: document.querySelector('[data-testid="agent-scroll"]').scrollTop }));
  session = await current();
  const card = Object.values(session.componentRegistry).find(b => b.dayKey === 'day3' && b.kind === 'ActivityCard');
  const response = await context.request.post(base + '/api/sessions/' + session.id + '/editor/preview', { data: {
    baseVersion: session.version, selectedComponentId: card.componentId, fields: ['description'],
    patch: [{ op: 'replace', path: '/entities/activities/' + card.entityId + '/description', value: '只读 API 预览' }] } });
  assert.equal(response.status(), 200);
  assert.deepEqual(await page.evaluate(() => ({ value: document.querySelector('#editor-value').value, focus: document.activeElement.id,
    scroll: document.querySelector('[data-testid="agent-scroll"]').scrollTop })), beforeState);
  record('Read-only preview preserves actual input, focused element and pane scroll');

  await page.getByTestId('open-fidelity').click();
  await page.getByTestId('show-fidelity-experiment').click();
  const shippedSample = path.join(root, 'docs/verification/phase6/matrix/description-L5-T1.json');
  const packetFile = process.env.FIDELITY_EXPERIMENT_FILE || (fs.existsSync(shippedSample) ? shippedSample : path.join(root, 'results/drafts/phase6-matrix-quick-1/description-L5-T1.json'));
  await page.getByTestId('import-fidelity-evidence').setInputFiles(packetFile);
  await page.getByTestId('experiment-method').waitFor();
  await page.getByTestId('experiment-method').selectOption('1');
  await page.getByTestId('first-drift').getByText('首次已测失真：第 3 轮', { exact: false }).waitFor();
  await page.getByRole('button', { name: '查看实验第3轮', exact: true }).click();
  await page.getByRole('region', { name: '实验轮次证据详情' }).getByText('失败 · hotel', { exact: false }).waitFor();
  await screenshot('phase6-experiment-desktop.png');
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await screenshot('phase6-experiment-mobile.png');
  const beforeImport = await current();
  const malformed = Buffer.from(JSON.stringify({ formalExperiment: true, episodes: [] }));
  await page.getByTestId('import-fidelity-evidence').setInputFiles({ name: 'not-accepted.json', mimeType: 'application/json', buffer: malformed });
  await page.getByTestId('fidelity-experiment').getByRole('alert').waitFor();
  assert.deepEqual(await current(), beforeImport);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await screenshot('phase6-experiment-invalid-mobile.png');
  await page.getByRole('button', { name: '关闭保真验证', exact: true }).click();
  record('Imported fixture report locates drift with evidence; invalid/formal claims rejected without state writes');
};
