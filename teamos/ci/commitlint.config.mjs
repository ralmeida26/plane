// Copyright (c) 2026-present Axxion and contributors
// SPDX-License-Identifier: AGPL-3.0-only

// commitlint rules for TeamOS commits and pull request titles: the types and scopes listed in
// teamos/CONTRIBUTING.md ("Commit messages"). Change both together. CI copies this file next to its
// own install of commitlint (.github/workflows/teamos-ci.yml).

export default {
  extends: ["@commitlint/config-conventional"],
  rules: {
    "type-enum": [2, "always", ["feat", "fix", "docs", "test", "build", "ci", "chore", "refactor", "perf", "revert"]],
    "scope-enum": [
      2,
      "always",
      [
        "api",
        "web",
        "admin",
        "deploy",
        "e2e",
        "adr",
        "db",
        "tools",
        "org",
        "gov",
        "templates",
        "tasks",
        "rules",
        "notify",
        "settings",
        "dashboard",
        "surveyor",
        "kpi",
      ],
    ],
    "header-max-length": [2, "always", 72],
  },
};
