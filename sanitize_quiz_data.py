name: Clean Questions and Answer Keys

on:
  workflow_dispatch:

permissions:
  contents: write

jobs:
  clean-files:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout repository
        uses: actions/checkout@v6

      - name: Set up Python
        uses: actions/setup-python@v6
        with:
          python-version: "3.12"

      - name: Run cleaning and deduplication script
        run: python sanitize_quiz_data.py

      - name: Commit and push only questions and answer keys
        run: |
          git config --local user.email "github-actions[bot]@users.noreply.github.com"
          git config --local user.name "github-actions[bot]"
          git add questions_3925.json answerKeys_3925.json
          if git diff --staged --quiet; then
            echo "No changes in questions_3925.json or answerKeys_3925.json to commit."
          else
            git commit -m "chore: clean questions_3925.json and answerKeys_3925.json"
            git push
          fi
