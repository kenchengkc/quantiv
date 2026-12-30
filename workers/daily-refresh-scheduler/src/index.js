const EASTERN = "America/New_York";
const RECOVERY_MODES = ["provider-free-recovery", "options-only-recovery", "calendar-only-recovery"];

function partsFor(date) {
  const formatter = new Intl.DateTimeFormat("en-US", {
    timeZone: EASTERN,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  return Object.fromEntries(
    formatter
      .formatToParts(date)
      .filter((part) => part.type !== "literal")
      .map((part) => [part.type, part.value]),
  );
}

export function easternDate(date) {
  const parts = partsFor(date);
  return `${parts.year}-${parts.month}-${parts.day}`;
}

function springForwardSubstitute(date, minute) {
  const current = partsFor(date);
  if (current.hour !== "03" || current.minute !== minute) return false;
  const previous = partsFor(new Date(date.getTime() - 60 * 60 * 1000));
  return (
    previous.year === current.year &&
    previous.month === current.month &&
    previous.day === current.day &&
    previous.hour === "01" &&
    previous.minute === minute
  );
}

export function scheduledMode(date) {
  const parts = partsFor(date);
  if (parts.hour === "21" && parts.minute === "30") {
    return ["Sat", "Sun"].includes(parts.weekday) ? "noop" : "freeze";
  }
  if (parts.hour === "02" && parts.minute === "00") return "dispatch";
  if (parts.hour === "02" && parts.minute === "10") return "watchdog";
  // 02:xx does not exist on the spring-forward Sunday. The 03:xx invocation
  // immediately after the one-hour local-time gap substitutes for it.
  if (springForwardSubstitute(date, "00")) return "dispatch";
  if (springForwardSubstitute(date, "10")) return "watchdog";
  return "noop";
}

function githubHeaders(token) {
  return {
    Accept: "application/vnd.github+json",
    Authorization: `Bearer ${token}`,
    "Content-Type": "application/json",
    "User-Agent": "quantiv-daily-refresh-scheduler",
    "X-GitHub-Api-Version": "2022-11-28",
  };
}

function workflowUrl(env, suffix, workflow = env.GITHUB_WORKFLOW || "data-refresh.yml") {
  return `https://api.github.com/repos/${env.GITHUB_OWNER}/${env.GITHUB_REPO}/actions/workflows/${encodeURIComponent(workflow)}${suffix}`;
}

async function githubRequest(env, url, init = {}) {
  const response = await fetch(url, {
    ...init,
    headers: {
      ...githubHeaders(env.GITHUB_TOKEN),
      ...(init.headers || {}),
    },
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(
      `GitHub API ${init.method || "GET"} ${url} failed: ${response.status} ${body.slice(0, 300)}`,
    );
  }
  return response;
}

export function isNormalRefreshRun(run, localDate, branch = "main") {
  if (run.head_branch && run.head_branch !== branch) return false;
  if (!["schedule", "workflow_dispatch"].includes(run.event)) return false;
  const title = String(run.display_title || run.name || "").toLowerCase();
  if (RECOVERY_MODES.some((mode) => title.includes(mode))) return false;
  if (!run.created_at) return false;
  return easternDate(new Date(run.created_at)) === localDate;
}

async function normalRunsForDate(env, localDate) {
  const branch = env.GITHUB_REF || "main";
  // UTC midnight includes the entire Eastern day. Filter each run in Eastern time.
  const query = new URLSearchParams({ branch, created: `>=${localDate}T00:00:00Z`, per_page: "100" });
  const runs = new Map();
  let total;
  for (let page = 1; ; page++) {
    query.set("page", String(page));
    const response = await githubRequest(env, workflowUrl(env, `/runs?${query}`), {
      signal: AbortSignal.timeout(10_000),
    });
    const { total_count: count, workflow_runs: items } = await response.json();
    if (!Number.isInteger(count) || count < 0 || count >= 1000 ||
        (total !== undefined && total !== count) || !Array.isArray(items) ||
        items.length !== Math.min(100, count - runs.size)) {
      throw new Error("Incomplete or changing refresh run list");
    }
    total = count;
    for (const run of items) {
      if (!Number.isSafeInteger(run.id) || runs.has(run.id) ||
          !Number.isFinite(Date.parse(run.created_at)) || !run.event) {
        throw new Error("Invalid or repeated entry in refresh run list");
      }
      runs.set(run.id, run);
    }
    if (runs.size === count) break;
  }
  return [...runs.values()].filter((run) => isNormalRefreshRun(run, localDate, branch));
}

async function dispatchWorkflow(env, inputs, { workflow, signal }) {
  await githubRequest(env, workflowUrl(env, "/dispatches", workflow), {
    method: "POST",
    signal,
    body: JSON.stringify({ ref: env.GITHUB_REF || "main", inputs }),
  });
}

export function watchdogRunState(run) {
  if (!["in_progress", "completed"].includes(run.status)) return "queued";
  if (run.status === "completed" && run.conclusion !== "success") return "failed";
  return "started";
}

async function morningRefresh(controller, env, scheduledAt, mode) {
  controller.noRetry();
  const localDate = easternDate(scheduledAt);
  const { minute, weekday } = partsFor(scheduledAt);
  // The primary trigger and watchdog share a deadline, including spring-forward Sunday.
  const start = scheduledAt.getTime();
  const deadline = start + (15 - Number(minute)) * 60_000;
  const now = Date.now();
  if (now < start || now >= deadline) return;
  const runs = await normalRunsForDate(env, localDate);
  if (runs.length === 0) {
    if (Date.now() >= deadline) return;
    await dispatchWorkflow(
      env,
      { refresh_mode: "normal", run_sunday_finnhub_sweep: weekday === "Sun" },
      { signal: AbortSignal.timeout(10_000) },
    );
    console.log(`Dispatched daily refresh for ${localDate} via ${mode}`);
    return;
  }
  if (mode === "dispatch") {
    console.log(`Daily refresh already exists for ${localDate}`);
    return;
  }

  const earliest = [...runs].sort(
    (a, b) =>
      new Date(a.created_at).getTime() - new Date(b.created_at).getTime() ||
      Number(a.id) - Number(b.id),
  )[0];
  const state = watchdogRunState(earliest);
  if (state === "queued") {
    console.warn(
      `Daily refresh run ${earliest.id} exists for ${localDate} but has not started by watchdog time; not duplicating it.`,
    );
  } else if (state === "failed") {
    console.error(
      `Daily refresh run ${earliest.id} already completed with ${earliest.conclusion}; automatic provider retry is intentionally disabled.`,
    );
  } else {
    console.log(
      `Daily refresh watchdog satisfied for ${localDate}: run=${earliest.id} status=${earliest.status}`,
    );
  }
}

export default {
  async scheduled(controller, env) {
    if (!env.GITHUB_TOKEN) {
      throw new Error("GITHUB_TOKEN secret is not configured");
    }
    const scheduledAt = new Date(controller.scheduledTime);
    const localDate = easternDate(scheduledAt);
    const mode = scheduledMode(scheduledAt);

    if (mode === "freeze") {
      await dispatchWorkflow(env, { scheduled_session: localDate }, { workflow: "event-forecast-freeze.yml" });
      console.log(`Dispatched event forecast freeze for ${localDate}`);
      return;
    }
    if (mode === "dispatch" || mode === "watchdog") {
      await morningRefresh(controller, env, scheduledAt, mode);
      return;
    }
    console.log(
      `Ignoring UTC cron ${controller.cron}; it does not map to the active Eastern trigger hour.`,
    );
  },
};
