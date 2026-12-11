// Production build of the RackCast frontend (run from the repository root).
//
//   npm run build          bundle and minify the application into app/static/dist
//   npm run build:plotly   rebuild the partial plotly.js bundle in app/static/vendor/plotly
//
// The sources in app/static (index.html, css/, js/) run as they are in the
// browser (`python -m app --dev`); the build turns them into one minified,
// content-hashed script and stylesheet, which `python -m app` serves. The
// outputs are committed, so running the application never needs Node.js.
//
// dist/build.json records a hash of the sources; a test fails when the
// sources change without a new build (tests/test_server.py).

import { createHash } from "node:crypto";
import { copyFileSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import * as esbuild from "esbuild";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const STATIC = join(ROOT, "app", "static");
const DIST = join(STATIC, "dist");
const PLOTLY_OUT = join(STATIC, "vendor", "plotly");
// ES2020: every browser released since 2020 (Chrome 80, Firefox 74, Safari 14).
const TARGET = ["es2020"];

/** Every file under ``dir``, as sorted paths relative to the repository root. */
function filesUnder(dir) {
  return readdirSync(dir, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => relative(ROOT, join(entry.parentPath, entry.name)).split("\\").join("/"))
    .sort();
}

/**
 * Hash of the frontend sources, line endings normalised so that a Windows
 * checkout gives the same value. Mirrored by ``source_hash`` in tests/test_server.py.
 */
export function sourceHash() {
  const files = [
    "app/static/index.html",
    ...filesUnder(join(STATIC, "css")),
    ...filesUnder(join(STATIC, "js")),
    "app/build/build.mjs",
  ];
  const hash = createHash("sha256");
  for (const file of files) {
    hash.update(`${file  }\n`);
    hash.update(readFileSync(join(ROOT, file), "utf8").replace(/\r\n/g, "\n"));
    hash.update("\n");
  }
  return hash.digest("hex");
}

/** Bundle and minify the application: script, stylesheet and page. */
async function buildApp() {
  rmSync(DIST, { recursive: true, force: true });
  const result = await esbuild.build({
    entryPoints: { app: join(STATIC, "js", "main.js"), rackcast: join(STATIC, "css", "rackcast.css") },
    outdir: DIST,
    entryNames: "[name]-[hash]",
    bundle: true,
    format: "esm",
    minify: true,
    sourcemap: "linked",
    target: TARGET,
    // Fonts, logos and the plotly.js bundle are served as they are. The
    // stylesheet finds the fonts at ../fonts/, from css/ as from dist/.
    external: ["/static/*", "../fonts/*"],
    metafile: true,
    logLevel: "warning",
  });
  const outputs = Object.keys(result.metafile.outputs).map((file) => relative(DIST, join(ROOT, file)).split("\\").join("/"));
  const script = outputs.find((file) => file.startsWith("app-") && file.endsWith(".js"));
  const style = outputs.find((file) => file.startsWith("rackcast-") && file.endsWith(".css"));

  const source = readFileSync(join(STATIC, "index.html"), "utf8");
  const replacements = [
    ['<link rel="stylesheet" href="/static/css/rackcast.css">', `<link rel="stylesheet" href="/static/dist/${style}">`],
    ['<script type="module" src="/static/js/main.js"></script>', `<script type="module" src="/static/dist/${script}"></script>`],
  ];
  let page = source;
  for (const [from, to] of replacements) {
    if (!page.includes(from)) throw new Error(`index.html no longer contains ${from}`);
    page = page.replace(from, to);
  }
  writeFileSync(join(DIST, "index.html"), page);
  const sizes = Object.fromEntries(outputs.filter((file) => !file.endsWith(".map")).map((file) => [file, result.metafile.outputs[relative(ROOT, join(DIST, file)).split("\\").join("/")].bytes]));
  writeFileSync(join(DIST, "build.json"), `${JSON.stringify({ source_sha256: sourceHash(), script, style, bytes: sizes }, null, 2)  }\n`);
  return sizes;
}

// plotly.js creates <style id="plotly.js-style-..."> elements; the dot is legal
// in HTML but rejected by strict validators, so the partial bundle uses dashes.
const renameStyleIds = {
  name: "rename-plotly-style-ids",
  setup(build) {
    build.onLoad({ filter: /plotly\.js[\\/]src[\\/]lib[\\/]dom\.js$/ }, (args) => {
      const code = readFileSync(args.path, "utf8");
      const renamed = code.replaceAll("'plotly.js-style-'", "'plotly-js-style-'");
      if (renamed === code) throw new Error("plotly.js no longer names its style elements plotly.js-style-");
      return { contents: renamed, loader: "js" };
    });
  },
};

// MapLibre's stylesheet, required by plotly.js from JavaScript, is injected as
// one <style id="maplibre-gl-style"> element when the first map is drawn.
const injectMapLibreCss = {
  name: "inject-maplibre-css",
  setup(build) {
    build.onResolve({ filter: /maplibre-gl\.css$/ }, (args) => ({
      path: args.path.startsWith(".") ? join(args.resolveDir, args.path) : join(ROOT, "node_modules", args.path),
      namespace: "inline-css",
    }));
    build.onLoad({ filter: /.*/, namespace: "inline-css" }, async (args) => {
      const css = (await esbuild.transform(readFileSync(args.path, "utf8"), { loader: "css", minify: true })).code;
      return {
        contents: `if (!document.getElementById("maplibre-gl-style")) {
  const style = document.createElement("style");
  style.id = "maplibre-gl-style";
  style.textContent = ${JSON.stringify(css)};
  document.head.appendChild(style);
}`,
        loader: "js",
      };
    });
  },
};

/** Build the two partial plotly.js bundles (charts, and maps on demand). */
async function buildPlotly() {
  rmSync(PLOTLY_OUT, { recursive: true, force: true });
  const result = await esbuild.build({
    entryPoints: { charts: join(ROOT, "app", "build", "plotly-charts.js"), maps: join(ROOT, "app", "build", "plotly-maps.js") },
    outdir: PLOTLY_OUT,
    chunkNames: "shared-[hash]",
    bundle: true,
    splitting: true,
    format: "esm",
    minify: true,
    target: TARGET,
    legalComments: "linked",
    // plotly.js and its dependencies were written for Node-style bundlers.
    define: { global: "globalThis", "process.env.NODE_ENV": '"production"' },
    plugins: [renameStyleIds, injectMapLibreCss],
    metafile: true,
    logLevel: "warning",
  });
  for (const [name, from] of [["LICENSE-plotly.js.txt", "plotly.js/LICENSE"], ["LICENSE-maplibre-gl.txt", "maplibre-gl/LICENSE.txt"]]) {
    copyFileSync(join(ROOT, "node_modules", from), join(PLOTLY_OUT, name));
  }
  const version = JSON.parse(readFileSync(join(ROOT, "node_modules", "plotly.js", "package.json"), "utf8")).version;
  const sizes = Object.fromEntries(Object.entries(result.metafile.outputs).map(([file, output]) => [relative(PLOTLY_OUT, join(ROOT, file)).split("\\").join("/"), output.bytes]));
  writeFileSync(join(PLOTLY_OUT, "build.json"), `${JSON.stringify({ "plotly.js": version, traces: ["scatter", "bar", "choroplethmap", "scattermap"], bytes: sizes }, null, 2)  }\n`);
  return sizes;
}

const args = new Set(process.argv.slice(2));
const sizes = args.has("--plotly") ? await buildPlotly() : await buildApp();
for (const [file, bytes] of Object.entries(sizes)) console.log(`${file.padEnd(40)} ${(bytes / 1024).toFixed(1).padStart(8)} KiB`);
