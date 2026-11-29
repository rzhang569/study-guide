---
name: study-guide
description: Build an interactive exam review website for a course. It has lecture-by-lecture notes with slide references and plain-language explanations, a practice bank that explains every option, step-by-step short answers, timed mock exams drawn from a separate pool calibrated to the real exam, and a mistake notebook. Exported progress lets you find weak spots and write targeted new drills. Use this whenever a student wants to prepare for a midterm, final or quiz, or asks for a study guide, review page, practice questions or a mock exam from their slides, notes or course website. Also use it when they share exam-prep progress and ask what to review next, even if they never say "website".
license: MIT
compatibility: Works with any agent that can run scripts. Needs Python 3 to build (standard library only; count_exam.py also needs pypdf). Web access helps research the course; a browser tool in the student's signed-in browser lets the agent fetch course files from Canvas and similar sites, and also helps check the page. The built page is one HTML file that works offline except for fonts and MathJax from public CDNs.
metadata:
  version: "0.1.0"
---

# Study guide

You produce **one self-contained HTML page** per exam, built from a course folder of plain files by `scripts/build.py`. The page has three parts:

- **Notes**, one section per lecture. Every claim cites a slide page. Each topic comes with plain-language boxes, worked examples, figures and red "trap" boxes. A practice box at the end of each section lets the student test themselves right after reading.
- **A practice center** with four tabs:
  - a practice bank with instant feedback and an explanation for every option;
  - step-by-step short answers with partial credit;
  - timed mock exams drawn from their own pool in the real exam's proportions;
  - a mistake notebook that fills itself.
- **A progress report**, which the page keeps for you. You read it later and write new drills that target what the student actually got wrong.

The engine (`assets/engine.js`) and the styles (`assets/page.css`) are finished and tested, so your job is the content and the questions. Most of what makes a page useful is in the reference files; read them when you reach that step.

| When you are about to... | Read |
|---|---|
| write the lecture sections | `references/content-standard.md` |
| write or audit questions, or calibrate the mock exam | `references/question-bank.md` |
| check a field name, the progress format or the db docs | `references/data-format.md` |

`examples/demo/` is a complete small course (fictional PROB 101, three lectures). When unsure how something should look, copy the pattern from its sources: `sections/*.html`, `practice.json`, `mock.json` and `short.json`.

Don't read `assets/engine.js`, `assets/page.css` or any built `review.html`. `build.py` inlines them, they are tens of thousands of tokens, and nothing in them needs your edits.

In the commands below, `<skill-dir>` is the folder that contains this `SKILL.md`. On Windows, use `py -3` (or `python`) instead of `python3`: there `python3` is often a Microsoft Store placeholder that prints nothing and exits with code 9009, or opens the Store. Elsewhere, if `python3` is not found, try `python`.

**No Python at all?** Offer to install it for the student instead of sending them off to do it. Installing software changes their computer, so **ask first and wait for a yes**: say what you'll install, what will pop up and what they'll click. Once they agree, do it:
- **Windows:** `winget install -e --id Python.Python.3.13 --source winget` (`--source winget` avoids the Microsoft Store source, whose first use asks a Y/N question inside your shell that the student can't see or answer). If `winget` is missing, open the Microsoft Store page for "Python install manager" and ask them to click **Get**. Windows may ask for permission; they click **Yes**.
- **macOS:** run `xcode-select --install`. Apple's window offers the command line developer tools, which include Python 3 and Git; they click **Install**, then **Agree** to the license, wait a few minutes, and click **Done**.
- **Linux:** use the system package manager (for example `sudo apt install python3`); they type their own password if asked.

Afterwards, open a new shell, because PATH only updates there, and check with `py -3 --version` or `python3 --version`. On Windows a new shell inside the same app can keep the old PATH, so a successful install can look like a failure. If the check fails, call the new interpreter by its full path, usually `%LOCALAPPDATA%\Programs\Python\Python313\python.exe` or `C:\Program Files\Python313\python.exe` (on Windows on ARM the folder is `Python313-arm64`), and keep going in the same chat. If the install can't run from your shell at all, give the student the exact clicks instead.

## 1. Find out what the exam is

Get these facts first. Look them up when you can, and ask the student only for what you cannot find. Students often don't know the format yet; that doesn't block the notes or the practice bank. Build those from the lectures you have, and say on the page which facts are still unconfirmed (step 3).

- **Exam:** date and time, length in minutes, which lectures are in scope, the format, and allowed materials. Format means question types, how many of each and their points. Materials means note sheets, a calculator or nothing.
- **Sources:** slides (PDFs or links), readings, the course website, and any official practice questions, quiz results or sample exam.
- **Student:** the language they want the page in (`lang`: `zh` or `en` for the interface; write the content in their language), and how strong their background is. A student who says "I'm lost" needs plain-language boxes on almost every topic.

### Get the files yourself

Most students have not downloaded anything yet, so don't stop at "please send me your slides". Collect the files into a `materials/` folder in the working directory (not inside the course folder), in this order:

1. **What is already here.** Files the student attached or dragged into the chat, and PDFs in the current folder. Look before asking.
2. **Public pages.** Many course websites, schedules and slide links are public. If you have web access, open them and download the slides directly.
3. **Pages behind a login** (Canvas, Moodle, Blackboard, Piazza). Check whether you have a tool that works in the student's own signed-in browser, such as the Claude in Chrome tools in Claude Code or a computer-use tool. That browser is the student's account, so **ask first and wait for a yes**, unless the student already asked you to fetch from it: name the site, the course and the files ("Canvas, STAT 240, the slides for lectures 1–4 and the syllabus"). Once they agree, download only those files and list what you got. Stay inside that course's files, modules and syllabus; don't open grades, messages, submissions or other courses. If a sign-in page appears, ask the student to sign in; never type a password.
4. **No such tool, or the student says no.** Offer the two ways in one short message and let the student pick:
   - connect a browser extension your agent supports (for Claude Code, Claude in Chrome), then say so, and you fetch the files you named;
   - or download the files themselves, with the exact clicks. On Canvas: open the course, go to **Files**, tick the slides for the lectures in scope (and the syllabus) and press **Download**, which makes one zip. If the instructor hid **Files**, go through **Modules** and download each slide file. Then drag the zip into the chat or tell you the folder.

Whichever way, collect only course material for the exam's scope: never homework solutions, answer keys or graded submissions. Fetch a sample exam only if the student asks, and don't open it (see step 2).

Ask only for what you need first: the slides for the lectures in scope. The syllabus, practice questions and a sample exam can come later. Unzip archives yourself. Convert `.pptx` or `.key` decks to PDF when you can, so slide references match the page numbers the student sees. If a `.pptx` can't be converted, or its speaker notes hold content the slides leave out, read it with `python3 <skill-dir>/scripts/extract_pptx.py deck.pptx --output deck.json`: text, tables and speaker notes per slide, numbered 1, 2, 3 in presentation order. Hidden slides count and are marked `hidden`. A PDF export leaves them out unless "Include hidden slides" was ticked, so if the student reads a PDF, check whether it has them before citing page numbers. It can't read text inside pictures, charts or diagrams, so look at the slides it lists under `look`; a slide it couldn't read says so under `problem`.

If you can browse, research the course yourself: the schedule page, the syllabus and posted quiz results. Look for patterns worth telling the student, such as "the in-class checkpoint questions come right after a specific slide" or "the official bank says it uses the same format as the exam". Put the logistics in the page's hero section.

**Check the course's AI policy** in the syllabus. Some courses forbid AI-generated study material or ban AI help on graded work. If the policy forbids this, tell the student before building. Never put graded homework answers on the page.

## 2. Calibrate the mock exam without spoilers

Students often want to save the official sample exam for one timed run. Then do not read its questions; measure it instead:

```bash
python3 <skill-dir>/scripts/count_exam.py sample_exam.pdf
```

The script never prints question, option or scenario text. It prints:

- the number of pages and questions, and the options per question;
- point values, the time limit and the cover instructions (calculator, notes);
- part headings and question ranges that share a scenario ("Questions 11–14 …");
- the numbers of questions that refer back to earlier material.

Use the output to set the mock sections (types and counts) and the time limit. A question that refers back, such as a short answer reusing an earlier scenario, belongs with that scenario when you describe the exam's structure.

If the script cannot tell you something, report it as unknown and ask the student to look at the cover page. If nobody knows, carry on and label your guess (step 3). Do not write your own probe that prints words or numbers from inside the questions. Even a stray "total" or "%" hints at a question's topic, and the numbers in an equation give the question away.

Ask before opening any sample or answer key. Even when the student allows reading it, use it only for calibration (structure, difficulty, style). Never copy its questions or scenarios into the page.

## 3. Set up the course folder

```bash
python3 <skill-dir>/scripts/build.py --init <course-dir>
```

This copies the demo course. Then edit `course.json`:

- `title`, `lang` and `lectures`. Lecture labels are exactly what questions and groups use, e.g. `"L1"` or `"L5–L6"`.
- `storageKey`: unique per course and exam, e.g. `"bio201-mt1"`. Progress is stored under it, so **never change it once the student has started**.
- `mock.sections`: one entry per question type, in exam order, with counts matching the real paper.
- `mock.minutes`: limits to choose from. Include the real one; if the mock omits long questions, also offer a proportionally shorter one.
- If the format or time limit is unknown, pick a sensible layout and say it's a guess, in `mock.note` and in the hero ("practice layout: the real exam's format isn't announced yet"). Never present your own counts or the demo's defaults as the real exam. If you can't write a useful mock pool yet, delete `mock.json`; the page then hides the mock tab.

Delete the demo's sections and questions as you replace them. See `references/data-format.md` for every field.

## 4. Write the sections

Write one file per lecture in `sections/` (`10-l1.html`, `20-l2.html`, …), plus `00-hero.html` for logistics and a final traps list. Each lecture is a `<section class="part" id="...">`. Its practice box appears automatically when a practice group points at that id with `"sec"`.

`references/content-standard.md` has the full recipe and the HTML for every component. In short: cite every claim, open hard lectures with a glossary and analogies, give each topic a one-line lead, a concrete example before any formula, a plain-language box, a figure where a picture helps, and a trap box for what true/false questions twist. For the one process per lecture students find hardest to follow, a step-by-step walkthrough (section 8 there) builds the figure up one step at a time and can read the steps aloud.

## 5. Write the questions

There are three banks. `references/question-bank.md` has the rules and the audit checklist.

- `practice.json`: 8–15 questions per lecture. Mix single choice, true/false, multi-select and fill-in, plus an occasional flashcard. Every option has its own explanation.
- `mock.json`: **its own questions**, never copies of practice items. Aim for about twice what one paper draws from each type, so repeat papers differ. Match the real exam's style as far as you know it.
- `short.json` (optional): step-by-step versions of the exam's short-answer types. Each step is a tolerant fill-in, a choice, or a self-check against the model answer.

## 6. Build and check

```bash
python3 <skill-dir>/scripts/build.py <course-dir>
```

Errors stop the build. Warnings come from the question-bank checks; fix them unless you have a reason not to. They flag patterns such as:

- the correct answer is the longest option in too many questions;
- one letter is the shown answer too often;
- two options of one question show the same text;
- every multi-select has the same number of answers;
- a mock question is a practice question with new numbers.

Add `--strict` to make warnings end the build with exit code 2 (the page is still written), so you can keep fixing until it is clean. Then open `<course-dir>/review.html` in a browser and check:

- the console shows no errors and formulas render;
- answering a practice question, a short-answer step and a full mock paper works;
- at 375 px width nothing scrolls the page sideways (figures and tables scroll inside their own boxes);
- no text in a figure overlaps a line, an arrowhead or other text (take a screenshot).

## 7. Deliver

- **Local (any agent):** open the page in the student's **default browser** (macOS `open "<path>"`; Windows PowerShell `Invoke-Item "<path>"`; Linux `xdg-open "<path>"`) and give the file path. Don't leave them with a copy in your own preview or built-in browser pane: progress is saved per browser (localStorage), and the student will come back in their normal browser. Your browser tool is for your own checks in step 6. If the command opens an editor instead of a browser (some computers link `.html` to one), tell the student to right-click the file and open it with their browser. The **Export progress** button in the practice center gives the student JSON to paste back to you.
- **claude.ai artifact (Claude only; experimental, not yet tested end to end):** publish the built HTML and grant the `db` capability. If `window.claude.use("db")` is available, the engine mirrors progress to the docs `progress/practice` and `progress/mock` and keeps a summary in `progress/report`. Before relying on it, answer one question on the published page and read `progress/report` back. If the doc is missing, tell the student to use **Export progress** instead.

Tell the student in two or three lines how to use the page: read a section, do its practice box, mock exams near the end, and the mistake notebook the day before.

## 8. Close the loop

When the student comes back, read their progress before changing anything. Use the exported JSON they paste or send (its `report` field), or the `progress/report` db doc if artifact sync is working. The report lists:

- first-try accuracy per lecture;
- every missed practice question with what they answered and the right answer;
- short-answer steps they missed;
- mock-exam history, plus the last paper's wrong and flagged questions.

Then:

1. **Name the weak spots** in a few lines. Count lectures below about 80% first-try accuracy, repeated misconceptions, and short-answer steps that keep failing. Also count questions flagged as unsure but answered right; those are shaky knowledge too.
2. **Write new drills** for each weak spot. Re-ask the same concept in different words, numbers or scenarios; never repeat the question they missed. Add them to `practice.json` with new ids, and to `mock.json` if the mock pool is thin there.
3. **Fix the explanation**, not just the questions. If a misconception repeats, the section probably explains it badly. Add a plain-language box, a worked example, a figure or a step-by-step walkthrough aimed at that exact mix-up.
4. Rebuild, then tell the student what changed and where.

### Keep saved progress valid when editing

Records are keyed by `storageKey`, question `id` and **original option index**. So:

- keep the `storageKey` and existing ids;
- don't reorder, insert or delete options in questions that have been answered (append a new question instead);
- don't reuse an old id for a different question;
- if a question's meaning or answer changes, give it a new id and remove the old one. Records for removed ids are ignored, not misread.

The engine shuffles the order options are shown in with a seed from the id, so the stored indexes stay correct. To change which letter an answer is shown as, set `"show"` (see `references/data-format.md`) instead of reordering options. Fixing typos or wording in stems and explanations is always safe, and so is editing section HTML.

## What students asked for

These lessons come from building review pages that were used for real exams:

- Abstract explanations didn't land. Students asked for concrete numbers first ("flip a coin 10 times…"), then the formula, with derivations folded away and labelled as not on the exam.
- Studying several lectures before practicing was exhausting. That is why every section ends with its own practice box.
- Format pickiness was infuriating, such as being marked wrong for `1/2` instead of `0.5`. The engine compares numeric answers by value; list text variants in `accept`.
- Students learn answer patterns fast. The correct answer was usually the longest option, every multi-select had 3 answers, and the correct answer was always B. The build audits the first two; the engine shuffles display order.
- A mock exam that reused practice questions measured memory, not understanding. That is why the mock pool is separate.
- Students wanted to select option text to copy it, and a timer that submits by itself when time runs out.
