// html-validate configuration (npm run validate, and the rendered pages in
// tests/e2e): the recommended rules, with one documented exception.
//
// The municipality search follows the WAI-ARIA combobox pattern, whose list of
// suggestions has role="listbox". The rule prefer-native-element suggests a
// <select> instead, which cannot filter 8,132 municipalities as the user types
// or show the province of each suggestion.

export default {
  extends: ["html-validate:recommended"],
  rules: {
    "prefer-native-element": ["error", { exclude: ["listbox"] }],
  },
};
