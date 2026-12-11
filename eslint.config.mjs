// ESLint configuration of the frontend (npm run lint): the recommended rules
// plus a few that keep the code strict and consistent.

import js from "@eslint/js";
import globals from "globals";

export default [
  {
    ignores: [".venv/**", "venv/**", "data/**", "notebooks/**", "app/static/dist/**", "app/static/vendor/**", "node_modules/**", "test-results/**", "playwright-report/**"],
  },
  js.configs.recommended,
  {
    files: ["app/static/js/**/*.js", "app/build/plotly-*.js"],
    languageOptions: { ecmaVersion: 2023, sourceType: "module", globals: globals.browser },
  },
  {
    files: ["app/build/*.mjs", "*.config.mjs", "*.config.js"],
    languageOptions: { ecmaVersion: 2023, sourceType: "module", globals: globals.node },
  },
  {
    // Browser tests: Node code that also runs functions in the page.
    files: ["tests/e2e/**/*.js"],
    languageOptions: { ecmaVersion: 2023, sourceType: "module", globals: { ...globals.node, ...globals.browser } },
  },
  {
    rules: {
      "no-unused-vars": ["error", { args: "after-used", argsIgnorePattern: "^_" }],
      eqeqeq: "error",
      "no-implicit-globals": "error",
      "prefer-const": "error",
      "no-var": "error",
      "object-shorthand": "error",
      "prefer-template": "error",
    },
  },
];
