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

test("morning dispatch and recovery still use the normal refresh workflow", async (t) => {
  t.mock.method(console, "log", () => {});
  const requests = [];
  t.mock.method(globalThis, "fetch", async (url, init) => {
    if (!init.body) return Response.json({ workflow_runs: [] });
    requests.push([url, JSON.parse(init.body)]);
    return new Response(null, { status: 204 });
  });
  const env = { GITHUB_OWNER: "owner", GITHUB_REPO: "repo", GITHUB_TOKEN: "test" };
  for (const minute of ["00", "10"]) {
    const scheduledTime = Date.parse(`2027-03-16T06:${minute}:00Z`);
    await worker.scheduled({ scheduledTime }, env);
  }
  const expected = [
    "https://api.github.com/repos/owner/repo/actions/workflows/data-refresh.yml/dispatches",
    { ref: "main", inputs: { refresh_mode: "normal" } },
  ];
  assert.deepEqual(requests, [expected, expected]);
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
