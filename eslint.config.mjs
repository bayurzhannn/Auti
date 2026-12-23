import js from "@eslint/js"
import globals from "globals"

export default [{
  files: ["static/**/*.js", "scripts/**/*.js"],
  languageOptions: {ecmaVersion: 2023, globals: {...globals.browser, ...globals.serviceworker, neurostep:"readonly"}},
  rules: {...js.configs.recommended.rules, "no-unused-vars":["error", {
    args: "after-used", varsIgnorePattern: "^routineSymbols$", caughtErrors:"none"
  }]}
}]
