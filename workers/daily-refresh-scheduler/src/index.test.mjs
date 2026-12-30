import assert from "node:assert/strict";
import test from "node:test";

import worker, {
  easternDate,
  isNormalRefreshRun,
  scheduledMode,
  watchdogRunState,
} from "./index.js";

test("dispatches one evening freeze per Eastern weekday across DST", async (t) => {
  const requests = [];
  t.mock.method(console, "log", () => {});
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(init.signal, undefined);
    requests.push([url, init.method, JSON.parse(init.body)]);
    return new Response(null, { status: 204 });
  });
  const env = {
    GITHUB_OWNER: "owner",
    GITHUB_REPO: "repo",
    GITHUB_TOKEN: "test",
    GITHUB_WORKFLOW: "data-refresh.yml",
  };
  // Friday before spring-forward, the weekend and the following Monday.
  for (const day of ["13", "14", "15", "16"]) {
    for (const hour of ["01", "02"]) {
      const scheduledTime = Date.parse(`2027-03-${day}T${hour}:30:00Z`);
      await worker.scheduled({ scheduledTime }, env);
    }
  }
  const url = "https://api.github.com/repos/owner/repo/actions/workflows/event-forecast-freeze.yml/dispatches";
  assert.deepEqual(requests, [
    [url, "POST", { ref: "main", inputs: { scheduled_session: "2027-03-12" } }],
    [url, "POST", { ref: "main", inputs: { scheduled_session: "2027-03-15" } }],
  ]);
  assert.equal(scheduledMode(new Date("2027-03-13T02:30:00Z")), "freeze");
  assert.equal(scheduledMode(new Date("2027-03-16T01:30:00Z")), "freeze");
});

test("dispatches at 02:00 Eastern in EDT", () => {
  assert.equal(scheduledMode(new Date("2026-09-28T06:00:00Z")), "dispatch");
  assert.equal(scheduledMode(new Date("2026-09-28T07:00:00Z")), "noop");
});

test("dispatches at 02:00 Eastern in EST", () => {
  assert.equal(scheduledMode(new Date("2026-12-28T07:00:00Z")), "dispatch");
  assert.equal(scheduledMode(new Date("2026-12-28T06:00:00Z")), "noop");
});

const env = { GITHUB_OWNER: "owner", GITHUB_REPO: "repo", GITHUB_TOKEN: "test" };

function morning(t, time, runs = [], afterList = 0) {
  const scheduledTime = Date.parse(time);
  const requests = [];
  let now = scheduledTime;
  t.mock.method(Date, "now", () => now);
  t.mock.method(console, "log", () => {});
  t.mock.method(globalThis, "fetch", async (url, init) => {
    assert.ok(init.signal instanceof AbortSignal);
    requests.push([url, init.body && JSON.parse(init.body)]);
    if (init.body) return new Response(null, { status: 204 });
    now += afterList;
    const params = new URL(url).searchParams;
    const page = Number(params.get("page") || 1);
    return Response.json({
      total_count: runs.length,
      workflow_runs: runs.slice((page - 1) * 100, page * 100),
    });
  });
  const controller = { scheduledTime, noRetry: t.mock.fn() };
  return { controller, requests };
}

for (const [time, sunday] of [
  ["2027-03-14T07:00:00Z", true],
  ["2027-03-14T07:10:00Z", true],
  ["2027-03-16T06:10:00Z", false],
]) {
  test(`morning trigger respects the scheduled Sunday sweep at ${time}`, async (t) => {
    const { controller, requests } = morning(t, time);
    await worker.scheduled(controller, env);
    assert.equal(controller.noRetry.mock.callCount(), 1);
    assert.equal(requests.length, 2);
    assert.equal(new URL(requests[0][0]).searchParams.get("branch"), "main");
    assert.deepEqual(requests[1], [
      "https://api.github.com/repos/owner/repo/actions/workflows/data-refresh.yml/dispatches",
      { ref: "main", inputs: { refresh_mode: "normal", run_sunday_finnhub_sweep: sunday } },
    ]);
  });
}

test("delayed cron does not dispatch on a later day", async (t) => {
  const { controller, requests } = morning(t, "2027-03-16T06:00:00Z");
  controller.scheduledTime -= 86400000;
  await worker.scheduled(controller, env);
  assert.equal(requests.length, 0);
});

test("watchdog checks the actual deadline again after listing", async (t) => {
  const { controller, requests } = morning(t, "2027-03-14T07:10:00Z", [], 5 * 60000);
  await worker.scheduled(controller, env);
  assert.equal(requests.length, 1);
});

const run = {
  event: "workflow_dispatch", head_branch: "main", status: "in_progress",
  created_at: "2027-03-16T06:00:00Z", display_title: "Daily data refresh [normal]",
};

test("only same-day main refreshes block dispatch, including on later pages", async (t) => {
  for (const mode of ["calendar-only-recovery", "options-only-recovery", "provider-free-recovery"]) {
    assert.equal(isNormalRefreshRun({ ...run, display_title: `Daily data refresh [${mode}]` }, "2027-03-16"), false);
  }
  assert.equal(isNormalRefreshRun({ ...run, head_branch: "fix/example" }, "2027-03-16"), false);
  const runs = Array.from({ length: 100 }, (_, id) => ({
    ...run, id: id + 1, display_title: "Daily data refresh [provider-free-recovery]",
  }));
  runs.push({ ...run, id: 101 });
  const { controller, requests } = morning(t, "2027-03-16T06:10:00Z", runs);
  await worker.scheduled(controller, env);
  assert.equal(requests.length, 2);
  assert.ok(requests.every(([, body]) => !body));
});

test("an incomplete list is not evidence that no refresh ran", async (t) => {
  const scheduledTime = Date.parse("2027-03-16T06:00:00Z");
  t.mock.method(Date, "now", () => scheduledTime);
  const fetch = t.mock.method(globalThis, "fetch", async () =>
    Response.json({ total_count: 1, workflow_runs: [] }));
  await assert.rejects(worker.scheduled({ scheduledTime, noRetry() {} }, env), /run list/);
  assert.equal(fetch.mock.callCount(), 1);
});

test("watchdog runs ten minutes after the Eastern dispatch", () => {
  assert.equal(scheduledMode(new Date("2026-09-28T06:10:00Z")), "watchdog");
  assert.equal(scheduledMode(new Date("2026-12-28T07:10:00Z")), "watchdog");
});

test("spring-forward day substitutes 03:00 for nonexistent 02:00", () => {
  assert.equal(scheduledMode(new Date("2027-03-14T07:00:00Z")), "dispatch");
  assert.equal(scheduledMode(new Date("2027-03-14T07:10:00Z")), "watchdog");
});

test("run matching uses Eastern calendar date and ignores recovery runs", () => {
  const localDate = easternDate(new Date("2026-09-28T06:00:00Z"));
  assert.equal(
    isNormalRefreshRun(
      {
        event: "workflow_dispatch",
        created_at: "2026-09-28T06:00:02Z",
        display_title: "Daily data refresh [normal]",
      },
      localDate,
    ),
    true,
  );
  assert.equal(
    isNormalRefreshRun(
      {
        event: "workflow_dispatch",
        created_at: "2026-09-28T06:00:02Z",
        display_title: "Daily data refresh [provider-free-recovery]",
      },
      localDate,
    ),
    false,
  );
});


test("watchdog distinguishes missing start from failed completion", () => {
  assert.equal(watchdogRunState({ status: "waiting", conclusion: null }), "queued");
  assert.equal(watchdogRunState({ status: "queued", conclusion: null }), "queued");
  assert.equal(
    watchdogRunState({ status: "completed", conclusion: "failure" }),
    "failed",
  );
  assert.equal(
    watchdogRunState({ status: "completed", conclusion: "success" }),
    "started",
  );
  assert.equal(watchdogRunState({ status: "in_progress", conclusion: null }), "started");
});
