import { exec, home } from "herdr";

const GITHUB_ITEM_RE = /^https:\/\/github\.com\/[^/]+\/[^/]+\/(issues|pull)\/[0-9]+([/?#].*)?$/;

export async function handleLink(click) {
  const link = click?.link;
  const url = typeof click === "string" ? click : link?.url || link?.raw || "";
  if (!GITHUB_ITEM_RE.test(url)) {
    return "pass";
  }
  const base = `${home()}/.config/herdr`;
  try {
    const match = await exec("python3", ["-B", `${base}/scripts/ops_config.py`, "match-url", url], { timeout: 3000 });
    if (match.code !== 0) {
      return "pass";
    }
    await exec("bash", [`${base}/plugins/herdr-ops/action-preview-link.sh`, url], { timeout: 8000 });
    return "handled";
  } catch (_err) {
    return "pass";
  }
}
