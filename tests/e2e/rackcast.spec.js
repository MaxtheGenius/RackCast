// Browser tests of RackCast on the production build: every page in both
// themes (no console error, no horizontal scroll, every chart and map drawn),
// accessibility (axe, WCAG 2.1 AA), valid rendered HTML (html-validate) and
// the main interactions. Run with `npm run test:e2e` (see playwright.config.mjs).

import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { FileSystemConfigLoader, HtmlValidate } from "html-validate";

const PAGES = [
  ["Overview", "/"],
  ["Explore", "/#/explore/24089"],
  ["Simulator", "/#/simulator"],
  ["Forecasts", "/#/forecasts"],
];
const THEMES = ["dark", "light"];

/**
 * Open a page in a theme, scroll through it so that every map draws, and
 * return the errors it logged.
 * @param {import("@playwright/test").Page} page
 * @param {string} path
 * @param {string} theme
 */
async function open(page, path, theme) {
  /** @type {string[]} */
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  await page.addInitScript((value) => localStorage.setItem("rackcast-theme", value), theme);
  await page.goto(path);
  await expect(page.locator("main h1").first()).toBeVisible();
  await expect(page.locator("main")).not.toHaveAttribute("aria-busy", "true");
  // Maps draw when they come into view: pass over the whole page.
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += innerHeight * 0.8) {
      scrollTo({ top: y, behavior: "instant" });
      await new Promise((resolve) => setTimeout(resolve, 120));
    }
    scrollTo({ top: 0, behavior: "instant" });
  });
  await page.waitForFunction(() => [...document.querySelectorAll(".chart, .sparkline, .map")].every((element) => element.querySelector(".main-svg, canvas")));
  return errors;
}

/**
 * The page as HTML source, the way it would be written by hand: boolean
 * attributes without a value, and the inside of the charts and plotly.js's
 * text-measuring SVG left out (that markup is plotly.js's own).
 * @param {import("@playwright/test").Page} page
 */
function renderedHtml(page) {
  return page.evaluate(() => {
    const VOID = new Set(["area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"]);
    const RAW = new Set(["script", "style"]);
    const text = (value) => value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    const attribute = (value) => value.replace(/&/g, "&amp;").replace(/"/g, "&quot;");
    const serialize = (node) => {
      if (node.nodeType === Node.TEXT_NODE) return RAW.has(node.parentNode?.localName) ? node.data : text(node.data);
      if (node.nodeType === Node.COMMENT_NODE) return `<!--${node.data}-->`;
      if (node.nodeType !== Node.ELEMENT_NODE) return "";
      const name = node.localName;
      const attributes = [...node.attributes].map((item) => (item.value === "" ? ` ${item.name}` : ` ${item.name}="${attribute(item.value)}"`)).join("");
      if (VOID.has(name)) return `<${name}${attributes}>`;
      const inner = node.classList.contains("js-plotly-plot") ? "" : [...node.childNodes].map(serialize).join("");
      // plotly.js measures text in an off-screen SVG of its own: not part of the page.
      if (node.id === "js-plotly-tester") return "";
      if (node.namespaceURI === "http://www.w3.org/2000/svg" && !inner) return `<${name}${attributes}/>`;
      return `<${name}${attributes}>${inner}</${name}>`;
    };
    return `<!DOCTYPE html>\n${serialize(document.documentElement)}\n`;
  });
}

const validator = new HtmlValidate(new FileSystemConfigLoader());

for (const theme of THEMES) {
  for (const [name, path] of PAGES) {
    test(`${name} renders in the ${theme} theme`, async ({ page }) => {
      const errors = await open(page, path, theme);
      expect(errors).toEqual([]);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      expect(overflow).toBeLessThanOrEqual(0);
    });

    test(`${name} meets WCAG 2.1 AA in the ${theme} theme`, async ({ page }) => {
      await open(page, path, theme);
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"]).analyze();
      expect(results.violations.map((violation) => `${violation.id}: ${violation.nodes.map((node) => node.target).join(", ")}`)).toEqual([]);
    });
  }
}

for (const [name, path] of PAGES) {
  test(`${name} renders valid HTML`, async ({ page }) => {
    await open(page, path, "dark");
    const report = await validator.validateString(await renderedHtml(page), "rendered.html");
    const messages = report.results.flatMap((result) => result.messages.map((message) => `${message.ruleId}: ${message.message}`));
    expect(messages).toEqual([]);
  });
}

test("the production build is served", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator('script[type="module"]')).toHaveAttribute("src", /^\/static\/dist\/app-[A-Z0-9]+\.js$/);
  await expect(page.locator('link[rel="stylesheet"]')).toHaveAttribute("href", /^\/static\/dist\/rackcast-[A-Z0-9]+\.css$/);
});

test("the theme switch changes and remembers the theme", async ({ page }) => {
  await page.goto("/");
  await page.evaluate(() => localStorage.setItem("rackcast-theme", "dark"));
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.click("#theme-toggle");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("the search finds a municipality without its accents", async ({ page }) => {
  await open(page, "/#/explore", "dark");
  const search = page.getByRole("combobox", { name: "Search a municipality" });
  await search.fill("cadiz");
  await expect(page.getByRole("option").first()).toContainText("Cádiz");
  await search.press("Enter");
  await expect(page.locator("#muni-head h1")).toHaveText("Cádiz");
  await expect(page).toHaveURL(/#\/explore\/11012$/);
});

test("clicking a municipality on the map opens its profile", async ({ page, isMobile }) => {
  test.skip(isMobile, "the map is clicked with a mouse");
  /**
   * Point at a municipality of the overview map, as a hand would, click it and
   * check that its profile opens (a click the busy test browser drops is repeated).
   * @param {string} name
   * @param {string} code
   * @param {number} lon
   * @param {number} lat
   */
  async function clickMap(name, code, lon, lat) {
    await open(page, "/", "dark");
    const map = page.locator("#overview-map");
    await map.evaluate((element) => scrollTo({ top: element.getBoundingClientRect().top + scrollY - 120, behavior: "instant" }));
    await page.waitForTimeout(300);
    const point = await map.evaluate((element, [x, y]) => {
      const view = element._fullLayout.map._subplot.map;
      const at = view.project([x, y]);
      const box = view.getCanvas().getBoundingClientRect();
      return { x: box.left + at.x, y: box.top + at.y };
    }, [lon, lat]);
    for (let step = 5; step >= 0; step--) {
      await page.mouse.move(point.x - step * 4, point.y);
      await page.waitForTimeout(40);
    }
    // Click once the map reads out the municipality under the pointer.
    const profile = new RegExp(`#/explore/${code}$`);
    await expect(async () => {
      if (!profile.test(page.url())) {
        await expect(map.locator(".hoverlayer .hovertext")).toContainText(name, { timeout: 2_000 });
        await page.mouse.click(point.x, point.y);
      }
      await expect(page).toHaveURL(profile, { timeout: 3_000 });
    }).toPass({ timeout: 20_000 });
    await expect(page.locator("#muni-head h1")).toHaveText(name);
  }
  // Any municipality: Madrid.
  await clickMap("Madrid", "28079", -3.7038, 40.4168);
  // The highlighted one, under its marker: León, the most viable.
  await clickMap("León", "24089", -5.5703, 42.5987);
});

test.describe("simulator", () => {
  /** Wait until the simulation of the last change has been drawn. */
  async function settled(page) {
    await page.waitForTimeout(400);
    await expect(page.locator("#sim-status")).not.toHaveAttribute("data-state", "busy");
  }

  test("inputs change the results, and invalid ones are explained", async ({ page }) => {
    await open(page, "/#/simulator", "dark");
    const power = page.locator("[data-scope=center][data-name=it_power_mw][data-kind=number]");
    const consumption = page.locator("#sim-kpis .stat").first().locator(".stat-value");
    const investment = page.locator("#sim-kpis .stat").nth(4).locator(".stat-value");
    const before = await consumption.textContent();
    await power.fill("40");
    await settled(page);
    await expect(consumption).not.toHaveText(before || "");
    const tierThree = await investment.textContent();
    await page.click("button[data-name=tier][data-value=IV]");
    await settled(page);
    await expect(investment).not.toHaveText(tierThree || "");
    await power.fill("0");
    await settled(page);
    await expect(page.locator("#sim-error")).toContainText("IT power");
    await expect(page.locator("#sim-status")).toHaveAttribute("data-state", "error");
    await power.fill("20");
    await settled(page);
    await expect(page.locator("#sim-error")).toBeHidden();
  });

  test("choosing a recommended municipality details its impact", async ({ page, isMobile }) => {
    await open(page, "/#/simulator", "dark");
    // Phones get a list of cards, wider screens the table.
    const items = isMobile ? page.locator("#sim-cards button") : page.locator("#sim-table tbody tr");
    await expect(isMobile ? page.locator("#sim-table") : page.locator("#sim-cards")).toBeHidden();
    const third = items.nth(2);
    const name = (await third.locator(".table-name strong").textContent()) || "";
    await third.click();
    await settled(page);
    await expect(page.locator("#sim-selected h2")).toHaveText(name);
  });
});

test("monthly forecasts are offered only where they exist", async ({ page }) => {
  await open(page, "/#/forecasts?variable=electricity_demand_mwh&scope=ES&frequency=month", "dark");
  await expect(page.locator("[data-frequency=month]")).toHaveAttribute("aria-pressed", "true");
  await page.selectOption("#fc-scope", "01");
  await expect(page).toHaveURL(/scope=01&frequency=year/);
  await expect(page.locator("[data-frequency=month]")).toBeDisabled();
  await expect(page.locator("#fc-body .card-title").first()).toContainText("Andalucía");
});

test("the forecast tabs switch the variable and the address", async ({ page }) => {
  await open(page, "/#/forecasts", "dark");
  await page.getByRole("tab", { name: "Population" }).click();
  await expect(page.locator("#fc-body .card-title").first()).toContainText("Population");
  await expect(page).toHaveURL(/variable=population/);
});
