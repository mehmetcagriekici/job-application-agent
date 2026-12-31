# source_of_truth.example

A **fictional** candidate (Deniz Aydın — not a real person; every name, link, number and project here is made up) in exactly the format the pipeline reads. It exists so the project can be read, tested and run without anyone's real data.

To use your own profile, create `source_of_truth/` next to this folder with the same five files — it's git-ignored, so it never leaves your machine. The code picks the folder in this order: the `SOURCE_OF_TRUTH_DIR` environment variable, then `source_of_truth/` if it exists, then this example.

## Files

- **`profile.json`** — personal details (fill the resume and letter headers), summary, skills, projects, certifications, education, `job_preferences` (answers to deterministic screening questions: salary, visa, notice period, languages), `eeo`, and `screening_answers` (answers to questions real forms ask besides those: preferred name, employer agreements, start date, how you heard about the job, expected salary, self-ratings, production experience; for `form_automation/`, not read by anything yet).
- **`projects-detail.json`** — deeper material per project (planning, structure, turning points), merged with `profile.json`'s `projects` by name. A project without an entry here still works; matching logs a warning.
- **`general-stories.json`** — anecdotes not tied to one project, for behavioral questions.
- **`known-gaps.json`** — the candidate's recurring gaps. The four `gap` ids are fixed (the rules in `../tailoring/gaps/` are keyed on them); `text` goes into a cover letter word for word when the posting asks for what's missing; `guidance` never reaches a letter.
- **`preferences.json`** — roles, locations and stacks the candidate is open to (search facts for `matching/`), plus `title_preferences`: word lists a posting's title is checked against before any search.

Nothing in the pipeline writes to this folder.
