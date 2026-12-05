// Starts genos-frontend's `uptime` workflow on a Cloudflare cron. GitHub delays and drops
// its own schedules, so the probe cannot rely on them. This Worker only starts the probe:
// the checks and their secret stay in GitHub. It has no HTTP handler.

export const DISPATCH_URL =
    "https://api.github.com/repos/genos-tech/genos-frontend/actions/workflows/uptime.yml/dispatches";

export async function dispatch(token, send = fetch) {
    if (!token) throw new Error("uptime dispatch: GH_DISPATCH_TOKEN is not set");
    const response = await send(DISPATCH_URL, {
        method: "POST",
        headers: {
            Authorization: `Bearer ${token}`,
            Accept: "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            // GitHub refuses a request without one.
            "User-Agent": "uptime-dispatch",
        },
        body: JSON.stringify({ ref: "main" }),
        signal: AbortSignal.timeout(20_000),
    });
    // 204, or 200 when GitHub returns the new run's details.
    if (!response.ok) throw new Error(`uptime dispatch: GitHub answered ${response.status}`);
}

export default {
    async scheduled(_event, env) {
        try {
            await dispatch(env.GH_DISPATCH_TOKEN);
        } catch (error) {
            console.error(error.message);
            throw error; // marks the cron run as failed in Cloudflare
        }
    },
};
